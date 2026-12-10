#!/usr/bin/env python3
"""Regression harness: diff the engine's Master output against a reference workbook.

Usage:
    python tools/regression.py <reference_workbook.xlsx> [options]

Options:
    --mode reference_exact|clean   rule set to run (default reference_exact)
    --threshold 99.9              required match % on formula-complete columns
    --json <path>                 write the full result as JSON
    --quiet                       benchmark + verdict only, no per-column table
    --trace-memory                also report the Python-allocation peak
                                  (tracemalloc; inflates the reported seconds)

The reference workbook must contain the sheets 'Lead data dump',
'Application Data Dump' and 'Raw data processing sheet'. The dumps are fed
through the REAL pipeline reader (single read-only open, alias mapping,
positional pre-split detection) and the generated Master is compared row by
row against the reference's computed sheet.

Two match rates are reported for each column:
  overall   - every compared row
  filled    - only rows where the REFERENCE cell is non-blank, which is the
              honest number for a column whose formula was not filled all the
              way down (Master AJ in the reference: filled to row 5098 only).
PII columns are never printed as value samples.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import load_config
from app.engines.excel_reader import resolve_presplit_indices
from app.engines.master_generator import MasterGenerator
from app.utils.bench import Benchmark, format_benchmark
from app.validators import input_validator as iv

MASTER_SHEET = "Raw data processing sheet"
# 0-based master positions that may hold PII; never print value samples
PII_COLS = {0, 1, 2, 6, 7, 21, 34}
# columns whose reference formula is NOT filled down for every row; judged on
# the filled subset instead (see docs/regression_findings.md, finding AJ)
UNDERFILLED = {"program_final"}


def _norm(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _args(argv):
    opts = {"path": None, "mode": "reference_exact", "threshold": 99.9,
            "json": None, "quiet": False, "trace_memory": False}
    rest = list(argv)
    while rest:
        a = rest.pop(0)
        if a == "--mode":
            opts["mode"] = rest.pop(0)
        elif a == "--threshold":
            opts["threshold"] = float(rest.pop(0))
        elif a == "--json":
            opts["json"] = rest.pop(0)
        elif a == "--quiet":
            opts["quiet"] = True
        elif a == "--trace-memory":
            opts["trace_memory"] = True
        elif opts["path"] is None:
            opts["path"] = a
    return opts


def run(ref_path: str, mode: str = "reference_exact",
        trace_memory: bool = False) -> dict:
    """Run the comparison and return the structured result."""
    cfg = load_config()
    cfg.set_mode(mode)
    bench = Benchmark(trace_python_allocations=trace_memory)

    session = iv.open_workbook(ref_path, cfg)
    try:
        if MASTER_SHEET not in session.sheetnames:
            cfg.errors.raise_("E003", path=ref_path, kind="computed Master",
                              aliases=repr(MASTER_SHEET), sheets=repr(session.sheetnames))

        apps_spec = cfg.input["applications"]
        apps_sheet = iv.require_sheet(session, apps_spec["sheet_name_aliases"],
                                      "application", cfg)
        apps_map = session.mapping(apps_sheet, apps_spec["fields"], cfg.column_mapping)
        iv.validate_mapping(apps_map, apps_spec, apps_sheet, "application", cfg)
        key_index = apps_map.field_index(apps_spec["match_key"])
        applications = list(session.iter_records(apps_sheet, apps_map, True,
                                                 key_index=key_index))
        bench.mark("read_applications")

        leads_spec = cfg.input["leads"]
        leads_sheet = iv.require_sheet(session, leads_spec["sheet_name_aliases"],
                                       "lead", cfg)
        leads_map = session.mapping(leads_sheet, leads_spec["fields"], cfg.column_mapping)
        iv.validate_mapping(leads_map, leads_spec, leads_sheet, "lead", cfg)
        presplit = resolve_presplit_indices(
            leads_map, leads_spec.get("optional_split_fields", {}),
            cfg.rules.rule("campaign"))
        lead_stream = session.iter_records(leads_sheet, leads_map, True,
                                           presplit_indices=presplit)

        gen = MasterGenerator(cfg)
        columns = cfg.master["columns"]
        fields = [c["field_id"] for c in columns]
        letters = [c["letter"] for c in columns]
        n = len(columns)

        match = [0] * n
        filled_match = [0] * n
        filled_total = [0] * n
        samples: dict[int, list] = {i: [] for i in range(n)}
        total = 0

        # stream both sides together: the generated rows are never materialized
        ref_rows = session.worksheet(MASTER_SHEET).iter_rows(values_only=True)
        next(ref_rows, None)  # header
        for row, refrow in zip(gen.iter_rows(lead_stream, applications), ref_rows):
            if refrow is None:
                break
            total += 1
            for i in range(n):
                rv = refrow[i] if i < len(refrow) else None
                gv = row.get(fields[i])
                ref_norm, gen_norm = _norm(rv), _norm(gv)
                hit = ref_norm == gen_norm
                if hit:
                    match[i] += 1
                elif len(samples[i]) < 3 and i not in PII_COLS:
                    samples[i].append([ref_norm, gen_norm])
                if ref_norm != "":
                    filled_total[i] += 1
                    if hit:
                        filled_match[i] += 1
        bench.mark("generate_and_compare")
    finally:
        session.close()

    bench.count("rows", total)
    bench.count("applications", len(applications))

    cols_out = []
    for i in range(n):
        overall = 100.0 * match[i] / total if total else 0.0
        filled = (100.0 * filled_match[i] / filled_total[i]) if filled_total[i] else None
        cols_out.append({
            "letter": letters[i], "field": fields[i],
            "overall_pct": round(overall, 3),
            "filled_pct": round(filled, 3) if filled is not None else None,
            "ref_filled_rows": filled_total[i],
            "mismatches": total - match[i],
            "underfilled_reference": fields[i] in UNDERFILLED,
            "samples": samples[i],
        })

    return {
        "reference": os.path.basename(ref_path), "mode": mode,
        "excel_compat": cfg.rules.excel_compat_enabled(),
        "rows_compared": total,
        "stats": {**gen.stats, "excel_compat": cfg.rules.excel_compat_enabled()},
        "warnings": {w["code"]: w["count"]
                     for w in gen.warnings.report()["by_code"]},
        "columns": cols_out, "benchmark": bench.result(),
    }


def verdict(result: dict, threshold: float) -> dict:
    """Which columns clear the threshold, judged on the right denominator."""
    failures, judged = [], []
    for col in result["columns"]:
        if col["underfilled_reference"]:
            pct, basis = col["filled_pct"], "filled"
        else:
            pct, basis = col["overall_pct"], "overall"
        judged.append({**col, "judged_pct": pct, "basis": basis})
        if pct is None or pct < threshold:
            failures.append(col["letter"])
    return {"threshold": threshold, "failing_columns": failures,
            "passed": not failures, "judged": judged}


def main(argv=None):
    opts = _args(argv or sys.argv[1:])
    if not opts["path"]:
        print(__doc__)
        return 2

    result = run(opts["path"], opts["mode"], opts["trace_memory"])
    v = verdict(result, opts["threshold"])
    result["verdict"] = {k: val for k, val in v.items() if k != "judged"}

    print(f"reference : {result['reference']}")
    print(f"mode      : {result['mode']}  (excel_compat={result['excel_compat']})")
    print("stats     :", json.dumps(result["stats"], default=str))
    print("warnings  :", json.dumps(result["warnings"]))
    print(format_benchmark(result["benchmark"]))
    print()

    if not opts["quiet"]:
        print(f"compared {result['rows_compared']} rows")
        print(f"{'col':>3} {'field':<28} {'overall':>9} {'filled':>9} {'ref rows':>9}"
              f"  samples (ref->gen)")
        for col in v["judged"]:
            filled = "-" if col["filled_pct"] is None else f"{col['filled_pct']:8.3f}%"
            flag = "  <- reference under-filled" if col["underfilled_reference"] else ""
            smp = "  " + " | ".join(f"{r!r}->{g!r}" for r, g in col["samples"])
            print(f"{col['letter']:>3} {col['field']:<28} {col['overall_pct']:8.3f}%"
                  f" {filled} {col['ref_filled_rows']:>9}{smp}{flag}")
        print()

    if v["passed"]:
        print(f"PASS  every column >= {opts['threshold']}% "
              f"(under-filled columns judged on their filled subset)")
    else:
        print(f"FAIL  below {opts['threshold']}%: {', '.join(v['failing_columns'])}")

    if opts["json"]:
        with open(opts["json"], "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, default=str)
        print(f"wrote {opts['json']}")
    return 0 if v["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
