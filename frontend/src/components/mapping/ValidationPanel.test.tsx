import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MasterSchemaPanel } from "@/components/mapping/MasterSchemaPanel";
import { ValidationPanel } from "@/components/mapping/ValidationPanel";
import { VALIDATION_E002, VALIDATION_OK } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";

describe("ValidationPanel", () => {
  it("offers to run validation before anything has run", () => {
    renderWithProviders(
      <ValidationPanel validation={undefined} isPending={false} onValidate={vi.fn()} />,
    );
    expect(screen.getByRole("button", { name: /run validation/i })).toBeEnabled();
    expect(screen.getByText(/not validated yet/i)).toBeInTheDocument();
  });

  it("calls back when the user runs validation", async () => {
    const user = userEvent.setup();
    const onValidate = vi.fn();
    renderWithProviders(
      <ValidationPanel validation={undefined} isPending={false} onValidate={onValidate} />,
    );
    await user.click(screen.getByRole("button", { name: /run validation/i }));
    expect(onValidate).toHaveBeenCalledTimes(1);
  });

  it("reports the active rule mode on success", () => {
    renderWithProviders(
      <ValidationPanel validation={VALIDATION_OK} isPending={false} onValidate={vi.fn()} />,
    );
    expect(screen.getByText(/inputs passed validation/i)).toBeInTheDocument();
    expect(screen.getByText("reference_exact")).toBeInTheDocument();
    expect(screen.getByText(/diagnostics catalog v1\.1\.0/i)).toBeInTheDocument();
  });

  it("renders every blocking error with its code, message and hint", () => {
    renderWithProviders(
      <ValidationPanel validation={VALIDATION_E002} isPending={false} onValidate={vi.fn()} />,
    );
    expect(screen.getByText(/1 blocking error/i)).toBeInTheDocument();
    // E002 is badged twice: once on the error, once on the failed check row
    expect(screen.getAllByText("E002")).toHaveLength(2);
    expect(screen.getByText("Required email column not found")).toBeInTheDocument();
    expect(screen.getByText(/Looked for: 'Registered Email'/)).toBeInTheDocument();
    expect(screen.getByText(/Hint: Email is the only join key/)).toBeInTheDocument();
  });

  it("shows the per-sheet checks", () => {
    renderWithProviders(
      <ValidationPanel validation={VALIDATION_OK} isPending={false} onValidate={vi.fn()} />,
    );
    expect(screen.getByText("lead")).toBeInTheDocument();
    expect(screen.getByText("Lead data dump")).toBeInTheDocument();
    expect(screen.getByText(/~6 rows/)).toBeInTheDocument();
  });

  it("notes that warnings never become a CRM column", () => {
    renderWithProviders(
      <ValidationPanel validation={VALIDATION_OK} isPending={false} onValidate={vi.fn()} />,
    );
    expect(
      screen.getByText(/never added as a\s+column to the CRM upload/i),
    ).toBeInTheDocument();
  });

  it("disables the button while validation is running", () => {
    renderWithProviders(
      <ValidationPanel validation={undefined} isPending onValidate={vi.fn()} />,
    );
    expect(screen.getByRole("button", { name: /run validation/i })).toBeDisabled();
  });
});

describe("MasterSchemaPanel", () => {
  const okSheet = {
    kind: "master",
    slot: "master",
    sheet: "Raw data processing sheet",
    addressed_by: "position",
    expected_columns: 36,
    headers: [],
    schema_mismatches: [],
    schema_ok: true,
  };

  it("confirms a matching 36-column template and mentions the leading spaces", () => {
    renderWithProviders(<MasterSchemaPanel sheet={okSheet} />);
    expect(screen.getByText(/schema matches the 36-column master template/i)).toBeInTheDocument();
    expect(screen.getByText(/leading spaces/i)).toBeInTheDocument();
    expect(screen.getByText("position")).toBeInTheDocument();
  });

  it("lists each mismatch and points at E005", () => {
    renderWithProviders(
      <MasterSchemaPanel
        sheet={{
          ...okSheet,
          schema_ok: false,
          schema_mismatches: [
            { position: 10, expected: " L1 User Called at", found: "L1 User Called at" },
          ],
        }}
      />,
    );
    expect(screen.getByText(/template mismatch/i)).toBeInTheDocument();
    expect(screen.getByText("E005")).toBeInTheDocument();
    expect(screen.getByText('" L1 User Called at"')).toBeInTheDocument();
    expect(screen.getByText('"L1 User Called at"')).toBeInTheDocument();
  });
});
