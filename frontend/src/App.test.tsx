import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

function doc(label: string) {
  return {
    id: label,
    label,
    file_type: "pdf",
    size_bytes: 1024,
    page_count: 1,
    created_at: "2026-01-02T03:04:05Z",
    status: "queued",
    error_code: null,
    duplicate_of: null,
  };
}

describe("App wiring (M1-AC7)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("refreshes the document list after a successful upload", async () => {
    let items: ReturnType<typeof doc>[] = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/health") return new Response(JSON.stringify({ status: "ok", database: "ok" }));
      if (url === "/api/documents" && init?.method === "POST") {
        items = [doc("doc-ab12cd")];
        return new Response(JSON.stringify(items[0]), { status: 202 });
      }
      return new Response(JSON.stringify({ items }));
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Choose a lab report file"), {
      target: { files: [new File(["%PDF"], "a.pdf", { type: "application/pdf" })] },
    });
    expect(await screen.findByText("Uploaded as doc-ab12cd")).toBeInTheDocument();
    expect(await screen.findByRole("cell", { name: "doc-ab12cd" })).toBeInTheDocument();
    expect(screen.queryByText("No documents yet")).not.toBeInTheDocument();
  });
});
