/** Human-readable text for each failure code a processing run can end with (closed set, spec 06 M2). */
export const RUN_ERROR_MESSAGES: Record<string, string> = {
  extraction_timeout: "Reading this document took longer than the time limit, so it was stopped. Try a smaller or simpler file.",
  worker_crashed: "The extraction process stopped unexpectedly, so this document could not be read.",
  worker_memory_exceeded: "Reading this document needed more memory than is allowed, so it was stopped.",
  worker_isolation_unavailable:
    "The safety sandbox for the extraction process is not available on this machine, so the document was not processed.",
  worker_protocol_error: "The extraction process gave an answer the system could not trust, so it was discarded.",
  ocr_unavailable:
    "Text recognition (OCR) is not installed or not working on the server. Ask the administrator to check the Tesseract installation.",
  extraction_failed: "Text extraction failed for this document.",
};

export const UNKNOWN_RUN_ERROR_MESSAGE = "The run failed for a reason this dashboard does not recognise.";

export function describeRunError(code: string): string {
  return RUN_ERROR_MESSAGES[code] ?? UNKNOWN_RUN_ERROR_MESSAGE;
}

/** Short label plus a one-sentence explanation for each page/document warning code. */
export const WARNING_INFO: Record<string, { label: string; explanation: string }> = {
  blank_page: { label: "Blank page", explanation: "No content was found on this page." },
  low_resolution: {
    label: "Low resolution",
    explanation: "The page image has a low resolution, so text recognition may be unreliable.",
  },
  rotation_corrected: {
    label: "Rotation corrected",
    explanation: "The page was rotated automatically before it was read.",
  },
  rotation_uncertain: {
    label: "Rotation uncertain",
    explanation: "The page may be rotated and the correct orientation could not be determined reliably.",
  },
  ocr_fallback: {
    label: "OCR fallback",
    explanation: "The page's text layer was too sparse, so the page was read with OCR instead.",
  },
  no_text_found: { label: "No text found", explanation: "No readable text was found in the document." },
};

/** Label for a warning code; an unrecognised code is shown as it is rather than hidden. */
export function warningLabel(code: string): string {
  return WARNING_INFO[code]?.label ?? code;
}

export function warningExplanation(code: string): string {
  return WARNING_INFO[code]?.explanation ?? "Warning code not recognised by this dashboard.";
}

/** Names of the stages a run reports (`current_stage` and stage event names). */
export const STAGE_LABELS: Record<string, string> = {
  text_extraction: "Text extraction",
  done: "Done",
};

export function stageLabel(stage: string): string {
  return STAGE_LABELS[stage] ?? stage;
}

export const TEXT_SOURCE_LABELS: Record<string, string> = {
  pdf_text: "Text layer",
  ocr: "OCR",
};

export function textSourceLabel(source: string): string {
  return TEXT_SOURCE_LABELS[source] ?? source;
}
