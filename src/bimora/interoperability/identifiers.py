"""Element identifier mapping: IFC GlobalId (22-character base64) ↔ UUID, plus tag / name / STEP id."""

from __future__ import annotations

import re
import uuid
from typing import Any

from bimora.ifc.model import Element, ModelData, SpatialNode

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
_GUID_RE = re.compile(r"^[0-3][0-9A-Za-z_$]{21}$")


def is_ifc_guid(value: str) -> bool:
    """True when ``value`` is a syntactically valid compressed IFC GlobalId."""
    return bool(_GUID_RE.match(value))


def guid_to_uuid(guid: str) -> str:
    """Expand a 22-character IFC GlobalId into a canonical UUID string.

    The encoding packs 128 bits into 22 characters of the IFC alphabet; the first character carries 2 bits.
    """
    if not is_ifc_guid(guid):
        raise ValueError(f"Not an IFC GlobalId: {guid!r}")
    number = 0
    for ch in guid:
        number = number * 64 + _ALPHABET.index(ch)
    return str(uuid.UUID(int=number))


def uuid_to_guid(value: str | uuid.UUID) -> str:
    """Compress a UUID into a 22-character IFC GlobalId."""
    number = (value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))).int
    chars = []
    for _ in range(22):
        number, rest = divmod(number, 64)
        chars.append(_ALPHABET[rest])
    return "".join(reversed(chars))


def identifier_map(model: ModelData) -> list[dict[str, Any]]:
    """Every spatial node, space and element with its identifiers."""
    rows = []
    seen: set[int] = set()
    items: list[SpatialNode | Element] = [*model.spatial, *model.elements]
    for item in items:
        if item.step_id in seen:
            continue
        seen.add(item.step_id)
        gid = item.global_id
        rows.append(
            {
                "global_id": gid,
                "uuid": guid_to_uuid(gid) if gid and is_ifc_guid(gid) else None,
                "step_id": item.step_id,
                "ifc_class": item.ifc_class,
                "name": item.name,
                "tag": getattr(item, "tag", None),
            }
        )
    return rows
