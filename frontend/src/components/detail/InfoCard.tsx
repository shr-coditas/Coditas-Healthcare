import type { RunInfo } from "../../api/runs";
import { GearIcon } from "../../icons";
import { stageLabel } from "../../runMessages";
import { RunStatusPill } from "./RunStatusPill";

/** Status, stage, page count and OCR engine of the latest run (as in M2's run details). */
export function InfoCard({ run }: { run: RunInfo | null }) {
  const summary = run?.extraction_summary ?? null;
  return (
    <section className="card" aria-labelledby="info-heading">
      <h2 id="info-heading" className="card-title">
        <GearIcon size={22} /> Processing Information
      </h2>
      {run === null ? (
        <p className="note">No processing run yet.</p>
      ) : (
        <dl className="facts">
          <dt>Status</dt>
          <dd>
            <RunStatusPill status={run.status} />
          </dd>
          <dt>Stage</dt>
          <dd>{run.current_stage ? stageLabel(run.current_stage) : "-"}</dd>
          <dt>Page count</dt>
          <dd>{summary ? summary.page_count : "-"}</dd>
          <dt>OCR engine</dt>
          <dd>{summary ? (summary.ocr ? `${summary.ocr.engine} ${summary.ocr.version}` : "Not used") : "-"}</dd>
        </dl>
      )}
    </section>
  );
}
