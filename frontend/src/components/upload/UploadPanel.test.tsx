import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { UploadPanel } from "@/components/upload/UploadPanel";
import { ApiError } from "@/services/api";
import { SHEETS, makeJob } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";

const upload = vi.fn();
const sheets = vi.fn();

vi.mock("@/hooks/useJobs", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/hooks/useJobs")>();
  return {
    ...actual,
    useUploadFile: () => ({
      mutate: upload,
      isPending: uploadPending,
      isError: uploadError !== null,
      error: uploadError,
    }),
    useSheets: () => ({ data: sheets(), isPending: false, isError: false }),
  };
});

let uploadPending = false;
let uploadError: unknown = null;

describe("UploadPanel", () => {
  beforeEach(() => {
    upload.mockReset();
    sheets.mockReturnValue(SHEETS);
    uploadPending = false;
    uploadError = null;
  });

  afterEach(() => vi.clearAllMocks());

  it("asks for exactly the slots the job's mode requires", () => {
    renderWithProviders(
      <UploadPanel job={makeJob({ state: "created", files: [], missing_slots: ["workbook"] })} />,
    );
    expect(screen.getByTestId("dropzone-upload-workbook")).toBeInTheDocument();
    expect(screen.queryByTestId("dropzone-upload-leads")).not.toBeInTheDocument();
  });

  it("asks for two files in two-file mode", () => {
    renderWithProviders(
      <UploadPanel
        job={makeJob({
          state: "created",
          mode: "two",
          files: [],
          required_slots: ["leads", "applications"],
          missing_slots: ["leads", "applications"],
        })}
      />,
    );
    expect(screen.getByTestId("dropzone-upload-leads")).toBeInTheDocument();
    expect(screen.getByTestId("dropzone-upload-applications")).toBeInTheDocument();
  });

  it("marks a missing slot as required", () => {
    renderWithProviders(
      <UploadPanel job={makeJob({ state: "created", files: [], missing_slots: ["workbook"] })} />,
    );
    expect(screen.getByText("Required")).toBeInTheDocument();
  });

  it("uploads the chosen file against the right slot", async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <UploadPanel job={makeJob({ state: "created", files: [], missing_slots: ["workbook"] })} />,
    );
    const file = new File(["data"], "leads.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    await user.upload(document.getElementById("upload-workbook") as HTMLInputElement, file);

    await waitFor(() => expect(upload).toHaveBeenCalledTimes(1));
    expect(upload.mock.calls[0]![0]).toMatchObject({ slot: "workbook" });
    expect((upload.mock.calls[0]![0] as { file: File }).file.name).toBe("leads.xlsx");
  });

  it("shows the per-file details the API reported", () => {
    renderWithProviders(<UploadPanel job={makeJob()} columnCounts={{ workbook: 22 }} />);
    expect(screen.getByText("probe.xlsx")).toBeInTheDocument();
    expect(screen.getByText("Accepted")).toBeInTheDocument();
    expect(screen.getByText("7.2 KB", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("22")).toBeInTheDocument(); // columns
    expect(screen.getByText("2")).toBeInTheDocument(); // sheets
  });

  it("shows the declared row count of the AUTO-DETECTED sheet", () => {
    // no sheet has been picked yet, so the card must fall back to the sheet
    // the engine detected rather than reporting an em dash
    renderWithProviders(
      <UploadPanel job={makeJob({ sheet_selection: {} })} onSheetChange={vi.fn()} />,
    );
    expect(screen.getByText("Rows (declared)")).toBeInTheDocument();
    expect(screen.getByText("6")).toBeInTheDocument();
    expect(screen.getByLabelText("Sheet to read")).toHaveTextContent("Lead data dump");
  });

  it("prefers an explicitly selected sheet over the detected one", () => {
    renderWithProviders(
      <UploadPanel
        job={makeJob({ sheet_selection: { lead_sheet: "Application Data Dump" } })}
        onSheetChange={vi.fn()}
      />,
    );
    expect(screen.getByLabelText("Sheet to read")).toHaveTextContent(
      "Application Data Dump",
    );
    expect(screen.getByText("5")).toBeInTheDocument(); // that sheet's row count
  });

  it("offers the detected sheets for selection", async () => {
    renderWithProviders(<UploadPanel job={makeJob()} onSheetChange={vi.fn()} />);
    const trigger = screen.getByLabelText("Sheet to read");
    expect(trigger).toBeInTheDocument();
    expect(trigger).toHaveTextContent("Lead data dump");
  });

  it("lets a stored file be replaced while the job is still editable", async () => {
    const user = userEvent.setup();
    renderWithProviders(<UploadPanel job={makeJob({ state: "uploaded" })} />);
    await user.click(screen.getByRole("button", { name: /replace/i }));
    expect(screen.getByTestId("dropzone-upload-workbook")).toBeInTheDocument();
  });

  it("hides replace and explains why once the job is finished", () => {
    renderWithProviders(<UploadPanel job={makeJob({ state: "completed" })} />);
    expect(screen.queryByRole("button", { name: /replace/i })).not.toBeInTheDocument();
    expect(screen.getByText(/uploads are closed/i)).toBeInTheDocument();
  });

  it("surfaces an E001 rejection with its code, message and hint", () => {
    uploadError = new ApiError(
      422,
      {
        code: "E001",
        title: "Invalid or unreadable workbook",
        message: "'bad.xlsx' could not be opened as an Excel workbook.",
        hint: "Legacy .xls and renamed .csv files all fail here.",
      },
      "",
    );
    renderWithProviders(
      <UploadPanel job={makeJob({ state: "created", files: [], missing_slots: ["workbook"] })} />,
    );
    // "E001" also appears in the standing explainer above the drop zone
    const callout = screen.getByText("Invalid or unreadable workbook").closest("[role=alert]");
    expect(callout).not.toBeNull();
    expect(callout!).toHaveTextContent("E001");
    expect(screen.getByText(/could not be opened as an Excel workbook/)).toBeInTheDocument();
    expect(screen.getByText(/Legacy \.xls/)).toBeInTheDocument();
  });

  it("tells the user the engine does the checking, not the browser", () => {
    renderWithProviders(
      <UploadPanel job={makeJob({ state: "created", files: [], missing_slots: ["workbook"] })} />,
    );
    expect(
      screen.getByText(/checked by the engine, not the browser/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/never modified/i)).toBeInTheDocument();
  });
});
