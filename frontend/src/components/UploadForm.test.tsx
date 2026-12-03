import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UploadForm } from "./UploadForm";
import { UPLOAD_ERROR_MESSAGES } from "../uploadMessages";

const CANARY = "CANARY-Jane-Doe-MRN123456.pdf";

const DOC = {
  id: "11111111-1111-4111-8111-111111111111",
  label: "doc-ab12cd",
  file_type: "pdf",
  size_bytes: 2048,
  page_count: 1,
  created_at: "2026-01-02T03:04:05Z",
  status: "queued",
  error_code: null,
  duplicate_of: null,
};

function json(body: unknown, status: number) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function stubFetch(...responses: (Response | Error)[]) {
  const fn = vi.fn();
  for (const r of responses) {
    if (r instanceof Error) fn.mockRejectedValueOnce(r);
    else fn.mockResolvedValueOnce(r);
  }
  vi.stubGlobal("fetch", fn);
  return fn;
}

function pdf(name = CANARY) {
  return new File(["%PDF-1.7 synthetic"], name, { type: "application/pdf" });
}

function pick(file: File) {
  fireEvent.change(screen.getByLabelText("Choose a lab report file"), { target: { files: [file] } });
}

function drop(files: File[]) {
  fireEvent.drop(screen.getByRole("group", { name: "File drop zone" }), { dataTransfer: { files } });
}

