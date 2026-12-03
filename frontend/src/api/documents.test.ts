import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchDocuments, UploadError, uploadDocument } from "./documents";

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
