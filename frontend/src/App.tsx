import { useState } from "react";
import { DocumentList } from "./components/DocumentList";
import { HealthStatus } from "./components/HealthStatus";
import { UploadForm } from "./components/UploadForm";
import "./App.css";

/** Dashboard shell (M1): system status, upload form and the list of accepted documents. Review screens come later. */
export default function App() {
  const [refreshKey, setRefreshKey] = useState(0);
  return (
    <main className="shell">
      <header>
        <h1>Healthcare Document Intelligence Harness</h1>
        <p className="note">Learning project · synthetic documents only · not HIPAA compliant</p>
      </header>
      <section aria-labelledby="status-heading">
        <h2 id="status-heading">System status</h2>
        <HealthStatus />
      </section>
      <section aria-labelledby="upload-heading">
        <h2 id="upload-heading">Upload a lab report</h2>
        <UploadForm onUploaded={() => setRefreshKey((n) => n + 1)} />
      </section>
      <section aria-labelledby="documents-heading">
        <h2 id="documents-heading">Documents</h2>
        <DocumentList refreshKey={refreshKey} />
      </section>
    </main>
  );
}
