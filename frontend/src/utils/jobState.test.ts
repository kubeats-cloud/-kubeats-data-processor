import { describe, expect, it } from "vitest";

import { JOB_STATES } from "@/types/api";
import type { JobState } from "@/types/api";
import { makeJob } from "@/test/fixtures";
import {
  MODE_META,
  STATE_META,
  availableDownloadKinds,
  canCancel,
  canDownload,
  canEditInputs,
  canProcess,
  highSeverityWarnings,
  isActive,
  isTerminal,
  needsReview,
  requiredSlots,
  wizardStepFor,
} from "@/utils/jobState";

describe("job lifecycle gates", () => {
  it("covers every state the API can report", () => {
    for (const state of JOB_STATES) {
      expect(STATE_META[state]).toBeDefined();
      expect(STATE_META[state].label).toBeTruthy();
      expect(wizardStepFor(state)).toBeTruthy();
    }
    expect(JOB_STATES).toHaveLength(10);
  });

  it("allows downloads only from completed and review_required", () => {
    const allowed = JOB_STATES.filter((state) => canDownload(state));
    expect(allowed).toEqual(["completed", "review_required"]);
  });

  it("treats the four finished states as terminal", () => {
    const terminal = JOB_STATES.filter((state) => isTerminal(state));
    expect(terminal).toEqual(["completed", "review_required", "failed", "cancelled"]);
  });

  it("treats queued and processing as active", () => {
    expect(JOB_STATES.filter((state) => isActive(state))).toEqual([
      "queued",
      "processing",
    ]);
  });

  it("accepts input edits only before the job is queued", () => {
    expect(JOB_STATES.filter((state) => canEditInputs(state))).toEqual([
      "created",
      "uploaded",
      "mapped",
      "validated",
    ]);
  });

  it("allows cancel until the job is finished", () => {
    for (const state of JOB_STATES) {
      expect(canCancel(state)).toBe(!isTerminal(state));
    }
  });

  it("refuses to process while a required slot is empty", () => {
    expect(
      canProcess(makeJob({ state: "uploaded", missing_slots: ["applications"] })),
    ).toBe(false);
    expect(canProcess(makeJob({ state: "uploaded", missing_slots: [] }))).toBe(true);
  });

  it("refuses to process from a non-startable state", () => {
    for (const state of ["created", "processing", "completed", "failed"] as JobState[]) {
      expect(canProcess(makeJob({ state, missing_slots: [] }))).toBe(false);
    }
  });

  it("refuses to process an undefined job", () => {
    expect(canProcess(undefined)).toBe(false);
  });

  it("passes the server's download segments through in a stable order", () => {
    expect(availableDownloadKinds(makeJob())).toEqual(["master", "upload", "report"]);
  });

  it("still maps a pre-Phase-4 backend's warnings_report key onto /report", () => {
    expect(
      availableDownloadKinds(
        makeJob({ available_downloads: ["master", "upload", "warnings_report"] }),
      ),
    ).toEqual(["master", "upload", "report"]);
  });

  it("offers no downloads before the job finishes", () => {
    expect(
      availableDownloadKinds(makeJob({ state: "processing", available_downloads: [] })),
    ).toEqual([]);
  });

  it("drops an output key it does not recognise rather than guessing a URL", () => {
    expect(
      availableDownloadKinds(makeJob({ available_downloads: ["master", "mystery"] })),
    ).toEqual(["master"]);
  });

  it("reports only high-severity warnings as review causes", () => {
    const high = highSeverityWarnings(makeJob());
    expect(high.map((entry) => entry.code)).toEqual(["W001"]);
    expect(needsReview(makeJob())).toBe(true);
    expect(needsReview(makeJob({ state: "completed" }))).toBe(false);
  });

  it("knows which slots each mode needs", () => {
    expect(requiredSlots("two")).toEqual(["leads", "applications"]);
    expect(requiredSlots("combined")).toEqual(["workbook"]);
    expect(requiredSlots("convert")).toEqual(["master"]);
    expect(requiredSlots("nonsense")).toEqual([]);
  });

  it("resumes the wizard at the step the state implies", () => {
    expect(wizardStepFor("created")).toBe("upload");
    expect(wizardStepFor("uploaded")).toBe("mapping");
    expect(wizardStepFor("validated")).toBe("mapping");
    expect(wizardStepFor("queued")).toBe("processing");
    expect(wizardStepFor("processing")).toBe("processing");
    expect(wizardStepFor("review_required")).toBe("results");
    expect(wizardStepFor("cancelled")).toBe("results");
  });

  it("describes all three processing modes", () => {
    for (const mode of ["two", "combined", "convert"] as const) {
      expect(MODE_META[mode].label).toBeTruthy();
      expect(MODE_META[mode].description).toBeTruthy();
    }
  });
});
