import { useOutletContext } from "react-router";

/** What a page can tell the shell; for now only the last breadcrumb of the document detail page. */
export interface ShellContext {
  setCrumb: (label: string | null) => void;
}

export function useShell(): ShellContext {
  return useOutletContext<ShellContext>();
}
