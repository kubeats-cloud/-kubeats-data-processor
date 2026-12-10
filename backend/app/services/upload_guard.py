"""Workbook acceptance checks, shared by the API and the CLI.

An .xlsx is a zip container, so anything accepted here gets handed to
openpyxl, which happily parses hostile archives. Every rejection below is an
**E001** (invalid or unreadable workbook) carrying a specific ``detail``:

  * size          - streamed to disk and aborted past KU_MAX_UPLOAD_MB; the
                    declared Content-Length is never trusted (API only)
  * signature     - must start with the zip local-header magic PK\\x03\\x04
  * structure     - must be a readable zip holding [Content_Types].xml and
                    xl/workbook.xml, with no corrupt entries
  * macros        - xl/vbaProject.bin, a macro-enabled content type, or an
                    .xlsm/.xlsb/.xltm name
  * external refs - xl/externalLinks/**, oleObject and ddeLink relationships,
                    which can pull data from other files on the operator's
                    machine when the workbook is opened
                    (KU_ALLOW_EXTERNAL_LINKS to permit, default off)
  * zip bomb      - declared uncompressed total above KU_MAX_UNCOMPRESSED_GB,
                    or a decompression ratio above KU_MAX_COMPRESSION_RATIO,
                    checked per entry as well as over the whole archive. The
                    limit has to stay under DEFLATE's own ~1032:1 ceiling to
                    mean anything at all
  * cell count    - the sum of the sheets' DECLARED dimensions above
                    KU_MAX_CELLS, so a workbook that would expand into
                    billions of cells is refused before openpyxl opens it

Nothing here parses cell data; it is a gate in front of the engine.

**One policy, two callers.** Phase 2 applied these checks in the API only,
so an operator could get a file through ``run_cli.py`` that the UI rejected
(and vice versa - the Phase 2 caps were tight enough to reject the real
reference workbook). :class:`UploadPolicy` is now built from the same KU_*
settings in both paths; see docs/regression_findings.md finding 15.
"""
from __future__ import annotations

import os
import re
import zipfile
from dataclasses import dataclass

ZIP_MAGIC = b"PK\x03\x04"
EMPTY_ZIP_MAGIC = b"PK\x05\x06"

REQUIRED_ENTRIES = ("[Content_Types].xml",)
WORKBOOK_ENTRIES = ("xl/workbook.xml", "xl/workbook.bin")

MACRO_ENTRIES = ("xl/vbaProject.bin",)
#: Any macro-enabled part declaration, matched case-insensitively against the
#: whole of [Content_Types].xml. The real declarations are
#: ``application/vnd.ms-excel.sheet.macroEnabled.main+xml`` (.xlsm),
#: ``...template.macroEnabled...`` (.xltm),
#: ``...sheet.binary.macroEnabled...`` (.xlsb) and
#: ``...addin.macroEnabled...`` (.xlam). The Phase 2 markers were spelled
#: "spreadsheetml.sheet.macroEnabled", which no real workbook contains, so
#: this check could never fire - regression finding 15. The extension check in
#: ``check_filename`` caught the common cases regardless; this one matters for
#: a macro-enabled workbook renamed to .xlsx.
MACRO_CONTENT_TYPE_MARKER = b"macroenabled"
MACRO_SUFFIXES = (".xlsm", ".xlsb", ".xltm", ".xls")

EXTERNAL_PREFIXES = ("xl/externalLinks/",)
EXTERNAL_RELS = (b"/externalLink", b"oleObject", b"ddeLink")

ACCEPTED_SUFFIXES = (".xlsx", ".xltx")

_SHEET_XML_RE = re.compile(r"^xl/worksheets/sheet[^/]*\.xml$")
_DIMENSION_RE = re.compile(rb"<dimension\s+ref=\"([^\"]{1,64})\"")
_REF_RE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d{1,7})(?::\$?([A-Z]{1,3})\$?(\d{1,7}))?$")

