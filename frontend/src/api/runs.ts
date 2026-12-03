import { readErrorCode } from "./documents";

/** How a page's text was obtained: the PDF's own text layer, or OCR. */
export type TextSource = "pdf_text" | "ocr";

/** Per-page extraction metadata. There is deliberately no field for text: the API never carries any. */
export interface PageSummary {
  page_no: number;
  text_source: TextSource;
  /** OCR mean confidence, 0-100; null for pages read from the text layer. */
  ocr_confidence: number | null;
  line_count: number;
  word_count: number;
  rotation_corrected: 0 | 90 | 180 | 270;
  warnings: string[];
  duration_ms: number;
}

export interface ExtractionSummary {
  page_count: number;
  pages: PageSummary[];
  warnings: string[];
  ocr: { engine: string; version: string } | null;
}

/** GET /runs/{id}. `extraction_summary` is null until the extraction stage has succeeded. */
export interface RunInfo {
  id: string;
  document_id: string;
  status: string;
  current_stage: string | null;
  error_code: string | null;
  started_at: string | null;
  finished_at: string | null;
  extraction_summary: ExtractionSummary | null;
}

/** One row of GET /runs/{id}/events (flat list ordered by seq). */
export interface RunEvent {
  seq: number;
  parent_seq: number | null;
  event_type: string;
  name: string;
  outcome: string | null;
  error_code: string | null;
  attempt: number | null;
  duration_ms: number | null;
  created_at: string;
}

/** A run request that failed. `status` is 0 for a network failure, 404 for an unknown run. */
export class RunFetchError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(status: number, code: string | null) {
    super(code ?? `run request failed (${status || "network"})`);
    this.name = "RunFetchError";
    this.status = status;
    this.code = code;
  }
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { signal });
  } catch (error) {
    // an abort is not a failure of the run; let the caller see it unchanged
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new RunFetchError(0, null);
  }
  if (!response.ok) {
    throw new RunFetchError(response.status, await readErrorCode(response));
  }
  return (await response.json()) as T;
}

/** GET /runs/{id}. */
export function fetchRun(id: string, signal?: AbortSignal): Promise<RunInfo> {
  return getJson<RunInfo>(`/api/runs/${encodeURIComponent(id)}`, signal);
}

/** GET /runs/{id}/events. */
export function fetchRunEvents(id: string, signal?: AbortSignal): Promise<RunEvent[]> {
  return getJson<RunEvent[]>(`/api/runs/${encodeURIComponent(id)}/events`, signal);
}
