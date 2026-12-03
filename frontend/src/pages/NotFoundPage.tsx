import { Link } from "react-router";
import { usePageTitle } from "../hooks/usePageTitle";

/** Unknown path, or a document that does not exist (M2b-AC3). */
export function NotFoundPage({ what = "page" }: { what?: "page" | "document" }) {
  usePageTitle(what === "document" ? "Document not found" : "Page not found");
  return (
    <section className="card not-found">
      <h1 className="page-title">{what === "document" ? "Document not found" : "Page not found"}</h1>
      <p>
        {what === "document"
          ? "This document does not exist (it may have been removed or the link is wrong)."
          : "There is nothing at this address."}
      </p>
      <Link to="/documents">Back to Documents</Link>
    </section>
  );
}
