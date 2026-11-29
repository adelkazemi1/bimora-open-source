"""Safe opening of IFC models in STEP encoding (``.ifc``) and IFC-ZIP archives (``.ifczip``).

Checks performed before the parser sees the data:

* the path exists and is a regular file (directories, devices and missing paths are refused);
* the size is below a configurable limit (default 256 MB);
* the content is recognised by its bytes, not its extension: a STEP file must start with ``ISO-10303-21;``;
  a ZIP archive is treated as IFC-ZIP and must contain exactly one ``.ifc`` entry, which is read in memory
  (never extracted to disk) under limits on entry count, uncompressed size and compression ratio;
* the declared schema (``FILE_SCHEMA``) is one this release has verified, unless explicitly allowed.
"""

from __future__ import annotations

import io
import os
import re
import zipfile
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

#: Schema identifiers (as declared in FILE_SCHEMA) exercised by the test suite in this release.
VERIFIED_SCHEMAS: frozenset[str] = frozenset({"IFC2X3", "IFC4", "IFC4X3_ADD2"})
DEFAULT_MAX_BYTES = 256 * 1024 * 1024
_HEADER_BYTES = 64 * 1024
_SCHEMA_RE = re.compile(rb"FILE_SCHEMA\s*\(\s*\(\s*'([A-Za-z0-9_]+)'", re.IGNORECASE)
#: IFC-ZIP limits.
MAX_ZIP_ENTRIES = 100
MAX_ZIP_RATIO = 100


@dataclass(frozen=True)
class LoadedModel:
    """An opened IFC model together with facts about its source file."""

    path: Path
    schema: str
    size_bytes: int
    header: dict[str, Any]
    ifc: Any  # ifcopenshell.file
    container: str = "step"  # "step" or "ifczip"
    declared_schema: str | None = None  # FILE_SCHEMA as written, for example IFC4X3_ADD2
    reference_issues: tuple[Any, ...] = ()  # unresolved #id references found in the STEP text


def sniff_schema(path: str | os.PathLike[str], *, max_bytes: int = DEFAULT_MAX_BYTES) -> str:
    """Return the schema identifier declared in the file header (for example ``IFC4``) without parsing the model.

    Works for STEP files and IFC-ZIP archives. Raises :class:`InputError` subclasses when the file is missing,
    too large or not an IFC file.
    """
    p = _check_path(path, max_bytes)
    head = _read_head(p)
    if _is_zip(head):
        data = _ifc_from_zip(p, max_bytes)
        return _schema_from_header(p, data[:_HEADER_BYTES])
    return _schema_from_header(p, head)


