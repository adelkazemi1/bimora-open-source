"""Safe opening of IFC (STEP Physical File) models.

Checks performed before the parser sees the file:

* the path exists and is a regular file (directories, devices and missing paths are refused);
* the size is below a configurable limit (default 256 MB);
* the content starts with the STEP header ``ISO-10303-21;`` (the extension alone is not trusted);
* the declared schema (``FILE_SCHEMA``) is one this release has verified, unless explicitly allowed.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bimora.errors import (
    FileTooLargeError,
    InputError,
    ParseError,
    UnsupportedFormatError,
    UnsupportedSchemaError,
)

#: Schemas exercised by the test suite in this release.
VERIFIED_SCHEMAS: frozenset[str] = frozenset({"IFC2X3", "IFC4"})
DEFAULT_MAX_BYTES = 256 * 1024 * 1024
_HEADER_BYTES = 64 * 1024
_SCHEMA_RE = re.compile(rb"FILE_SCHEMA\s*\(\s*\(\s*'([A-Za-z0-9_]+)'", re.IGNORECASE)


@dataclass(frozen=True)
class LoadedModel:
    """An opened IFC model together with facts about its source file."""

    path: Path
    schema: str
    size_bytes: int
    header: dict[str, Any]
    ifc: Any  # ifcopenshell.file


def sniff_schema(path: str | os.PathLike[str], *, max_bytes: int = DEFAULT_MAX_BYTES) -> str:
    """Return the schema identifier declared in the file header (for example ``IFC4``) without parsing the model.

    Raises :class:`InputError` subclasses when the file is missing, too large or not a STEP/IFC file.
    """
    p = _check_path(path, max_bytes)
    with p.open("rb") as fh:
        head = fh.read(_HEADER_BYTES)
    return _schema_from_header(p, head)


def load_model(
    path: str | os.PathLike[str],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allow_untested_schema: bool = False,
) -> LoadedModel:
    """Open an IFC file after the safety checks described in the module documentation.

    Args:
        path: Path to a ``.ifc`` file (STEP Physical File encoding).
        max_bytes: Refuse files larger than this many bytes.
        allow_untested_schema: Open schemas other than IFC2X3 / IFC4 anyway (results are not verified).

    Raises:
        InputError: missing path, directory, empty file.
        FileTooLargeError: file larger than ``max_bytes``.
        UnsupportedFormatError: not a STEP-encoded IFC file (for example IFC-ZIP or ifcXML).
        UnsupportedSchemaError: schema not verified in this release and not explicitly allowed.
        ParseError: the parser could not read the file.
    """
    p = _check_path(path, max_bytes)
    with p.open("rb") as fh:
        head = fh.read(_HEADER_BYTES)
    schema = _schema_from_header(p, head)
    if schema not in VERIFIED_SCHEMAS and not allow_untested_schema:
        raise UnsupportedSchemaError(
            f"{p.name}: schema {schema} has not been verified with this release "
            f"(verified: {', '.join(sorted(VERIFIED_SCHEMAS))}). Use allow_untested_schema / "
            "--allow-untested-schema to open it anyway."
        )
    import ifcopenshell  # imported lazily so that `bimora --help` stays fast

    try:
        ifc = ifcopenshell.open(str(p))
    except Exception as exc:  # the parser raises several exception types for broken input
        raise ParseError(f"{p.name}: the IFC file could not be parsed ({type(exc).__name__}).") from exc
    return LoadedModel(
        path=p, schema=str(ifc.schema).upper(), size_bytes=p.stat().st_size, header=_header(ifc), ifc=ifc
    )


def _check_path(path: str | os.PathLike[str], max_bytes: int) -> Path:
    p = Path(path)
    if not p.exists():
        raise InputError(f"{p}: file not found.")
    if not p.is_file():
        raise InputError(f"{p}: not a regular file.")
    size = p.stat().st_size
    if size == 0:
        raise InputError(f"{p.name}: the file is empty.")
    if size > max_bytes:
        raise FileTooLargeError(f"{p.name}: {size} bytes exceeds the limit of {max_bytes} bytes.")
    return p


def _schema_from_header(p: Path, head: bytes) -> str:
    stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"PK"):
        raise UnsupportedFormatError(
            f"{p.name}: looks like a ZIP archive (IFC-ZIP is not supported in this release)."
        )
    if stripped.startswith(b"<"):
        raise UnsupportedFormatError(f"{p.name}: looks like XML (ifcXML is not supported in this release).")
    if not stripped.upper().startswith(b"ISO-10303-21;"):
        raise UnsupportedFormatError(f"{p.name}: not an IFC STEP file (missing the ISO-10303-21 header).")
    m = _SCHEMA_RE.search(head)
    if not m:
        raise ParseError(f"{p.name}: no FILE_SCHEMA declaration found in the header.")
    return m.group(1).decode("ascii").upper()


def _header(ifc: Any) -> dict[str, Any]:
    """Header fields (FILE_DESCRIPTION / FILE_NAME) as plain Python values."""
    out: dict[str, Any] = {}
    try:
        fn = ifc.header.file_name
        out = {
            "name": fn.name or None,
            "time_stamp": fn.time_stamp or None,
            "author": [a for a in (fn.author or ()) if a],
            "organization": [o for o in (fn.organization or ()) if o],
            "preprocessor_version": fn.preprocessor_version or None,
            "originating_system": fn.originating_system or None,
            "authorization": fn.authorization or None,
        }
        fd = ifc.header.file_description
        out["description"] = [d for d in (fd.description or ()) if d]
        out["implementation_level"] = fd.implementation_level or None
    except Exception:  # header access differs slightly between parser versions
        return out
    return out
