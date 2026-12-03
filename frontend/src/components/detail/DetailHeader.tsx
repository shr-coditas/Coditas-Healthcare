import type { DocumentInfo } from "../../api/documents";
import { formatBytes } from "../../format";
import { CalendarIcon, FileIcon } from "../../icons";
import { fileTypeLabel, pluralPages } from "../../runStats";
import { RunStatusPill } from "./RunStatusPill";

/** Generated label, status, "JPEG · 1 page · 31.5 KiB" and the upload time (M2b-AC6). Never a filename. */
export function DetailHeader({ document }: { document: DocumentInfo }) {
  return (
    <header className="detail-header">
      <span className="detail-icon">
        <FileIcon size={36} />
      </span>
      <div className="detail-title">
        <div className="detail-title-row">
          <h1 className="page-title">{document.label}</h1>
          <RunStatusPill status={document.status} />
        </div>
        <p className="note">
          {fileTypeLabel(document.file_type)} · {pluralPages(document.page_count)} · {formatBytes(document.size_bytes)}
        </p>
      </div>
      <div className="detail-uploaded">
        <CalendarIcon size={28} />
        <div>
          <p className="note">Uploaded</p>
          <time dateTime={document.created_at}>{new Date(document.created_at).toLocaleString()}</time>
        </div>
      </div>
    </header>
  );
}
