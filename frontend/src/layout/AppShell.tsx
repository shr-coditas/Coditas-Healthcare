import { useCallback, useState } from "react";
import { Link, Outlet, useLocation, useMatch } from "react-router";
import { Sidebar } from "./Sidebar";
import type { ShellContext } from "./shellContext";
import { StatusPill } from "./StatusPill";

function Breadcrumb({ crumb }: { crumb: string | null }) {
  const { pathname } = useLocation();
  const onDetail = useMatch("/documents/:id") !== null;
  let trail: { label: string; to?: string }[];
  if (pathname === "/") trail = [{ label: "Overview" }];
  else if (pathname === "/documents") trail = [{ label: "Documents" }];
  else if (onDetail) trail = [{ label: "Documents", to: "/documents" }, { label: crumb ?? "Document" }];
  else trail = [{ label: "Page not found" }];
  return (
    <nav aria-label="Breadcrumb" className="breadcrumb">
      <ol>
        {trail.map((item, index) => (
          <li key={item.label} aria-current={index === trail.length - 1 ? "page" : undefined}>
            {item.to ? <Link to={item.to}>{item.label}</Link> : item.label}
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** App frame (M2b-AC1): sidebar, top bar with breadcrumb and system status, and the page itself. */
export function AppShell() {
  const [crumb, setCrumbState] = useState<string | null>(null);
  const setCrumb = useCallback((label: string | null) => setCrumbState(label), []);
  return (
    <div className="app">
      <Sidebar />
      <div className="app-main">
        <header className="topbar">
          <Breadcrumb crumb={crumb} />
          <StatusPill />
        </header>
        <main className="content">
          <Outlet context={{ setCrumb } satisfies ShellContext} />
        </main>
      </div>
    </div>
  );
}
