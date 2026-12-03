import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchDocument, fetchDocuments, UploadError, uploadDocument } from "./documents";

describe("fetchDocument (M2b-AC3)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("returns the document and URL-encodes the id", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "d1", label: "doc-ab12cd" })));
    vi.stubGlobal("fetch", fetchMock);
    expect(await fetchDocument("d 1")).toMatchObject({ label: "doc-ab12cd" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/documents/d%201");
  });

  it("maps 404, 500 and a network failure to DocumentFetchError with the status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 404 })));
    await expect(fetchDocument("x")).rejects.toMatchObject({ name: "DocumentFetchError", status: 404 });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("boom", { status: 500 })));
    await expect(fetchDocument("x")).rejects.toMatchObject({ status: 500 });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    await expect(fetchDocument("x")).rejects.toMatchObject({ status: 0 });
  });

  it("passes an abort through unchanged", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new DOMException("aborted", "AbortError")));
    await expect(fetchDocument("x")).rejects.toMatchObject({ name: "AbortError" });
  });
});

const file = new File(["x"], "CANARY-Jane-Doe-MRN123456.pdf", { type: "application/pdf" });

describe("documents API client", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("uploadDocument returns the document on 202", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ label: "doc-ab12cd" }), { status: 202 })));
    expect((await uploadDocument(file)).label).toBe("doc-ab12cd");
  });

  it("uploadDocument throws UploadError with the backend code", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "empty_file" }), { status: 422 })));
    await expect(uploadDocument(file)).rejects.toMatchObject({ status: 422, code: "empty_file" });
  });

  it("uploadDocument throws UploadError with a null code on non-JSON and on network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("oops", { status: 500 })));
    await expect(uploadDocument(file)).rejects.toMatchObject({ status: 500, code: null });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    const error = await uploadDocument(file).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(UploadError);
    expect(error).toMatchObject({ status: 0, code: null });
  });

  it("fetchDocuments returns the items and throws on an error status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [{ label: "doc-ab12cd" }] }), { status: 200 })));
    expect(await fetchDocuments()).toHaveLength(1);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("x", { status: 503 })));
    await expect(fetchDocuments()).rejects.toThrow("503");
  });
});
