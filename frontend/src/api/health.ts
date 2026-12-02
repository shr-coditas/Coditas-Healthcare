/** Response of GET /health (backend app/api/health.py). */
export interface Health {
  status: "ok";
  database: "ok" | "unavailable";
}

/** Fetch backend health; throws if the backend does not answer or answers with an error status. */
export async function fetchHealth(signal?: AbortSignal): Promise<Health> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`health check failed with HTTP ${response.status}`);
  }
  return (await response.json()) as Health;
}
