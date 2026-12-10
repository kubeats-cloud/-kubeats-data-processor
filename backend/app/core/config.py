"""Centralized configuration loader.

Loads the five JSON config files and resolves per-rule mode
(reference_exact | clean). Business rules never hard-code values that
live in config; they read them through ``RuleConfig``.
"""
from __future__ import annotations

import json
from pathlib import Path

from .errors import ErrorCatalog

# repo_root/config
CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"

MODES = ("reference_exact", "clean")


def _load(name: str) -> dict:
    with open(CONFIG_DIR / name, "r", encoding="utf-8") as fh:
        return json.load(fh)


class RuleConfig:
    """Wraps business_rules.json and flattens the active mode per rule."""

    def __init__(self, raw: dict):
        self.raw = raw
        self.global_mode = raw.get("mode", "reference_exact")

    # ---- mode resolution ----

    def rule(self, name: str) -> dict:
        """Return a rule's config with the active mode's keys merged in.

        A rule block may contain plain keys plus ``reference_exact`` and
        ``clean`` sub-dicts. The active mode's sub-dict is merged over the
        plain keys. A per-rule ``mode`` key overrides the global mode.

        Three resolved keys are injected for every rule:
          ``_active_mode``   the mode this rule was resolved under
          ``_excel_compat``  whether Excel evaluation quirks apply (see
                             ``excel_compat``); always False in clean mode
                             unless clean is explicitly opted in
          ``_excel_quirks``  the quirk settings themselves, or an EMPTY dict
                             when the gate is closed - so a rule reading a
                             quirk through ``helpers.quirk`` cannot
                             accidentally see a reference-only setting while
                             running in clean mode.
        """
        block = dict(self.raw.get(name, {}))
        mode = block.pop("mode", self.global_mode)
        merged = {k: v for k, v in block.items()
                  if k not in MODES and not k.startswith("_")}
        merged.update({k: v for k, v in block.get(mode, {}).items()
                       if not k.startswith("_")})
        merged["_active_mode"] = mode
        compat = self.excel_compat_enabled(mode)
        merged["_excel_compat"] = compat
        merged["_excel_quirks"] = self.quirks(mode) if compat else {}
        return merged

    def quirks(self, mode: str | None = None) -> dict:
        """Every excel_compat setting, or {} when the gate is closed."""
        if not self.excel_compat_enabled(mode):
            return {}
        return {k: v for k, v in self.excel_compat.items()
                if not k.startswith("_") and k not in ("enabled", "applies_to_modes")}

    def active_mode(self, name: str) -> str:
        return self.raw.get(name, {}).get("mode", self.global_mode)

    # ---- excel_compat gate ----

    @property
    def excel_compat(self) -> dict:
        """The raw excel_compat block, with ``_``-prefixed help keys kept."""
        return self.raw.get("excel_compat", {})

    def excel_compat_enabled(self, mode: str | None = None) -> bool:
        """True only when the flag is on AND the mode opted in.

        This is the single gate that keeps ``clean`` output free of Excel
        quirks: as long as "clean" is absent from ``applies_to_modes`` the
        flag cannot reach clean-mode rules, whatever ``enabled`` says.
        """
        block = self.excel_compat
        if not block.get("enabled", False):
            return False
        return (mode or self.global_mode) in block.get("applies_to_modes", [])

    def excel_quirk(self, name: str, default=None, mode: str | None = None):
        """Read one quirk sub-setting, forced off when the gate is closed."""
        if not self.excel_compat_enabled(mode):
            return default
        return self.excel_compat.get(name, default)

    # ---- plain sections ----

    def section(self, name: str) -> dict:
        return {k: v for k, v in self.raw.get(name, {}).items()
                if not k.startswith("_")}

    @property
    def missing_markers(self) -> set[str]:
        return {str(m).strip().upper() for m in self.raw.get("missing_markers", [])}

    def unmatched(self) -> dict:
        block = self.raw.get("unmatched", {})
        return block.get(self.global_mode, {})


class AppConfig:
    def __init__(self, env_mode: str | None = None):
        self.input = _load("input_columns.json")
        self.master = _load("master_columns.json")
        self.crm = _load("crm_upload_columns.json")
        self.rules = RuleConfig(_load("business_rules.json"))
        self.diagnostics = _load("diagnostics.json")
        self.errors = ErrorCatalog(self.diagnostics.get("errors", {}))
        if env_mode:
            self.set_mode(env_mode)

    @property
    def warning_catalog(self) -> dict:
        return self.diagnostics.get("warnings", {})

    @property
    def mode(self) -> str:
        return self.rules.global_mode

    def set_mode(self, mode: str) -> None:
        assert mode in MODES, mode
        self.rules.global_mode = mode

    # ---- resolved output / performance settings ----

    @property
    def output(self) -> dict:
        return self.rules.section("output")

    @property
    def performance(self) -> dict:
        return self.rules.section("performance")

    @property
    def column_mapping(self) -> dict:
        return self.rules.section("column_mapping")

    def master_field_ids(self) -> list[str]:
        return [c["field_id"] for c in self.master["columns"]]

    def master_headers(self) -> list[str]:
        return [c["header"] for c in self.master["columns"]]

    def crm_headers(self) -> list[str]:
        return [c["header"] for c in self.crm["columns"]]


def load_config(use_env: bool = False) -> AppConfig:
    """Load the config set.

    ``use_env=True`` lets KU_RULE_MODE override business_rules.json "mode" -
    opt-in, so the CLI, the test suite and the regression harness keep reading
    exactly what is in the config file regardless of the developer's shell.
    The API layer opts in (Phase 2 requirement 7).
    """
    env_mode = None
    if use_env:
        from .settings import get_settings
        env_mode = get_settings().rule_mode
    return AppConfig(env_mode)
