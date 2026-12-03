import { useEffect, useRef, useState } from "react";
import { fetchOriginal, type PreviewKind } from "../../api/original";
import { EyeIcon, FileIcon } from "../../icons";

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ready"; url: string; type: PreviewKind }
  | { kind: "error" };

/**
 * Original document preview (M2b-AC7). Nothing is fetched until the button is clicked: an original contains
 * PHI and every view is audited (one request = one `original_accessed` row), so viewing is a deliberate act.
 * The bytes are shown from an object URL that is revoked when the card goes away; nothing is persisted.
 * Render this with `key={documentId}` so a different document starts from the idle state.
 */
export function PreviewCard({ documentId }: { documentId: string }) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const controller = useRef<AbortController | null>(null);
  const objectUrl = useRef<string | null>(null);

  useEffect(
    () => () => {
      controller.current?.abort();
      if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
      objectUrl.current = null;
    },
    [],
  );

  function show() {
    if (state.kind === "loading") return;
    controller.current?.abort();
    const request = new AbortController();
    controller.current = request;
    setState({ kind: "loading" });
    fetchOriginal(documentId, request.signal)
      .then(({ blob, kind }) => {
        if (request.signal.aborted) return;
        const url = URL.createObjectURL(blob);
        objectUrl.current = url;
        setState({ kind: "ready", url, type: kind });
      })
      .catch(() => {
        if (!request.signal.aborted) setState({ kind: "error" });
      });
  }

  return (
    <section className="card" aria-labelledby="preview-heading">
      <div className="card-head">
        <h2 id="preview-heading" className="card-title">
          <FileIcon size={22} /> Document Preview
        </h2>
        <div className="seg" role="group" aria-label="Preview version">
          <button type="button" className="seg-on" aria-pressed="true">
            Original
          </button>
          <button type="button" className="seg-off" disabled title="Redacted text arrives with M3">
            Processed <span className="nav-tag">Coming in M3</span>
          </button>
        </div>
      </div>
      <div className="preview-stage">
        {state.kind === "idle" && (
          <div className="preview-placeholder">
            <p>
              The original is not loaded until you ask for it. Each time it is shown, the access is recorded in the audit log.
            </p>
            <button type="button" className="primary" onClick={show}>
              <EyeIcon size={18} /> Show original
            </button>
          </div>
        )}
        {state.kind === "loading" && <p role="status">Loading original…</p>}
        {state.kind === "error" && (
          <div className="preview-placeholder">
            <p role="alert" className="bad">Could not load the original document.</p>
            <button type="button" onClick={show}>
              Try again
            </button>
          </div>
        )}
        {state.kind === "ready" && state.type === "image" && (
          <img className="preview-media" src={state.url} alt="Original document" />
        )}
        {state.kind === "ready" && state.type === "pdf" && (
          <iframe className="preview-media preview-pdf" src={state.url} title="Original document" />
        )}
      </div>
    </section>
  );
}
