"""Property normalisation, unit normalisation and CSV field mapping.

A field mapping is a JSON object::

    {
      "columns": {"global_id": "GUID", "Pset_WallCommon.FireRating": "fire_rating"},
      "normalize_names": true,
      "units": "si"            # "si", "imperial" or null (keep declared units)
    }

``columns`` selects and renames fields. Keys are either element fields (``global_id``, ``ifc_class``, ``name``,
``storey`` …) or ``PropertySet.Property`` references, which are looked up in the element's properties.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bimora.errors import ConfigError
from bimora.ifc.model import Element, ModelData, Quantity
from bimora.interoperability.csv_export import write_csv
from bimora.spatial.units import convert

_TRUE = {"true", "t", ".t.", "yes", "y", "1"}
_FALSE = {"false", "f", ".f.", "no", "n", "0"}
_NUMBER = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
_IMPERIAL_TARGET = {"length": "ft", "area": "ft2", "volume": "ft3"}
_SI_TARGET = {"length": "m", "area": "m2", "volume": "m3"}
MAX_MAPPING_BYTES = 256 * 1024


def normalize_property_name(name: str) -> str:
    """``"Fire Rating"`` / ``"fireRating"`` / ``"FIRE_RATING"`` → ``"fire_rating"``."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name.strip())
    s = re.sub(r"[^0-9A-Za-z]+", "_", s)
    return s.strip("_").lower()


def normalize_value(value: Any) -> Any:
    """Convert textual booleans and numbers to typed values; trim strings; keep everything else."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    low = text.lower()
    if low in _TRUE:
        return True
    if low in _FALSE:
        return False
    if _NUMBER.match(text):
        number = float(text)
        return int(number) if number.is_integer() and "." not in text and "e" not in low else number
    return text


def normalize_quantity(q: Quantity, system: str = "si") -> dict[str, Any]:
    """Quantity expressed in SI (m, m², m³) or imperial (ft, ft², ft³) units, when the declared unit is known."""
    targets = _SI_TARGET if system == "si" else _IMPERIAL_TARGET
    if q.kind in targets and q.si_value is not None:
        base = _SI_TARGET[q.kind]
        return {
            "name": q.name,
            "value": round(convert(q.si_value, base, targets[q.kind]), 6),
            "unit": targets[q.kind],
            "declared_value": q.value,
            "declared_unit": q.unit,
        }
    return {
        "name": q.name,
        "value": q.value,
        "unit": q.unit,
        "declared_value": q.value,
        "declared_unit": q.unit,
    }


def load_mapping(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"{p}: mapping file not found.")
    if p.stat().st_size > MAX_MAPPING_BYTES:
        raise ConfigError(f"{p.name}: mapping file is too large.")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{p.name}: invalid JSON ({exc}).") from exc
    return check_mapping(data)


def check_mapping(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or not isinstance(data.get("columns"), dict) or not data["columns"]:
        raise ConfigError("A mapping needs a non-empty 'columns' object.")
    if not all(isinstance(k, str) and isinstance(v, str) and v for k, v in data["columns"].items()):
        raise ConfigError("'columns' must map source fields to output column names (strings).")
    if data.get("units") not in (None, "si", "imperial"):
        raise ConfigError("'units' must be 'si', 'imperial' or null.")
    unknown = set(data) - {"columns", "normalize_names", "units"}
    if unknown:
        raise ConfigError(f"Unknown mapping keys: {', '.join(sorted(unknown))}.")
    return data


def mapped_rows(
    model: ModelData, mapping: dict[str, Any], include_spaces: bool = True
) -> list[dict[str, Any]]:
    """One row per element with the mapped columns. Missing values are empty, never guessed."""
    mapping = check_mapping(mapping)
    rows = []
    for e in [*model.elements, *(model.spaces if include_spaces else [])]:
        row = {}
        for source, column in mapping["columns"].items():
            row[column] = _field(e, source, mapping.get("units"))
        rows.append(row)
    return rows


def export_mapped_csv(model: ModelData, mapping: dict[str, Any], path: str | Path) -> Path:
    mapping = check_mapping(mapping)
    return write_csv(mapped_rows(model, mapping), list(mapping["columns"].values()), path)


_ELEMENT_FIELDS: dict[str, Callable[[Element], Any]] = {
    "global_id": lambda e: e.global_id,
    "ifc_class": lambda e: e.ifc_class,
    "name": lambda e: e.name,
    "long_name": lambda e: e.long_name,
    "object_type": lambda e: e.object_type,
    "tag": lambda e: e.tag,
    "predefined_type": lambda e: e.predefined_type,
    "type_name": lambda e: e.type_name,
    "storey": lambda e: e.storey_name,
    "materials": lambda e: "; ".join(e.materials),
}


def _field(e: Element, source: str, units: str | None) -> Any:
    if source in _ELEMENT_FIELDS:
        return _ELEMENT_FIELDS[source](e)
    if source.startswith("quantity:"):
        q = e.quantity(source.removeprefix("quantity:"))
        if q is None:
            return None
        return normalize_quantity(q, units)["value"] if units else q.value
    pset, _, prop = source.partition(".")
    if not prop:
        raise ConfigError(
            f"Unknown field '{source}'. Use an element field, 'Pset.Property' or 'quantity:Name'."
        )
    return normalize_value(e.properties.get(pset, {}).get(prop))
