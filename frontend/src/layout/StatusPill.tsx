import { useEffect, useState } from "react";
import { fetchHealth, type Health } from "../api/health";

type State = { kind: "loading" } | { kind: "ok"; health: Health } | { kind: "down" };

/**
 * System status in the top bar (M2b-AC2, keeps M0-AC3). The visible text is short; the older wording
 * ("Backend OK", "DB OK" / "DB unavailable") stays available as text for assistive technology.
 */
export function StatusPill() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then((health) => setState({ kind: "ok", health }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: "down" });
      });
    return () => controller.abort();
  }, []);

  if (state.kind === "loading") {
    return (
      <p role="status" className="pill pill-neutral">
        <span className="pill-dot" aria-hidden="true" />
        Checking…
      </p>
    );
  }
  if (state.kind === "down") {
    return (
      <p role="status" className="pill pill-bad">
        <span className="pill-dot" aria-hidden="true" />
        Backend unreachable
      </p>
    );
  }
  const dbOk = state.health.database === "ok";
  return (
    <p role="status" className={`pill ${dbOk ? "pill-good" : "pill-bad"}`}>
      <span className="pill-dot" aria-hidden="true" />
      {dbOk ? "System operational" : "Database unavailable"}
      <span className="sr-only">
        <span>Backend OK</span>, <span>{dbOk ? "DB OK" : "DB unavailable"}</span>
      </span>
    </p>
  );
}
