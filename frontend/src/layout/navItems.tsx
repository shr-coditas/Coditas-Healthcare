import type { ReactNode } from "react";
import {
  ChartIcon,
  DocumentsIcon,
  ExtractIcon,
  HistoryIcon,
  HomeIcon,
  ReviewIcon,
  ShieldIcon,
  TraceIcon,
} from "../icons";

/** One sidebar entry. An item without `to` is not built yet: it renders disabled with its milestone tag. */
export interface NavItem {
  label: string;
  icon: ReactNode;
  to?: string;
  /** Shown as "Coming in <milestone>" on a disabled item. */
  milestone?: string;
}

export const ACTIVE_ITEMS: NavItem[] = [
  { label: "Overview", icon: <HomeIcon />, to: "/" },
  { label: "Documents", icon: <DocumentsIcon />, to: "/documents" },
];

/**
 * Sections of the later milestones (M2b-AC1). When one ships it gets a `to` and moves to ACTIVE_ITEMS;
 * the tags follow the current plan in specs/06.
 */
export const FUTURE_ITEMS: NavItem[] = [
  { label: "Redaction", icon: <ShieldIcon />, milestone: "M3" },
  { label: "Extraction", icon: <ExtractIcon />, milestone: "M4" },
  { label: "Agent trace", icon: <TraceIcon />, milestone: "M5" },
  { label: "Evaluation", icon: <ChartIcon />, milestone: "M6" },
  { label: "Review", icon: <ReviewIcon />, milestone: "M7" },
  { label: "History and audit", icon: <HistoryIcon />, milestone: "M7" },
];
