/**
 * Document as returned by the backend (M1, extended in M2). No filename, hash or storage key is ever part of it.
 * `status`, `error_code`, `run_id` and `current_stage` all come from the document's latest run.
 * `status` is `queued | running | completed | failed` (later also `blocked`).
 */
export interface DocumentInfo {
  id: string;
  label: string;
  file_type: "pdf" | "jpeg" | "png";
  size_bytes: number;
  page_count: number;
  created_at: string;
  status: string;
  error_code: string | null;
  duplicate_of: string | null;
  run_id: string | null;
  current_stage: string | null;
}

/**
 * An upload that did not produce a document.
 * `code` is the backend's `{"error": "<code>"}` value, or null when the answer had none
 * (network failure, or a non-JSON 500). `status` is 0 for a network failure.
 */
export class UploadError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(status: number, code: string | null) {
    super(code ?? `upload failed (${status || "network"})`);
    this.name = "UploadError";
    this.status = status;
    this.code = code;
  }
}

export async function readErrorCode(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "error" in body && typeof body.error === "string") {
      return body.error;
    }
  } catch {
    // not JSON (e.g. an unexpected 500): no code available
  }
  return null;
}

/**
 * POST /documents. The file is sent as the multipart part `file`; its client-side name is not
 * read, stored or logged here (AC7: the filename leaves the browser only inside the multipart body).
 */
export async function uploadDocument(file: File, signal?: AbortSignal): Promise<DocumentInfo> {
  const body = new FormData();
  body.append("file", file);
  let response: Response;
  try {
    response = await fetch("/api/documents", { method: "POST", body, signal });
  } catch {
    throw new UploadError(0, null);
  }
  if (!response.ok) {
    throw new UploadError(response.status, await readErrorCode(response));
  }
  return (await response.json()) as DocumentInfo;
}

/** A single-document request that failed. `status` is 0 for a network failure, 404 for an unknown or malformed id. */
export class DocumentFetchError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`document request failed (${status || "network"})`);
    this.name = "DocumentFetchError";
    this.status = status;
  }
}

/** GET /documents/{id}. An abort is rethrown unchanged; every other failure is a `DocumentFetchError`. */
export async function fetchDocument(id: string, signal?: AbortSignal): Promise<DocumentInfo> {
  let response: Response;
  try {
    response = await fetch(`/api/documents/${encodeURIComponent(id)}`, { signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new DocumentFetchError(0);
  }
  if (!response.ok) throw new DocumentFetchError(response.status);
  return (await response.json()) as DocumentInfo;
}

/** GET /documents (newest first, no pagination). Throws if the backend does not answer or answers with an error. */
export async function fetchDocuments(signal?: AbortSignal): Promise<DocumentInfo[]> {
  const response = await fetch("/api/documents", { signal });
  if (!response.ok) {
    throw new Error(`document list failed with HTTP ${response.status}`);
  }
  const body = (await response.json()) as { items: DocumentInfo[] };
  return body.items;
}
