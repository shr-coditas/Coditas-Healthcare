import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StatusPill } from "./StatusPill";

function mockFetch(response: Partial<Response> | Error) {
  const fn = response instanceof Error ? vi.fn().mockRejectedValue(response) : vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fn);
}

describe("StatusPill (M2b-AC2, keeps M0-AC3)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows 'Checking…' while the health call is pending", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<StatusPill />);
    expect(screen.getByRole("status")).toHaveTextContent("Checking…");
  });

  it("shows 'System operational' with the old wording as accessible text when both are healthy", async () => {
    mockFetch({ ok: true, json: async () => ({ status: "ok", database: "ok" }) });
    render(<StatusPill />);
    expect(await screen.findByText("System operational", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("Backend OK")).toBeInTheDocument();
    expect(screen.getByText("DB OK")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveClass("pill-good");
  });

  it("shows 'Database unavailable' when the backend reports the database down", async () => {
    mockFetch({ ok: true, json: async () => ({ status: "ok", database: "unavailable" }) });
    render(<StatusPill />);
    expect(await screen.findByText("Database unavailable", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("Backend OK")).toBeInTheDocument();
    expect(screen.getByText("DB unavailable")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveClass("pill-bad");
    expect(screen.queryByText("System operational", { exact: false })).not.toBeInTheDocument();
  });

  it("shows 'Backend unreachable' when the request fails", async () => {
    mockFetch(new TypeError("network"));
    render(<StatusPill />);
    expect(await screen.findByText("Backend unreachable")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveClass("pill-bad");
  });

  it("shows 'Backend unreachable' on an HTTP error", async () => {
    mockFetch({ ok: false, status: 500 });
    render(<StatusPill />);
    expect(await screen.findByText("Backend unreachable")).toBeInTheDocument();
  });
});
