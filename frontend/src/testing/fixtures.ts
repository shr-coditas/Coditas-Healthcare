/** Shared fixtures for dashboard tests: synthetic API answers only. */
export function doc(over: Record<string, unknown> = {}) {
  return {
    id: "d1",
    label: "doc-ab12cd",
    file_type: "pdf",
    size_bytes: 2048,
    page_count: 3,
    created_at: "2026-01-02T03:04:05Z",
    status: "completed",
    error_code: null,
    duplicate_of: null,
    run_id: "r1",
    current_stage: "done",
    ...over,
  };
}

export const ocrPage = {
  page_no: 1,
  text_source: "ocr",
  ocr_confidence: 94.8,
  line_count: 2,
  word_count: 4,
  rotation_corrected: 0,
  warnings: ["low_resolution", "rotation_uncertain"],
  duration_ms: 1300,
};

export const textPage = { ...ocrPage, page_no: 1, text_source: "pdf_text", ocr_confidence: null, warnings: [], duration_ms: 40 };

export function summary(over: Record<string, unknown> = {}) {
  return {
    page_count: 1,
    pages: [ocrPage],
    warnings: ["low_resolution", "rotation_uncertain"],
    ocr: { engine: "tesseract", version: "5.4.0.20240606" },
    ...over,
  };
}

export function run(over: Record<string, unknown> = {}) {
  return {
    id: "r1",
    document_id: "d1",
    status: "completed",
    current_stage: "done",
    error_code: null,
    started_at: "2026-01-02T03:04:05.000Z",
    finished_at: "2026-01-02T03:04:06.300Z",
    extraction_summary: summary(),
    ...over,
  };
}

export const stageEvent = {
  seq: 1,
  parent_seq: null,
  event_type: "stage",
  name: "text_extraction",
  outcome: "ok",
  error_code: null,
  attempt: null,
  duration_ms: 1700,
  created_at: "2026-01-02T03:04:05Z",
};

export function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export const HEALTHY = { status: "ok", database: "ok" };