#: how much of a sheet's XML to read when hunting for its <dimension> element;
#: Excel and openpyxl both emit it inside the first few hundred bytes
_DIMENSION_PROBE_BYTES = 4096

#: an entry small enough that its ratio is meaningless (headers, _rels stubs)
_RATIO_FLOOR_BYTES = 64 * 1024

#: DEFLATE cannot do much better than 1032:1 on any single stream (1027:1
#: measured on 8 MB of a repeated byte). A configured ratio limit at or above
#: this can never fire - which is exactly what the Phase 2 default of 2000:1
#: did, leaving the guard as dead code (regression finding 15).
DEFLATE_CEILING_RATIO = 1032


class UploadRejected(Exception):
    """Internal signal; the caller turns it into E001."""

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class UploadPolicy:
    """The structural limits applied to every workbook, whatever the entry point.

    ``max_upload_bytes`` is enforced on the *stream* and therefore only by the
    API; a CLI input is already a file on the operator's own disk.

    The defaults mirror ``core.settings``, which carries the measurement
    behind each number. A ``max_compression_ratio`` at or above
    :data:`DEFLATE_CEILING_RATIO` disables that guard in practice; see
    :attr:`ratio_guard_can_fire`.
    """
    allow_external_links: bool = False
    max_uncompressed_bytes: int = 12 * 1024 * 1024 * 1024
    max_compression_ratio: int = 200
    max_cells: int = 250_000_000

    @property
    def ratio_guard_can_fire(self) -> bool:
        """False when the configured ratio exceeds what DEFLATE can produce."""
        return self.max_compression_ratio < DEFLATE_CEILING_RATIO

    @classmethod
    def from_settings(cls, settings) -> "UploadPolicy":
        return cls(allow_external_links=settings.allow_external_links,
                   max_uncompressed_bytes=settings.max_uncompressed_bytes,
                   max_compression_ratio=settings.max_compression_ratio,
                   max_cells=settings.max_cells)


#: used when a caller has no Settings to hand (tests, ad-hoc tooling)
DEFAULT_POLICY = UploadPolicy()


# --------------------------------------------------------------- streaming


def save_streaming(source, dest_path: str, max_bytes: int,
                   chunk_size: int = 1024 * 1024) -> int:
    """Copy an upload stream to ``dest_path``, aborting past ``max_bytes``.

    The partial file is removed on rejection, so an oversize upload never
    leaves a half-written workbook in the job directory. Returns the byte
    count written.
    """
    written = 0
    try:
        with open(dest_path, "wb") as out:
            while True:
                chunk = source.read(chunk_size)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise UploadRejected(
                        f"file exceeds the {max_bytes // (1024 * 1024)} MB upload "
                        f"limit (KU_MAX_UPLOAD_MB)")
                out.write(chunk)
    except UploadRejected:
        _unlink(dest_path)
        raise
    except OSError as exc:
        _unlink(dest_path)
        raise UploadRejected(f"could not store the upload: {exc}") from exc
    if written == 0:
        _unlink(dest_path)
        raise UploadRejected("file is empty")
    return written


