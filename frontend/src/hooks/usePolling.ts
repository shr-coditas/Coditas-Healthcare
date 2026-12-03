import { useEffect, useRef } from "react";

/**
 * Calls `callback` every `intervalMs` while `enabled` is true. Nothing runs while it is false,
 * and the timer is cleared when it turns false or the component unmounts.
 * The latest `callback` is always used, so callers need not memoise it.
 */
export function usePolling(callback: () => void, intervalMs: number, enabled: boolean): void {
  const latest = useRef(callback);
  useEffect(() => {
    latest.current = callback;
  });

  useEffect(() => {
    if (!enabled) return;
    const timer = setInterval(() => latest.current(), intervalMs);
    return () => clearInterval(timer);
  }, [enabled, intervalMs]);
}
