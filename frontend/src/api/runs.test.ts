import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchRun, fetchRunEvents, RunFetchError } from "./runs";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("runs API client (M2)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("fetchRun GETs /api/runs/{id} and returns the run", async () => {
    const run = { id: "r1", status: "completed", extraction_summary: null };
    const fetchMock = vi.fn().mockResolvedValue(json(run));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchRun("r1")).resolves.toEqual(run);
    expect(fetchMock).toHaveBeenCalledWith("/api/runs/r1", expect.anything());
  });

  it("fetchRunEvents GETs /api/runs/{id}/events and returns the list", async () => {
    const events = [{ seq: 1, event_type: "stage", name: "text_extraction" }];
    const fetchMock = vi.fn().mockResolvedValue(json(events));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchRunEvents("r1")).resolves.toEqual(events);
    expect(fetchMock).toHaveBeenCalledWith("/api/runs/r1/events", expect.anything());
  });

  it("encodes the id in the path", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({}));
    vi.stubGlobal("fetch", fetchMock);
    await fetchRun("a/b?c");
    expect(fetchMock).toHaveBeenCalledWith("/api/runs/a%2Fb%3Fc", expect.anything());
  });

  it("throws a typed 404 error carrying the backend code", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ error: "not_found" }, 404)));
    const error = await fetchRun("nope").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(RunFetchError);
    expect(error).toMatchObject({ status: 404, code: "not_found" });
  });

  it("throws with a null code for a non-JSON error body", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("boom", { status: 500 })));
    await expect(fetchRunEvents("r1")).rejects.toMatchObject({ status: 500, code: null });
  });

  it("maps a network failure to status 0", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    await expect(fetchRun("r1")).rejects.toMatchObject({ name: "RunFetchError", status: 0, code: null });
  });
});
