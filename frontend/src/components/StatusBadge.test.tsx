import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RUN_ERROR_MESSAGES } from "../runMessages";
import { StatusBadge } from "./StatusBadge";

describe("StatusBadge (M2-AC8)", () => {
  it("renders queued", () => {
    render(<StatusBadge status="queued" stage={null} errorCode={null} />);
    expect(screen.getByText("queued")).toHaveClass("status-queued");
  });

  it("renders running with the current stage name", () => {
    render(<StatusBadge status="running" stage="text_extraction" errorCode={null} />);
    expect(screen.getByText("running")).toHaveClass("status-running");
    expect(screen.getByText("Text extraction")).toBeInTheDocument();
  });

  it("renders running without a stage", () => {
    render(<StatusBadge status="running" stage={null} errorCode={null} />);
    expect(screen.getByText("running")).toBeInTheDocument();
  });

  it("renders completed without a failure message", () => {
    render(<StatusBadge status="completed" stage="done" errorCode={null} />);
    expect(screen.getByText("completed")).toHaveClass("status-completed");
    expect(screen.queryByText("Done")).not.toBeInTheDocument();
  });

  it.each(Object.entries(RUN_ERROR_MESSAGES))("renders failed with code %s and its explanation", (code, message) => {
    render(<StatusBadge status="failed" stage={null} errorCode={code} />);
    expect(screen.getByText("failed")).toHaveClass("status-failed");
    expect(screen.getByText(code)).toBeInTheDocument();
    expect(screen.getByText(message)).toBeInTheDocument();
  });

  it("renders failed with a generic explanation for an unknown code", () => {
    render(<StatusBadge status="failed" stage={null} errorCode="mystery_code" />);
    expect(screen.getByText("mystery_code")).toBeInTheDocument();
    expect(screen.getByText(/does not recognise/)).toBeInTheDocument();
  });

  it("renders an unrecognised status as plain text (e.g. blocked later)", () => {
    render(<StatusBadge status="blocked" stage={null} errorCode={null} />);
    expect(screen.getByText("blocked")).toBeInTheDocument();
  });
});
