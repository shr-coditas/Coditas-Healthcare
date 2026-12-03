import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { HEALTHY, doc, json, run, stageEvent, summary, textPage } from "../testing/fixtures";
import { stubApi, stubObjectUrls } from "../testing/api";

const CANARY = "CANARY-Jane-Doe-MRN123456";

/** Every API answer carries extra fields a misbehaving backend might send. */
const polluted = {
  document: doc({ filename: `${CANARY}.pdf`, text: CANARY, patient_name: CANARY, sha256: "deadbeefcafe", storage_key: "x/y" }),
  run: run({
    filename: `${CANARY}.pdf`,
    text: CANARY,
    extraction_summary: summary({ text: CANARY, lines: [CANARY], pages: [{ ...textPage, text: CANARY, lines: [CANARY], patient_name: CANARY }] }),
  }),
  events: [{ ...stageEvent, text: CANARY, filename: `${CANARY}.pdf` }],
};

function routes() {
  return {
    "/api/health": () => json(HEALTHY),
    "/api/documents": () => json({ items: [polluted.document] }),
    "/api/documents/d1": () => json(polluted.document),
    "/api/runs/r1": () => json(polluted.run),
    "/api/runs/r1/events": () => json(polluted.events),
    "/api/documents/d1/original": () => new Response(new Uint8Array([1, 2, 3]), { headers: { "Content-Type": "image/png" } }),
  };
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe("No leakage (M2b-AC8)", () => {
  let spies: ReturnType<typeof vi.spyOn>[];
  beforeEach(() => {
    stubObjectUrls();
    localStorage.clear();
    sessionStorage.clear();
    spies = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => {}));
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it.each(["/", "/documents"])("%s renders only the fields it names", async (path) => {
    stubApi(routes());
    renderAt(path);
    await screen.findByRole("link", { name: "doc-ab12cd" });
    const html = document.body.innerHTML;
    expect(html).not.toContain("CANARY");
    expect(html).not.toContain("deadbeefcafe");
    expect(html).not.toContain("/original");
    expect(document.title).not.toContain("CANARY");
  });

  it("the detail page and the shown preview render only the fields they name and never write anywhere", async () => {
    stubApi(routes());
    renderAt("/documents/d1");
    await screen.findByRole("heading", { level: 1, name: "doc-ab12cd" });
    fireEvent.click(screen.getByRole("button", { name: /Show original/ }));
    const img = await screen.findByRole("img", { name: "Original document" });

    const html = document.body.innerHTML.replace(img.outerHTML, "");
    expect(html).not.toContain("CANARY");
    expect(html).not.toContain("deadbeefcafe");
    expect(html).not.toContain(".pdf");
    expect(document.title).toBe("doc-ab12cd · Healthcare Document Intelligence");
    expect(document.querySelector("a[href*='original']")).toBeNull();

    // nothing is kept in browser storage, and nothing is logged (no label, filename, text or blob URL)
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    for (const spy of spies) {
      const logged = JSON.stringify(spy.mock.calls);
      expect(logged).not.toContain("CANARY");
      expect(logged).not.toContain("blob:");
      expect(logged).not.toContain("doc-ab12cd");
    }
  });
});
