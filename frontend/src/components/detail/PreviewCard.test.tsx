import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import App from "../../App";
import { HEALTHY, doc, json, run, stageEvent } from "../../testing/fixtures";
import { callsTo, stubApi, stubObjectUrls } from "../../testing/api";
import { PreviewCard } from "./PreviewCard";

const ORIGINAL = "/api/documents/d1/original";

function file(type: string, status = 200) {
  return new Response(new Uint8Array([37, 80, 68, 70]), { status, headers: { "Content-Type": type } });
}

let urls: ReturnType<typeof stubObjectUrls>;
beforeEach(() => {
  urls = stubObjectUrls();
});
afterEach(() => vi.unstubAllGlobals());

async function showOriginal() {
  fireEvent.click(screen.getByRole("button", { name: /Show original/ }));
}

describe("PreviewCard (M2b-AC7)", () => {
  it("fetches nothing until the button is clicked, then exactly once", async () => {
    const fetchMock = stubApi({ [ORIGINAL]: () => file("application/pdf") });
    render(<PreviewCard documentId="d1" />);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByText(/recorded in the audit log/)).toBeInTheDocument();
    await showOriginal();
    expect(await screen.findByTitle("Original document")).toBeInTheDocument();
    expect(callsTo(fetchMock, ORIGINAL)).toBe(1);
    expect(urls.create).toHaveBeenCalledTimes(1);
  });

  it("a PDF response renders an iframe from an object URL", async () => {
    stubApi({ [ORIGINAL]: () => file("application/pdf") });
    render(<PreviewCard documentId="d1" />);
    await showOriginal();
    const frame = await screen.findByTitle("Original document");
    expect(frame.tagName).toBe("IFRAME");
    expect(frame).toHaveAttribute("src", "blob:test/application/pdf");
    expect(screen.queryByRole("img", { name: "Original document" })).not.toBeInTheDocument();
  });

  it.each(["image/png", "image/jpeg"])("a %s response renders an img", async (type) => {
    stubApi({ [ORIGINAL]: () => file(type) });
    render(<PreviewCard documentId="d1" />);
    await showOriginal();
    const img = await screen.findByRole("img", { name: "Original document" });
    expect(img.tagName).toBe("IMG");
    expect(img).toHaveAttribute("src", `blob:test/${type}`);
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("the response content type decides, not the document: an image served for a 'pdf' document is an img", async () => {
    stubApi({ [ORIGINAL]: () => file("image/png") });
    render(<PreviewCard documentId="d1" />);
    await showOriginal();
    expect(await screen.findByRole("img", { name: "Original document" })).toBeInTheDocument();
  });

  it("revokes the object URL when the card goes away", async () => {
    stubApi({ [ORIGINAL]: () => file("application/pdf") });
    const { unmount } = render(<PreviewCard documentId="d1" />);
    await showOriginal();
    await screen.findByTitle("Original document");
    expect(urls.revoke).not.toHaveBeenCalled();
    unmount();
    expect(urls.revoke).toHaveBeenCalledTimes(1);
    expect(urls.revoke).toHaveBeenCalledWith("blob:test/application/pdf");
  });

  it("a different document (new key) starts idle again and revokes the previous object URL", async () => {
    const fetchMock = stubApi({ [ORIGINAL]: () => file("application/pdf"), "/api/documents/d2/original": () => file("application/pdf") });
    const { rerender } = render(<PreviewCard key="d1" documentId="d1" />);
    await showOriginal();
    await screen.findByTitle("Original document");
    rerender(<PreviewCard key="d2" documentId="d2" />);
    expect(urls.revoke).toHaveBeenCalledTimes(1);
    expect(screen.queryByTitle("Original document")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Show original/ })).toBeInTheDocument();
    expect(callsTo(fetchMock, "/api/documents/d2/original")).toBe(0);
  });

  it("does not create an object URL if the card is left while the request is in flight", async () => {
    let release: (r: Response) => void = () => {};
    stubApi({ [ORIGINAL]: () => new Promise<Response>((resolve) => (release = resolve)) });
    const { unmount } = render(<PreviewCard documentId="d1" />);
    await showOriginal();
    expect(screen.getByRole("status")).toHaveTextContent("Loading original");
    unmount();
    release(file("application/pdf"));
    await new Promise((r) => setTimeout(r, 20));
    expect(urls.create).not.toHaveBeenCalled();
  });

  it.each([
    ["404", () => file("application/json", 404)],
    ["500 (file missing on disk)", () => new Response("boom", { status: 500 })],
    ["not an image or PDF", () => file("text/html")],
  ])("a failed fetch (%s) shows a message and no partial preview; retry fetches again", async (_name, answer) => {
    let respond: () => Response = answer;
    const fetchMock = stubApi({ [ORIGINAL]: () => respond() });
    render(<PreviewCard documentId="d1" />);
    await showOriginal();
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the original document.");
    expect(document.querySelector("iframe, img")).toBeNull();
    expect(urls.create).not.toHaveBeenCalled();

    respond = () => file("application/pdf");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTitle("Original document")).toBeInTheDocument();
    expect(callsTo(fetchMock, ORIGINAL)).toBe(2);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("a network failure is the same error state", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    render(<PreviewCard documentId="d1" />);
    await showOriginal();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("'Processed' is disabled and says 'Coming in M3'; 'Original' is the pressed tab", () => {
    stubApi({});
    render(<PreviewCard documentId="d1" />);
    const processed = screen.getByRole("button", { name: /Processed/ });
    expect(processed).toBeDisabled();
    expect(processed).toHaveTextContent("Coming in M3");
    expect(screen.getByRole("button", { name: "Original" })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("Preview on the detail page (M2b-AC7)", () => {
  it("opening the page makes no request to /original; a click makes one", async () => {
    const fetchMock = stubApi({
      "/api/health": () => json(HEALTHY),
      "/api/documents/d1": () => json(doc()),
      "/api/runs/r1": () => json(run()),
      "/api/runs/r1/events": () => json([stageEvent]),
      [ORIGINAL]: () => file("application/pdf"),
    });
    render(
      <MemoryRouter initialEntries={["/documents/d1"]}>
        <App />
      </MemoryRouter>,
    );
    await screen.findByRole("heading", { level: 1, name: "doc-ab12cd" });
    expect(callsTo(fetchMock, ORIGINAL)).toBe(0);
    await showOriginal();
    expect(await screen.findByTitle("Original document")).toBeInTheDocument();
    expect(callsTo(fetchMock, ORIGINAL)).toBe(1);
  });
});
