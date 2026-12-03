import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { PageSummary } from "../api/runs";
import { PageTable } from "./PageTable";

function page(over: Partial<PageSummary>): PageSummary {
  return {
    page_no: 1,
    text_source: "pdf_text",
    ocr_confidence: null,
    line_count: 12,
    word_count: 48,
    rotation_corrected: 0,
    warnings: [],
    duration_ms: 35,
    ...over,
  };
}

function rowOf(pageNo: number) {
  const cells = screen.getAllByRole("row").find((r) => within(r).queryAllByRole("cell")[0]?.textContent === String(pageNo));
  if (!cells) throw new Error(`no row for page ${pageNo}`);
  return within(cells).getAllByRole("cell");
}

describe("PageTable (M2-AC2, AC4, AC5)", () => {
  it("shows the text layer method, a dash for confidence, counts and no warnings", () => {
    render(<PageTable pages={[page({})]} />);
    const cells = rowOf(1).map((c) => c.textContent);
    expect(cells).toEqual(["1", "Text layer", "-", "12", "48", "-", "-", "35 ms"]);
  });

  it("shows the OCR method with mean confidence and rotation", () => {
    render(<PageTable pages={[page({ page_no: 2, text_source: "ocr", ocr_confidence: 87.456, rotation_corrected: 90, duration_ms: 1500 })]} />);
    const cells = rowOf(2).map((c) => c.textContent);
    expect(cells).toEqual(["2", "OCR", "87.5%", "12", "48", "90°", "-", "1.5 s"]);
  });

  it("handles a mixed document, one row per page", () => {
    render(
      <PageTable
        pages={[page({ page_no: 1 }), page({ page_no: 2, text_source: "ocr", ocr_confidence: 70 })]}
      />,
    );
    expect(screen.getAllByRole("row")).toHaveLength(3); // header + 2 pages
    expect(screen.getByText("Text layer")).toBeInTheDocument();
    expect(screen.getByText("OCR")).toBeInTheDocument();
  });

  it("shows a 0% confidence as 0.0%, not a dash", () => {
    render(<PageTable pages={[page({ text_source: "ocr", ocr_confidence: 0 })]} />);
    expect(rowOf(1)[2].textContent).toBe("0.0%");
  });

  it.each([
    ["blank_page", "Blank page"],
    ["low_resolution", "Low resolution"],
    ["rotation_corrected", "Rotation corrected"],
    ["rotation_uncertain", "Rotation uncertain"],
    ["ocr_fallback", "OCR fallback"],
    ["no_text_found", "No text found"],
  ])("renders warning %s as %s", (code, label) => {
    render(<PageTable pages={[page({ warnings: [code] })]} />);
    const badge = within(screen.getAllByRole("row")[1]).getByText(label);
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveAttribute("title");
  });

  it("shows an unknown warning code as it is and several warnings together", () => {
    render(<PageTable pages={[page({ warnings: ["blank_page", "new_code"] })]} />);
    expect(screen.getByText("Blank page")).toBeInTheDocument();
    expect(screen.getByText("new_code")).toBeInTheDocument();
  });

  it("renders only the fields it is given (no text can appear)", () => {
    const polluted = { ...page({}), text: "CANARY-Jane-Doe", lines: ["CANARY-Jane-Doe"] };
    const { container } = render(<PageTable pages={[polluted]} />);
    expect(container.innerHTML).not.toContain("CANARY");
  });
});
