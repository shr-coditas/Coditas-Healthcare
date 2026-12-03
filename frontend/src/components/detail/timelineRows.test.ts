import { describe, expect, it } from "vitest";
import type { RunEvent, RunInfo } from "../../api/runs";
import { run, stageEvent } from "../../testing/fixtures";
import { timelineRows } from "./timelineRows";

const asRun = (over: Record<string, unknown>) => run(over) as unknown as RunInfo;
const events = [stageEvent] as RunEvent[];

describe("timelineRows (M2b-AC6)", () => {
  it("completed run: the stage row, then 'Processing finished' with the run time", () => {
    const rows = timelineRows(asRun({}), events);
    expect(rows.map((r) => [r.label, r.state, r.detail])).toEqual([
      ["Text extraction", "ok", "Completed · 1.7 s"],
      ["Processing finished", "ok", "Completed · 1.3 s"],
    ]);
  });

  it("failed run: failed stage and a 'Processing failed' row with code and message", () => {
    const failedEvent = { ...stageEvent, outcome: "error", error_code: "extraction_timeout", duration_ms: 120000 } as RunEvent;
    const rows = timelineRows(asRun({ status: "failed", error_code: "extraction_timeout", extraction_summary: null }), [failedEvent]);
    expect(rows[0]).toMatchObject({ label: "Text extraction", state: "error", detail: "Failed · 120.0 s", note: "extraction_timeout" });
    expect(rows[1]).toMatchObject({ label: "Processing failed", state: "error", detail: "Failed · extraction_timeout" });
    expect(rows[1].note).toContain("took longer than the time limit");
  });

  it("queued run: only a waiting row, no final row", () => {
    const rows = timelineRows(asRun({ status: "queued", current_stage: null, started_at: null, finished_at: null }), []);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ label: "Queued", state: "pending", detail: "Waiting to start" });
  });

  it("running run: the current stage is 'In progress' unless its event already exists; no final row", () => {
    const running = asRun({ status: "running", current_stage: "text_extraction", finished_at: null });
    expect(timelineRows(running, []).map((r) => [r.label, r.detail])).toEqual([["Text extraction", "In progress"]]);
    const withEvent = timelineRows(running, [{ ...stageEvent, outcome: null, duration_ms: null } as RunEvent]);
    expect(withEvent).toHaveLength(1);
    expect(withEvent[0].detail).toBe("In progress");
  });

  it("completed run without timestamps still shows a finished row (no NaN)", () => {
    const rows = timelineRows(asRun({ started_at: null, finished_at: null }), []);
    expect(rows[0]).toMatchObject({ label: "Processing finished", detail: "Completed" });
  });
});
