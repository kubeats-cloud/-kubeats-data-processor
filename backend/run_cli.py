#!/usr/bin/env python3
"""KU Beats Data Processor - command-line runner.

Examples:
  # Mode 1: two separate files
  python run_cli.py two --leads leads.xlsx --apps applications.xlsx --out ./out

  # Mode 2: one combined workbook (two sheets)
  python run_cli.py combined --workbook book.xlsx --out ./out

  # Mode 3: existing Master -> Upload only
  python run_cli.py convert --master Master_Working_File.xlsx --out ./out

Use --mode reference_exact|clean to switch the rule set, and
--no-excel-compat to turn off the Excel-fidelity quirks in reference_exact.

Blocking problems are reported as E001-E006 with an actionable message and a
non-zero exit code; non-blocking problems become W001-W011 in the warnings
report written next to the exports.

**Input hardening is the same here as in the API.** Phase 2 gated uploads in
the API only, so an operator could get a workbook through this script that the
UI refused - and the Phase 2 caps were tight enough to refuse the real 497 MB
reference workbook. Every input named below now goes through the same
``upload_guard`` policy, built from the same KU_* environment:

  KU_ALLOW_EXTERNAL_LINKS   default false; --allow-external-links overrides
  KU_MAX_UNCOMPRESSED_GB    default 12   (the reference declares 4.97 GB)
  KU_MAX_COMPRESSION_RATIO  default 2000 (the reference is 10:1)
  KU_MAX_CELLS              default 250M (the reference declares 54.2M)

The one check that stays API-only is KU_MAX_UPLOAD_MB: it bounds an HTTP
stream, and a path on this machine is already a file the operator chose.

Verification depth is shared too: --verify-mode full|headers|off, or
KU_VERIFY_OUTPUTS. ``full`` re-reads both exports and parses every row;
``headers`` keeps the template contract and an exact row count but parses no
cell (8.7 s instead of 37.3 s on 100k rows). See
app/engines/output_verifier.py.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys

from app.core.config import load_config
from app.core.errors import ProcessingError
from app.core.settings import Settings, VERIFY_MODES
from app.services import pipeline, upload_guard
from app.utils.bench import format_benchmark


def _print_summary(result: dict):
    print(json.dumps({"outputs": result.get("outputs", {}),
                      "stats": result.get("stats", {})}, indent=2, default=str))

    integrity = result.get("integrity") or {}
    if integrity:
        print("\noutput integrity (reopened and checked):")
        for kind, info in integrity.items():
            counted = "" if info.get("rows_counted", True) else " (declared)"
            print(f"  {kind:<8} {info['sheet']!r}  "
                  f"{info['columns']} cols  {info['rows']} rows{counted}  "
                  f"verified={info['verified']}  [{info.get('verify_mode', 'full')}]")

    report = result.get("warnings_report") or {}
    if report.get("total"):
        print(f"\n{report['total']} warning(s) across "
              f"{report['distinct_codes']} code(s):")
        for entry in report["by_code"]:
            print(f"  {entry['code']}  {entry['count']:>7}  "
                  f"[{entry['severity']}] {entry['title']}")
        if report.get("items_truncated"):
            print(f"  (row detail capped at {report['max_retained']} items; "
                  f"counts above are exact)")

    mapping = result.get("column_mapping") or {}
    unmapped = (mapping.get("leads") or {}).get("unmapped_headers") or []
    if unmapped:
        print("\nunmapped lead columns (ignored):",
              ", ".join(repr(h["header"]) for h in unmapped))
    if mapping.get("presplit_columns"):
        print("pre-split campaign columns:", mapping["presplit_columns"])

    if result.get("benchmark"):
        print()
        print(format_benchmark(result["benchmark"]))


def _guard_inputs(paths: list[str], policy: upload_guard.UploadPolicy,
                  cfg) -> None:
    """Apply the API's acceptance policy to every CLI input, or raise E001.

    Runs before the engine opens anything, so a hostile or implausible archive
    is refused at the same gate the API uses rather than inside openpyxl.
    """
    for path in paths:
        try:
            upload_guard.validate_local_file(path, policy)
        except upload_guard.UploadRejected as exc:
            raise cfg.errors.build("E001", path=path,
                                   detail=exc.detail) from exc


def main(argv=None):
    p = argparse.ArgumentParser(description="KU Beats Data Processor")
    p.add_argument("--mode", choices=["reference_exact", "clean"], default=None,
                   help="Override the global rule mode from business_rules.json")
    p.add_argument("--no-excel-compat", action="store_true",
                   help="Disable the Excel-fidelity quirks (reference_exact only)")
    p.add_argument("--verify-mode", choices=list(VERIFY_MODES), default=None,
                   help="Post-write check depth: full (count every row), "
                        "headers (template contract only, fast), off. "
                        "Default KU_VERIFY_OUTPUTS, else full")
    p.add_argument("--no-verify", action="store_true",
                   help="Alias for --verify-mode off")
    p.add_argument("--allow-external-links", action="store_true",
                   help="Accept a workbook with external links / OLE / DDE "
                        "references (same effect as KU_ALLOW_EXTERNAL_LINKS)")
    p.add_argument("--skip-input-checks", action="store_true",
                   help="Skip the structural acceptance checks entirely. The "
                        "API has no such switch, so a file processed this way "
                        "is NOT one the API would accept")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("two")
    a.add_argument("--leads", required=True)
    a.add_argument("--apps", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--leads-sheet")
    a.add_argument("--apps-sheet")

    b = sub.add_parser("combined")
    b.add_argument("--workbook", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--leads-sheet")
    b.add_argument("--apps-sheet")

    c = sub.add_parser("convert")
    c.add_argument("--master", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--master-sheet")

    args = p.parse_args(argv)
    cfg = load_config()
    if args.mode:
        cfg.set_mode(args.mode)
    if args.no_excel_compat:
        cfg.rules.raw["excel_compat"]["enabled"] = False

    settings = Settings.from_env()
    verify_mode = args.verify_mode or settings.verify_outputs
    if args.no_verify:
        verify_mode = "off"
    cfg.rules.raw.setdefault("output", {})["verify_mode"] = verify_mode

    policy = upload_guard.UploadPolicy.from_settings(settings)
    if args.allow_external_links:
        policy = dataclasses.replace(policy, allow_external_links=True)

    inputs = {"two": lambda: [args.leads, args.apps],
              "combined": lambda: [args.workbook],
              "convert": lambda: [args.master]}[args.cmd]()

    try:
        if not args.skip_input_checks:
            _guard_inputs(inputs, policy, cfg)
        if args.cmd == "two":
            result = pipeline.process_two_files(args.leads, args.apps, args.out, cfg,
                                               args.leads_sheet, args.apps_sheet)
        elif args.cmd == "combined":
            result = pipeline.process_combined(args.workbook, args.out, cfg,
                                               args.leads_sheet, args.apps_sheet)
        else:
            result = pipeline.convert_master(args.master, args.out, cfg,
                                             args.master_sheet)
    except ProcessingError as exc:
        print(f"\n{exc.code}  {exc.title}", file=sys.stderr)
        print(f"  {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"  hint: {exc.hint}", file=sys.stderr)
        return 1

    _print_summary(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
