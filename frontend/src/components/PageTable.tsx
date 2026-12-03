import type { PageSummary } from "../api/runs";
import { formatDuration } from "../format";
import { textSourceLabel, warningExplanation, warningLabel } from "../runMessages";

/** Per-page extraction metadata (method, OCR confidence, counts, rotation, warnings). Never any page text. */
export function PageTable({ pages }: { pages: PageSummary[] }) {
  return (
    <table aria-label="Pages" className="page-table">
      <thead>
        <tr>
          <th scope="col">Page</th>
          <th scope="col">Method</th>
          <th scope="col">OCR confidence</th>
          <th scope="col">Lines</th>
          <th scope="col">Words</th>
          <th scope="col">Rotation corrected</th>
          <th scope="col">Warnings</th>
          <th scope="col">Time</th>
        </tr>
      </thead>
      <tbody>
        {pages.map((p) => (
          <tr key={p.page_no}>
            <td>{p.page_no}</td>
            <td>{textSourceLabel(p.text_source)}</td>
            <td>{p.ocr_confidence === null ? "-" : `${p.ocr_confidence.toFixed(1)}%`}</td>
            <td>{p.line_count}</td>
            <td>{p.word_count}</td>
            <td>{p.rotation_corrected === 0 ? "-" : `${p.rotation_corrected}°`}</td>
            <td>
              {p.warnings.length === 0
                ? "-"
                : p.warnings.map((w) => (
                    <span key={w} className="badge warning" title={warningExplanation(w)}>
                      {warningLabel(w)}
                    </span>
                  ))}
            </td>
            <td>{formatDuration(p.duration_ms)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
