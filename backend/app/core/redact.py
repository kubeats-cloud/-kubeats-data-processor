"""Response redaction: no server internals, no operator identity, no PII.

Three concerns, one module:

* **Paths.** The engine works in absolute paths; a browser must never see one.
  On a workstation install an absolute path embeds the operator's OS username
  (``C:/Users/jsmith/...``), so a leaked path is also a leaked identity.
  :func:`basename` and :func:`job_relative` shape the few paths a client
  legitimately needs; :func:`scrub` is the safety net that rewrites any
  absolute path still embedded in a rendered error message or context.
* **The operator's account name.** Scrubbed independently of paths, because it
  can also arrive through ``%USERNAME%`` expansion in an OS error string.
* **Students.** Nothing here handles student rows: the engine never puts a
  name, email or mobile into a warning, a stat or a log line, and
  ``tests/test_security_redaction.py`` holds that line. Preview and download
  responses DO carry student data - that is the operator reading their own
  upload back, not a leak.

Scrubbing happens at the API boundary only. The CLI prints full paths on
purpose: it runs on the operator's own machine, against files they named.

A deliberate limitation: :data:`_PATH_RE` stops at whitespace, so an absolute
path containing a space is reduced to its last space-free segment rather than
to a clean basename. That still removes every directory component, which is
what matters here; the exact display names come from :func:`basename` at the
shaping sites, not from the net.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# A path run ends at whitespace or at any character that normally closes a
# quoted/parenthesised phrase, so a path embedded in prose does not swallow the
# sentence around it.
_TAIL = r"[^\s'\"<>,;)\]}|]*"

_PATH_RE = re.compile(
    # C:\dir\file or C:/dir/file. The lookbehind keeps a URL scheme out of it:
    # without it, the "p:/" inside "http://host" reads as a drive-rooted path.
    r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]" + _TAIL +
    # \\server\share\file
    r"|\\\\[^\\/\s'\"]+[\\/]" + _TAIL +
    # /dir/file - only when it starts a token and has at least two segments, so
    # a relative "output/Master.xlsx" and prose like "1/2" are left alone. "/"
    # is in the lookbehind as well, so the "//host/path" of a URL is not taken
    # for a path; the cost is that a POSIX-style //server/share is not
    # recognised either, and nothing in this app produces one.
    r"|(?<![\w.~$/-])/(?:[\w.~$@+%-]+/)+[\w.~$@+%-]*"
)


def _os_user() -> str:
    """The account the server runs as, or "" when it cannot be determined."""
    for key in ("USERNAME", "USER", "LOGNAME"):
        value = (os.environ.get(key) or "").strip()
        if value:
            return value
    try:                                    # last resort: the home dir's name
        return Path.home().name
    except (RuntimeError, OSError):
        return ""


def basename(path: str | os.PathLike | None) -> str:
    """The display name of a path: its last segment, separators normalised."""
    if path is None:
        return ""
    text = str(path).replace("\\", "/").rstrip("/")
    return text.rsplit("/", 1)[-1] if "/" in text else text


def job_relative(path: str | os.PathLike | None,
                 job_dir: str | os.PathLike | None) -> str:
    """``path`` expressed relative to its job directory, else its basename.

    This is how a client tells two generated files apart
    (``output/Master_Working_File.xlsx``) without learning where on the server
    the job lives. Anything resolving outside the job directory degrades to a
    basename rather than exposing ``..`` hops.
    """
    if path is None:
        return ""
    if not job_dir:
        return basename(path)
    try:
        rel = os.path.relpath(os.path.realpath(str(path)),
                              os.path.realpath(str(job_dir)))
    except (ValueError, OSError):           # different drive, or no job dir
        return basename(path)
    if rel.startswith(".."):
        return basename(path)
    return rel.replace("\\", "/")


def scrub_text(text: str) -> str:
    """Replace every absolute path and the OS username inside one string."""
    if not text:
        return text
    scrubbed = _PATH_RE.sub(lambda m: basename(m.group(0)) or "<path>", text)
    user = _os_user()
    # A 1-2 character username would match far too much ordinary prose; such an
    # account name is also not identifying enough to be worth the damage.
    if user and len(user) >= 3:
        scrubbed = re.sub(re.escape(user), "<user>", scrubbed,
                          flags=re.IGNORECASE)
    return scrubbed


def scrub(value):
    """Recursively scrub strings in a JSON-shaped structure.

    Dict KEYS are scrubbed too: an error context can be keyed by a path.
    """
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, dict):
        return {(scrub_text(k) if isinstance(k, str) else k): scrub(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    return value


def looks_absolute(text: str) -> bool:
    """True when ``text`` contains an absolute path. Used by the tests."""
    return bool(_PATH_RE.search(text or ""))


def os_user() -> str:
    """Exposed so a test can assert the username is absent from a response."""
    return _os_user()
