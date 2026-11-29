"""IFC → CSV exports (elements, properties, quantities, spaces).

Text cells that begin with ``=``, ``+``, ``-``, ``@``, tab or carriage return are prefixed with an apostrophe so
spreadsheet applications do not evaluate them as formulas (CSV injection). Numbers are written unchanged.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from bimora.ifc.model import ModelData

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

ELEMENT_FIELDS = [
    "global_id",
    "ifc_class",
    "name",
    "object_type",
    "tag",
    "predefined_type",
    "type_name",
    "storey",
    "container_id",
    "container_relationship",
    "materials",
    "classifications",
]
PROPERTY_FIELDS = ["global_id", "ifc_class", "name", "storey", "property_set", "property", "value"]
QUANTITY_FIELDS = [
    "global_id",
    "ifc_class",
    "name",
    "storey",
    "quantity_set",
    "quantity",
    "value",
    "unit",
    "si_value",
    "kind",
    "source",
]


def safe_cell(value: Any) -> Any:
    """Return a CSV-safe cell value (see module documentation)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = str(value)
    if text.startswith(_FORMULA_START):
        return "'" + text
    return text


def element_rows(model: ModelData, include_spaces: bool = False) -> list[dict[str, Any]]:
    items = [*model.elements, *(model.spaces if include_spaces else [])]
    return [
        {
            "global_id": e.global_id,
            "ifc_class": e.ifc_class,
            "name": e.name,
            "object_type": e.object_type,
            "tag": e.tag,
            "predefined_type": e.predefined_type,
            "type_name": e.type_name,
            "storey": e.storey_name,
            "container_id": e.container_id,
            "container_relationship": e.container_source,
            "materials": "; ".join(e.materials),
            "classifications": "; ".join(
                ":".join(x for x in (c.system, c.identification) if x) for c in e.classifications
            ),
        }
        for e in items
    ]


def property_rows(model: ModelData, include_spaces: bool = True) -> list[dict[str, Any]]:
    rows = []
    for e in [*model.elements, *(model.spaces if include_spaces else [])]:
        for pset, props in sorted(e.properties.items()):
            for prop, value in sorted(props.items()):
                rows.append(
                    {
                        "global_id": e.global_id,
                        "ifc_class": e.ifc_class,
                        "name": e.name,
                        "storey": e.storey_name,
                        "property_set": pset,
                        "property": prop,
                        "value": value,
                    }
                )
    return rows


def quantity_rows(model: ModelData, include_spaces: bool = True) -> list[dict[str, Any]]:
    rows = []
    for e in [*model.elements, *(model.spaces if include_spaces else [])]:
        for q in e.quantities:
            rows.append(
                {
                    "global_id": e.global_id,
                    "ifc_class": e.ifc_class,
                    "name": e.name,
                    "storey": e.storey_name,
                    "quantity_set": q.quantity_set,
                    "quantity": q.name,
                    "value": q.value,
                    "unit": q.unit,
                    "si_value": q.si_value,
                    "kind": q.kind,
                    "source": q.source,
                }
            )
    return rows


def to_csv(rows: Iterable[dict[str, Any]], fields: Sequence[str]) -> str:
    """Render rows as CSV text (comma separated, header row, CSV-injection-safe cells)."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(fields), extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: safe_cell(row.get(k)) for k in fields})
    return buf.getvalue()


def write_csv(rows: Iterable[dict[str, Any]], fields: Sequence[str], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(to_csv(rows, fields), encoding="utf-8", newline="")
    return p


def export_csv(model: ModelData, out_dir: str | Path, prefix: str | None = None) -> dict[str, Path]:
    """Write ``elements``, ``properties`` and ``quantities`` CSV files into ``out_dir``."""
    d = Path(out_dir)
    stem = prefix or Path(model.file_name).stem
    return {
        "elements": write_csv(
            element_rows(model, include_spaces=True), ELEMENT_FIELDS, d / f"{stem}.elements.csv"
        ),
        "properties": write_csv(property_rows(model), PROPERTY_FIELDS, d / f"{stem}.properties.csv"),
        "quantities": write_csv(quantity_rows(model), QUANTITY_FIELDS, d / f"{stem}.quantities.csv"),
    }
