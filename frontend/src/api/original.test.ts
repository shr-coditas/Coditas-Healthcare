import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchOriginal, OriginalFetchError } from "./original";

function bytes(type: string | null, status = 200) {
  const headers: Record<string, string> = type ? { "Content-Type": type } : {};
  return new Response(new Uint8Array([1, 2, 3]), { status, headers });
}

describe("fetchOriginal (M2b-AC7)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("calls the audited original endpoint once, with the id URL-encoded", async () => {
    const fetchMock = vi.fn().mockResolvedValue(bytes("application/pdf"));
    vi.stubGlobal("fetch", fetchMock);
    await fetchOriginal("a/b");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/documents/a%2Fb/original");
  });

  it.each([
    ["application/pdf", "pdf"],
    ["image/png", "image"],
    ["image/jpeg", "image"],
    ["IMAGE/PNG; charset=binary", "image"],
  ])("kind is chosen by response content type %s", async (type, kind) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(bytes(type)));
    const file = await fetchOriginal("d1");
    expect(file.kind).toBe(kind);
    expect(file.blob.type).toBe(type.split(";")[0].trim().toLowerCase());
  });

  it.each(["text/html", "application/octet-stream", null])("rejects content type %s as not previewable", async (type) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(bytes(type)));
    await expect(fetchOriginal("d1")).rejects.toMatchObject({ name: "OriginalFetchError", status: -1 });
  });

  it("maps HTTP errors and network failures, and passes an abort through unchanged", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(bytes("application/pdf", 404)));
    await expect(fetchOriginal("d1")).rejects.toMatchObject({ status: 404 });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    await expect(fetchOriginal("d1")).rejects.toBeInstanceOf(OriginalFetchError);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new DOMException("aborted", "AbortError")));
    await expect(fetchOriginal("d1")).rejects.toMatchObject({ name: "AbortError" });
  });
});
