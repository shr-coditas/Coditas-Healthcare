import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { RUN_ERROR_MESSAGES } from "../runMessages";
import { HEALTHY, doc, json, ocrPage, run, stageEvent, summary, textPage } from "../testing/fixtures";
import { callsTo, stubApi } from "../testing/api";

type Routes = Parameters<typeof stubApi>[0];

/** The API for document d1 / run r1; override any route per test. */
function api(over: Routes = {}) {
  return stubApi({
    "/api/health": () => json(HEALTHY),
    "/api/documents/d1": () => json(doc({ file_type: "jpeg", page_count: 1, size_bytes: 32256 })),
    "/api/runs/r1": () => json(run()),
    "/api/runs/r1/events": () => json([stageEvent]),
    ...over,
  });
}

function renderDetail() {
  return render(
    <MemoryRouter initialEntries={["/documents/d1"]}>
      <App />
    </MemoryRouter>,
  );
}

const region = (name: string | RegExp) => screen.getByRole("region", { name });

async function loaded() {
  return screen.findByRole("heading", { level: 1, name: "doc-ab12cd" });
}

describe("Document detail: a completed OCR document (M2b-AC6)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("loads the document, its run and its events", async () => {
    const fetchMock = api();
    renderDetail();
    await loaded();
    expect(callsTo(fetchMock, "/api/documents/d1")).toBe(1);
    expect(callsTo(fetchMock, "/api/runs/r1")).toBe(1);
    expect(callsTo(fetchMock, "/api/runs/r1/events")).toBe(1);
  });

  it("shows the header: label, status, 'JPEG · 1 page · 31.5 KiB' and the upload time", async () => {
    api();
    renderDetail();
    const header = (await loaded()).closest("header")!;
    expect(within(header).getByText("Completed")).toBeInTheDocument();
    expect(within(header).getByText("JPEG · 1 page · 31.5 KiB")).toBeInTheDocument();
    expect(header.querySelector("time")).toHaveAttribute("datetime", "2026-01-02T03:04:05Z");
  });

  it("shows the three headline cards", async () => {
    api();
    renderDetail();
    await loaded();
    expect(screen.getByRole("img", { name: "OCR confidence 94.8 percent" })).toBeInTheDocument();
    const cards = screen.getByRole("list", { name: "Summary" });
    expect(within(cards).getByText("High confidence in text recognition")).toBeInTheDocument();
    expect(within(cards).getByText("1.3 s")).toBeInTheDocument(); // finished_at - started_at
    expect(within(cards).getByText("Processing Time")).toBeInTheDocument();
    expect(within(cards).getByText("Pages Processed").previousElementSibling).toHaveTextContent("1");
  });

  it("shows Processing Information", async () => {
    api();
    renderDetail();
    await loaded();
    const info = region("Processing Information");
    const facts = within(info).getByText("Status").closest("dl")!;
    expect(within(facts).getByText("Completed")).toBeInTheDocument();
    expect(within(facts).getByText("Done")).toBeInTheDocument();
    expect(within(facts).getByText("tesseract 5.4.0.20240606")).toBeInTheDocument();
    expect(within(facts).getByText("Page count").nextElementSibling).toHaveTextContent("1");
  });

  it("shows the warnings with labels, explanations and a count chip", async () => {
    api();
    renderDetail();
    await loaded();
    const warnings = region(/Warnings/);
    expect(within(warnings).getByText("2 warnings")).toBeInTheDocument();
    const list = within(warnings).getByRole("list", { name: "Document warnings" });
    expect(within(list).getByText("Low resolution")).toBeInTheDocument();
    expect(list).toHaveTextContent("The page image has a low resolution, so text recognition may be unreliable.");
    expect(within(list).getByText("Rotation uncertain")).toBeInTheDocument();
  });

  it("uses the singular for one warning", async () => {
    api({ "/api/runs/r1": () => json(run({ extraction_summary: summary({ warnings: ["blank_page"] }) })) });
    renderDetail();
    await loaded();
    expect(within(region(/Warnings/)).getByText("1 warning")).toBeInTheDocument();
  });

  it("shows the timeline: the stage, then 'Processing finished' with the run time", async () => {
    api();
    renderDetail();
    await loaded();
    const items = within(screen.getByRole("list", { name: "Processing timeline" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Text extraction");
    expect(items[0]).toHaveTextContent("Completed · 1.7 s");
    expect(items[1]).toHaveTextContent("Processing finished");
    expect(items[1]).toHaveTextContent("Completed · 1.3 s");
  });

  it("shows the pages table with a page-count chip and per-page warning chips", async () => {
    api();
    renderDetail();
    await loaded();
    const pages = region(/^Pages/);
    expect(within(pages).getByText("1 page")).toBeInTheDocument();
    const row = within(within(pages).getByRole("table", { name: "Pages" })).getAllByRole("row")[1];
    expect(within(row).getByText("OCR")).toBeInTheDocument();
    expect(within(row).getByText("94.8%")).toBeInTheDocument();
    expect(within(row).getByText("Low resolution")).toBeInTheDocument();
    expect(within(row).getByText("Rotation uncertain")).toBeInTheDocument();
  });
});

describe("Document detail: other documents (M2b-AC6)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("mixed pages: the ring is the mean of the OCR pages only", async () => {
    const pages = [
      { ...textPage, page_no: 1 },
      { ...ocrPage, page_no: 2, ocr_confidence: 90, warnings: [] },
      { ...ocrPage, page_no: 3, ocr_confidence: 80, warnings: [] },
    ];
    api({ "/api/runs/r1": () => json(run({ extraction_summary: summary({ page_count: 3, pages, warnings: [] }) })) });
    renderDetail();
    await loaded();
    expect(screen.getByRole("img", { name: "OCR confidence 85.0 percent" })).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Summary" })).getByText("High confidence in text recognition")).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Summary" })).getByText("Pages Processed").previousElementSibling).toHaveTextContent("3");
  });

  it("rounds the mean to one decimal", async () => {
    const pages = [{ ...ocrPage, ocr_confidence: 91.25 }, { ...ocrPage, page_no: 2, ocr_confidence: 90 }];
    api({ "/api/runs/r1": () => json(run({ extraction_summary: summary({ page_count: 2, pages }) })) });
    renderDetail();
    await loaded();
    expect(screen.getByRole("img", { name: "OCR confidence 90.6 percent" })).toBeInTheDocument();
  });

  it.each([
    [96, "High"],
    [75, "Medium"],
    [50, "Low"],
  ])("a mean of %s reads '%s confidence'", async (confidence, band) => {
    const pages = [{ ...ocrPage, ocr_confidence: confidence, warnings: [] }];
    api({ "/api/runs/r1": () => json(run({ extraction_summary: summary({ pages, warnings: [] }) })) });
    renderDetail();
    await loaded();
    expect(screen.getByText(`${band} confidence in text recognition`)).toBeInTheDocument();
  });

  it("a text PDF with no OCR page: '-' ring, 'OCR not used', OCR engine 'Not used', no warnings card", async () => {
    api({
      "/api/runs/r1": () => json(run({ extraction_summary: summary({ pages: [textPage], warnings: [], ocr: null }) })),
    });
    renderDetail();
    await loaded();
    expect(screen.getByRole("img", { name: "OCR confidence not available" })).toBeInTheDocument();
    expect(screen.getByText("OCR not used")).toBeInTheDocument();
    expect(within(region("Processing Information")).getByText("Not used")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /Warnings/ })).not.toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "Pages" })).getByText("Text layer")).toBeInTheDocument();
  });

  it("a failed run: failure code and message, '-' in the confidence and pages cards, a 'Processing failed' row", async () => {
    api({
      "/api/documents/d1": () => json(doc({ status: "failed", error_code: "extraction_timeout", current_stage: "text_extraction" })),
      "/api/runs/r1": () =>
        json(run({ status: "failed", current_stage: "text_extraction", error_code: "extraction_timeout", extraction_summary: null })),
      "/api/runs/r1/events": () => json([{ ...stageEvent, outcome: "error", error_code: "extraction_timeout", duration_ms: 120000 }]),
    });
    renderDetail();
    await loaded();
    const failure = region("Failure");
    expect(within(failure).getByText("extraction_timeout")).toBeInTheDocument();
    expect(failure).toHaveTextContent(RUN_ERROR_MESSAGES.extraction_timeout);
    expect(screen.getByRole("img", { name: "OCR confidence not available" })).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Summary" })).getByText("Pages Processed").previousElementSibling).toHaveTextContent("-");
    const timeline = screen.getByRole("list", { name: "Processing timeline" });
    expect(timeline).toHaveTextContent("Processing failed");
    expect(timeline).toHaveTextContent("Failed · extraction_timeout");
    expect(screen.queryByRole("table", { name: "Pages" })).not.toBeInTheDocument();
    expect(screen.getByText("No extraction results for this run.")).toBeInTheDocument();
    expect(screen.queryByText("Processing finished")).not.toBeInTheDocument();
  });

  it.each(Object.entries(RUN_ERROR_MESSAGES))("explains failure code %s", async (code, message) => {
    api({
      "/api/documents/d1": () => json(doc({ status: "failed", error_code: code })),
      "/api/runs/r1": () => json(run({ status: "failed", error_code: code, extraction_summary: null })),
    });
    renderDetail();
    await loaded();
    expect(region("Failure")).toHaveTextContent(message);
  });

  it("a queued run: '-' everywhere, 'Queued / Waiting to start', and never NaN, undefined or null on screen", async () => {
    api({
      "/api/documents/d1": () => json(doc({ status: "queued", current_stage: null })),
      "/api/runs/r1": () =>
        json(run({ status: "queued", current_stage: null, started_at: null, finished_at: null, extraction_summary: null })),
      "/api/runs/r1/events": () => json([]),
    });
    renderDetail();
    await loaded();
    expect(screen.getByRole("img", { name: "OCR confidence not available" })).toBeInTheDocument();
    expect(screen.getByText("Not available yet")).toBeInTheDocument();
    const timeline = screen.getByRole("list", { name: "Processing timeline" });
    expect(timeline).toHaveTextContent("Queued");
    expect(timeline).toHaveTextContent("Waiting to start");
    expect(timeline).not.toHaveTextContent("Processing finished");
    const text = document.body.textContent ?? "";
    for (const bad of ["NaN", "undefined", "null", "Infinity"]) expect(text).not.toContain(bad);
  });

  it("a document without a run says so, in the info card and the timeline", async () => {
    api({ "/api/documents/d1": () => json(doc({ run_id: null, status: "queued" })) });
    renderDetail();
    await loaded();
    expect(screen.getAllByText("No processing run yet.")).toHaveLength(2);
  });

  it("shows a loading state first", async () => {
    api({ "/api/documents/d1": () => new Promise<Response>(() => {}) });
    renderDetail();
    expect(screen.getByText("Loading document…")).toHaveAttribute("role", "status");
  });

  it("shows an error with Retry on a server error, and recovers", async () => {
    let fail = true;
    api({ "/api/documents/d1": () => (fail ? new Response("boom", { status: 500 }) : json(doc())) });
    renderDetail();
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load this document.");
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await loaded();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows the same error when the run cannot be loaded", async () => {
    api({ "/api/runs/r1": () => new Response("boom", { status: 500 }) });
    renderDetail();
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load this document.");
  });
});

