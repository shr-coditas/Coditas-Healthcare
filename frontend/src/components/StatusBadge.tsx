import { describeRunError, stageLabel } from "../runMessages";

interface Props {
  status: string;
  /** Stage the run is currently in; shown next to `running`. */
  stage?: string | null;
  /** Failure code; shown with a plain-English explanation next to `failed`. */
  errorCode?: string | null;
}

/** Run status of a document: queued, running (with stage), completed, or failed (with code and explanation). */
export function StatusBadge({ status, stage, errorCode }: Props) {
  return (
    <span className="status">
      <span className={`badge status-${status}`}>{status}</span>
      {status === "running" && stage && <span className="status-stage">{stageLabel(stage)}</span>}
      {status === "failed" && errorCode && (
        <span className="status-failure">
          <code>{errorCode}</code>
          <span className="status-explanation">{describeRunError(errorCode)}</span>
        </span>
      )}
    </span>
  );
}
