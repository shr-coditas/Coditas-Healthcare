import type { RunInfo } from "../../api/runs";
import { CrossCircleIcon, WarningIcon } from "../../icons";
import { describeRunError, warningExplanation, warningLabel } from "../../runMessages";

/** Document-level warnings with their explanations, and the failure message of a failed run. Hidden when empty. */
export function WarningsCard({ run }: { run: RunInfo | null }) {
  const warnings = run?.extraction_summary?.warnings ?? [];
  return (
    <>
      {run?.error_code && (
        <section className="card card-failure" aria-labelledby="failure-heading">
          <h2 id="failure-heading" className="card-title">
            <CrossCircleIcon size={22} /> Failure
          </h2>
          <p>
            <code>{run.error_code}</code> {describeRunError(run.error_code)}
          </p>
        </section>
      )}
      {warnings.length > 0 && (
        <section className="card card-warning" aria-labelledby="warnings-heading">
          <div className="card-head">
            <h2 id="warnings-heading" className="card-title">
              <WarningIcon size={22} /> Warnings
            </h2>
            <span className="chip chip-warning">{warnings.length === 1 ? "1 warning" : `${warnings.length} warnings`}</span>
          </div>
          <ul aria-label="Document warnings" className="warning-items">
            {warnings.map((w) => (
              <li key={w}>
                <WarningIcon size={18} />
                <div>
                  <strong>{warningLabel(w)}</strong>
                  <p>{warningExplanation(w)}</p>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
