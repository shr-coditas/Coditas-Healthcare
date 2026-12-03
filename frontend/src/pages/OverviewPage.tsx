import { useState } from "react";
import { Link } from "react-router";
import { DocumentList } from "../components/DocumentList";
import { StatusCounts } from "../components/StatusCounts";
import { UploadForm } from "../components/UploadForm";
import { useDocumentList } from "../hooks/useDocumentList";
import { usePageTitle } from "../hooks/usePageTitle";

/** Overview (M2b-AC4): upload form, counts per status and the five newest documents. */
export function OverviewPage() {
  usePageTitle("Overview");
  const [refreshKey, setRefreshKey] = useState(0);
  const { state, retry } = useDocumentList(refreshKey);
  return (
    <>
      <h1 className="page-title">Overview</h1>
      <section aria-labelledby="upload-heading" className="card">
        <h2 id="upload-heading">Upload a lab report</h2>
        <UploadForm onUploaded={() => setRefreshKey((n) => n + 1)} />
      </section>
      {state.kind === "ok" && <StatusCounts items={state.items} />}
      <section aria-labelledby="recent-heading" className="card">
        <div className="card-head">
          <h2 id="recent-heading">Recent documents</h2>
          <Link to="/documents">View all</Link>
        </div>
        <DocumentList state={state} onRetry={retry} limit={5} />
      </section>
    </>
  );
}
