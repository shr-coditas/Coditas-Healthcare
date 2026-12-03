import type { RunInfo } from "../../api/runs";
import { LayersIcon } from "../../icons";
import { pluralPages } from "../../runStats";
import { PageTable } from "../PageTable";

/** Per-page extraction metadata of the latest run. Never any page text. */
export function PagesCard({ run }: { run: RunInfo | null }) {
  const summary = run?.extraction_summary ?? null;
  return (
    <section className="card" aria-labelledby="pages-heading">
      <div className="card-head">
        <h2 id="pages-heading" className="card-title">
          <LayersIcon size={22} /> Pages
        </h2>
        {summary && <span className="chip">{pluralPages(summary.page_count)}</span>}
      </div>
      {summary ? (
        <div className="table-wrap">
          <PageTable pages={summary.pages} />
        </div>
      ) : (
        <p className="note">No extraction results for this run.</p>
      )}
    </section>
  );
}
