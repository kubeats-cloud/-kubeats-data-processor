import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { PreviewPagination } from "@/components/preview/PreviewPagination";
import { PreviewToolbar } from "@/components/preview/PreviewToolbar";
import { renderWithProviders } from "@/test/render";

function toolbar(overrides: Partial<Parameters<typeof PreviewToolbar>[0]> = {}) {
  const props = {
    search: "",
    onSearchChange: vi.fn(),
    warningsOnly: false,
    onWarningsOnlyChange: vi.fn(),
    pageSize: 50,
    onPageSizeChange: vi.fn(),
    total: 120,
    totalIsExact: true,
    returned: 50,
    isFetching: false,
    idPrefix: "t",
    ...overrides,
  };
  renderWithProviders(<PreviewToolbar {...props} />);
  return props;
}

describe("PreviewToolbar", () => {
  it("reports the record count the server returned", () => {
    toolbar();
    expect(screen.getByText("50 of 120 records")).toBeInTheDocument();
  });

  it("marks an inexact total as a lower bound", () => {
    toolbar({ totalIsExact: false, total: 50 });
    expect(screen.getByText("50 of ≥50 records")).toBeInTheDocument();
  });

  it("debounces the search so each keystroke is not a request", async () => {
    const user = userEvent.setup();
    const props = toolbar();
    await user.type(screen.getByLabelText(/search all columns/i), "PUNE");
    expect(props.onSearchChange).not.toHaveBeenCalled();
    await waitFor(() => expect(props.onSearchChange).toHaveBeenCalledWith("PUNE"), {
      timeout: 1500,
    });
    expect(props.onSearchChange).toHaveBeenCalledTimes(1);
  });

  it("clears the search immediately", async () => {
    const user = userEvent.setup();
    const props = toolbar({ search: "PUNE" });
    await user.click(screen.getByRole("button", { name: /clear search/i }));
    expect(props.onSearchChange).toHaveBeenCalledWith("");
  });

  it("toggles the warnings-only filter", async () => {
    const user = userEvent.setup();
    const props = toolbar();
    await user.click(screen.getByLabelText(/warning rows only/i));
    expect(props.onWarningsOnlyChange).toHaveBeenCalledWith(true);
  });

  it("changes the page size", async () => {
    const user = userEvent.setup();
    const props = toolbar();
    await user.click(screen.getByLabelText(/rows per page/i));
    await user.click(screen.getByRole("option", { name: "100" }));
    expect(props.onPageSizeChange).toHaveBeenCalledWith(100);
  });
});

describe("PreviewPagination", () => {
  function pagination(overrides: Partial<Parameters<typeof PreviewPagination>[0]> = {}) {
    const props = {
      page: 2,
      totalPages: 5,
      totalIsExact: true,
      canNext: true,
      onPageChange: vi.fn(),
      ...overrides,
    };
    renderWithProviders(<PreviewPagination {...props} />);
    return props;
  }

  it("announces the current page", () => {
    pagination();
    expect(screen.getByText(/Page/)).toHaveTextContent("Page 2 of 5");
  });

  it("steps forward and back by one page", async () => {
    const user = userEvent.setup();
    const props = pagination();
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(props.onPageChange).toHaveBeenCalledWith(3);
    await user.click(screen.getByRole("button", { name: "Previous page" }));
    expect(props.onPageChange).toHaveBeenCalledWith(1);
  });

  it("jumps to the first and last page", async () => {
    const user = userEvent.setup();
    const props = pagination();
    await user.click(screen.getByRole("button", { name: "First page" }));
    expect(props.onPageChange).toHaveBeenCalledWith(1);
    await user.click(screen.getByRole("button", { name: "Last page" }));
    expect(props.onPageChange).toHaveBeenCalledWith(5);
  });

  it("disables backward navigation on page 1", () => {
    pagination({ page: 1 });
    expect(screen.getByRole("button", { name: "First page" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
  });

  it("disables next when the server returned a short page", () => {
    pagination({ canNext: false });
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
  });

  it("cannot jump to the last page while the total is a lower bound", () => {
    pagination({ totalIsExact: false });
    expect(screen.getByRole("button", { name: "Last page" })).toBeDisabled();
    expect(screen.getByText(/Page/)).toHaveTextContent("≥5");
  });
});
