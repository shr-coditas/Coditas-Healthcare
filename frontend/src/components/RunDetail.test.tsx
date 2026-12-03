import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunDetail } from "./RunDetail";

const summary = {
  page_count: 2,
  pages: [
    { page_no: 1, text_source: "pdf_text", ocr_confidence: null, line_count: 20, word_count: 90, rotation_corrected: 0, warnings: [], duration_ms: 40 },
    { page_no: 2, text_source: "ocr", ocr_confidence: 91.25, line_count: 18, word_count: 80, rotation_corrected: 180, warnings: ["rotation_corrected", "low_resolution"], duration_ms: 2300 },
  ],
  warnings: ["low_resolution"],
  ocr: { engine: "tesseract", version: "5.3.3" },
};

function run(over: Record<string, unknown> = {}) {
  return {
    id: "r1",
    document_id: "d1",
    status: "completed",
    current_stage: "done",
    error_code: null,
    started_at: "2026-01-02T03:04:05Z",
    finished_at: "2026-01-02T03:04:08Z",
    extraction_summary: summary,
    ...over,
  };
}

const events = [
  { seq: 1, parent_seq: null, event_type: "stage", name: "text_extraction", outcome: "ok", error_code: null, attempt: null, duration_ms: 2400, created_at: "2026-01-02T03:04:05Z" },
];

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Routes /api/runs/{id} and /api/runs/{id}/events to the given answers. */
function stubRunApi(runAnswer: () => Response, eventsAnswer: () => Response = () => json(events)) {
  const fetchMock = vi.fn(async (url: string) => (url.endsWith("/events") ? eventsAnswer() : runAnswer()));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("RunDetail (M2 dashboard, AC8)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows a loading state first", async () => {
    stubRunApi(() => json(run()));
    render(<RunDetail runId="r1" status="completed" stage="done" />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading run details");
    await screen.findByText("Page count");
  });

  it("fetches the run and its events and shows stage, page count, OCR engine, pages and event durations", async () => {
    const fetchMock = stubRunApi(() => json(run()));
    render(<RunDetail runId="r1" status="completed" stage="done" />);
    expect(await screen.findByText("Page count")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("/api/runs/r1", expect.anything());
    expect(fetchMock).toHaveBeenCalledWith("/api/runs/r1/events", expect.anything());

    const facts = screen.getByText("Page count").closest("dl")!;
    expect(within(facts).getByText("completed")).toBeInTheDocument();
    expect(within(facts).getByText("Done")).toBeInTheDocument();
    expect(within(facts).getByText("2")).toBeInTheDocument();
    expect(within(facts).getByText("tesseract 5.3.3")).toBeInTheDocument();

    const pages = screen.getByRole("table", { name: "Pages" });
    expect(within(pages).getByText("Text layer")).toBeInTheDocument();
    expect(within(pages).getByText("OCR")).toBeInTheDocument();
    expect(within(pages).getByText("91.3%")).toBeInTheDocument();
    expect(within(pages).getByText("180°")).toBeInTheDocument();
    expect(within(pages).getByText("Rotation corrected", { selector: "span" })).toBeInTheDocument();
    expect(within(pages).getByText("Low resolution")).toBeInTheDocument();

    const eventTable = screen.getByRole("table", { name: "Run events" });
    expect(within(eventTable).getByText("Text extraction")).toBeInTheDocument();
    expect(within(eventTable).getByText("ok")).toBeInTheDocument();
    expect(within(eventTable).getByText("2.4 s")).toBeInTheDocument();
  });

  it("lists document-level warnings with explanations", async () => {
    stubRunApi(() => json(run({ extraction_summary: { ...summary, warnings: ["no_text_found"] } })));
    render(<RunDetail runId="r1" status="completed" stage="done" />);
    const list = await screen.findByRole("list", { name: "Document warnings" });
    expect(within(list).getByText("No text found")).toBeInTheDocument();
    expect(list).toHaveTextContent("No readable text was found in the document.");
  });

  it("shows 'Not used' when no OCR engine was needed", async () => {
    stubRunApi(() => json(run({ extraction_summary: { ...summary, ocr: null } })));
    render(<RunDetail runId="r1" status="completed" stage="done" />);
    expect(await screen.findByText("Not used")).toBeInTheDocument();
  });

  it("shows the failure code with its explanation and no page table when extraction failed", async () => {
    stubRunApi(
      () => json(run({ status: "failed", current_stage: "text_extraction", error_code: "extraction_timeout", extraction_summary: null })),
      () => json([{ ...events[0], outcome: "error", error_code: "extraction_timeout", duration_ms: 60000 }]),
    );
    render(<RunDetail runId="r1" status="failed" stage="text_extraction" />);
    const failure = await screen.findByText("extraction_timeout", { selector: "code" });
    expect(failure.closest("p")).toHaveTextContent("took longer than the time limit");
    expect(screen.queryByRole("table", { name: "Pages" })).not.toBeInTheDocument();
    expect(screen.getByText("No extraction results for this run.")).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "Run events" })).getByText("60.0 s")).toBeInTheDocument();
  });

  it("shows a queued run without results and without events", async () => {
    stubRunApi(
      () => json(run({ status: "queued", current_stage: null, started_at: null, finished_at: null, extraction_summary: null })),
      () => json([]),
    );
    render(<RunDetail runId="r1" status="queued" stage={null} />);
    expect(await screen.findByText("No extraction results for this run.")).toBeInTheDocument();
    expect(screen.getByText("No events recorded yet.")).toBeInTheDocument();
  });

  it("shows a not-found message on 404", async () => {
    stubRunApi(() => json({ error: "not_found" }, 404), () => json({ error: "not_found" }, 404));
    render(<RunDetail runId="gone" status="completed" stage="done" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("This run no longer exists");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows an error with retry on a server error, and recovers on retry", async () => {
    let fail = true;
    stubRunApi(() => (fail ? new Response("boom", { status: 500 }) : json(run())));
    render(<RunDetail runId="r1" status="completed" stage="done" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load run details");
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Page count")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows an error on a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    render(<RunDetail runId="r1" status="completed" stage="done" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load run details");
  });

  it("reloads when the run's status changes, keeping the old result visible meanwhile", async () => {
    let answer = run({ status: "running", current_stage: "text_extraction", extraction_summary: null });
    const fetchMock = stubRunApi(() => json(answer));
    const { rerender } = render(<RunDetail runId="r1" status="running" stage="text_extraction" />);
    expect(await screen.findByText("Text extraction", { selector: "dd" })).toBeInTheDocument();
    answer = run();
    rerender(<RunDetail runId="r1" status="completed" stage="done" />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument(); // no flash back to "Loading"
    expect(await screen.findByText("tesseract 5.3.3")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(4); // run + events, twice
  });

  it("renders no document text and no filename even if the backend sent some", async () => {
    const polluted = run({
      filename: "CANARY-Jane-Doe.pdf",
      text: "CANARY patient Jane Doe MRN123456",
      extraction_summary: {
        ...summary,
        pages: [{ ...summary.pages[0], text: "CANARY Hemoglobin 13.2", lines: ["CANARY"] }],
      },
    });
    stubRunApi(() => json(polluted));
    const { container } = render(<RunDetail runId="r1" status="completed" stage="done" />);
    await screen.findByText("Page count");
    expect(container.innerHTML).not.toContain("CANARY");
    expect(container.innerHTML).not.toContain(".pdf");
  });
});