describe("Document detail: live updates (M2b-AC6)", () => {
  beforeEach(() => vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] }));
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  async function tick(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  it("polls every 2 s while the run is queued or running, shows progress, then stops once it is terminal", async () => {
    const answers = [
      { status: "queued", current_stage: null, events: [] as unknown[], summary: null as unknown },
      { status: "running", current_stage: "text_extraction", events: [], summary: null },
      { status: "completed", current_stage: "done", events: [stageEvent], summary: summary() },
    ];
    let step = 0;
    const current = () => answers[step];
    const fetchMock = api({
      "/api/documents/d1": () => json(doc({ status: current().status, current_stage: current().current_stage })),
      "/api/runs/r1": () =>
        json(
          run({
            status: current().status,
            current_stage: current().current_stage,
            extraction_summary: current().summary,
            finished_at: current().status === "completed" ? "2026-01-02T03:04:06.300Z" : null,
          }),
        ),
      "/api/runs/r1/events": () => json(current().events),
    });
    renderDetail();
    await loaded();
    expect(screen.getByRole("list", { name: "Processing timeline" })).toHaveTextContent("Waiting to start");
    expect(within(screen.getByRole("list", { name: "Summary" })).getByText("Processing Time").previousElementSibling).toHaveTextContent("-");

    step = 1;
    await tick(2000);
    expect(callsTo(fetchMock, "/api/documents/d1")).toBe(2);
    expect(screen.getByRole("list", { name: "Processing timeline" })).toHaveTextContent("In progress");
    expect(within(screen.getByRole("heading", { level: 1 }).closest("header")!).getByText("Running")).toBeInTheDocument();

    step = 2;
    await tick(2000);
    expect(callsTo(fetchMock, "/api/documents/d1")).toBe(3);
    expect(screen.getByRole("list", { name: "Processing timeline" })).toHaveTextContent("Processing finished");
    expect(screen.getByRole("img", { name: "OCR confidence 94.8 percent" })).toBeInTheDocument();

    await tick(30000);
    expect(callsTo(fetchMock, "/api/documents/d1")).toBe(3);
    expect(callsTo(fetchMock, "/api/runs/r1")).toBe(3);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("does not poll a finished or failed run", async () => {
    const fetchMock = api();
    renderDetail();
    await loaded();
    await tick(20000);
    expect(callsTo(fetchMock, "/api/documents/d1")).toBe(1);
  });

  it("keeps what is on screen when a refresh fails, and recovers on the next tick", async () => {
    let calls = 0;
    api({
      "/api/documents/d1": () => {
        calls += 1;
        if (calls === 2) return new Response("boom", { status: 500 });
        return json(doc({ status: calls === 1 ? "running" : "completed" }));
      },
      "/api/runs/r1": () => json(run({ status: calls <= 2 ? "running" : "completed", finished_at: calls <= 2 ? null : "2026-01-02T03:04:06.300Z" })),
    });
    renderDetail();
    await loaded();
    await tick(2000); // the refresh fails
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "doc-ab12cd" })).toBeInTheDocument();
    await tick(2000);
    expect(within(screen.getByRole("heading", { level: 1 }).closest("header")!).getByText("Completed")).toBeInTheDocument();
  });

  it("never requests the original while polling", async () => {
    const fetchMock = api({
      "/api/documents/d1": () => json(doc({ status: "running", current_stage: "text_extraction" })),
      "/api/runs/r1": () => json(run({ status: "running", current_stage: "text_extraction", finished_at: null, extraction_summary: null })),
      "/api/runs/r1/events": () => json([]),
    });
    renderDetail();
    await loaded();
    await tick(6000);
    expect(callsTo(fetchMock, "/api/documents/d1")).toBeGreaterThan(1);
    expect(callsTo(fetchMock, "/api/documents/d1/original")).toBe(0);
  });
});