def load_model(
    path: str | os.PathLike[str],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allow_untested_schema: bool = False,
    check_references: bool = True,
) -> LoadedModel:
    """Open an IFC file after the safety checks described in the module documentation.

    Args:
        path: Path to a ``.ifc`` file (STEP encoding) or an IFC-ZIP archive containing one ``.ifc`` file.
        max_bytes: Refuse files (and, for IFC-ZIP, the uncompressed model) larger than this many bytes.
        allow_untested_schema: Open schemas other than the verified ones anyway (results are not verified).
        check_references: Scan the STEP text for ``#id`` references that no instance defines (the parser drops
            them silently). Costs one extra pass over the file.

    Raises:
        InputError: missing path, directory, empty file.
        FileTooLargeError: file or uncompressed IFC-ZIP content larger than ``max_bytes``.
        UnsupportedFormatError: not an IFC file (for example ifcXML), or an IFC-ZIP without exactly one model.
        UnsupportedSchemaError: schema not verified in this release and not explicitly allowed.
        ParseError: the archive or the model could not be read.
    """
    p = _check_path(path, max_bytes)
    head = _read_head(p)
    container = "step"
    data: bytes | None = None
    if _is_zip(head):
        container = "ifczip"
        data = _ifc_from_zip(p, max_bytes)
        head = data[:_HEADER_BYTES]
    schema = _schema_from_header(p, head)
    if schema not in VERIFIED_SCHEMAS and not allow_untested_schema:
        raise UnsupportedSchemaError(
            f"{p.name}: schema {schema} has not been verified with this release "
            f"(verified: {', '.join(sorted(VERIFIED_SCHEMAS))}). Use allow_untested_schema / "
            "--allow-untested-schema to open it anyway."
        )
    import ifcopenshell  # imported lazily so that `bimora --help` stays fast

    try:
        ifc = ifcopenshell.open(str(p)) if data is None else ifcopenshell.file.from_string(_decode_step(data))
    except Exception as exc:  # the parser raises several exception types for broken input
        if type(exc).__name__ == "SchemaError":
            raise UnsupportedSchemaError(
                f"{p.name}: schema {schema} is not supported by the installed IfcOpenShell."
            ) from exc
        raise ParseError(f"{p.name}: the IFC file could not be parsed ({type(exc).__name__}).") from exc
    issues: tuple[Any, ...] = ()
    if check_references:
        from bimora.ifc.integrity import unresolved_references

        issues = tuple(unresolved_references(data if data is not None else p.read_bytes()))
    return LoadedModel(
        path=p,
        schema=str(ifc.schema).upper(),
        size_bytes=p.stat().st_size,
        header=_header(ifc),
        ifc=ifc,
        container=container,
        declared_schema=schema,
        reference_issues=issues,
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


def _read_head(p: Path) -> bytes:
    with p.open("rb") as fh:
        return fh.read(_HEADER_BYTES)


def _is_zip(head: bytes) -> bool:
    return head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06")


def _ifc_from_zip(p: Path, max_bytes: int) -> bytes:
    """Bytes of the single ``.ifc`` entry of an IFC-ZIP archive, read in memory under safety limits."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(p.read_bytes()))
    except zipfile.BadZipFile as exc:
        raise ParseError(f"{p.name}: damaged ZIP archive.") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise UnsupportedFormatError(
                f"{p.name}: IFC-ZIP with {len(infos)} entries (limit {MAX_ZIP_ENTRIES})."
            )
        models = [
            i
            for i in infos
            if not i.is_dir()
            and i.filename.lower().endswith(".ifc")
            and not i.filename.startswith("__MACOSX/")
        ]
        if len(models) != 1:
            found = ", ".join(i.filename for i in models[:5]) or "none"
            raise UnsupportedFormatError(
                f"{p.name}: an IFC-ZIP must contain exactly one .ifc file (found: {found})."
            )
        info = models[0]
        if info.file_size > max_bytes:
            raise FileTooLargeError(
                f"{p.name}: the model expands to {info.file_size} bytes (limit {max_bytes} bytes)."
            )
        if (
            info.compress_size
            and info.file_size / info.compress_size > MAX_ZIP_RATIO
            and info.file_size > 1024**2
        ):
            raise ParseError(f"{p.name}: suspicious compression ratio in {info.filename} (refused).")
        try:
            with zf.open(info) as fh:
                data = fh.read(max_bytes + 1)
        except (
            zipfile.BadZipFile,
            RuntimeError,
            NotImplementedError,
        ) as exc:  # encrypted / unsupported method
            raise ParseError(f"{p.name}: {info.filename} could not be read from the archive.") from exc
    if len(data) > max_bytes:
        raise FileTooLargeError(f"{p.name}: the model expands beyond the limit of {max_bytes} bytes.")
    if not data:
        raise InputError(f"{p.name}: the model inside the archive is empty.")
    return data


def _decode_step(data: bytes) -> str:
    """STEP files are 7-bit ASCII with escapes; decode leniently without changing byte values."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _schema_from_header(p: Path, head: bytes) -> str:
    stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"PK"):
        raise UnsupportedFormatError(f"{p.name}: nested ZIP archives are not supported.")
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
