import type { RunInfo } from "../../api/runs";
import { formatDuration } from "../../format";
import { BoltIcon, FileIcon } from "../../icons";
import { confidenceBand, ocrConfidenceMean, processingMs } from "../../runStats";
import { ConfidenceRing } from "./ConfidenceRing";

/** The three headline numbers (M2b-AC6): OCR confidence, processing time, pages processed. "-" when unknown. */
export function StatCards({ run }: { run: RunInfo | null }) {
  const summary = run?.extraction_summary ?? null;
  const mean = ocrConfidenceMean(summary?.pages);
  const confidenceCaption =
    mean !== null
      ? `${confidenceBand(mean)} confidence in text recognition`
      : summary
        ? "OCR not used"
        : "Not available yet";
  const time = run ? processingMs(run) : null;
  return (
    <ul className="stat-cards" aria-label="Summary">
      <li className="stat-card">
        <ConfidenceRing value={mean} />
        <div>
          <p className="stat-title">OCR Confidence</p>
          <p className="stat-caption">{confidenceCaption}</p>
        </div>
      </li>
      <li className="stat-card">
        <span className="stat-icon stat-icon-purple">
          <BoltIcon size={28} />
        </span>
        <div>
          <p className="stat-value">{formatDuration(time)}</p>
          <p className="stat-caption">Processing Time</p>
        </div>
      </li>
      <li className="stat-card">
        <span className="stat-icon stat-icon-teal">
          <FileIcon size={28} />
        </span>
        <div>
          <p className="stat-value">{summary ? summary.page_count : "-"}</p>
          <p className="stat-caption">Pages Processed</p>
        </div>
      </li>
    </ul>
  );
}
