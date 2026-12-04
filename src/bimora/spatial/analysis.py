"""Spatial summaries built only from what the model declares.

* Areas are taken from declared quantities (``IfcElementQuantity``); nothing is measured from geometry.
* Totals are labelled ``"calculated": "sum of declared quantities"`` so that derived numbers are never confused
  with declared ones. Spaces without a declared area are listed, not estimated.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from bimora.ifc.model import Element, ModelData, SpatialNode
from bimora.spatial.units import convert

AREA_QUANTITIES = ("NetFloorArea", "GrossFloorArea")


def hierarchy(model: ModelData) -> dict[str, Any]:
    """Nested Project → Site → Building → Storey → Space tree with element counts per storey."""
    by_id: dict[str, SpatialNode] = {n.global_id: n for n in model.spatial if n.global_id}
    per_container = Counter(e.storey_id for e in model.elements if e.storey_id)

    def node(n: SpatialNode, depth: int) -> dict[str, Any]:
        children = [by_id[c] for c in n.children if c in by_id] if depth < 32 else []
        out: dict[str, Any] = {"global_id": n.global_id, "ifc_class": n.ifc_class, "name": n.name}
        if n.long_name:
            out["long_name"] = n.long_name
        if n.ifc_class == "IfcBuildingStorey":
            out["elevation"] = n.elevation
            out["element_count"] = per_container.get(n.global_id or "", 0)
        if children:
            out["children"] = [node(c, depth + 1) for c in children]
        return out

    roots = [n for n in model.spatial if n.parent_id is None or n.parent_id not in by_id]
    roots.sort(key=lambda n: (n.ifc_class != "IfcProject", n.step_id))
    return {"roots": [node(r, 0) for r in roots], "length_unit": _unit(model, "LENGTHUNIT")}


def floors(model: ModelData) -> list[dict[str, Any]]:
    """Storeys ordered by declared elevation (storeys without an elevation come last)."""
    spaces_per = Counter(s.storey_id for s in model.spaces)
    elements_per = Counter(e.storey_id for e in model.elements)
    rows = [
        {
            "global_id": s.global_id,
            "name": s.name,
            "elevation": s.elevation,
            "elevation_unit": _unit(model, "LENGTHUNIT"),
            "building_id": s.parent_id,
            "space_count": spaces_per.get(s.global_id, 0),
            "element_count": elements_per.get(s.global_id, 0),
        }
        for s in model.storeys
    ]
    rows.sort(
        key=lambda r: (
            r["elevation"] is None,
            r["elevation"] if r["elevation"] is not None else 0.0,
            r["name"] or "",
        )
    )
    return rows


def room_inventory(model: ModelData) -> list[dict[str, Any]]:
    """One row per space with its declared floor areas (value, unit and SI value in m²)."""
    rows = []
    for sp in model.spaces:
        row: dict[str, Any] = {
            "global_id": sp.global_id,
            "number": sp.name,
            "name": sp.long_name,
            "storey": sp.storey_name,
            "storey_id": sp.storey_id,
            "category": space_category(sp),
        }
        for qname in AREA_QUANTITIES:
            q = sp.quantity(qname)
            row[qname] = (
                {"value": q.value, "unit": q.unit, "m2": q.si_value, "source": q.source} if q else None
            )
        rows.append(row)
    return rows


def space_category(sp: Element) -> str:
    """Classification code if present, else ObjectType, else the predefined type, else ``unclassified``."""
    for c in sp.classifications:
        if c.identification:
            return f"{c.system or 'classification'}:{c.identification}"
    return sp.object_type or sp.predefined_type or "unclassified"


def space_classes(model: ModelData) -> dict[str, list[str]]:
    """Spaces grouped by :func:`space_category` (values are space numbers / names)."""
    groups: dict[str, list[str]] = defaultdict(list)
    for sp in model.spaces:
        groups[space_category(sp)].append(sp.name or sp.long_name or sp.global_id or f"#{sp.step_id}")
    return dict(sorted(groups.items()))


def area_summary(model: ModelData, unit: str = "m2") -> dict[str, Any]:
    """Totals of declared space areas per storey and overall, converted to ``unit`` (m2 or ft2)."""
    per_storey: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    totals = dict.fromkeys(AREA_QUANTITIES, 0.0)
    for sp in model.spaces:
        key = sp.storey_name or "(no storey)"
        bucket = per_storey.setdefault(key, dict.fromkeys(AREA_QUANTITIES, 0.0) | {"space_count": 0})
        bucket["space_count"] += 1
        found = False
        for qname in AREA_QUANTITIES:
            q = sp.quantity(qname)
            if q is not None and q.si_value is not None and q.si_value >= 0:
                value = convert(q.si_value, "m2", unit)
                bucket[qname] += value
                totals[qname] += value
                found = True
        if not found:
            missing.append(sp.global_id or f"#{sp.step_id}")
    return {
        "unit": unit,
        "calculated": "sum of declared quantities",
        "per_storey": {
            k: {q: (round(v, 4) if isinstance(v, float) else v) for q, v in d.items()}
            for k, d in per_storey.items()
        },
        "total": {q: round(v, 4) for q, v in totals.items()},
        "spaces_without_declared_area": missing,
    }


def element_statistics(model: ModelData) -> dict[str, Any]:
    """Counts by IFC class, by storey and by class within storey."""
    by_class = Counter(e.ifc_class for e in model.elements)
    by_storey = Counter(e.storey_name or "(no storey)" for e in model.elements)
    matrix: dict[str, Counter[str]] = defaultdict(Counter)
    for e in model.elements:
        matrix[e.storey_name or "(no storey)"][e.ifc_class] += 1
    return {
        "total": len(model.elements),
        "by_class": dict(sorted(by_class.items())),
        "by_storey": dict(sorted(by_storey.items())),
        "by_storey_and_class": {k: dict(sorted(v.items())) for k, v in sorted(matrix.items())},
        "by_container": dict(
            sorted(Counter(e.container_name or "(not contained)" for e in model.elements).items())
        ),
        "spaces": len(model.spaces),
        "openings": model.opening_count,
    }


def group_elements(model: ModelData, by: str = "ifc_class") -> dict[str, list[str]]:
    """Element GlobalIds grouped by ``ifc_class``, ``storey``, ``type`` or ``material``."""
    groups: dict[str, list[str]] = defaultdict(list)
    for e in model.elements:
        ident = e.global_id or f"#{e.step_id}"
        if by == "ifc_class":
            groups[e.ifc_class].append(ident)
        elif by == "storey":
            groups[e.storey_name or "(no storey)"].append(ident)
        elif by == "type":
            groups[e.type_name or "(no type)"].append(ident)
        elif by == "material":
            for mat in e.materials or ["(no material)"]:
                groups[mat].append(ident)
        else:
            raise ValueError("by must be one of: ifc_class, storey, type, material")
    return dict(sorted(groups.items()))


def spatial_relationships(model: ModelData) -> list[dict[str, Any]]:
    """Element → container relationships, including how the container was found (direct or via the host)."""
    return [
        {
            "global_id": e.global_id,
            "ifc_class": e.ifc_class,
            "name": e.name,
            "container_id": e.container_id,
            "container_class": e.container_class,
            "relationship": e.container_source,
            "storey": e.storey_name,
        }
        for e in model.elements
    ]


def _unit(model: ModelData, unit_type: str) -> str | None:
    info = model.units.get(unit_type)
    if not info:
        return None
    symbol = info.get("symbol") or info.get("name")
    return str(symbol) if symbol else None
