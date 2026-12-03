/** Human-readable text for each rejection code the backend can return from POST /documents. */
export const UPLOAD_ERROR_MESSAGES: Record<string, string> = {
  file_too_large: "This file is too large. The maximum size is 10 MiB.",
  unsupported_type: "This file type is not supported. Upload a PDF, JPG, JPEG or PNG.",
  empty_file: "This file is empty.",
  too_many_pages: "This PDF has too many pages. The maximum is 15 pages.",
  image_too_large: "This image is too large. The maximum is 25 megapixels.",
  corrupt_file: "This file could not be read. It may be damaged or not a valid document.",
  encrypted_pdf: "This file is encrypted. Remove the password and try again.",
  pdf_active_content: "This PDF contains scripts or embedded actions, which are not accepted.",
  intake_unavailable: "Intake is busy or unavailable right now. Try again in a moment.",
  internal_error: "Something went wrong on the server. Try again.",
};

export const NETWORK_ERROR_MESSAGE = "Could not reach the server. Check that the backend is running and try again.";
export const GENERIC_SERVER_ERROR_MESSAGE = "Something went wrong on the server. Try again.";
export const GENERIC_REJECTION_MESSAGE = "The upload was rejected.";

/** Message shown on the upload form for a failed upload: readable text plus the code itself when there is one. */
export function describeUploadFailure(status: number, code: string | null): string {
  if (status === 0) return NETWORK_ERROR_MESSAGE;
  if (code === null) return GENERIC_SERVER_ERROR_MESSAGE;
  const text = UPLOAD_ERROR_MESSAGES[code] ?? GENERIC_REJECTION_MESSAGE;
  return `${text} (${code})`;
}
