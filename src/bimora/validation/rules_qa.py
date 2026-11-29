"""Quality-assurance rules added in v0.3.0 (BIM013-BIM025).

They are *opt-in*: the default configuration runs the v0.1 / v0.2 rules BIM001-BIM012 only, so the output of
``bimora validate`` without a profile is unchanged. Profiles (``bimora validate --profile general``) and
``bimora quality`` enable them.

Each check yields ``(subject, description, source_property, recommendation)``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import Any

from bimora.ifc.model import Element, ModelData

Hit = tuple[Any, str, str | None, str]

_METRIC = {"m", "mm", "cm", "km", "dm", "m2", "mm2", "cm2", "km2", "m3", "mm3", "cm3", "l", "kg", "g", "t"}
_IMPERIAL = {"ft", "in", "yd", "mi", "ft2", "in2", "yd2", "ac", "ft3", "in3", "yd3", "lb", "gal"}
_GENERIC_NAMES = {"default", "unnamed", "untitled", "new", "copy", "element", "object", "-", "?"}


def _items(m: ModelData) -> list[Element]:
    return [*m.elements, *m.spaces]


def orphaned(m: ModelData, _c: dict[str, Any]) -> Iterator[Hit]:
    """BIM013: element with no path to the spatial structure (not contained, not hosted, not part of anything)."""
    by_id = {e.global_id: e for e in m.elements if e.global_id}
    for e in m.elements:
        node: Element | None = e
        seen = 0
        connected = False
        while node is not None and seen < 32:
            if node.container_id or node.host_id:
                connected = True
                break
            parent = node.aggregate_parent_id
            node = by_id.get(parent) if parent else None
            if parent and node is None:  # aggregated into something that is not an element (spatial)
                connected = True
                break
            seen += 1
        if not connected:
            yield (
                e,
                "Element is not connected to the spatial structure (no containment, host or aggregate).",
                "ContainedInStructure / Decomposes",
                "Contain the element in a storey (or space / facility part) or aggregate it into a contained "
                "assembly.",
            )


def storey_assignment(m: ModelData, c: dict[str, Any]) -> Iterator[Hit]:
    """BIM014: building elements that are contained, but not on a storey."""
    if not m.buildings:
        return
    classes = set(c["storey_required_for"])
    for e in m.elements:
        if e.ifc_class in classes and e.container_id and e.storey_id is None:
            yield (
                e,
                f"{e.ifc_class} is contained in {e.container_class} '{e.container_name or e.container_id}', not "
                "on a building storey.",
                "ContainedInStructure",
                "Contain the element in the IfcBuildingStorey it belongs to.",
            )


def detached_container(m: ModelData, _c: dict[str, Any]) -> Iterator[Hit]:
    """BIM015: element contained in a spatial structure that is not part of the project hierarchy."""
    nodes = {n.global_id: n for n in m.spatial if n.global_id}

    def rooted(gid: str | None) -> bool:
        seen = 0
        while gid and seen < 32:
            n = nodes.get(gid)
            if n is None:
                return False
            if n.kind == "project":
                return True
            gid = n.parent_id
            seen += 1
        return False

    cache: dict[str, bool] = {}
    for e in _items(m):
        cid = e.container_id
        if not cid or e.container_source == "via-host":
            continue
        if cid not in cache:
            cache[cid] = rooted(cid)
        if not cache[cid]:
            yield (
                e,
                f"Element is contained in {e.container_class} '{e.container_name or cid}', which is not connected "
                "to the IfcProject through the spatial hierarchy.",
                "ContainedInStructure",
                "Aggregate the containing structure into the project's spatial hierarchy.",
            )


def property_types(m: ModelData, c: dict[str, Any]) -> Iterator[Hit]:
    """BIM016: property values whose type differs from the configured type."""
    expected: dict[str, str] = c["property_types"]
    if not expected:
        return
    for e in _items(m):
        for pset, props in e.properties.items():
            for name, value in props.items():
                want = expected.get(f"{pset}.{name}")
                if want is None or value is None:
                    continue
                if not _type_ok(value, want):
                    yield (
                        e,
                        f"Property '{pset}.{name}' is {_type_name(value)} ({value!r}); the profile expects {want}.",
                        f"{pset}.{name}",
                        f"Export the value as {want}.",
                    )


def _type_ok(value: Any, want: str) -> bool:
    if want == "boolean":
        return isinstance(value, bool)
    if want == "logical":
        return isinstance(value, bool) or value in ("UNKNOWN", "TRUE", "FALSE")
    if want == "string":
        return isinstance(value, str)
    if want == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if want == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if want == "list":
        return isinstance(value, list)
    return True


def _type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, int):
        return "an integer"
    if isinstance(value, float):
        return "a number"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, list):
        return "a list"
    return type(value).__name__


def quantity_values(m: ModelData, c: dict[str, Any]) -> Iterator[Hit]:
    """BIM017: zero values, fractional counts and values outside configured ranges (SI units)."""
    ranges: dict[str, list[float | None]] = c["quantity_ranges"]
    for e in _items(m):
        for q in e.quantities:
            ref = f"{q.quantity_set}.{q.name}"
            if q.value is None:
                continue  # BIM012 reports missing values
            if q.value == 0 and q.kind in ("length", "area", "volume", "weight"):
                yield (
                    e,
                    f"Quantity '{ref}' is zero.",
                    ref,
                    "Check the element geometry and re-export quantities.",
                )
            if q.kind == "count" and not float(q.value).is_integer():
                yield (
                    e,
                    f"Count quantity '{ref}' is not a whole number ({q.value}).",
                    ref,
                    "Export counts as integers.",
                )
            bounds = ranges.get(f"{e.ifc_class}.{q.name}")
            if bounds is None or q.si_value is None:
                continue
            lo, hi = bounds
            if (lo is not None and q.si_value < lo) or (hi is not None and q.si_value > hi):
                yield (
                    e,
                    f"Quantity '{ref}' = {q.si_value:g} (SI) is outside the profile range [{_b(lo)}, {_b(hi)}].",
                    ref,
                    "Check the value; the range is set by the validation profile.",
                )


def _b(v: float | None) -> str:
    return "-" if v is None else f"{v:g}"


def quantity_units(m: ModelData, _c: dict[str, Any]) -> Iterator[Hit]:
    """BIM018: quantities whose unit belongs to a different measurement system than the project units."""
    system = m.measurement_system
    if system not in ("metric", "imperial"):
        return
    for e in _items(m):
        for q in e.quantities:
            unit = (q.unit or "").lower().replace("²", "2").replace("³", "3")
            other = (system == "metric" and unit in _IMPERIAL) or (system == "imperial" and unit in _METRIC)
            if other:
                yield (
                    e,
                    f"Quantity '{q.quantity_set}.{q.name}' is declared in {q.unit} in a {system} project.",
                    f"{q.quantity_set}.{q.name}",
                    "Use the project units for quantities (values are still converted correctly by SI scale).",
                )


def space_information(m: ModelData, c: dict[str, Any]) -> Iterator[Hit]:
    """BIM019: spaces missing information listed in ``space_requirements``."""
    needed: list[str] = c["space_requirements"]
    for sp in m.spaces:
        missing = [f for f in needed if not _space_has(sp, f)]
        if missing:
            yield (
                sp,
                f"Space '{sp.name or sp.long_name or sp.global_id}' has no {', '.join(missing)}.",
                ", ".join(missing),
                "Complete the room information in the authoring tool (the requirement list is set by the profile).",
            )


def _space_has(sp: Element, f: str) -> bool:
    if f == "name":
        return bool(sp.name)
    if f == "long_name":
        return bool(sp.long_name)
    if f == "storey":
        return sp.storey_id is not None
    if f == "area":
        return any(q.kind == "area" and q.value for q in sp.quantities)
    if f == "height":
        return any(q.kind == "length" and "height" in q.name.lower() and q.value for q in sp.quantities)
    if f == "category":
        return bool(
            sp.object_type
            or sp.classifications
            or (sp.predefined_type and sp.predefined_type not in ("NOTDEFINED", "USERDEFINED"))
            or any("Category" in props and props["Category"] for props in sp.properties.values())
        )
    return True


def naming(m: ModelData, c: dict[str, Any]) -> Iterator[Hit]:
    """BIM020: whitespace, generic placeholder names and profile naming conventions."""
    conventions = {k: re.compile(v) for k, v in c["naming_conventions"].items()}
    items: list[Any] = [*m.spatial, *m.elements, *m.spaces]
    for item in items:
        name = getattr(item, "name", None)
        if name is not None:
            if name != name.strip() or "  " in name:
                yield (
                    item,
                    f"Name '{name}' has leading, trailing or repeated spaces.",
                    "Name",
                    "Trim the name.",
                )
            elif name.lower() in _GENERIC_NAMES or name == item.ifc_class or name == item.ifc_class[3:]:
                yield item, f"Name '{name}' is a placeholder.", "Name", "Give the object a meaningful name."
        for key, attr in ((item.ifc_class, "name"), (f"{item.ifc_class}.LongName", "long_name")):
            pattern = conventions.get(key)
            value = getattr(item, attr, None)
            if pattern is not None and value and not pattern.fullmatch(value):
                yield (
                    item,
                    f"{'LongName' if attr == 'long_name' else 'Name'} '{value}' does not follow the naming convention "
                    f"for {item.ifc_class} ({pattern.pattern}).",
                    "LongName" if attr == "long_name" else "Name",
                    "Rename the object; the convention is set by the validation profile.",
                )


def broken_relationships(m: ModelData, _c: dict[str, Any]) -> Iterator[Hit]:
    """BIM021: relationships with a missing relating object or an empty related set."""
    for i in m.integrity:
        if i.kind == "broken-relationship":
            yield (
                i,
                i.detail,
                i.attribute,
                "Re-export the model; the relationship has lost the objects it connects.",
            )


def invalid_references(m: ModelData, _c: dict[str, Any]) -> Iterator[Hit]:
    """BIM022: references to an entity of the wrong type, or to an instance that does not exist."""
    for i in m.integrity:
        if i.kind in ("invalid-reference", "unresolved-reference"):
            yield (
                i,
                i.detail,
                i.attribute,
                "Repair the reference in the authoring tool or re-export; downstream tools may drop or misread it.",
            )


def asset_identifiers(m: ModelData, c: dict[str, Any]) -> Iterator[Hit]:
    """BIM023: classes listed in ``asset_identifier_required_for`` without an identifier from the sources."""
    classes = set(c["asset_identifier_required_for"])
    sources: list[str] = c["asset_identifier_sources"]
    for e in _items(m):
        if e.ifc_class in classes and asset_identifier(e, sources) is None:
            yield (
                e,
                f"{e.ifc_class} has no asset identifier ({' / '.join(sources)}).",
                " / ".join(sources),
                "Record an asset identifier for facility management hand-over.",
            )


def asset_identifier(e: Element, sources: list[str]) -> str | None:
    for src in sources:
        if src == "Tag":
            value: Any = e.tag
        elif src == "Name":
            value = e.name
        else:
            pset, _, prop = src.partition(".")
            value = e.properties.get(pset, {}).get(prop)
        if value not in (None, "") and not (isinstance(value, float) and math.isnan(value)):
            return str(value)
    return None


def documents(m: ModelData, c: dict[str, Any]) -> Iterator[Hit]:
    """BIM024: classes listed in ``document_required_for`` without a document reference."""
    classes = set(c["document_required_for"])
    for e in _items(m):
        if e.ifc_class in classes and not e.documents:
            yield (
                e,
                f"{e.ifc_class} has no document reference.",
                "HasAssociations (IfcRelAssociatesDocument)",
                "Associate the relevant document (for example a data sheet or manual).",
            )


def schema_conformance(m: ModelData, _c: dict[str, Any]) -> Iterator[Hit]:
    """BIM025: schema errors reported by IfcOpenShell's validator (only when the schema check was run)."""
    for issue in m.schema_issues or ():
        yield (
            _Subject(issue),
            issue["message"],
            issue.get("attribute"),
            "Re-export with a schema-conformant exporter, or repair the entity.",
        )


class _Subject:
    def __init__(self, issue: dict[str, Any]) -> None:
        self.step_id = issue.get("step_id") or 0
        self.global_id = issue.get("global_id")
        self.ifc_class = issue.get("ifc_class")
        self.name = None
