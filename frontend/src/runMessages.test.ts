import { describe, expect, it } from "vitest";
import {
  describeRunError,
  RUN_ERROR_MESSAGES,
  stageLabel,
  textSourceLabel,
  UNKNOWN_RUN_ERROR_MESSAGE,
  warningExplanation,
  warningLabel,
} from "./runMessages";

const ERROR_CODES = [
  "extraction_timeout",
  "worker_crashed",
  "worker_memory_exceeded",
  "worker_isolation_unavailable",
  "worker_protocol_error",
  "ocr_unavailable",
  "extraction_failed",
];
const WARNING_CODES = [
  ["blank_page", "Blank page"],
  ["low_resolution", "Low resolution"],
  ["rotation_corrected", "Rotation corrected"],
  ["rotation_uncertain", "Rotation uncertain"],
  ["ocr_fallback", "OCR fallback"],
  ["no_text_found", "No text found"],
] as const;

describe("run messages", () => {
  it("covers exactly the closed set of failure codes", () => {
    expect(Object.keys(RUN_ERROR_MESSAGES).sort()).toEqual([...ERROR_CODES].sort());
  });

  it.each(ERROR_CODES)("has a readable, distinct message for %s", (code) => {
    const text = describeRunError(code);
    expect(text).not.toBe(UNKNOWN_RUN_ERROR_MESSAGE);
    expect(text.length).toBeGreaterThan(20);
    expect(text).not.toContain("_");
    const others = ERROR_CODES.filter((c) => c !== code).map(describeRunError);
    expect(others).not.toContain(text);
  });

  it("falls back to a generic message for an unknown code", () => {
    expect(describeRunError("something_new")).toBe(UNKNOWN_RUN_ERROR_MESSAGE);
  });

  it.each(WARNING_CODES)("labels warning %s as %s", (code, label) => {
    expect(warningLabel(code)).toBe(label);
    expect(warningExplanation(code).length).toBeGreaterThan(10);
  });

  it("shows an unknown warning code as it is", () => {
    expect(warningLabel("brand_new")).toBe("brand_new");
  });

  it("labels stages and text sources", () => {
    expect(stageLabel("text_extraction")).toBe("Text extraction");
    expect(stageLabel("unknown_stage")).toBe("unknown_stage");
    expect(textSourceLabel("pdf_text")).toBe("Text layer");
    expect(textSourceLabel("ocr")).toBe("OCR");
  });
});
