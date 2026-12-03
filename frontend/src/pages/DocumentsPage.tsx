import { DocumentList } from "../components/DocumentList";
import { useDocumentList } from "../hooks/useDocumentList";
import { usePageTitle } from "../hooks/usePageTitle";

/** All accepted documents (M2b-AC5). */
export function DocumentsPage() {
  usePageTitle("Documents");
  const { state, retry } = useDocumentList();
  return (
    <>
      <h1 className="page-title">Documents</h1>
      <section aria-label="All documents" className="card">
        <DocumentList state={state} onRetry={retry} />
      </section>
    </>
  );
}
