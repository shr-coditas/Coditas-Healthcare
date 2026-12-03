import { CheckCircleIcon, ClockIcon, CrossCircleIcon } from "../../icons";

const LABELS: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
};

/** Run status with an icon and text, so the state never depends on colour alone. */
export function RunStatusPill({ status }: { status: string }) {
  const icon =
    status === "completed" ? <CheckCircleIcon size={18} /> : status === "failed" ? <CrossCircleIcon size={18} /> : <ClockIcon size={18} />;
  return (
    <span className={`run-pill run-pill-${status}`}>
      {icon}
      {LABELS[status] ?? status}
    </span>
  );
}
