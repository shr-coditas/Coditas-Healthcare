import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { DocumentList } from "./DocumentList";
import { useDocumentList } from "../hooks/useDocumentList";
import { formatBytes } from "../format";

/** The list as a page uses it: the hook supplies the state, the component renders it. */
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
    id: "11111111-1111-4111-8111-111111111111",
    label: "doc-ab12cd",
    file_type: "pdf",
    size_bytes: 2048,
    page_count: 3,
    created_at: "2026-01-02T03:04:05Z",
    status: "queued",
    error_code: null,
    duplicate_of: null,
    ...over,
  };
}

function listResponse(items: unknown[], status = 200) {
  return new Response(JSON.stringify({ items }), { status, headers: { "Content-Type": "application/json" } });
}

describe("DocumentList (M1-AC7, M2b-AC5)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("renders one row per document with label, type, pages, size and status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        listResponse([
          doc({}),
          doc({ id: "2", label: "doc-ef34ab", file_type: "png", page_count: 1, size_bytes: 5 * 1024 * 1024 }),
        ]),
      ),
    );
    render(<Harness refreshKey={0} />);
    const row = (await screen.findByText("doc-ab12cd")).closest("tr")!;
    expect(within(row).getByText("PDF")).toBeInTheDocument();
    expect(within(row).getByText("3")).toBeInTheDocument();
    expect(within(row).getByText("2.0 KiB")).toBeInTheDocument();
    expect(within(row).getByText("queued")).toBeInTheDocument();
    const row2 = screen.getByText("doc-ef34ab").closest("tr")!;
    expect(within(row2).getByText("PNG")).toBeInTheDocument();
    expect(within(row2).getByText("5.0 MiB")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Uploaded documents" })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/documents", expect.anything());
  });

  it("shows a duplicate badge with the original's label, resolved from the list", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        listResponse([doc({ id: "2", label: "doc-ef34ab", duplicate_of: "1" }), doc({ id: "1", label: "doc-ab12cd" })]),
      ),
    );
    render(<Harness refreshKey={0} />);
    expect(await screen.findByText("duplicate of doc-ab12cd")).toBeInTheDocument();
  });

  it("falls back to a generic duplicate badge when the original is not in the list", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(listResponse([doc({ id: "2", duplicate_of: "gone" })])));
    render(<Harness refreshKey={0} />);
    expect(await screen.findByText("duplicate")).toBeInTheDocument();
  });

  it("shows no duplicate badge for a non-duplicate", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(listResponse([doc({})])));
    render(<Harness refreshKey={0} />);
    await screen.findByText("doc-ab12cd");
    expect(screen.queryByText(/duplicate/)).not.toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(listResponse([])));
    render(<Harness refreshKey={0} />);
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows an error state with a retry button that reloads", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("boom", { status: 500 }))
      .mockResolvedValueOnce(listResponse([doc({})]));
    vi.stubGlobal("fetch", fetchMock);
    render(<Harness refreshKey={0} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load documents");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("doc-ab12cd")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("shows the error state on a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    render(<Harness refreshKey={0} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load documents");
  });

  it("reloads when refreshKey changes", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(listResponse([]))
      .mockResolvedValueOnce(listResponse([doc({})]));
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<Harness refreshKey={0} />);
    await screen.findByText("No documents yet");
    rerender(<Harness refreshKey={1} />);
    expect(await screen.findByText("doc-ab12cd")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("renders no filename and no link to the original; each label links to its detail page", async () => {
    // even if a misbehaving backend sent one, the UI must not render it
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        listResponse([doc({ filename: "CANARY-Jane-Doe-MRN123456.pdf", sha256: "deadbeef", storage_key: "x/y" })]),
      ),
    );
    const { container } = render(<Harness refreshKey={0} />);
    await screen.findByText("doc-ab12cd");
    expect(container.innerHTML).not.toContain("CANARY");
    expect(container.innerHTML).not.toContain("deadbeef");
    expect(container.innerHTML).not.toContain("/original");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    const links = screen.getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveTextContent("doc-ab12cd");
    expect(links[0]).toHaveAttribute("href", "/documents/11111111-1111-4111-8111-111111111111");
  });

  it("shows only the newest N documents when a limit is given", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(listResponse([doc({ id: "1", label: "doc-111111" }), doc({ id: "2", label: "doc-222222" }), doc({ id: "3", label: "doc-333333" })])));
    function Limited() {
      const { state, retry } = useDocumentList();
      return (
        <MemoryRouter>
          <DocumentList state={state} onRetry={retry} limit={2} />
        </MemoryRouter>
      );
    }
    render(<Limited />);
    await screen.findByText("doc-111111");
    expect(screen.getByText("doc-222222")).toBeInTheDocument();
    expect(screen.queryByText("doc-333333")).not.toBeInTheDocument();
  });
});

describe("formatBytes", () => {
  it.each([
    [0, "0 B"],
    [999, "999 B"],
    [1024, "1.0 KiB"],
    [1536, "1.5 KiB"],
    [10 * 1024 * 1024, "10.0 MiB"],
  ])("%i -> %s", (n, expected) => {
    expect(formatBytes(n)).toBe(expected);
  });
});
