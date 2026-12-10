"""Environment settings (KU_* from .env.example).

Deliberately dependency-free: pydantic-settings is not in requirements, and a
couple of dozen env vars do not justify adding it. Values are read once at
import of the process-wide ``settings`` singleton, and ``Settings.from_env()``
can rebuild them in tests.

Phase 4 added four groups, all defaulting to the safe / local-first value:

* ``KU_DEBUG``                 server internals in responses (OFF)
* ``KU_AUTH_*``                bearer auth for a shared deployment (OFF)
* ``KU_ALLOW_EXTERNAL_LINKS``  + the zip/cell caps, shared by API and CLI
* ``KU_SERVE_FRONTEND``        single-process install serving the built SPA
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_STORAGE = "./storage"
MODES = ("reference_exact", "clean")

#: how thoroughly a written export is re-read before the job is called done
VERIFY_MODES = ("full", "headers", "off")

#: ``<repo>/frontend/dist`` relative to this file, for the single-process install
DEFAULT_FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"

# ---------------------------------------------------------------------------
# Upload-guard defaults.
#
# These are sized against the REAL reference workbook, which is 497 MB on disk
# and declares 4.97 GB uncompressed across 54.2 M cells (its Master and Format
# sheets are formula-filled to Excel's 1,048,576-row limit). The Phase 2
# defaults rejected that file outright - see docs/regression_findings.md
# finding 15 - so every cap now carries real headroom and is tunable.
# ---------------------------------------------------------------------------
DEFAULT_MAX_UNCOMPRESSED_GB = 12     # reference: 4.97 GB
DEFAULT_MAX_CELLS = 250_000_000      # reference: 54.2 M declared cells

# The ratio limit must sit BELOW deflate's own ceiling of ~1027:1 or it can
# never fire - which is what the Phase 2 default of 2000:1 did. Measured
# ratios: the reference workbook 10:1, this engine's own 100k-row Master
# 12.9:1, its CRM upload 12.5:1. 200:1 leaves ~15x headroom over all of them
# and still catches a 1 MB archive that wants to become a gigabyte.
DEFAULT_MAX_COMPRESSION_RATIO = 200


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return list(default)
    return [part.strip() for part in raw.split(",") if part.strip()]


def _choice(name: str, default: str, allowed: tuple[str, ...]) -> str:
    raw = (os.getenv(name) or "").strip().lower()
    return raw if raw in allowed else default


@dataclass
class Settings:
    storage_dir: Path = field(default_factory=lambda: Path(DEFAULT_STORAGE))
    max_upload_mb: int = 600
    job_retention_hours: int = 24
    rule_mode: str | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173"])

    # ---- security
    #: expose server internals (absolute paths, pid) in API responses
    debug: bool = False
    auth_enabled: bool = False
    auth_secret: str = ""

    # ---- upload policy (shared by the API and run_cli.py)
    allow_external_links: bool = False
    max_uncompressed_gb: int = DEFAULT_MAX_UNCOMPRESSED_GB
    max_compression_ratio: int = DEFAULT_MAX_COMPRESSION_RATIO
    max_cells: int = DEFAULT_MAX_CELLS

    # ---- concurrency: how many jobs may run at once
    worker_threads: int = 2
    cleanup_interval_seconds: int = 900
    preview_max_page_size: int = 200
    warnings_max_page_size: int = 500

    # ---- output verification: full | headers | off
    verify_outputs: str = "full"

    # ---- single-process install
    serve_frontend: bool = False
    frontend_dir: Path = field(default_factory=lambda: DEFAULT_FRONTEND_DIR)

    @classmethod
    def from_env(cls) -> "Settings":
        mode = (os.getenv("KU_RULE_MODE") or "").strip() or None
        if mode and mode not in MODES:
            mode = None  # ignore a typo rather than crashing the whole API
        # KU_MAX_CONCURRENT_JOBS is the name the deployment docs use;
        # KU_WORKER_THREADS stays as the Phase 2 spelling.
        concurrency = _int("KU_MAX_CONCURRENT_JOBS", _int("KU_WORKER_THREADS", 2))
        return cls(
            storage_dir=Path(os.getenv("KU_STORAGE_DIR") or DEFAULT_STORAGE),
            max_upload_mb=_int("KU_MAX_UPLOAD_MB", 600),
            job_retention_hours=_int("KU_JOB_RETENTION_HOURS", 24),
            rule_mode=mode,
            api_host=os.getenv("KU_API_HOST") or "127.0.0.1",
            api_port=_int("KU_API_PORT", 8000),
            cors_origins=_list("KU_CORS_ORIGINS", ["http://localhost:5173"]),
            debug=_bool("KU_DEBUG", False),
            auth_enabled=_bool("KU_AUTH_ENABLED", False),
            auth_secret=os.getenv("KU_AUTH_SECRET") or "",
            allow_external_links=_bool("KU_ALLOW_EXTERNAL_LINKS", False),
            max_uncompressed_gb=max(1, _int("KU_MAX_UNCOMPRESSED_GB",
                                            DEFAULT_MAX_UNCOMPRESSED_GB)),
            max_compression_ratio=max(2, _int("KU_MAX_COMPRESSION_RATIO",
                                              DEFAULT_MAX_COMPRESSION_RATIO)),
            max_cells=max(1_000_000, _int("KU_MAX_CELLS", DEFAULT_MAX_CELLS)),
            worker_threads=max(1, concurrency),
            cleanup_interval_seconds=_int("KU_CLEANUP_INTERVAL_SECONDS", 900),
            preview_max_page_size=_int("KU_PREVIEW_MAX_PAGE_SIZE", 200),
            warnings_max_page_size=_int("KU_WARNINGS_MAX_PAGE_SIZE", 500),
            verify_outputs=_choice("KU_VERIFY_OUTPUTS", "full", VERIFY_MODES),
            serve_frontend=_bool("KU_SERVE_FRONTEND", False),
            frontend_dir=Path(os.getenv("KU_FRONTEND_DIR")
                              or DEFAULT_FRONTEND_DIR),
        )

    # ---- derived

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_uncompressed_bytes(self) -> int:
        return self.max_uncompressed_gb * 1024 * 1024 * 1024

    @property
    def jobs_dir(self) -> Path:
        return self.storage_dir / "temporary"

    @property
    def exports_dir(self) -> Path:
        return self.storage_dir / "exports"

    def job_dir(self, job_id: str) -> Path:
        """Isolated directory for one job. Caller must pass a validated id."""
        return self.jobs_dir / f"job_{job_id}"

    def public_dict(self) -> dict:
        """Safe-to-expose settings.

        Never the auth secret, and never ``storage_dir``: it is an absolute
        server path that embeds the operator's OS username on a workstation
        install (regression finding 13). It returns only under ``KU_DEBUG``.
        """
        out = {"max_upload_mb": self.max_upload_mb,
               "job_retention_hours": self.job_retention_hours,
               "rule_mode": self.rule_mode,
               "cors_origins": list(self.cors_origins),
               "auth_enabled": self.auth_enabled,
               "auth_configured": bool(self.auth_secret),
               "allow_external_links": self.allow_external_links,
               "verify_outputs": self.verify_outputs,
               "serve_frontend": self.serve_frontend,
               "debug": self.debug,
               "max_concurrent_jobs": self.worker_threads,
               "worker_threads": self.worker_threads}
        if self.debug:
            out["storage_dir"] = str(self.storage_dir)
            out["frontend_dir"] = str(self.frontend_dir)
        return out


settings = Settings.from_env()


def get_settings() -> Settings:
    """FastAPI dependency; overridable in tests."""
    return settings
