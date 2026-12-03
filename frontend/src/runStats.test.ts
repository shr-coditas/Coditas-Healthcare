import { describe, expect, it } from "vitest";
import type { DocumentInfo } from "./api/documents";
import type { PageSummary } from "./api/runs";
import { confidenceBand, countByStatus, ocrConfidenceMean, pluralPages, processingMs } from "./runStats";
import { doc } from "./testing/fixtures";

function page(over: Partial<PageSummary>): PageSummary {
  return {
    page_no: 1,
    text_source: "ocr",
    ocr_confidence: 90,
    line_count: 1,
    word_count: 1,
    rotation_corrected: 0,
    warnings: [],
    duration_ms: 1,
    ...over,
  };
}

describe("ocrConfidenceMean (M2b-AC6)", () => {
  it("is the unweighted mean over OCR pages, one decimal", () => {
    expect(ocrConfidenceMean([page({ ocr_confidence: 91.25 }), page({ page_no: 2, ocr_confidence: 90 })])).toBe(90.6);
    expect(ocrConfidenceMean([page({ ocr_confidence: 94.8 })])).toBe(94.8);
  });
  it("ignores text-layer pages", () => {
    const pages = [
      page({ text_source: "pdf_text", ocr_confidence: null }),
      page({ page_no: 2, ocr_confidence: 80 }),
      page({ page_no: 3, ocr_confidence: 90 }),
    ];
    expect(ocrConfidenceMean(pages)).toBe(85);
  });
  it("is null with no OCR page, no pages or no pages known yet", () => {
    expect(ocrConfidenceMean([page({ text_source: "pdf_text", ocr_confidence: null })])).toBeNull();
    expect(ocrConfidenceMean([])).toBeNull();
    expect(ocrConfidenceMean(undefined)).toBeNull();
  });
  it("skips an OCR page whose confidence is null instead of producing NaN", () => {
    expect(ocrConfidenceMean([page({ ocr_confidence: null }), page({ page_no: 2, ocr_confidence: 70 })])).toBe(70);
    expect(ocrConfidenceMean([page({ ocr_confidence: null })])).toBeNull();
  });
});

describe("confidenceBand thresholds (D17)", () => {
  it.each([
    [100, "High"],
    [85, "High"],
    [84.9, "Medium"],
    [70, "Medium"],
    [69.9, "Low"],
    [0, "Low"],
  ])("%s -> %s", (value, band) => {
    expect(confidenceBand(value)).toBe(band);
  });
});

describe("processingMs", () => {
  it("is finished minus started", () => {
    expect(processingMs({ started_at: "2026-01-02T03:04:05.000Z", finished_at: "2026-01-02T03:04:06.300Z" })).toBe(1300);
  });
  it("is null while unfinished, unstarted, unparseable or negative", () => {
    expect(processingMs({ started_at: "2026-01-02T03:04:05Z", finished_at: null })).toBeNull();
    expect(processingMs({ started_at: null, finished_at: null })).toBeNull();
    expect(processingMs({ started_at: "nope", finished_at: "also nope" })).toBeNull();
    expect(processingMs({ started_at: "2026-01-02T03:04:06Z", finished_at: "2026-01-02T03:04:05Z" })).toBeNull();
  });
});

describe("countByStatus (M2b-AC4)", () => {
  it("counts per status, in progress = queued + running", () => {
    const items = ["queued", "running", "completed", "completed", "failed"].map((status, i) =>
      doc({ id: String(i), status }),
    ) as unknown as DocumentInfo[];
    expect(countByStatus(items)).toEqual({ total: 5, inProgress: 2, completed: 2, failed: 1 });
  });
  it("is all zeros for no documents", () => {
    expect(countByStatus([])).toEqual({ total: 0, inProgress: 0, completed: 0, failed: 0 });
  });
});

describe("pluralPages", () => {
  it("handles one and many", () => {
    expect(pluralPages(1)).toBe("1 page");
    expect(pluralPages(15)).toBe("15 pages");
  });
});
