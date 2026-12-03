import { act, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RUN_ERROR_MESSAGES } from "../runMessages";
import { MemoryRouter } from "react-router";
import { DocumentList } from "./DocumentList";
import { useDocumentList } from "../hooks/useDocumentList";

/** The list as a page uses it: the hook polls and supplies the state, the component renders it. */
function Harness({ refreshKey }: { refreshKey: number }) {
  const { state, retry } = useDocumentList(refreshKey);
  return (
    <MemoryRouter>
      <DocumentList state={state} onRetry={retry} />
    </MemoryRouter>
  );
}

function doc(over: Record<string, unknown>) {
  return {
    id: "d1",
    label: "doc-ab12cd",
    file_type: "pdf",
    size_bytes: 2048,
    page_count: 3,
    created_at: "2026-01-02T03:04:05Z",
    status: "queued",
    error_code: null,
    duplicate_of: null,
    run_id: "r1",
    current_stage: null,
    ...over,
  };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Flush promise callbacks after a (fake) timer advance. */
async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("DocumentList status and polling (M2-AC8)", () => {
  // Only the interval functions are faked, so testing-library's own waiting (setTimeout) keeps working.
  beforeEach(() => vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] }));
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("polls every 2 s while a document is queued/running and stops once none is", async () => {
    const answers = [
      [doc({ status: "queued" })],
      [doc({ status: "running", current_stage: "text_extraction" })],
      [doc({ status: "completed", current_stage: "done" })],
    ];
    const fetchMock = vi.fn().mockImplementation(async () => json({ items: answers[Math.min(fetchMock.mock.calls.length - 1, 2)] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<Harness refreshKey={0} />);

    expect(await screen.findByText("queued")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await tick(1999);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await tick(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByText("running")).toBeInTheDocument();
    expect(screen.getByText("Text extraction")).toBeInTheDocument();

    await tick(2000);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(screen.getByText("completed")).toBeInTheDocument();

    await tick(20000); // no active run left: no more requests
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(vi.getTimerCount()).toBe(0);
  });

  it.each(["completed", "failed"])("does not poll when the only documents are %s", async (status) => {
    const fetchMock = vi.fn().mockImplementation(async () => json({ items: [doc({ status, error_code: status === "failed" ? "worker_crashed" : null })] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<Harness refreshKey={0} />);
    await screen.findByText(status);
    await tick(10000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("does not poll the empty list or the error state", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ items: [] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<Harness refreshKey={0} />);
    await screen.findByText("No documents yet");
    await tick(10000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("clears the timer when unmounted and ignores a poll still in flight", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ items: [doc({ status: "running", current_stage: "text_extraction" })] }));
    vi.stubGlobal("fetch", fetchMock);
    const { unmount } = render(<Harness refreshKey={0} />);
    await screen.findByText("running");
    expect(vi.getTimerCount()).toBe(1);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
    await tick(10000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("keeps the list when a poll fails and tries again on the next tick", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ items: [doc({ status: "running", current_stage: "text_extraction" })] }))
      .mockRejectedValueOnce(new TypeError("network"))
      .mockResolvedValueOnce(json({ items: [doc({ status: "completed", current_stage: "done" })] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<Harness refreshKey={0} />);
    await screen.findByText("running");
    await tick(2000);
    expect(screen.getByText("running")).toBeInTheDocument(); // list survives, no error banner
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await tick(2000);
    expect(screen.getByText("completed")).toBeInTheDocument();
  });

  it("does not start a new poll while the previous one is still waiting", async () => {
    let release: (r: Response) => void = () => {};
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ items: [doc({ status: "running", current_stage: "text_extraction" })] }))
      .mockImplementationOnce(() => new Promise<Response>((resolve) => (release = resolve)))
      .mockResolvedValue(json({ items: [doc({ status: "completed" })] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<Harness refreshKey={0} />);
    await screen.findByText("running");
    await tick(2000); // poll #1 starts and hangs
    await tick(4000); // two more ticks: skipped
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await act(async () => {
      release(json({ items: [doc({ status: "completed" })] }));
    });
    expect(await screen.findByText("completed")).toBeInTheDocument();
  });
});

describe("DocumentList status rendering (M2)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("renders distinct badges for queued, running (with stage), completed and failed (with code and explanation)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        json({
          items: [
            doc({ id: "a", label: "doc-aaaaaa", status: "queued" }),
            doc({ id: "b", label: "doc-bbbbbb", status: "running", current_stage: "text_extraction" }),
            doc({ id: "c", label: "doc-cccccc", status: "completed", current_stage: "done" }),
            doc({ id: "d", label: "doc-dddddd", status: "failed", error_code: "ocr_unavailable" }),
          ],
        }),
      ),
    );
    render(<Harness refreshKey={0} />);
    const row = async (label: string) => (await screen.findByText(label)).closest("tr")!;
    expect(within(await row("doc-aaaaaa")).getByText("queued")).toHaveClass("status-queued");
    const running = await row("doc-bbbbbb");
    expect(within(running).getByText("running")).toHaveClass("status-running");
    expect(within(running).getByText("Text extraction")).toBeInTheDocument();
    expect(within(await row("doc-cccccc")).getByText("completed")).toHaveClass("status-completed");
    const failed = await row("doc-dddddd");
    expect(within(failed).getByText("failed")).toHaveClass("status-failed");
    expect(within(failed).getByText("ocr_unavailable")).toBeInTheDocument();
    expect(within(failed).getByText(RUN_ERROR_MESSAGES.ocr_unavailable)).toBeInTheDocument();
  });

  it.each(Object.entries(RUN_ERROR_MESSAGES))("shows the explanation for failure code %s in the list", async (code, message) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ items: [doc({ status: "failed", error_code: code })] })));
    render(<Harness refreshKey={0} />);
    expect(await screen.findByText(code)).toBeInTheDocument();
    expect(screen.getByText(message)).toBeInTheDocument();
  });
});
