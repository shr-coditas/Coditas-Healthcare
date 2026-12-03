import type { RunEvent, RunInfo } from "../../api/runs";
import { formatDuration } from "../../format";
import { describeRunError, stageLabel } from "../../runMessages";
import { processingMs } from "../../runStats";

export interface TimelineRow {
  key: string;
  label: string;
  state: "ok" | "error" | "pending";
  detail: string;
  note?: string;
}

function eventRow(e: RunEvent): TimelineRow {
  const failed = e.outcome !== null && e.outcome !== "ok";
  const outcome = e.outcome === null ? "In progress" : e.outcome === "ok" ? "Completed" : "Failed";
  const parts = [outcome, e.duration_ms === null ? null : formatDuration(e.duration_ms)].filter(Boolean);
  return {
    key: `event-${e.seq}`,
    label: stageLabel(e.name),
    state: e.outcome === null ? "pending" : failed ? "error" : "ok",
    detail: parts.join(" · "),
    note: e.error_code ?? undefined,
  };
}

/** Rows for the recorded events plus the run's own state (M2b-AC6). The final row only appears once terminal. */
export function timelineRows(run: RunInfo, events: RunEvent[]): TimelineRow[] {
  const rows = events.map(eventRow);
  if (run.status === "queued") {
    rows.push({ key: "queued", label: "Queued", state: "pending", detail: "Waiting to start" });
  } else if (run.status === "running") {
    const stage = run.current_stage ?? "text_extraction";
    if (!events.some((e) => e.name === stage)) {
      rows.push({ key: "running", label: stageLabel(stage), state: "pending", detail: "In progress" });
    }
  } else if (run.status === "completed") {
    const total = processingMs(run);
    rows.push({
      key: "finished",
      label: "Processing finished",
      state: "ok",
      detail: ["Completed", total === null ? null : formatDuration(total)].filter(Boolean).join(" · "),
    });
  } else if (run.status === "failed") {
    rows.push({
      key: "failed",
      label: "Processing failed",
      state: "error",
      detail: run.error_code ? `Failed · ${run.error_code}` : "Failed",
      note: run.error_code ? describeRunError(run.error_code) : undefined,
    });
  }
  return rows;
}
