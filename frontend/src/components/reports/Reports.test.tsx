import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ExportPanel } from "@/components/reports/ExportPanel";
import { OpenDecisionsList } from "@/components/reports/OpenDecisionsList";
import { ReviewBanner } from "@/components/reports/ReviewBanner";
import { SummaryStats } from "@/components/reports/SummaryStats";
import { WarningsTable } from "@/components/reports/WarningsTable";
import { SUMMARY, WARNINGS, makeJob } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";

describe("ReviewBanner", () => {
  it("names the high-severity warnings that forced a review", () => {
    renderWithProviders(<ReviewBanner job={makeJob()} />);
    expect(screen.getByTestId("review-banner")).toBeInTheDocument();
    expect(screen.getByText("W001")).toBeInTheDocument();
    expect(screen.getByText("Missing student email")).toBeInTheDocument();
    expect(screen.getByText(/1 row/)).toBeInTheDocument();
  });

  it("says downloads still work and the flag is advisory", () => {
    renderWithProviders(<ReviewBanner job={makeJob()} />);
    expect(screen.getByText(/the flag is advisory/i)).toBeInTheDocument();
  });

  it("does not list medium or low warnings as review causes", () => {
    renderWithProviders(<ReviewBanner job={makeJob()} />);
    expect(screen.queryByText("W003")).not.toBeInTheDocument();
    expect(screen.queryByText("W010")).not.toBeInTheDocument();
  });

  it("confirms a clean completion", () => {
    renderWithProviders(
      <ReviewBanner
        job={makeJob({
          state: "completed",
          warning_totals: { total: 0, distinct_codes: 0, by_code: [] },
        })}
      />,
    );
    expect(screen.getByText(/completed with no high-severity warnings/i)).toBeInTheDocument();
  });

  it("renders a failure with its diagnostics code and hint", () => {
    renderWithProviders(
      <ReviewBanner
        job={makeJob({
          state: "failed",
          error: {
            code: "E002",
            title: "Required email column not found",
            message: "The lead sheet has no student email column.",
            hint: "Email is the only join key (BR-01).",
          },
        })}
      />,
    );
    expect(screen.getByText("E002")).toBeInTheDocument();
    expect(screen.getByText(/Hint: Email is the only join key/)).toBeInTheDocument();
  });

  it("explains a cancelled run", () => {
    renderWithProviders(<ReviewBanner job={makeJob({ state: "cancelled" })} />);
    expect(screen.getByText(/no output files were\s+produced/i)).toBeInTheDocument();
  });
});

describe("ExportPanel", () => {
  it("offers all three downloads once the job is downloadable", () => {
    renderWithProviders(<ExportPanel job={makeJob()} />);
    expect(screen.getByText("Master Working File")).toBeInTheDocument();
    expect(screen.getByText("KU Beats Upload File")).toBeInTheDocument();
    expect(screen.getByText("Warnings report")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /download/i })).toHaveLength(3);
  });

  it("maps the warnings_report output key to the report download", () => {
    renderWithProviders(<ExportPanel job={makeJob()} />);
    // the job envelope says "warnings_report"; the UI must still offer it
    expect(screen.getByText(/never a CRM column/i)).toBeInTheDocument();
  });

  it("shows the row and column counts of each export", () => {
    renderWithProviders(<ExportPanel job={makeJob()} />);
    expect(screen.getAllByText("6 rows")).toHaveLength(2);
    expect(screen.getByText("36 cols")).toBeInTheDocument();
    expect(screen.getByText("14 cols")).toBeInTheDocument();
  });

  it("locks downloads before the job finishes", () => {
    renderWithProviders(<ExportPanel job={makeJob({ state: "processing" })} />);
    expect(screen.getByText(/downloads unlock once/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /download/i })).not.toBeInTheDocument();
  });

  it("offers only the upload file for a convert job", () => {
    renderWithProviders(
      <ExportPanel
        job={makeJob({ mode: "convert", available_downloads: ["upload", "report"] })}
      />,
    );
    expect(screen.queryByText("Master Working File")).not.toBeInTheDocument();
    expect(screen.getByText("KU Beats Upload File")).toBeInTheDocument();
  });
});

