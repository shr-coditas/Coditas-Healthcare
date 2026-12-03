import { Link } from "react-router";
import type { DocumentListState } from "../hooks/useDocumentList";
import { formatBytes } from "../format";
import { fileTypeLabel } from "../runStats";
import { StatusBadge } from "./StatusBadge";

interface Props {
  state: DocumentListState;
  onRetry: () => void;
  /** Show only the newest N documents (the Overview page); all of them when omitted. */
  limit?: number;
}

/**
 * Accepted uploads, newest first (M1-AC7, M2b-AC5). Shows only the generated label and server-side metadata:
 * never a filename, and no link or button to the original document. The label links to the detail page.
 */
export function DocumentList({ state, onRetry, limit }: Props) {
  if (state.kind === "loading") return <p role="status">Loading documents…</p>;
  if (state.kind === "error") {
    return (
      <div>
        <p role="alert" className="bad">Could not load documents.</p>
        <button type="button" onClick={onRetry}>
          Retry
        </button>
      </div>
    );
  }
  if (state.items.length === 0) return <p>No documents yet</p>;

  const labelById = new Map(state.items.map((d) => [d.id, d.label]));
  const items = limit === undefined ? state.items : state.items.slice(0, limit);
  return (
    <div className="table-wrap">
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
          {items.map((d) => {
            const original = d.duplicate_of ? labelById.get(d.duplicate_of) : undefined;
            return (
              <tr key={d.id}>
                <td>
                  <Link to={`/documents/${encodeURIComponent(d.id)}`} className="doc-link">
                    {d.label}
                  </Link>
                  {d.duplicate_of && (
                    <span className="badge duplicate">{original ? `duplicate of ${original}` : "duplicate"}</span>
                  )}
                </td>
                <td>{fileTypeLabel(d.file_type)}</td>
                <td>{d.page_count}</td>
                <td>{formatBytes(d.size_bytes)}</td>
                <td>
                  <StatusBadge status={d.status} stage={d.current_stage} errorCode={d.error_code} />
                </td>
                <td>
                  <time dateTime={d.created_at}>{new Date(d.created_at).toLocaleString()}</time>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
