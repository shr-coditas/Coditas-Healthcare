import type { DocumentInfo } from "../api/documents";
import { countByStatus } from "../runStats";

export function StatusCounts({ items }: { items: DocumentInfo[] }) {
  const counts = countByStatus(items);
  const cards: { label: string; value: number; tone: string }[] = [
    { label: "Total documents", value: counts.total, tone: "neutral" },
    { label: "In progress", value: counts.inProgress, tone: "info" },
    { label: "Completed", value: counts.completed, tone: "good" },
    { label: "Failed", value: counts.failed, tone: "bad" },
  ];
  return (
    <ul className="count-cards" aria-label="Document counts">
      {cards.map((c) => (
        <li key={c.label} className={`count-card tone-${c.tone}`}>
          <span className="count-value">{c.value}</span>
          <span className="count-label">{c.label}</span>
        </li>
      ))}
    </ul>
  );
}
