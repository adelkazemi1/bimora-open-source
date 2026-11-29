"""Combined report: inspection summary, spatial summaries and validation results."""

from __future__ import annotations

from collections import Counter
from typing import Any

from bimora import __version__
from bimora.ifc.model import ModelData
from bimora.spatial import analysis
from bimora.validation.engine import ValidationResult

REPORT_FORMAT = "bimora-os.report"


def inspection_summary(model: ModelData) -> dict[str, Any]:
    """Short description of the file: schema, project, units, hierarchy and element counts."""
    return {
        "file": model.file_name,
        "schema": model.schema,
        "declared_schema": model.declared_schema,
        "container": model.container,
        "size_bytes": model.size_bytes,
        "header": model.header,
        "project": model.project,
        "units": model.units,
        "measurement_system": model.measurement_system,
        "counts": {
            "sites": len(model.by_class("IfcSite")),
            "buildings": len(model.buildings),
            "facilities": len(model.facilities),
            "facility_parts": len(model.facility_parts),
            "storeys": len(model.storeys),
            "spaces": len(model.spaces),
            "elements": len(model.elements),
            "openings": model.opening_count,
            "elements_by_class": dict(sorted(Counter(e.ifc_class for e in model.elements).items())),
        },
        "storeys": [
            {
                "name": f["name"],
                "elevation": f["elevation"],
                "elevation_unit": f["elevation_unit"],
                "global_id": f["global_id"],
            }
            for f in analysis.floors(model)
        ],
        "property_sets": sorted({p for e in [*model.elements, *model.spaces] for p in e.properties}),
        "quantity_sets": sorted(
            {q.quantity_set for e in [*model.elements, *model.spaces] for q in e.quantities}
        ),
        "materials": sorted({m for e in model.elements for m in e.materials}),
        "classification_systems": sorted(
            {c.system for e in [*model.elements, *model.spaces] for c in e.classifications if c.system}
        ),
    }


#: Limitations included in every report (``known_limitations``).
KNOWN_LIMITATIONS = [
    "Validation, IDS and completeness results are automated data-quality checks against configurable requirements. "
    "They are not building-code compliance checking, engineering approval, professional design verification or "
    "buildingSMART certification.",
    "Quantities and areas are reported as declared in the file; they are never measured from geometry.",
    "Revision comparison matches elements by GlobalId and compares metadata only; it is not clash detection.",
    "Geometry diagnostics (when included) check geometry data with IfcOpenShell; they are not clash detection or "
    "geometric alignment verification.",
    "The report is generated locally and contains no external resources; nothing is sent to any service.",
]


def build_report(
    model: ModelData,
    validation: ValidationResult,
    area_unit: str = "m2",
    min_severity: str = "info",
    *,
    completeness: Any = None,
    comparison: Any = None,
    ids: Any = None,
    geometry: Any = None,
    statistics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Report document (format ``bimora-os.report`` v1).

    The optional sections (``completeness``, ``comparison``, ``ids``, ``geometry``, ``statistics``) are added only
    when given, so a report without them has the same structure as in v0.1.0. Without ``statistics`` (timings) the
    report contains no timestamps and is reproducible.
    """
    doc: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "format_version": "1",
        "generator": f"bimora-open-source {__version__}",
        "inspection": inspection_summary(model),
        "spatial": {
            "floors": analysis.floors(model),
            "rooms": analysis.room_inventory(model),
            "space_categories": analysis.space_classes(model),
            "areas": analysis.area_summary(model, area_unit),
            "elements": analysis.element_statistics(model),
        },
        "validation": validation.to_dict(min_severity),
    }
    if completeness is not None:
        doc["completeness"] = completeness.to_dict()
    if comparison is not None:
        doc["comparison"] = comparison.to_dict()
    if ids is not None:
        doc["ids"] = ids.to_dict()
    if geometry is not None:
        doc["geometry"] = geometry.to_dict()
    if statistics is not None:
        doc["statistics"] = statistics
    if any(x is not None for x in (completeness, comparison, ids, geometry, statistics)):
        doc["integrity"] = {
            "issues": len(model.integrity),
            "by_kind": dict(sorted(Counter(i.kind for i in model.integrity).items())),
        }
        doc["known_limitations"] = KNOWN_LIMITATIONS
    return doc


def render_text(summary: dict[str, Any]) -> str:
    """Human-readable rendering of :func:`inspection_summary`."""
    c = summary["counts"]
    p = summary["project"]
    lines = [
        f"File:        {summary['file']} ({summary['size_bytes']} bytes)",
        f"Schema:      {summary['schema']}",
        f"Project:     {p.get('name') or '(unnamed)'}",
        f"Units:       {summary['measurement_system']} "
        + ", ".join(
            f"{k.replace('UNIT', '').lower()}={v.get('symbol') or v.get('name')}"
            for k, v in sorted(summary["units"].items())
        ),
        f"Hierarchy:   {c['sites']} site(s), {c['buildings']} building(s), {c['storeys']} storey(s), {c['spaces']} space(s)"
        + (
            f", {c['facilities'] - c['buildings']} other facility(ies), {c['facility_parts']} facility part(s)"
            if c["facilities"] > c["buildings"] or c["facility_parts"]
            else ""
        ),
        f"Elements:    {c['elements']} (+{c['openings']} openings)",
    ]
    for cls, n in c["elements_by_class"].items():
        lines.append(f"  {cls:<28}{n:>6}")
    if summary["storeys"]:
        lines.append("Storeys:")
        for s in summary["storeys"]:
            lines.append(f"  {s['name'] or '(unnamed)':<28}elevation {s['elevation']}")
    return "\n".join(lines)
