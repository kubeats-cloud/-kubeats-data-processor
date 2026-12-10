import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ColumnMappingTable } from "@/components/mapping/ColumnMappingTable";
import { MappingNotices } from "@/components/mapping/MappingNotices";
import { COLUMNS, COLUMNS_WITH_PROBLEMS } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";

const leadSheet = COLUMNS.sheets[0]!;
const problemSheet = COLUMNS_WITH_PROBLEMS.sheets[0]!;

describe("ColumnMappingTable", () => {
  it("shows the proposed mapping with its match kind", () => {
    renderWithProviders(
      <ColumnMappingTable sheet={leadSheet} overrides={{}} onOverride={vi.fn()} />,
    );
    // scope to the row: the humanised field label ("Registered Email") and the
    // detected header happen to read the same, so target the header cell by
    // its title attribute.
    const row = within(screen.getByTestId("map-row-registered_email"));
    expect(row.getByText("registered_email")).toBeInTheDocument();
    expect(row.getByTitle("Registered Email")).toHaveTextContent("Registered Email");
    expect(row.getByText("Exact")).toBeInTheDocument();
    expect(
      within(screen.getByTestId("map-row-program")).getByText("Normalised"),
    ).toBeInTheDocument();
  });

  it("reports the 1-based column position of each detected column", () => {
    renderWithProviders(
      <ColumnMappingTable sheet={leadSheet} overrides={{}} onOverride={vi.fn()} />,
    );
    // registered_email is at 0-based index 2
    expect(screen.getByText("column 3")).toBeInTheDocument();
  });

  it("marks a missing required field and sorts it to the top", () => {
    renderWithProviders(
      <ColumnMappingTable sheet={problemSheet} overrides={{}} onOverride={vi.fn()} />,
    );
    expect(screen.getByText("Required")).toBeInTheDocument();
    const rows = screen.getAllByTestId(/^map-row-/);
    expect(rows[0]).toHaveAttribute("data-testid", "map-row-registered_email");
  });

  it("flags an ambiguous field and says how many columns claim it", () => {
    renderWithProviders(
      <ColumnMappingTable sheet={problemSheet} overrides={{}} onOverride={vi.fn()} />,
    );
    expect(screen.getByText(/2 columns claim this field/)).toBeInTheDocument();
  });

  it("emits the 0-based column index when the user picks an override", async () => {
    const user = userEvent.setup();
    const onOverride = vi.fn();
    renderWithProviders(
      <ColumnMappingTable sheet={leadSheet} overrides={{}} onOverride={onOverride} />,
    );
    await user.click(screen.getByLabelText("Override column for registered_email"));
    await user.click(screen.getByRole("option", { name: /^2\. Registered Mobile/ }));
    expect(onOverride).toHaveBeenCalledWith("registered_email", 1);
  });

  it("clears an override back to auto detection", async () => {
    const user = userEvent.setup();
    const onOverride = vi.fn();
    renderWithProviders(
      <ColumnMappingTable
        sheet={leadSheet}
        overrides={{ registered_email: 1 }}
        onOverride={onOverride}
      />,
    );
    await user.click(screen.getByLabelText("Override column for registered_email"));
    await user.click(screen.getByRole("option", { name: /auto \(alias detection\)/i }));
    expect(onOverride).toHaveBeenCalledWith("registered_email", null);
  });

  it("marks an applied override as the user's choice", () => {
    const sheet = {
      ...leadSheet,
      mapped: {
        ...leadSheet.mapped,
        registered_email: { index: 1, header: "Registered Mobile", match: "override" },
      },
    };
    renderWithProviders(
      <ColumnMappingTable sheet={sheet} overrides={{}} onOverride={vi.fn()} />,
    );
    expect(screen.getByText("Your choice")).toBeInTheDocument();
  });

  it("disables the override pickers when the job is no longer editable", () => {
    renderWithProviders(
      <ColumnMappingTable sheet={leadSheet} overrides={{}} onOverride={vi.fn()} disabled />,
    );
    expect(screen.getByLabelText("Override column for registered_email")).toBeDisabled();
  });
});

describe("MappingNotices", () => {
  it("always states that normalisation does not change the data", () => {
    renderWithProviders(<MappingNotices sheet={leadSheet} />);
    expect(screen.getByText(/never changes your data/i)).toBeInTheDocument();
    expect(screen.getByText(/written through unchanged/i)).toBeInTheDocument();
  });

  it("explains the positional pre-split and cites the open decision", () => {
    renderWithProviders(<MappingNotices sheet={leadSheet} />);
    expect(screen.getByText(/pre-split campaign columns found by position/i)).toBeInTheDocument();
    expect(screen.getByText(/OD-03/)).toBeInTheDocument();
  });

  it("warns about a missing required field and names the join key rule", () => {
    renderWithProviders(<MappingNotices sheet={problemSheet} />);
    expect(screen.getByText(/required field not detected/i)).toBeInTheDocument();
    expect(screen.getByText(/BR-01/)).toBeInTheDocument();
  });

  it("lists every column claiming an ambiguous field", () => {
    renderWithProviders(<MappingNotices sheet={problemSheet} />);
    expect(screen.getByText(/ambiguous mapping/i)).toBeInTheDocument();
    expect(screen.getByText("col 2: Mobile Number")).toBeInTheDocument();
    expect(screen.getByText("col 3: Mobile Number")).toBeInTheDocument();
  });

  it("says an override settles an ambiguity", () => {
    renderWithProviders(<MappingNotices sheet={problemSheet} />);
    expect(screen.getByText(/settles it/i)).toBeInTheDocument();
  });
});
