"""KU Beats Upload File generator (14 columns).

Projects each Master row onto the exact 14-column CRM layout defined in
crm_upload_columns.json. Values only - no formulas, no references, no extra
columns. Warning codes are deliberately NOT surfaced here; they live in the
separate warnings report.
"""
from __future__ import annotations

from ..core.config import AppConfig


class CrmConverter:
    def __init__(self, cfg: AppConfig):
        self.cols = cfg.crm["columns"]

    def headers(self) -> list[str]:
        return [c["header"] for c in self.cols]

    def field_ids(self) -> list[str | None]:
        """Master field_id behind each CRM column (None for blank columns).

        The writer uses these to apply BR-11 text preservation to the CRM
        file as well, so Mobile Number and Application ID keep their leading
        zeros in the upload too.
        """
        return [c.get("source_field") for c in self.cols]

    def convert_row(self, master_row: dict) -> list:
        out = []
        for c in self.cols:
            sf = c.get("source_field")
            out.append(None if sf is None else master_row.get(sf))
        return out

    def convert(self, master_rows: list[dict]) -> list[list]:
        return [self.convert_row(r) for r in master_rows]
