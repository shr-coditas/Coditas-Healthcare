import { useCallback, useEffect, useRef, useState } from "react";
import { DocumentFetchError, fetchDocument, type DocumentInfo } from "../api/documents";
import { fetchRun, fetchRunEvents, type RunEvent, type RunInfo } from "../api/runs";
import { isActiveStatus } from "../runStats";
import { POLL_INTERVAL_MS } from "./useDocumentList";
import { usePolling } from "./usePolling";

export type DocumentDetailState =
  | { kind: "loading" }
  | { kind: "not_found" }
  | { kind: "error" }
  | { kind: "ok"; document: DocumentInfo; run: RunInfo | null; events: RunEvent[] };

async function loadAll(id: string, signal: AbortSignal): Promise<DocumentDetailState> {
  const document = await fetchDocument(id, signal);
  if (!document.run_id) return { kind: "ok", document, run: null, events: [] };
  const [run, events] = await Promise.all([fetchRun(document.run_id, signal), fetchRunEvents(document.run_id, signal)]);
  return { kind: "ok", document, run, events };
}

/** An unknown or malformed id (the API answers 404 for both) is `not_found`; anything else is `error`. */
function failureState(error: unknown): DocumentDetailState {
  return error instanceof DocumentFetchError && error.status === 404 ? { kind: "not_found" } : { kind: "error" };
}

/**
 * One document with its latest run and trace events. Reloads every 2 s only while the run is queued or running,
 * keeps showing the previous data when a refresh fails, and stops requesting once the run is terminal.
 */
export function useDocumentDetail(id: string): { state: DocumentDetailState; retry: () => void } {
  const [state, setState] = useState<DocumentDetailState>({ kind: "loading" });
  const [retries, setRetries] = useState(0);
  const pollInFlight = useRef(false);
  const pollAbort = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    loadAll(id, controller.signal)
      .then((next) => {
        if (!controller.signal.aborted) setState(next);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setState(failureState(error));
      });
    return () => controller.abort();
  }, [id, retries]);

  useEffect(() => () => pollAbort.current?.abort(), []);

  const poll = useCallback(() => {
    if (pollInFlight.current) return;
    pollInFlight.current = true;
    const controller = new AbortController();
    pollAbort.current = controller;
    loadAll(id, controller.signal)
      .then((next) => {
        if (!controller.signal.aborted) setState(next);
      })
      .catch(() => {
        // a failed refresh keeps what is on screen; the next tick tries again
      })
      .finally(() => {
        pollInFlight.current = false;
      });
  }, [id]);

  const active = state.kind === "ok" && isActiveStatus(state.document.status);
  usePolling(poll, POLL_INTERVAL_MS, active);

  const retry = useCallback(() => setRetries((n) => n + 1), []);
  return { state, retry };
}
