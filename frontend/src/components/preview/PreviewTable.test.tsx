import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PreviewTable } from "@/components/preview/PreviewTable";
import { makePreview } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";

const preview = makePreview();

describe("PreviewTable", () => {
  it("renders the headers the API returned, in order", () => {
    renderWithProviders(
      <PreviewTable headers={preview.headers} rows={preview.rows} />,
    );
    const headers = screen.getAllByRole("columnheader").map((cell) => cell.textContent);
    expect(headers).toEqual(["#", "Registered Name", "Mobile Number", "Email ID"]);
  });

  it("renders exactly the rows it was given - never more", () => {
    renderWithProviders(
      <PreviewTable headers={preview.headers} rows={preview.rows} />,
    );
    // one header row + three data rows
    expect(screen.getAllByRole("row")).toHaveLength(4);
  });

  it("shows the output row ordinal from the API", () => {
    renderWithProviders(
      <PreviewTable headers={preview.headers} rows={preview.rows} />,
    );
    expect(screen.getByTestId("preview-row-1")).toBeInTheDocument();
    expect(screen.getByTestId("preview-row-3")).toBeInTheDocument();
  });

  it("writes values through verbatim, including a leading backtick", () => {
    renderWithProviders(
      <PreviewTable headers={preview.headers} rows={preview.rows} />,
    );
    expect(screen.getByText("`+91-9000000000")).toBeInTheDocument();
    expect(screen.getByText("ALPHA")).toBeInTheDocument();
  });

  it("renders a blank cell as a dash rather than inventing a value", () => {
    renderWithProviders(
      <PreviewTable headers={preview.headers} rows={preview.rows} />,
    );
    const row = within(screen.getByTestId("preview-row-2"));
    expect(row.getByText("—")).toBeInTheDocument();
  });

  it("flags the rows that raised a warning", () => {
    renderWithProviders(
      <PreviewTable
        headers={preview.headers}
        rows={preview.rows}
        warnedRows={new Set([2])}
      />,
    );
    expect(screen.getByTestId("preview-row-2")).toHaveAttribute("data-warned", "true");
    expect(screen.getByTestId("preview-row-1")).toHaveAttribute("data-warned", "false");
    expect(
      screen.getByLabelText("This row raised a warning"),
    ).toBeInTheDocument();
  });

  it("marks #N/A so the Excel sentinel is recognisable", () => {
    renderWithProviders(
      <PreviewTable
        headers={preview.headers}
        rows={[{ row: 1, values: ["X", "#N/A", "y@example.com"] }]}
      />,
    );
    expect(screen.getByText("#N/A")).toBeInTheDocument();
  });

  it("shows a context-specific empty message instead of a blank grid", () => {
    renderWithProviders(
      <PreviewTable headers={preview.headers} rows={[]} emptyMessage="No rows match “ZZZ”." />,
    );
    expect(screen.getByText("No rows match “ZZZ”.")).toBeInTheDocument();
    expect(screen.queryByTestId("preview-table")).not.toBeInTheDocument();
  });

  it("keeps the wide table inside its own horizontal scroller", () => {
    renderWithProviders(
      <PreviewTable headers={preview.headers} rows={preview.rows} />,
    );
    expect(screen.getByTestId("preview-table").className).toContain("overflow-x-auto");
  });
});
