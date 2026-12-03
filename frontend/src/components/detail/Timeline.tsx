import type { RunEvent, RunInfo } from "../../api/runs";
import { CheckCircleIcon, ClockIcon, CrossCircleIcon } from "../../icons";
import { timelineRows } from "./timelineRows";

const ICONS = {
  ok: <CheckCircleIcon size={20} />,
  error: <CrossCircleIcon size={20} />,
  pending: <ClockIcon size={20} />,
};
const STATE_TEXT = { ok: "Done", error: "Failed", pending: "Pending" };

/** The run's stages in order, with outcome and duration; the final row only once the run is terminal. */
export function Timeline({ run, events }: { run: RunInfo | null; events: RunEvent[] }) {
  return (
    <section className="card" aria-labelledby="timeline-heading">
      <h2 id="timeline-heading" className="card-title">
        <ClockIcon size={22} /> Processing Timeline
      </h2>
      {run === null ? (
        <p className="note">No processing run yet.</p>
      ) : (
        <ol className="timeline" aria-label="Processing timeline">
          {timelineRows(run, events).map((row) => (
            <li key={row.key} className={`timeline-row timeline-${row.state}`}>
              <span className="timeline-icon">
                {ICONS[row.state]}
                <span className="sr-only">{STATE_TEXT[row.state]}: </span>
              </span>
              <span className="timeline-label">{row.label}</span>
              <span className="timeline-detail">{row.detail}</span>
              {row.note && <span className="timeline-note">{row.note}</span>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
