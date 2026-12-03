import { useEffect, useState } from "react";
import { fetchRun, fetchRunEvents, RunFetchError, type RunEvent, type RunInfo } from "../api/runs";
import { formatDuration } from "../format";
import { describeRunError, stageLabel, warningExplanation, warningLabel } from "../runMessages";
import { PageTable } from "./PageTable";

type State =
  | { kind: "loading" }
  | { kind: "ok"; run: RunInfo; events: RunEvent[] }
  | { kind: "not_found" }
  | { kind: "error" };

interface Props {
  runId: string;
  /** Run status/stage from the document list: when either changes the detail is reloaded. */
  status: string;
  stage: string | null;
}

/**
 * Metadata of one processing run: stage, event durations, page count, per-page table, OCR engine and
 * failure code. The API carries no document text, so none can be shown here.
 */
export function RunDetail({ runId, status, stage }: Props) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [retries, setRetries] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    // keep showing the previous result while a refresh is in flight
    setState((prev) => (prev.kind === "ok" ? prev : { kind: "loading" }));
    Promise.all([fetchRun(runId, controller.signal), fetchRunEvents(runId, controller.signal)])
      .then(([run, events]) => {
        if (!controller.signal.aborted) setState({ kind: "ok", run, events });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setState(error instanceof RunFetchError && error.status === 404 ? { kind: "not_found" } : { kind: "error" });
      });
    return () => controller.abort();
  }, [runId, status, stage, retries]);

  if (state.kind === "loading") return <p role="status">Loading run details…</p>;
  if (state.kind === "not_found") return <p role="alert" className="bad">This run no longer exists.</p>;
  if (state.kind === "error") {
    return (
      <div>
        <p role="alert" className="bad">Could not load run details.</p>
        <button type="button" onClick={() => setRetries((n) => n + 1)}>
          Retry
        </button>
      </div>
    );
  }

  const { run, events } = state;
  const summary = run.extraction_summary;
  return (
    <div className="run-detail">
      <dl className="run-facts">
        <dt>Status</dt>
        <dd>{run.status}</dd>
        <dt>Stage</dt>
        <dd>{run.current_stage ? stageLabel(run.current_stage) : "-"}</dd>
        {summary && (
          <>
            <dt>Page count</dt>
            <dd>{summary.page_count}</dd>
            <dt>OCR engine</dt>
            <dd>{summary.ocr ? `${summary.ocr.engine} ${summary.ocr.version}` : "Not used"}</dd>
          </>
        )}
      </dl>

      {run.error_code && (
        <p className="run-failure">
          <strong>Failure:</strong> <code>{run.error_code}</code> {describeRunError(run.error_code)}
        </p>
      )}

      {summary && summary.warnings.length > 0 && (
        <ul aria-label="Document warnings" className="warning-list">
          {summary.warnings.map((w) => (
            <li key={w}>
              <strong>{warningLabel(w)}</strong>: {warningExplanation(w)}
            </li>
          ))}
        </ul>
      )}

      <h3>Pages</h3>
      {summary ? <PageTable pages={summary.pages} /> : <p className="note">No extraction results for this run.</p>}

      <h3>Events</h3>
      {events.length === 0 ? (
        <p className="note">No events recorded yet.</p>
      ) : (
        <table aria-label="Run events" className="page-table">
          <thead>
            <tr>
              <th scope="col">#</th>
              <th scope="col">Type</th>
              <th scope="col">Name</th>
              <th scope="col">Outcome</th>
              <th scope="col">Duration</th>
              <th scope="col">Error code</th>
            </tr>
          </thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.seq}>
                <td>{e.seq}</td>
                <td>{e.event_type}</td>
                <td>{stageLabel(e.name)}</td>
                <td>{e.outcome ?? "-"}</td>
                <td>{formatDuration(e.duration_ms)}</td>
                <td>{e.error_code ?? "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
