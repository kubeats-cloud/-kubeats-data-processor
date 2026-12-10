/**
 * The derived Master columns and the original columns that feed them, by
 * 0-based position in the 36-column Master.
 *
 * Positions come from config/master_columns.json. The UI reads them only to
 * line the two halves up side by side for the comparison view - it computes
 * nothing and applies no rule.
 */
export interface DerivedColumn {
  /** 0-based index of the derived column. */
  target: number;
  letter: string;
  rule: string;
  /** 0-based indexes of the inputs that feed it. */
  sources: { index: number; letter: string }[];
  note: string;
}

export const DERIVED_COLUMNS: DerivedColumn[] = [
  {
    target: 28,
    letter: "AC",
    rule: "BR-10 Campus",
    sources: [{ index: 18, letter: "S" }],
    note: "A straight copy of the matched application's Campus.",
  },
  {
    target: 29,
    letter: "AD",
    rule: "BR-03 Source",
    sources: [
      { index: 24, letter: "Y" },
      { index: 25, letter: "Z" },
      { index: 26, letter: "AA" },
    ],
    note: "Priority Claim wins; HARD COPY falls back to Medium; else Source.",
  },
  {
    target: 30,
    letter: "AE",
    rule: "BR-04 Disposition",
    sources: [
      { index: 16, letter: "Q" },
      { index: 14, letter: "O" },
      { index: 10, letter: "K" },
    ],
    note: "APPL stages become APPLICATION FORM FILLED; UNTOUCHED falls back L3 then L1.",
  },
  {
    target: 31,
    letter: "AF",
    rule: "BR-05 Registration date",
    sources: [{ index: 22, letter: "W" }],
    note: "Time removed from the registration timestamp.",
  },
  {
    target: 32,
    letter: "AG",
    rule: "BR-06 Verification",
    sources: [
      { index: 19, letter: "T" },
      { index: 20, letter: "U" },
    ],
    note: "Email + mobile verification combined.",
  },
  {
    target: 33,
    letter: "AH",
    rule: "BR-07 Form status",
    sources: [
      { index: 17, letter: "R" },
      { index: 30, letter: "AE" },
    ],
    note: "From the original Form Initiated field plus the final disposition.",
  },
  {
    target: 34,
    letter: "AI",
    rule: "BR-08 Lead owner",
    sources: [{ index: 21, letter: "V" }],
    note: "Copied verbatim in reference_exact; email-stripped in clean mode.",
  },
  {
    target: 35,
    letter: "AJ",
    rule: "BR-09 Program",
    sources: [
      { index: 4, letter: "E" },
      { index: 3, letter: "D" },
    ],
    note: "Select Program unless empty, in which case the lead's Program.",
  },
];

/** 0-based Master indexes that are derived (AC..AJ). */
export const DERIVED_MASTER_INDEXES = new Set(
  DERIVED_COLUMNS.map((column) => column.target),
);
