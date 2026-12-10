#!/usr/bin/env python3
"""Run the pipeline against a workbook and report throughput, time and memory.

    cd backend
    python tools/make_synthetic.py --leads 100000 --apps 50000 --out bench.xlsx
    python tools/benchmark.py bench.xlsx --out ./benchout
    python tools/benchmark.py bench.xlsx --out ./benchout --verify-mode headers
    python tools/benchmark.py bench.xlsx --out ./benchout --compare-verify
    python tools/benchmark.py leads.xlsx --apps apps.xlsx --out ./benchout

Reports wall time, rows/second, peak process RSS and the per-phase split, all
straight from ``app/utils/bench.py`` - the same benchmark the API attaches to
every job, so these numbers and a job's ``summary.benchmark`` are comparable.

``--compare-verify`` runs the same file once per verification depth, which is
how the documented cost of the post-write re-read is measured. Use a SYNTHETIC
workbook (``tools/make_synthetic.py``); nothing here needs real student data.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import load_config                 # noqa: E402
from app.engines.output_verifier import MODES           # noqa: E402
from app.services import pipeline                       # noqa: E402
from app.utils.bench import format_benchmark            # noqa: E402


def run_once(path: str, out_dir: str, verify_mode: str,
             apps_path: str | None = None, mode: str | None = None) -> dict:
    cfg = load_config()
    if mode:
        cfg.set_mode(mode)
    cfg.rules.raw.setdefault("output", {})["verify_mode"] = verify_mode
    # a stale output directory would let a half-written export be reused
    shutil.rmtree(out_dir, ignore_errors=True)

    started = time.perf_counter()
    if apps_path:
        result = pipeline.process_two_files(path, apps_path, out_dir, cfg)
    else:
        result = pipeline.process_combined(path, out_dir, cfg)
    result["wall_seconds"] = round(time.perf_counter() - started, 3)
    return result


def _report(label: str, result: dict) -> dict:
    bench = result.get("benchmark", {})
    stats = result.get("stats", {})
    rows = bench.get("rows", 0)
    seconds = bench.get("seconds", 0) or 0
    print(f"\n--- {label}")
    print(format_benchmark(bench))
    print(f"  leads {stats.get('total_leads', 0):,} · "
          f"applications {stats.get('total_applications', 0):,} · "
          f"matched {stats.get('matched_leads', 0):,}")
    print(f"  wall {result['wall_seconds']}s "
          f"(including config load and output cleanup)")
    return {"label": label, "rows": rows, "seconds": seconds,
            "rows_per_second": bench.get("rows_per_second"),
            "peak_process_mb": bench.get("peak_process_mb"),
            "phases": bench.get("phases", {}),
            "wall_seconds": result["wall_seconds"],
            "stats": {k: v for k, v in stats.items()
                      if not isinstance(v, dict)}}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark the pipeline")
    parser.add_argument("workbook", help="combined workbook, or the LEADS file "
                                         "when --apps is given")
    parser.add_argument("--apps", help="applications workbook (mode 'two')")
    parser.add_argument("--out", default="./benchout")
    parser.add_argument("--mode", choices=["reference_exact", "clean"])
    parser.add_argument("--verify-mode", choices=list(MODES), default="full")
    parser.add_argument("--compare-verify", action="store_true",
                        help="run once per verification depth")
    parser.add_argument("--json", help="write the collected results here")
    args = parser.parse_args(argv)

    depths = list(MODES) if args.compare_verify else [args.verify_mode]
    collected = []
    for depth in depths:
        result = run_once(args.workbook, args.out, depth, args.apps, args.mode)
        collected.append(_report(f"verify_mode={depth}", result))

    if len(collected) > 1:
        print("\n--- verification cost")
        full = next((c for c in collected if c["label"].endswith("full")), None)
        for entry in collected:
            delta = ""
            if full and entry is not full and full["seconds"]:
                saved = full["seconds"] - entry["seconds"]
                delta = f"   ({saved:+.1f}s vs full, " \
                        f"{saved / full['seconds'] * -100:+.0f}%)"
            print(f"  {entry['label']:<22} {entry['seconds']:>7.1f}s  "
                  f"{entry['rows_per_second'] or 0:>7,} rows/s{delta}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(collected, handle, indent=2, default=str)
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
