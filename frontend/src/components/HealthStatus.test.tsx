import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { HealthStatus } from "./HealthStatus";

function mockFetch(response: Partial<Response> | Error) {
  const fn = response instanceof Error ? vi.fn().mockRejectedValue(response) : vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fn);
}

describe("HealthStatus (M0-AC3 dashboard smoke test)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows Backend OK, DB OK when both are healthy", async () => {
    mockFetch({ ok: true, json: async () => ({ status: "ok", database: "ok" }) });
    render(<HealthStatus />);
    expect(await screen.findByText("DB OK")).toBeInTheDocument();
    expect(screen.getByText("Backend OK")).toBeInTheDocument();
  });

  it("shows DB unavailable when the backend reports it", async () => {
    mockFetch({ ok: true, json: async () => ({ status: "ok", database: "unavailable" }) });
    render(<HealthStatus />);
    expect(await screen.findByText("DB unavailable")).toBeInTheDocument();
  });

  it("shows Backend unreachable when the request fails", async () => {
    mockFetch(new TypeError("network"));
    render(<HealthStatus />);
    expect(await screen.findByText("Backend unreachable")).toBeInTheDocument();
  });
});
