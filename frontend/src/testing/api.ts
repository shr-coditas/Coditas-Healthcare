import { vi } from "vitest";
import { json } from "./fixtures";

type Handler = (init?: RequestInit) => Response | Promise<Response>;

/**
 * Stubs `fetch` with exact-URL routes (the dashboard calls `/api/...`); any other URL answers 404.
 * Returns the mock so tests can count and inspect calls.
 */
export function stubApi(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const handler = routes[url];
    return handler ? handler(init) : json({ error: "not_found" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function callsTo(fetchMock: ReturnType<typeof vi.fn>, url: string): number {
  return fetchMock.mock.calls.filter((c) => c[0] === url).length;
}

/** jsdom has no object URLs; give the preview something to create and revoke. */
export function stubObjectUrls() {
  const create = vi.fn((blob: Blob) => `blob:test/${blob.type || "none"}`);
  const revoke = vi.fn();
  Object.defineProperty(URL, "createObjectURL", { value: create, configurable: true, writable: true });
  Object.defineProperty(URL, "revokeObjectURL", { value: revoke, configurable: true, writable: true });
  return { create, revoke };
}