def _unlink(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


# ---------------------------------------------------------------- checking


def check_filename(filename: str | None) -> None:
    """Reject by extension before anything is read."""
    name = (filename or "").strip()
    if not name:
        raise UploadRejected("no filename was supplied")
    lower = name.lower()
    for suffix in MACRO_SUFFIXES:
        if lower.endswith(suffix):
            kind = "legacy binary .xls" if suffix == ".xls" else f"macro-enabled {suffix}"
            raise UploadRejected(
                f"{kind} files are not accepted; save as .xlsx "
                f"(Excel 2007 or later, macro-free)")
    if not lower.endswith(ACCEPTED_SUFFIXES):
        raise UploadRejected(
            f"{name!r} is not an .xlsx workbook (extension not recognised)")


def check_signature(path: str) -> None:
    with open(path, "rb") as fh:
        head = fh.read(4)
    if head == EMPTY_ZIP_MAGIC:
        raise UploadRejected("the file is an empty zip container")
    if head != ZIP_MAGIC:
        raise UploadRejected(
            f"file does not start with the .xlsx (zip) signature; "
            f"found {head.hex() or '<empty>'}")


def check_structure(path: str, policy: UploadPolicy | None = None) -> dict:
    """Validate the zip container and its contents. Returns a short summary."""
    policy = policy or DEFAULT_POLICY
    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise UploadRejected(f"corrupt entry in the workbook archive: {bad}")
            names = zf.namelist()
            _check_entries(names, policy)
            _check_bomb(zf, policy)
            _check_macro_content_type(zf, names)
            _check_external_rels(zf, names, policy)
            cells = _check_cells(zf, names, policy)
            return {"entries": len(names),
                    "uncompressed_bytes": sum(i.file_size for i in zf.infolist()),
                    "declared_cells": cells}
    except UploadRejected:
        raise
    except zipfile.BadZipFile as exc:
        raise UploadRejected(f"not a readable .xlsx archive: {exc}") from exc
    except OSError as exc:
        raise UploadRejected(f"could not read the workbook: {exc}") from exc


def _check_entries(names: list[str], policy: UploadPolicy) -> None:
    for required in REQUIRED_ENTRIES:
        if required not in names:
            raise UploadRejected(
                f"missing {required} - the file is a zip but not an Office document")
    if not any(entry in names for entry in WORKBOOK_ENTRIES):
        raise UploadRejected(
            "missing xl/workbook.xml - the file is not an Excel workbook")

    for name in names:
        if name.startswith(MACRO_ENTRIES):
            raise UploadRejected(
                f"workbook contains macros ({name}); upload a macro-free .xlsx")
        if name.startswith(EXTERNAL_PREFIXES) and not policy.allow_external_links:
            raise UploadRejected(
                f"workbook contains external links ({name}); break the links and "
                f"re-save so every value is local to the file, or set "
                f"KU_ALLOW_EXTERNAL_LINKS=true if this source is trusted")
        # defensive: a zip entry must not escape the extraction root
        if name.startswith("/") or ".." in name.replace("\\", "/").split("/"):
            raise UploadRejected(f"unsafe entry path in the archive: {name!r}")


def _check_bomb(zf: zipfile.ZipFile, policy: UploadPolicy) -> None:
    """Decompression-ratio and absolute-expansion guards.

    Checked per entry as well as over the archive, because a single crafted
    sheet can hide behind a thousand ordinary ones in the aggregate ratio.
    Entries below ``_RATIO_FLOOR_BYTES`` are exempt from the ratio check:
    tiny XML stubs compress arbitrarily well and say nothing about intent.
    """
    total_uncompressed = 0
    total_compressed = 0
    for info in zf.infolist():
        total_uncompressed += info.file_size
        total_compressed += info.compress_size
        if (info.file_size >= _RATIO_FLOOR_BYTES and info.compress_size > 0):
            ratio = info.file_size / info.compress_size
            if ratio > policy.max_compression_ratio:
                raise UploadRejected(
                    f"archive entry {info.filename!r} expands {ratio:.0f}:1, above "
                    f"the {policy.max_compression_ratio}:1 limit "
                    f"(KU_MAX_COMPRESSION_RATIO); the file looks crafted rather "
                    f"than saved by Excel")

    if total_uncompressed > policy.max_uncompressed_bytes:
        limit_gb = policy.max_uncompressed_bytes / (1024 ** 3)
        raise UploadRejected(
            f"workbook declares {total_uncompressed / (1024 ** 3):.1f} GB "
            f"uncompressed, above the {limit_gb:.0f} GB limit "
            f"(KU_MAX_UNCOMPRESSED_GB)")
    if total_compressed > 0:
        ratio = total_uncompressed / total_compressed
        if ratio > policy.max_compression_ratio:
            raise UploadRejected(
                f"implausible compression ratio ({ratio:.0f}:1, limit "
                f"{policy.max_compression_ratio}:1); the archive looks crafted "
                f"rather than saved by Excel (KU_MAX_COMPRESSION_RATIO)")


def _check_macro_content_type(zf: zipfile.ZipFile, names: list[str]) -> None:
    if "[Content_Types].xml" not in names:
        return
    try:
        blob = zf.read("[Content_Types].xml")
    except (KeyError, OSError, zipfile.BadZipFile):
        return
    if MACRO_CONTENT_TYPE_MARKER in blob.lower():
        raise UploadRejected(
            "workbook declares a macro-enabled content type; upload a "
            "macro-free .xlsx")


def _check_external_rels(zf: zipfile.ZipFile, names: list[str],
                         policy: UploadPolicy) -> None:
    if policy.allow_external_links:
        return
    for name in names:
        if not name.endswith(".rels"):
            continue
        try:
            blob = zf.read(name)
        except (KeyError, OSError, zipfile.BadZipFile):
            continue
        for marker in EXTERNAL_RELS:
            if marker in blob:
                raise UploadRejected(
                    f"workbook references external data ({marker.decode()} in "
                    f"{name}); break the links and re-save, or set "
                    f"KU_ALLOW_EXTERNAL_LINKS=true if this source is trusted")


# ------------------------------------------------------------- cell budget


def _column_number(letters: str) -> int:
    """'A' -> 1, 'AJ' -> 36, 'XFD' -> 16384."""
    total = 0
    for char in letters:
        total = total * 26 + (ord(char) - 64)
    return total


def cells_in_ref(ref: str) -> int:
    """Cell count of a ``<dimension ref=...>`` value, or 0 when unparseable."""
    match = _REF_RE.match((ref or "").strip().upper())
    if not match:
        return 0
    col1, row1, col2, row2 = match.groups()
    if col2 is None:                       # a single cell, e.g. "A1"
        return 1
    cols = abs(_column_number(col2) - _column_number(col1)) + 1
    rows = abs(int(row2) - int(row1)) + 1
    return cols * rows


def declared_cells(zf: zipfile.ZipFile, names: list[str]) -> int:
    """Sum the sheets' declared dimensions without parsing any cell.

    Reads only the head of each sheet part, where Excel writes
    ``<dimension ref="A1:AJ1048576"/>``. A sheet with no dimension element
    contributes 0 - the row/cell caps downstream still apply.
    """
    total = 0
    for name in names:
        if not _SHEET_XML_RE.match(name):
            continue
        try:
            with zf.open(name) as part:
                head = part.read(_DIMENSION_PROBE_BYTES)
        except (KeyError, OSError, zipfile.BadZipFile):
            continue
        found = _DIMENSION_RE.search(head)
        if found:
            total += cells_in_ref(found.group(1).decode("ascii", "ignore"))
    return total


def _check_cells(zf: zipfile.ZipFile, names: list[str],
                 policy: UploadPolicy) -> int:
    total = declared_cells(zf, names)
    if total > policy.max_cells:
        raise UploadRejected(
            f"workbook declares {total:,} cells across its sheets, above the "
            f"{policy.max_cells:,} limit (KU_MAX_CELLS); split the file or "
            f"delete the unused formula-filled rows")
    return total


# ----------------------------------------------------------------- facade


def validate_saved_upload(path: str, filename: str | None,
                          policy: UploadPolicy | None = None) -> dict:
    """Run every structural check on a workbook already on disk."""
    check_filename(filename)
    check_signature(path)
    return check_structure(path, policy)


def validate_local_file(path: str, policy: UploadPolicy | None = None) -> dict:
    """The CLI entry point: same checks, keyed off the real filename.

    Identical to :func:`validate_saved_upload` except that the name checked is
    the one on disk, so the API and the CLI cannot disagree about a file.
    """
    if not os.path.isfile(path):
        raise UploadRejected("file does not exist")
    return validate_saved_upload(path, os.path.basename(path), policy)