describe("WarningsTable", () => {
  function table(overrides: Partial<Parameters<typeof WarningsTable>[0]> = {}) {
    const props = {
      data: WARNINGS,
      isFetching: false,
      page: 1,
      onPageChange: vi.fn(),
      code: "",
      onCodeChange: vi.fn(),
      severity: "",
      onSeverityChange: vi.fn(),
      availableCodes: [
        { code: "W001", count: 1, title: "Missing student email" },
        { code: "W003", count: 2, title: "Multiple matching applications" },
      ],
      ...overrides,
    };
    renderWithProviders(<WarningsTable {...props} />);
    return props;
  }

  it("lists each warning with its code, severity and scope", () => {
    table();
    expect(screen.getByText("W001")).toBeInTheDocument();
    expect(screen.getByText("Missing student email")).toBeInTheDocument();
    expect(screen.getAllByText("lead").length).toBeGreaterThan(0);
    expect(screen.getByText("application")).toBeInTheDocument();
  });

  it("labels the row as the SOURCE sheet row, not the output ordinal", () => {
    table();
    expect(screen.getByText("Source row")).toBeInTheDocument();
  });

  it("filters by code", async () => {
    const user = userEvent.setup();
    const props = table();
    await user.click(screen.getByLabelText("Code"));
    await user.click(screen.getByRole("option", { name: /^W001/ }));
    expect(props.onCodeChange).toHaveBeenCalledWith("W001");
  });

  it("filters by severity", async () => {
    const user = userEvent.setup();
    const props = table();
    await user.click(screen.getByLabelText("Severity"));
    await user.click(screen.getByRole("option", { name: "High" }));
    expect(props.onSeverityChange).toHaveBeenCalledWith("high");
  });

  it("resets a filter to all", async () => {
    const user = userEvent.setup();
    const props = table({ code: "W001" });
    await user.click(screen.getByLabelText("Code"));
    await user.click(screen.getByRole("option", { name: /all codes/i }));
    expect(props.onCodeChange).toHaveBeenCalledWith("");
  });

  it("explains an empty filter result", () => {
    table({ data: { ...WARNINGS, items: [], total: 0, returned: 0, total_pages: 0 } });
    expect(screen.getByText(/no warnings match this filter/i)).toBeInTheDocument();
  });

  it("says when row detail was capped but counts stay exact", () => {
    table({
      data: { ...WARNINGS, items_truncated: true, items_retained: 5000, max_retained: 5000 },
    });
    expect(screen.getByText(/counts above remain exact/i)).toBeInTheDocument();
  });
});

describe("OpenDecisionsList", () => {
  const decisions = [
    {
      id: "OD-01",
      title: "Keep the Excel-fidelity quirks on for sign-off?",
      setting: "excel_compat.enabled",
      doc_ref: "regression_findings.md#1",
      summary: "On reproduces the reference byte-for-byte.",
      current_value: true,
    },
    {
      id: "OD-09",
      title: "Row totals during processing are an estimate",
      setting: "-",
      doc_ref: "regression_findings.md#9",
      summary: "The denominator comes from the declared dimension.",
      current_value: null,
    },
  ];

  it("shows each decision with the value the run actually used", () => {
    renderWithProviders(<OpenDecisionsList decisions={decisions} />);
    expect(screen.getByTestId("decision-OD-01")).toHaveTextContent("excel_compat.enabled");
    expect(screen.getByTestId("decision-OD-01")).toHaveTextContent("true");
  });

  it("marks an informational item rather than faking a setting", () => {
    renderWithProviders(<OpenDecisionsList decisions={decisions} />);
    expect(screen.getByTestId("decision-OD-09")).toHaveTextContent("informational");
  });

  it("offers no control that could change a decision", () => {
    renderWithProviders(<OpenDecisionsList decisions={decisions} />);
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(screen.queryAllByRole("switch")).toHaveLength(0);
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
  });

  it("handles an empty list without inventing decisions", () => {
    renderWithProviders(<OpenDecisionsList decisions={[]} />);
    expect(screen.getByText(/no open decisions reported/i)).toBeInTheDocument();
  });
});

describe("SummaryStats", () => {
  it("renders the headline counts the engine reported", () => {
    renderWithProviders(<SummaryStats summary={SUMMARY} />);
    expect(screen.getByTestId("stat-total_leads")).toHaveTextContent("6");
    expect(screen.getByTestId("stat-matched_leads")).toHaveTextContent("4");
    expect(screen.getByTestId("stat-missing_emails")).toHaveTextContent("1");
  });

  it("renders both distributions", () => {
    renderWithProviders(<SummaryStats summary={SUMMARY} />);
    expect(screen.getByText("Verification distribution")).toBeInTheDocument();
    expect(screen.getByText("Form Status distribution")).toBeInTheDocument();
    expect(screen.getByText("BOTH VERIFIED")).toBeInTheDocument();
  });

  it("reports the integrity verdict", () => {
    renderWithProviders(<SummaryStats summary={SUMMARY} />);
    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText("Raw data processing sheet")).toBeInTheDocument();
  });

  it("never renders the absolute server path the API returns", () => {
    const { container } = renderWithProviders(<SummaryStats summary={SUMMARY} />);
    expect(container.textContent).not.toContain("Master_Working_File.xlsx");
    expect(container.textContent).not.toContain("storage");
    expect(container.textContent).not.toContain("Users");
  });

  it("shows the benchmark", () => {
    renderWithProviders(<SummaryStats summary={SUMMARY} />);
    expect(screen.getByText("42.5 MB")).toBeInTheDocument();
    expect(screen.getByText("120 ms")).toBeInTheDocument();
  });
});
