import { useRef, useState, type DragEvent } from "react";
import { UploadError, uploadDocument, type DocumentInfo } from "../api/documents";
import { describeUploadFailure } from "../uploadMessages";

type State =
  | { kind: "idle" }
  | { kind: "uploading" }
  | { kind: "success"; label: string }
  | { kind: "error"; message: string };

interface Props {
  /** Called after the backend accepted a document, so the list can refresh. */
  onUploaded: (document: DocumentInfo) => void;
}

/**
 * Upload form (M1-AC7): drag-and-drop zone plus a file picker, one file at a time.
 * The server is the authority on what is acceptable; the only client check is "a file was provided".
 * The client filename is handed straight to the request and never kept in state, shown or logged.
 * Only the latest outcome is shown: a new attempt replaces the previous message (no rejection history).
 */
export function UploadForm({ onUploaded }: Props) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const busyRef = useRef(false);
  const busy = state.kind === "uploading";

  async function upload(files: FileList | File[] | null | undefined) {
    if (busyRef.current) return;
    if (!files || files.length === 0) {
      setState({ kind: "error", message: "No file selected." });
      return;
    }
    if (files.length > 1) {
      setState({ kind: "error", message: "Please upload one file at a time." });
      return;
    }
    busyRef.current = true;
    setState({ kind: "uploading" });
    try {
      const document = await uploadDocument(files[0]);
      setState({ kind: "success", label: document.label });
      onUploaded(document);
    } catch (error) {
      const failure = error instanceof UploadError ? error : new UploadError(0, null);
      setState({ kind: "error", message: describeUploadFailure(failure.status, failure.code) });
    } finally {
      busyRef.current = false;
      // forget the picked file so the browser form does not keep holding it
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void upload(event.dataTransfer?.files);
  }

  return (
    <div>
      <div
        role="group"
        aria-label="File drop zone"
        className={`dropzone${dragging ? " dragging" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!busy) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <p>Drag and drop a lab report here, or</p>
        <button type="button" disabled={busy} onClick={() => inputRef.current?.click()}>
          Choose file
        </button>
        <input
          ref={inputRef}
          type="file"
          hidden
          aria-label="Choose a lab report file"
          accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
          disabled={busy}
          onChange={(event) => void upload(event.target.files)}
        />
      </div>
      <p className="note">
        Accepted: PDF, JPG, JPEG or PNG, one file at a time. Maximum 10 MiB; PDFs up to 15 pages; images up to 25
        megapixels. Synthetic documents only.
      </p>
      <div aria-live="polite">
        {state.kind === "uploading" && <p role="status">Uploading…</p>}
        {state.kind === "success" && <p role="status" className="good">Uploaded as {state.label}</p>}
      </div>
      {state.kind === "error" && (
        <p role="alert" className="bad">
          {state.message}
        </p>
      )}
    </div>
  );
}
