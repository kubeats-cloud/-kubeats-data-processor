import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ComparisonView } from "@/components/preview/ComparisonView";
import { renderWithProviders } from "@/test/render";
import { DERIVED_COLUMNS } from "@/utils/derivedColumns";

/** A full 36-wide row so every derived column has a real value. */
function masterRow(): unknown[] {
  const values = Array.from({ length: 36 }, (_, index) => `v${index}`);
  values[3] = "BBA";                      // D original program
  values[4] = "BBA (Hons.) Finance";      // E select program
  values[35] = "BBA (Hons.) Finance";     // AJ program final
  values[21] = "RAHUL SHARMA (R@X.COM)";  // V lead owner
  values[34] = "RAHUL SHARMA (R@X.COM)";  // AI lead owner final
  return values;
}

const HEADERS = Array.from({ length: 36 }, (_, index) => `H${index}`);

describe("ComparisonView", () => {
  it("lists every derived column with its rule", () => {
    renderWithProviders(
      <ComparisonView headers={HEADERS} rows={[{ row: 1, values: masterRow() }]} />,
    );
    for (const column of DERIVED_COLUMNS) {
      expect(screen.getByText(column.rule)).toBeInTheDocument();
    }
  });

  it("shows the original input beside the processed output", () => {
    renderWithProviders(
      <ComparisonView headers={HEADERS} rows={[{ row: 1, values: masterRow() }]} />,
    );
    // AJ Program: inputs E and D, output AJ
    expect(screen.getByText("AJ")).toBeInTheDocument();
    expect(screen.getByText("BBA")).toBeInTheDocument();
    expect(screen.getAllByText("BBA (Hons.) Finance").length).toBeGreaterThanOrEqual(2);
  });

  it("states that the rules run server-side", () => {
    renderWithProviders(
      <ComparisonView headers={HEADERS} rows={[{ row: 1, values: masterRow() }]} />,
    );
    expect(screen.getByText(/rules themselves run server-side/i)).toBeInTheDocument();
  });

  it("lets the user pick which row on the page to inspect", () => {
    renderWithProviders(
      <ComparisonView
        headers={HEADERS}
        rows={[
          { row: 1, values: masterRow() },
          { row: 2, values: masterRow() },
        ]}
      />,
    );
    expect(screen.getByLabelText(/row on this page/i)).toBeInTheDocument();
  });

  it("explains itself when the page has no rows", () => {
    renderWithProviders(<ComparisonView headers={HEADERS} rows={[]} />);
    expect(screen.getByText(/no rows on this page to compare/i)).toBeInTheDocument();
  });
});
