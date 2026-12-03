import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { HEALTHY, doc, json, run, stageEvent } from "./testing/fixtures";
import { stubApi } from "./testing/api";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

function stubDefaultApi() {
  return stubApi({
    "/api/health": () => json(HEALTHY),
    "/api/documents": () => json({ items: [doc()] }),
    "/api/documents/d1": () => json(doc()),
    "/api/runs/r1": () => json(run()),
    "/api/runs/r1/events": () => json([stageEvent]),
  });
}

const FUTURE = [
  ["Redaction", "M3"],
  ["Extraction", "M4"],
  ["Agent trace", "M5"],
  ["Evaluation", "M6"],
  ["Review", "M7"],
  ["History and audit", "M7"],
];

describe("App shell (M2b-AC1)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the project name, the two real links and the system status on every page", async () => {
    stubDefaultApi();
    renderAt("/");
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(screen.getByText("Healthcare Document Intelligence", { selector: ".brand-name" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Overview" })).toHaveAttribute("href", "/");
    expect(within(nav).getByRole("link", { name: "Documents" })).toHaveAttribute("href", "/documents");
    expect(within(nav).getAllByRole("link")).toHaveLength(2);
    expect(await screen.findByText("System operational", { exact: false })).toBeInTheDocument();
  });

  it.each(FUTURE)("%s is a disabled item tagged 'Coming in %s': not a link, not focusable, inert on click", async (label, milestone) => {
    stubDefaultApi();
    renderAt("/");
    const nav = screen.getByRole("navigation", { name: "Main" });
    const item = within(nav).getByText(label, { selector: "span" }).closest("[aria-disabled]") as HTMLElement;
    expect(item).toHaveAttribute("aria-disabled", "true");
    expect(item).toHaveTextContent(`Coming in ${milestone}`);
    expect(item.tagName).toBe("SPAN");
    expect(item).not.toHaveAttribute("href");
    expect(item).not.toHaveAttribute("tabindex");
    expect(within(nav).queryByRole("link", { name: new RegExp(label) })).not.toBeInTheDocument();
    fireEvent.click(item);
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
  });

  it("lists exactly the six future items", () => {
    stubDefaultApi();
    renderAt("/");
    expect(document.querySelectorAll(".nav-item.disabled")).toHaveLength(6);
  });

  it.each(["/", "/documents", "/documents/d1", "/nowhere"])("shows the synthetic-data / not-HIPAA notice on %s", (path) => {
    stubDefaultApi();
    renderAt(path);
    expect(screen.getByText("Learning project · synthetic documents only · not HIPAA compliant")).toBeInTheDocument();
  });

  it("marks the active link with aria-current on Overview and on Documents (also on a document page)", async () => {
    stubDefaultApi();
    const first = renderAt("/");
    let nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Documents" })).not.toHaveAttribute("aria-current");
    first.unmount();

    const second = renderAt("/documents");
    nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Documents" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");
    second.unmount();

    renderAt("/documents/d1");
    await screen.findByRole("heading", { level: 1, name: "doc-ab12cd" });
    nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Documents" })).toHaveAttribute("aria-current", "page");
  });

  it("shows a breadcrumb that follows the page, with the label on a document page", async () => {
    stubDefaultApi();
    renderAt("/documents/d1");
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByRole("link", { name: "Documents" })).toHaveAttribute("href", "/documents");
    expect(await within(crumbs).findByText("doc-ab12cd")).toHaveAttribute("aria-current", "page");
  });
});

describe("Routing (M2b-AC3)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    ["/", "Overview"],
    ["/documents", "Documents"],
  ])("%s renders its page and sets the tab title", async (path, heading) => {
    stubDefaultApi();
    renderAt(path);
    expect(screen.getByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
    expect(document.title).toBe(`${heading} · Healthcare Document Intelligence`);
  });

  it("/documents/:id renders the detail page (deep link) and titles the tab with the label", async () => {
    stubDefaultApi();
    renderAt("/documents/d1");
    expect(await screen.findByRole("heading", { level: 1, name: "doc-ab12cd" })).toBeInTheDocument();
    expect(document.title).toBe("doc-ab12cd · Healthcare Document Intelligence");
  });

  it("an unknown path shows a not-found page with a link back to Documents", () => {
    stubDefaultApi();
    renderAt("/no/such/page");
    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Documents" })).toHaveAttribute("href", "/documents");
    expect(document.title).toBe("Page not found · Healthcare Document Intelligence");
  });

  it.each(["does-not-exist", "%E0%A4%A", "not a uuid"])("an unknown or malformed document id (%s) shows 'Document not found'", async (id) => {
    stubApi({ "/api/health": () => json(HEALTHY) }); // every other URL answers 404, like the real API
    renderAt(`/documents/${id}`);
    expect(await screen.findByRole("heading", { level: 1, name: "Document not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Documents" })).toBeInTheDocument();
    expect(document.title).toBe("Document not found · Healthcare Document Intelligence");
  });

  it("a document label in the list links to its detail page and the breadcrumb leads back", async () => {
    stubDefaultApi();
    renderAt("/documents");
    fireEvent.click(await screen.findByRole("link", { name: "doc-ab12cd" }));
    expect(await screen.findByRole("heading", { level: 1, name: "doc-ab12cd" })).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByRole("link", { name: "Documents" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Documents" })).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Uploaded documents" })).toBeInTheDocument();
  });
});
