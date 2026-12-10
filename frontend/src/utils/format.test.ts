import { describe, expect, it } from "vitest";

import {
  formatBytes,
  formatCell,
  formatConfigValue,
  formatDuration,
  formatNumber,
  formatPercent,
  humanise,
} from "@/utils/format";

describe("formatters", () => {
  it("formats byte sizes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(7331)).toBe("7.2 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
    expect(formatBytes(null)).toBe("—");
  });

  it("formats counts and leaves missing values as a dash", () => {
    expect(formatNumber(69566)).toBe("69,566");
    expect(formatNumber(0)).toBe("0");
    expect(formatNumber(undefined)).toBe("—");
  });

  it("formats percentages without trailing noise", () => {
    expect(formatPercent(100)).toBe("100%");
    expect(formatPercent(41.9)).toBe("41.9%");
    expect(formatPercent(null)).toBe("—");
  });

  it("formats durations across scales", () => {
    expect(formatDuration(0.12)).toBe("120 ms");
    expect(formatDuration(17.8)).toBe("17.8 s");
    expect(formatDuration(73.2)).toBe("1m 13s");
  });

  it("renders a cell value verbatim, never reformatting data", () => {
    expect(formatCell("`+91-9000894312")).toBe("`+91-9000894312");
    expect(formatCell("007890123456")).toBe("007890123456");
    expect(formatCell("#N/A")).toBe("#N/A");
    expect(formatCell(0)).toBe("0");
    expect(formatCell(null)).toBe("");
    expect(formatCell(undefined)).toBe("");
    expect(formatCell(false)).toBe("FALSE");
  });

  it("humanises engine keys for labels", () => {
    expect(humanise("verification_distribution")).toBe("Verification Distribution");
    expect(humanise("generating_master")).toBe("Generating Master");
  });

  it("shows a config value exactly as configured", () => {
    expect(formatConfigValue(true)).toBe("true");
    expect(formatConfigValue(false)).toBe("false");
    expect(formatConfigValue(null)).toBe("not set");
    expect(formatConfigValue("exact")).toBe("exact");
    expect(formatConfigValue(["a", "b"])).toBe('["a","b"]');
  });
});
