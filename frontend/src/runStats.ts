import type { DocumentInfo } from "./api/documents";
import type { PageSummary, RunInfo } from "./api/runs";

/**
 * Unweighted mean of the OCR confidence over the pages that were read with OCR (M2b-AC6), one decimal.
 * Null when no page was read with OCR (text PDF) or no pages are known yet.
 */
export function ocrConfidenceMean(pages: PageSummary[] | undefined): number | null {
  if (!pages) return null;
  const values = pages
    .filter((p) => p.text_source === "ocr" && p.ocr_confidence !== null)
    .map((p) => p.ocr_confidence as number);
  if (values.length === 0) return null;
  const mean = values.reduce((sum, v) => sum + v, 0) / values.length;
  return Math.round(mean * 10) / 10;
}

export type ConfidenceBand = "High" | "Medium" | "Low";

/** High from 85, Medium from 70 up to 85, Low below 70 (thresholds are the builder's choice, D17). */
export function confidenceBand(mean: number): ConfidenceBand {
  if (mean >= 85) return "High";
  if (mean >= 70) return "Medium";
  return "Low";
}

/** `finished_at - started_at` in milliseconds; null while the run has not finished or a time is missing. */
export function processingMs(run: Pick<RunInfo, "started_at" | "finished_at">): number | null {
  if (!run.started_at || !run.finished_at) return null;
  const ms = new Date(run.finished_at).getTime() - new Date(run.started_at).getTime();
  return Number.isFinite(ms) && ms >= 0 ? ms : null;
}

export function isActiveStatus(status: string): boolean {
  return status === "queued" || status === "running";
}

/** Short type label for the detail header: "JPEG", "PDF", "PNG". */
export function fileTypeLabel(fileType: string): string {
  return fileType.toUpperCase();
}

export function pluralPages(count: number): string {
  return `${count} ${count === 1 ? "page" : "pages"}`;
}

/** Documents per run status, computed in the browser from the list (M2b-AC4); no endpoint needed. */
export function countByStatus(items: DocumentInfo[]) {
  return {
    total: items.length,
    inProgress: items.filter((d) => isActiveStatus(d.status)).length,
    completed: items.filter((d) => d.status === "completed").length,
    failed: items.filter((d) => d.status === "failed").length,
  };
}
