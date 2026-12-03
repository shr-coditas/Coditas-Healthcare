import { useEffect } from "react";
import { useParams } from "react-router";
import { DetailHeader } from "../components/detail/DetailHeader";
import { InfoCard } from "../components/detail/InfoCard";
import { PagesCard } from "../components/detail/PagesCard";
import { PreviewCard } from "../components/detail/PreviewCard";
import { StatCards } from "../components/detail/StatCards";
import { Timeline } from "../components/detail/Timeline";
import { WarningsCard } from "../components/detail/WarningsCard";
import { useDocumentDetail } from "../hooks/useDocumentDetail";
import { usePageTitle } from "../hooks/usePageTitle";
import { useShell } from "../layout/shellContext";
import { NotFoundPage } from "./NotFoundPage";

/** One document and its latest run (M2b-AC6, AC7): header, headline numbers, preview, run facts, warnings, timeline, pages. */
export function DocumentDetailPage() {
  const { id = "" } = useParams();
  const { state, retry } = useDocumentDetail(id);
  const { setCrumb } = useShell();
  const label = state.kind === "ok" ? state.document.label : null;
  usePageTitle(label ?? "Document");
  useEffect(() => {
    setCrumb(label);
    return () => setCrumb(null);
  }, [label, setCrumb]);

  if (state.kind === "loading") return <p role="status">Loading document…</p>;
  if (state.kind === "not_found") return <NotFoundPage what="document" />;
  if (state.kind === "error") {
    return (
      <div>
        <p role="alert" className="bad">Could not load this document.</p>
        <button type="button" onClick={retry}>
          Retry
        </button>
      </div>
    );
  }

  const { document, run, events } = state;
  return (
    <>
      <DetailHeader document={document} />
      <StatCards run={run} />
      <div className="detail-grid">
        <PreviewCard key={document.id} documentId={document.id} />
        <div className="detail-side">
          <InfoCard run={run} />
          <WarningsCard run={run} />
        </div>
      </div>
      <div className="detail-grid detail-grid-bottom">
        <Timeline run={run} events={events} />
        <PagesCard run={run} />
      </div>
    </>
  );
}