describe("UploadForm (M1-AC7)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("file picker calls POST /documents with the multipart field `file` and shows the label", async () => {
    const fetchMock = stubFetch(json(DOC, 202));
    const onUploaded = vi.fn();
    render(<UploadForm onUploaded={onUploaded} />);
    pick(pdf());
    expect(await screen.findByText("Uploaded as doc-ab12cd")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/documents");
    expect(init.method).toBe("POST");
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
    expect(onUploaded).toHaveBeenCalledTimes(1);
  });

  it("drag and drop calls POST /documents and shows the label", async () => {
    const fetchMock = stubFetch(json(DOC, 202));
    render(<UploadForm onUploaded={() => {}} />);
    drop([pdf()]);
    expect(await screen.findByText("Uploaded as doc-ab12cd")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/documents");
  });

  it("the picker button opens the hidden file input and is keyboard reachable", () => {
    render(<UploadForm onUploaded={() => {}} />);
    const input = screen.getByLabelText("Choose a lab report file") as HTMLInputElement;
    const click = vi.spyOn(input, "click");
    const button = screen.getByRole("button", { name: "Choose file" });
    expect(button).not.toHaveAttribute("tabindex", "-1");
    fireEvent.click(button);
    expect(click).toHaveBeenCalled();
  });

  it("accepts one file at a time: several dropped files send nothing", () => {
    const fetchMock = stubFetch(json(DOC, 202));
    render(<UploadForm onUploaded={() => {}} />);
    drop([pdf("a.pdf"), pdf("b.pdf")]);
    expect(screen.getByRole("alert")).toHaveTextContent("one file at a time");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("an empty drop sends nothing", () => {
    const fetchMock = stubFetch();
    render(<UploadForm onUploaded={() => {}} />);
    drop([]);
    expect(screen.getByRole("alert")).toHaveTextContent("No file selected");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  const CODES: [number, string][] = [
    [413, "file_too_large"],
    [415, "unsupported_type"],
    [422, "empty_file"],
    [422, "too_many_pages"],
    [422, "image_too_large"],
    [422, "corrupt_file"],
    [422, "encrypted_pdf"],
    [422, "pdf_active_content"],
    [503, "intake_unavailable"],
    [500, "internal_error"],
  ];

  it("has a message for every backend rejection code", () => {
    expect(Object.keys(UPLOAD_ERROR_MESSAGES).sort()).toEqual(CODES.map(([, c]) => c).sort());
  });

  it.each(CODES)("HTTP %i %s shows a readable message and the code itself", async (status, code) => {
    stubFetch(json({ error: code }, status));
    const onUploaded = vi.fn();
    render(<UploadForm onUploaded={onUploaded} />);
    pick(pdf());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(`(${code})`);
    expect(alert).toHaveTextContent(UPLOAD_ERROR_MESSAGES[code]);
    expect(onUploaded).not.toHaveBeenCalled();
  });

  it("shows the encrypted_pdf message exactly as specified", async () => {
    stubFetch(json({ error: "encrypted_pdf" }, 422));
    render(<UploadForm onUploaded={() => {}} />);
    pick(pdf());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This file is encrypted. Remove the password and try again. (encrypted_pdf)",
    );
  });

  it("keeps no history: a new attempt replaces the previous rejection, and success clears it", async () => {
    stubFetch(json({ error: "corrupt_file" }, 422), json({ error: "empty_file" }, 422), json(DOC, 202));
    render(<UploadForm onUploaded={() => {}} />);
    pick(pdf());
    expect(await screen.findByText(/corrupt_file/)).toBeInTheDocument();
    pick(pdf());
    expect(await screen.findByText(/empty_file/)).toBeInTheDocument();
    expect(screen.queryByText(/corrupt_file/)).not.toBeInTheDocument();
    pick(pdf());
    expect(await screen.findByText("Uploaded as doc-ab12cd")).toBeInTheDocument();
    expect(screen.queryByText(/empty_file/)).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("a rejection after a success clears the success message", async () => {
    stubFetch(json(DOC, 202), json({ error: "corrupt_file" }, 422));
    render(<UploadForm onUploaded={() => {}} />);
    pick(pdf());
    await screen.findByText("Uploaded as doc-ab12cd");
    pick(pdf());
    await screen.findByText(/corrupt_file/);
    expect(screen.queryByText("Uploaded as doc-ab12cd")).not.toBeInTheDocument();
  });

  it("disables the controls while an upload is in flight and ignores a second drop", async () => {
    let resolve!: (r: Response) => void;
    const fetchMock = vi.fn().mockReturnValueOnce(new Promise<Response>((r) => (resolve = r)));
    vi.stubGlobal("fetch", fetchMock);
    render(<UploadForm onUploaded={() => {}} />);
    pick(pdf());
    expect(await screen.findByText("Uploading…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose file" })).toBeDisabled();
    expect(screen.getByLabelText("Choose a lab report file")).toBeDisabled();
    drop([pdf()]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    resolve(json(DOC, 202));
    expect(await screen.findByText("Uploaded as doc-ab12cd")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose file" })).toBeEnabled();
  });

  it("shows a generic message on a network error", async () => {
    stubFetch(new TypeError("Failed to fetch"));
    render(<UploadForm onUploaded={() => {}} />);
    pick(pdf());
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach the server");
  });

  it("shows a generic message on a non-JSON 500", async () => {
    stubFetch(new Response("<html>Internal Server Error</html>", { status: 500 }));
    render(<UploadForm onUploaded={() => {}} />);
    pick(pdf());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something went wrong on the server");
    expect(alert).not.toHaveTextContent("Internal Server Error");
  });

  it("shows a generic message with the code for an unknown error code", async () => {
    stubFetch(json({ error: "brand_new_code" }, 422));
    render(<UploadForm onUploaded={() => {}} />);
    pick(pdf());
    expect(await screen.findByRole("alert")).toHaveTextContent("(brand_new_code)");
  });

  it("states the accepted types and limits", () => {
    render(<UploadForm onUploaded={() => {}} />);
    expect(screen.getByText(/PDF, JPG, JPEG or PNG/)).toBeInTheDocument();
    expect(screen.getByText(/10 MiB/)).toBeInTheDocument();
    expect(screen.getByText(/15 pages/)).toBeInTheDocument();
    expect(screen.getByText(/25 megapixels/)).toBeInTheDocument();
  });

  it("never renders or logs the client filename (success, rejection, network error)", async () => {
    const { container } = render(<UploadForm onUploaded={() => {}} />);
    const noCanary = () => {
      expect(container.innerHTML).not.toContain("CANARY");
      expect(container.innerHTML).not.toContain("Jane-Doe");
      expect(container.innerHTML).not.toContain("MRN123456");
    };
    const consoleSpies = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m));

    stubFetch(json(DOC, 202));
    pick(pdf());
    await screen.findByText("Uploaded as doc-ab12cd");
    noCanary();

    stubFetch(json({ error: "corrupt_file" }, 422));
    pick(pdf());
    await screen.findByText(/corrupt_file/);
    noCanary();

    stubFetch(new TypeError("Failed to fetch"));
    drop([pdf()]);
    await screen.findByText(/Could not reach the server/);
    noCanary();

    // the hidden input is reset so the previous file is not kept in the form
    await waitFor(() => expect((screen.getByLabelText("Choose a lab report file") as HTMLInputElement).value).toBe(""));
    for (const spy of consoleSpies) {
      for (const call of spy.mock.calls) expect(JSON.stringify(call)).not.toContain("CANARY");
      spy.mockRestore();
    }
  });
});
