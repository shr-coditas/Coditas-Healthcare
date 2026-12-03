import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { HEALTHY, doc, json } from "../testing/fixtures";
import { callsTo, stubApi } from "../testing/api";

function renderOverview() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
}

function counts() {
  const list = screen.getByRole("list", { name: "Document counts" });
  const read = (label: string) => within(list).getByText(label).parentElement!.querySelector(".count-value")!.textContent;
  return { total: read("Total documents"), inProgress: read("In progress"), completed: read("Completed"), failed: read("Failed") };
}

describe("Overview page (M2b-AC4)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("refreshes counts and the recent list after a successful upload", async () => {
    let items: ReturnType<typeof doc>[] = [];
    stubApi({
      "/api/health": () => json(HEALTHY),
      "/api/documents": (init) => {
        if (init?.method === "POST") {
          items = [doc({ id: "n1", label: "doc-ab12cd", status: "queued", current_stage: null })];
          return json(items[0], 202);
        }
        return json({ items });
      },
    });
    renderOverview();
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
    expect(counts()).toEqual({ total: "0", inProgress: "0", completed: "0", failed: "0" });

    fireEvent.change(screen.getByLabelText("Choose a lab report file"), {
      target: { files: [new File(["%PDF"], "a.pdf", { type: "application/pdf" })] },
    });
    expect(await screen.findByText("Uploaded as doc-ab12cd")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "doc-ab12cd" })).toBeInTheDocument();
    expect(screen.queryByText("No documents yet")).not.toBeInTheDocument();
    expect(counts()).toEqual({ total: "1", inProgress: "1", completed: "0", failed: "0" });
  });

  it("counts documents per status", async () => {
    const statuses = ["queued", "running", "completed", "completed", "failed"];
    stubApi({
      "/api/health": () => json(HEALTHY),
      "/api/documents": () =>
        json({ items: statuses.map((status, i) => doc({ id: `d${i}`, label: `doc-00000${i}`, status })) }),
    });
    renderOverview();
    await screen.findByRole("list", { name: "Document counts" });
    expect(counts()).toEqual({ total: "5", inProgress: "2", completed: "2", failed: "1" });
  });

  it("lists the 5 newest documents (the API order is newest first) and links to all of them", async () => {
    const items = Array.from({ length: 7 }, (_, i) => doc({ id: `d${i}`, label: `doc-00000${i}` }));
    stubApi({ "/api/health": () => json(HEALTHY), "/api/documents": () => json({ items }) });
    renderOverview();
    await screen.findByText("doc-000000");
    for (const i of [0, 1, 2, 3, 4]) expect(screen.getByText(`doc-00000${i}`)).toBeInTheDocument();
    expect(screen.queryByText("doc-000005")).not.toBeInTheDocument();
    expect(screen.queryByText("doc-000006")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View all" })).toHaveAttribute("href", "/documents");
    expect(counts().total).toBe("7"); // counts cover every document, not just the five shown
  });

  it("shows the upload form and keeps a rejection on the form only", async () => {
    stubApi({
      "/api/health": () => json(HEALTHY),
      "/api/documents": (init) => (init?.method === "POST" ? json({ error: "empty_file" }, 422) : json({ items: [] })),
    });
    renderOverview();
    await screen.findByText("No documents yet");
    fireEvent.change(screen.getByLabelText("Choose a lab report file"), {
      target: { files: [new File([""], "a.pdf", { type: "application/pdf" })] },
    });
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("No documents yet")).toBeInTheDocument();
  });

  it("shows an error with retry when the list cannot be loaded, and no counts", async () => {
    let fail = true;
    stubApi({
      "/api/health": () => json(HEALTHY),
      "/api/documents": () => (fail ? new Response("boom", { status: 500 }) : json({ items: [doc()] })),
    });
    renderOverview();
    expect(await screen.findByText("Could not load documents.")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Document counts" })).not.toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("link", { name: "doc-ab12cd" })).toBeInTheDocument();
  });
});

describe("Overview polling (M2b-AC4)", () => {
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

  it("polls every 2 s only while some run is queued or running, then stops and the counts follow", async () => {
    let status = "running";
    const fetchMock = stubApi({
      "/api/health": () => json(HEALTHY),
      "/api/documents": () => json({ items: [doc({ status })] }),
    });
    renderOverview();
    await screen.findByRole("list", { name: "Document counts" });
    expect(callsTo(fetchMock, "/api/documents")).toBe(1);
    expect(counts().inProgress).toBe("1");

    status = "completed";
    await tick(2000);
    expect(callsTo(fetchMock, "/api/documents")).toBe(2);
    expect(counts()).toMatchObject({ inProgress: "0", completed: "1" });

    await tick(20000);
    expect(callsTo(fetchMock, "/api/documents")).toBe(2);
  });

  it("does not poll when everything is finished or the list is empty", async () => {
    const fetchMock = stubApi({
      "/api/health": () => json(HEALTHY),
      "/api/documents": () => json({ items: [doc({ status: "completed" }), doc({ id: "d2", status: "failed" })] }),
    });
    renderOverview();
    await screen.findByRole("list", { name: "Document counts" });
    await tick(10000);
    expect(callsTo(fetchMock, "/api/documents")).toBe(1);
  });
});
