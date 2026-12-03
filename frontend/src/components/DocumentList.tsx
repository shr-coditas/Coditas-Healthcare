import { useEffect, useState } from "react";
import { fetchDocuments, type DocumentInfo } from "../api/documents";
import { formatBytes } from "../format";

type State = { kind: "loading" } | { kind: "ok"; items: DocumentInfo[] } | { kind: "error" };

interface Props {
  /** Change this value to reload the list (e.g. after a successful upload). */
  refreshKey: number;
}

/**
 * Accepted uploads, newest first (M1-AC7). Shows only the generated label and server-side metadata:
 * never a filename, and no link or button to the original document.
 */
export function DocumentList({ refreshKey }: Props) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [retries, setRetries] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchDocuments(controller.signal)
      .then((items) => setState({ kind: "ok", items }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: "error" });
      });
    return () => controller.abort();
  }, [refreshKey, retries]);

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
        </tr>
      </thead>
      <tbody>
        {state.items.map((d) => {
          const original = d.duplicate_of ? labelById.get(d.duplicate_of) : undefined;
          return (
            <tr key={d.id}>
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
                <span className="badge">{d.status}</span>
              </td>
              <td>
                <time dateTime={d.created_at}>{new Date(d.created_at).toLocaleString()}</time>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
