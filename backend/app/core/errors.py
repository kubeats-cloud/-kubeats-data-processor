"""Blocking processing errors (E001-E006).

Every blocking failure carries a stable code from config/diagnostics.json plus
a message rendered from that catalog, so the API layer (Phase 2) and the CLI
report identical text. Rendering never raises: a missing placeholder falls back
to the raw template rather than masking the original problem.
"""
from __future__ import annotations


class ProcessingError(Exception):
    """A blocking error identified by its catalog code (E001-E006)."""

    def __init__(self, code: str, message: str, title: str = "", hint: str = "",
                 context: dict | None = None):
        self.code = code
        self.title = title
        self.hint = hint
        self.context = context or {}
        super().__init__(f"[{code}] {message}" + (f"  Hint: {hint}" if hint else ""))
        self.message = message

    def to_dict(self) -> dict:
        return {"code": self.code, "title": self.title, "message": self.message,
                "hint": self.hint, "context": self.context}


class ErrorCatalog:
    """Renders ProcessingError instances from the diagnostics config."""

    def __init__(self, catalog: dict):
        self.catalog = catalog or {}

    def raise_(self, code: str, **fields):
        raise self.build(code, **fields)

    def build(self, code: str, **fields) -> ProcessingError:
        entry = self.catalog.get(code, {})
        template = entry.get("message", f"{code}: {fields!r}")
        try:
            message = template.format(**fields)
        except (KeyError, IndexError, ValueError):
            # never let a formatting slip hide the real failure
            message = f"{template}  ({fields!r})"
        return ProcessingError(code, message, entry.get("title", ""),
                               entry.get("hint", ""), fields)
