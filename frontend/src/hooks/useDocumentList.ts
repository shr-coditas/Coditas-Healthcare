import { useCallback, useEffect, useRef, useState } from "react";
import { fetchDocuments, type DocumentInfo } from "../api/documents";
import { isActiveStatus } from "../runStats";
import { usePolling } from "./usePolling";

export type DocumentListState = { kind: "loading" } | { kind: "ok"; items: DocumentInfo[] } | { kind: "error" };

/** How often the list is reloaded while a run is queued or running (M2 rule, kept in M2b). */
export const POLL_INTERVAL_MS = 2000;

/**
 * The accepted documents, newest first. Reloads when `refreshKey` changes or `retry` is called, and every 2 s
 * only while some run is queued or running; never stacks requests when the backend is slow.
 */
export function useDocumentList(refreshKey = 0): { state: DocumentListState; retry: () => void } {
  const [state, setState] = useState<DocumentListState>({ kind: "loading" });
  const [retries, setRetries] = useState(0);
  const pollInFlight = useRef(false);
  const pollAbort = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchDocuments(controller.signal)
      .then((items) => setState({ kind: "ok", items }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: "error" });
      });
    return () => controller.abort();
  }, [refreshKey, retries]);

  // Abort a poll request that is still in flight when the page goes away.
  useEffect(() => () => pollAbort.current?.abort(), []);

  const poll = useCallback(() => {
    if (pollInFlight.current) return;
    pollInFlight.current = true;
    const controller = new AbortController();
    pollAbort.current = controller;
    fetchDocuments(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setState({ kind: "ok", items });
      })
      .catch(() => {
        // a failed poll keeps the list as it is; the next tick tries again
      })
      .finally(() => {
        pollInFlight.current = false;
      });
  }, []);

  const hasActiveRun = state.kind === "ok" && state.items.some((d) => isActiveStatus(d.status));
  usePolling(poll, POLL_INTERVAL_MS, hasActiveRun);

  const retry = useCallback(() => {
    setState({ kind: "loading" });
    setRetries((n) => n + 1);
  }, []);

  return { state, retry };
}
