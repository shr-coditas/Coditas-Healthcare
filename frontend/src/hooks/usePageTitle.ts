import { useEffect } from "react";

export const APP_TITLE = "Healthcare Document Intelligence";

/** Sets the browser tab title to "<page> · Healthcare Document Intelligence" (M2b-AC3). */
export function usePageTitle(page: string): void {
  useEffect(() => {
    document.title = `${page} · ${APP_TITLE}`;
  }, [page]);
}
