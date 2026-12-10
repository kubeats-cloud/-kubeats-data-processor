import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ProgressPanel } from "@/components/jobs/ProgressPanel";
import { makeJob, makeProcessingJob } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";

describe("ProgressPanel", () => {
  it("renders the real percentage the API reported", () => {
    renderWithProviders(<ProgressPanel job={makeProcessingJob()} />);
    expect(screen.getByText("41.9%")).toBeInTheDocument();
    const overall = screen.getByRole("progressbar", { name: "Overall job progress" });
    expect(overall).toHaveAttribute("aria-valuenow", "42");
  });

  it("shows real row counts even while the total is an estimate", () => {
    renderWithProviders(<ProgressPanel job={makeProcessingJob()} />);
    expect(screen.getByText(/1,250/)).toBeInTheDocument();
    expect(screen.getByText(/4,000/)).toBeInTheDocument();
    expect(screen.getByText("(est.)")).toBeInTheDocument();
  });

  it("uses an INDETERMINATE row bar when the total is an estimate", () => {
    renderWithProviders(<ProgressPanel job={makeProcessingJob()} />);
    const rowBar = screen.getByRole("progressbar", { name: "Rows streamed" });
    // no fabricated percentage while the denominator is a guess
    expect(rowBar).not.toHaveAttribute("aria-valuenow");
    expect(rowBar).toHaveAttribute(
      "aria-valuetext",
      "In progress, total not yet known",
    );
    expect(
      screen.getByText(/total not yet known/i),
    ).toBeInTheDocument();
  });

  it("switches the row bar to a real percentage once the total is exact", () => {
    const job = makeProcessingJob();
    job.progress = {
      ...job.progress,
      rows_done: 2000,
      rows_total: 4000,
      rows_total_is_estimate: false,
    };
    renderWithProviders(<ProgressPanel job={job} />);
    const rowBar = screen.getByRole("progressbar", { name: "Rows streamed" });
    expect(rowBar).toHaveAttribute("aria-valuenow", "50");
    expect(screen.queryByText("(est.)")).not.toBeInTheDocument();
  });

  it("lists the fused sub-steps as concurrent, not as separate stages", () => {
    renderWithProviders(<ProgressPanel job={makeProcessingJob()} />);
    expect(screen.getByText("run together in one pass")).toBeInTheDocument();
    for (const label of ["Matching", "Applying Rules", "Generating Master", "Generating Upload"]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
  });

  it("marks completed stages and the current one distinctly", () => {
    renderWithProviders(<ProgressPanel job={makeProcessingJob()} />);
    expect(screen.getByText("Validating files")).toBeInTheDocument();
    expect(screen.getByText("Building email index")).toBeInTheDocument();
    const steps = screen.getAllByRole("listitem");
    const current = steps.find((item) => item.getAttribute("aria-current") === "step");
    expect(current).toBeDefined();
    expect(current).toHaveTextContent(/Matching, applying rules/);
  });

  it("says the progress is not a timer", () => {
    renderWithProviders(<ProgressPanel job={makeProcessingJob()} />);
    expect(
      screen.getByText(/rows streamed, not elapsed time/i),
    ).toBeInTheDocument();
  });

  it("reaches 100% and reports stage 5 of 5 when finished", () => {
    renderWithProviders(<ProgressPanel job={makeJob()} />);
    expect(screen.getByText("100%")).toBeInTheDocument();
    expect(screen.getByText("Finished")).toBeInTheDocument();
    expect(screen.getByText(/Stage 5 of 5/)).toBeInTheDocument();
  });

  it("shows a cancelling badge once a cancel was requested", () => {
    const job = makeProcessingJob();
    job.cancel_requested = true;
    job.progress = { ...job.progress, cancel_requested: true };
    renderWithProviders(<ProgressPanel job={job} />);
    expect(screen.getByText("Cancelling…")).toBeInTheDocument();
  });

  it("explains that a cancelled run produced no files", () => {
    renderWithProviders(
      <ProgressPanel job={makeJob({ state: "cancelled" })} />,
    );
    expect(screen.getByText(/no output files were produced/i)).toBeInTheDocument();
  });
});
