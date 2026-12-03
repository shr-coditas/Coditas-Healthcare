/** What the preview can show. The kind comes from the response's Content-Type, never from the URL or the label. */
export type PreviewKind = "image" | "pdf";

export interface OriginalFile {
  blob: Blob;
  kind: PreviewKind;
}

/** A failed original request. `status` is 0 for a network failure, -1 when the answer was not an image or PDF. */
export class OriginalFetchError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`original request failed (${status || "network"})`);
    this.name = "OriginalFetchError";
    this.status = status;
  }
}

/**
 * GET /documents/{id}/original: the audited endpoint (M1-AC6), one request = one `original_accessed` row.
 * The bytes stay in memory as a Blob; nothing is cached or stored by this function.
 */
export async function fetchOriginal(id: string, signal?: AbortSignal): Promise<OriginalFile> {
  let response: Response;
  try {
    response = await fetch(`/api/documents/${encodeURIComponent(id)}/original`, { signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new OriginalFetchError(0);
  }
  if (!response.ok) throw new OriginalFetchError(response.status);
  const contentType = (response.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  const kind: PreviewKind | null =
    contentType === "application/pdf" ? "pdf" : contentType.startsWith("image/") ? "image" : null;
  if (kind === null) throw new OriginalFetchError(-1);
  const blob = await response.blob();
  return { blob: blob.type === contentType ? blob : new Blob([blob], { type: contentType }), kind };
}
