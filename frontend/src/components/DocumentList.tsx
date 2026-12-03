import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { fetchDocuments, type DocumentInfo } from "../api/documents";
import { formatBytes } from "../format";
import { usePolling } from "../hooks/usePolling";
import { RunDetail } from "./RunDetail";
import { StatusBadge } from "./StatusBadge";

type State = { kind: "loading" } | { kind: "ok"; items: DocumentInfo[] } | { kind: "error" };

/** How often the list is reloaded while a run is queued or running. */
const POLL_INTERVAL_MS = 2000;

const COLUMN_COUNT = 7;

interface Props {
  /** Change this value to reload the list (e.g. after a successful upload). */
  refreshKey: number;
}

function isActive(status: string): boolean {
  return status === "queued" || status === "running";
}

/**
 * Accepted uploads, newest first (M1-AC7). Shows only the generated label and server-side metadata:
 * never a filename, and no link or button to the original document.
 * M2: shows each document's run status, polls every 2 s only while a run is queued or running,
 * and lets a row with a run expand into its run details (metadata only, never document text).
 */
export function DocumentList({ refreshKey }: Props) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [retries, setRetries] = useState(0);
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const pollInFlight = useRef(false);
  const pollAbort = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchDocuments(controller.signal)
      .then((items) => setState({ kind: "ok", items }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: "error" });
      });
    return () => controller.abort();
  }, [refreshKey, retries]);

  // Abort a poll request that is still in flight when the component goes away.
  useEffect(() => () => pollAbort.current?.abort(), []);

  const poll = useCallback(() => {
    if (pollInFlight.current) return; // never stack requests if the backend is slow
    pollInFlight.current = true;
    const controller = new AbortController();
    pollAbort.current = controller;
    fetchDocuments(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setState({ kind: "ok", items });
      })
      .catch(() => {
        // a failed poll keeps the list as it is; the next tick tries again
      })
      .finally(() => {
        pollInFlight.current = false;
      });
  }, []);

  const hasActiveRun = state.kind === "ok" && state.items.some((d) => isActive(d.status));
  usePolling(poll, POLL_INTERVAL_MS, hasActiveRun);

  function toggle(id: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  if (state.kind === "loading") return <p role="status">Loading documents…</p>;
  if (state.kind === "error") {
    return (
      <div>
        <p role="alert" className="bad">Could not load documents.</p>
        <button
          type="button"
          onClick={() => {
            setState({ kind: "loading" });
            setRetries((n) => n + 1);
          }}
        >
          Retry
        </button>
      </div>
    );
  }
  if (state.items.length === 0) return <p>No documents yet</p>;

  const labelById = new Map(state.items.map((d) => [d.id, d.label]));
  return (
    <table aria-label="Uploaded documents" className="doc-table">
      <thead>
        <tr>
          <th scope="col">Document</th>
          <th scope="col">Type</th>
          <th scope="col">Pages</th>
          <th scope="col">Size</th>
          <th scope="col">Status</th>
          <th scope="col">Uploaded</th>
          <th scope="col">Details</th>
        </tr>
      </thead>
      <tbody>
        {state.items.map((d) => {
          const original = d.duplicate_of ? labelById.get(d.duplicate_of) : undefined;
          const isOpen = expanded.has(d.id);
          const detailId = `run-detail-${d.id}`;
          return (
            <Fragment key={d.id}>
              <tr>
                <td>
                  {d.label}
                  {d.duplicate_of && (
                    <span className="badge duplicate">{original ? `duplicate of ${original}` : "duplicate"}</span>
                  )}
                </td>
                <td>{d.file_type.toUpperCase()}</td>
                <td>{d.page_count}</td>
                <td>{formatBytes(d.size_bytes)}</td>
                <td>
                  <StatusBadge status={d.status} stage={d.current_stage} errorCode={d.error_code} />
                </td>
                <td>
                  <time dateTime={d.created_at}>{new Date(d.created_at).toLocaleString()}</time>
                </td>
                <td>
                  {d.run_id && (
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={isOpen ? detailId : undefined}
                      aria-label={`${isOpen ? "Hide" : "Show"} run details for ${d.label}`}
                      onClick={() => toggle(d.id)}
                    >
                      {isOpen ? "Hide" : "Show"}
                    </button>
                  )}
                </td>
              </tr>
              {isOpen && d.run_id && (
                <tr id={detailId} className="detail-row">
                  <td colSpan={COLUMN_COUNT}>
                    <RunDetail runId={d.run_id} status={d.status} stage={d.current_stage} />
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}
