import { useEffect, useState } from "react";
import { fetchHealth, type Health } from "../api/health";

type State = { kind: "loading" } | { kind: "ok"; health: Health } | { kind: "down" };

/** Shows whether the backend and its database are reachable (M0-AC3). */
export function HealthStatus() {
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

  if (state.kind === "loading") return <p role="status">Checking backend…</p>;
  if (state.kind === "down") return <p role="status" className="bad">Backend unreachable</p>;
  const dbOk = state.health.database === "ok";
  return (
    <p role="status">
      <span className="good">Backend OK</span>, <span className={dbOk ? "good" : "bad"}>DB {dbOk ? "OK" : "unavailable"}</span>
    </p>
  );
}
