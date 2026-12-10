#!/usr/bin/env python3
"""Generate the two shipped templates from config.

    cd backend
    python tools/make_templates.py            # write templates/
    python tools/make_templates.py --check    # verify, write nothing (CI)
    python tools/make_templates.py --out DIR  # write somewhere else

Produces header-only workbooks - no student data, nothing to redact:

    templates/master_template.xlsx             36 cols, 'Raw data processing sheet'
    templates/ku_beats_upload_template.xlsx    14 cols, 'Format'

``config/master_columns.json`` and ``config/crm_upload_columns.json`` remain
the single source of truth; these files are their committed artifacts and the
thing the E005 template-match check compares an uploaded Master against. Run
this after any header change - ``--check`` is wired into CI so a stale
template fails the build.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import load_config          # noqa: E402
from app.engines import template_store           # noqa: E402


def _report(cfg) -> int:
    problems = template_store.drift(cfg)
    if problems:
        print("templates are OUT OF DATE with config:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print("\nrun: python tools/make_templates.py", file=sys.stderr)
        return 1
    print(f"templates match config "
          f"({len(cfg.master['columns'])} master / "
          f"{len(cfg.crm['columns'])} upload columns)")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in argv
    out = None
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]

    cfg = load_config()
    if check:
        return _report(cfg)

    written = template_store.build_all(cfg, out)
    for label, path in written.items():
        headers = template_store.read_headers(
            path, cfg.master["worksheet_name"] if label == "master"
            else cfg.crm["worksheet_name"])
        print(f"{label:<7} {path}  "
              f"{len(headers or [])} columns, header row only")
    # a generated template that does not match config would be a generator bug
    if out is None:
        return _report(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
