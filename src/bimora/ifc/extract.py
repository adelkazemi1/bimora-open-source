"""Extraction of metadata, hierarchy, properties, quantities, materials and classifications from an IFC model.

Implemented directly against the public IFC schema relationships so that IFC2X3, IFC4 and IFC4X3 behave the same:

* hierarchy: ``IfcRelAggregates`` (Decomposes / IsDecomposedBy)
* containment: ``IfcRelContainedInSpatialStructure``; doors and windows without their own containment take the
  container of the element they fill (``IfcRelFillsElement`` → ``IfcRelVoidsElement``), reported as ``via-host``
* properties and quantities: ``IfcRelDefinesByProperties`` on the occurrence, plus the type's ``HasPropertySets``
  (occurrence values take precedence)
* classifications: ``IfcRelAssociatesClassification`` (``Identification`` in IFC4, ``ItemReference`` in IFC2X3)
* materials: ``IfcRelAssociatesMaterial`` including layer, profile, constituent sets and IFC2X3 material lists
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from bimora.ifc.georef import coordinates, discipline_of
from bimora.ifc.integrity import relationship_issues
from bimora.ifc.loader import DEFAULT_MAX_BYTES, LoadedModel, load_model
from bimora.ifc.model import Classification, Element, IntegrityIssue, ModelData, Quantity, SpatialNode
from bimora.ifc.model import redact_header as _redact
from bimora.ifc.units import UnitInfo, measurement_system, project_units, unit_info

#: Order of spatial kinds in ModelData.spatial (then by STEP id).
SPATIAL_KIND_ORDER = {
    "project": 0,
    "site": 1,
    "facility": 2,
    "facility-part": 3,
    "storey": 4,
    "space": 5,
    "spatial": 6,
}


def spatial_kind(e: Any) -> str:
    """Kind of a spatial entity: project, site, facility (IfcBuilding, IFC4X3 IfcBridge / IfcRoad / …),
    facility-part (IFC4X3), storey, space, or spatial (other spatial structure elements)."""
    if e.is_a("IfcProject"):
        return "project"
    if e.is_a("IfcSite"):
        return "site"
    if e.is_a("IfcBuildingStorey"):
        return "storey"
    if e.is_a("IfcSpace"):
        return "space"
    if e.is_a("IfcBuilding") or e.is_a("IfcFacility"):
        return "facility"
    if e.is_a("IfcFacilityPart"):
        return "facility-part"
    return "spatial"


_QUANTITY_KIND = {
    "IfcQuantityLength": ("length", "LengthValue", "LENGTHUNIT"),
    "IfcQuantityArea": ("area", "AreaValue", "AREAUNIT"),
    "IfcQuantityVolume": ("volume", "VolumeValue", "VOLUMEUNIT"),
    "IfcQuantityCount": ("count", "CountValue", None),
    "IfcQuantityWeight": ("weight", "WeightValue", "MASSUNIT"),
    "IfcQuantityTime": ("time", "TimeValue", "TIMEUNIT"),
}


def extract(loaded: LoadedModel, *, schema_check: bool = False) -> ModelData:
    """Build a :class:`ModelData` from an opened model.

    ``schema_check=True`` also runs IfcOpenShell's schema validator (see :mod:`bimora.ifc.schema_check`).
    """
    ifc = loaded.ifc
    units = project_units(ifc)
    spatial = _spatial(ifc)
    spaces = [_element(e, units) for e in ifc.by_type("IfcSpace")]
    elements: list[Element] = []
    openings = 0
    for e in ifc.by_type("IfcElement"):
        if e.is_a("IfcFeatureElement"):
            openings += 1 if e.is_a("IfcOpeningElement") else 0
            continue
        if e.is_a("IfcVirtualElement"):
            continue
        elements.append(_element(e, units))
    return ModelData(
        file_name=loaded.path.name,
        schema=loaded.schema,
        size_bytes=loaded.size_bytes,
        header=loaded.header,
        project=_project(ifc),
        units={k: v.as_dict() for k, v in units.items()},
        measurement_system=measurement_system(units),
        spatial=spatial,
        spaces=spaces,
        elements=elements,
        opening_count=openings,
        container=loaded.container,
        declared_schema=loaded.declared_schema,
        coordinates=coordinates(ifc),
        integrity=relationship_issues(ifc) + _resolve_owners(ifc, loaded.reference_issues),
        entity_count=len(ifc.entity_names()),
        schema_issues=_schema_issues(ifc) if schema_check else None,
    )


def _schema_issues(ifc: Any) -> list[dict[str, Any]]:
    from bimora.ifc.schema_check import schema_issues

    return schema_issues(ifc)


def _resolve_owners(ifc: Any, issues: Iterable[IntegrityIssue]) -> list[IntegrityIssue]:
    """Fill in the class name and GlobalId of the instances that hold unresolved references."""
    out = []
    for issue in issues:
        try:
            owner = ifc.by_id(issue.step_id)
        except RuntimeError:
            owner = None
        if owner is not None:
            issue.ifc_class = owner.is_a()
            issue.global_id = _s(getattr(owner, "GlobalId", None)) if hasattr(owner, "GlobalId") else None
        out.append(issue)
    return out


def read_model(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allow_untested_schema: bool = False,
    redact_header: bool = False,
    check_references: bool = True,
    schema_check: bool = False,
) -> ModelData:
    """Open and extract an IFC file in one call.

    ``redact_header=True`` replaces the author, organisation and authorisation fields of the file header (which can
    identify people) with ``"(redacted)"`` in everything derived from the model.
    """
    model = extract(
        load_model(
            path,
            max_bytes=max_bytes,
            allow_untested_schema=allow_untested_schema,
            check_references=check_references,
        ),
        schema_check=schema_check,
    )
    if redact_header:
        model.header = _redact(model.header)
    return model


# ── project and hierarchy ─────────────────────────────────────────────────────


def _project(ifc: Any) -> dict[str, Any]:
    projects = ifc.by_type("IfcProject")
    if not projects:
        return {
            "global_id": None,
            "name": None,
            "long_name": None,
            "description": None,
            "phase": None,
            "count": 0,
        }
    p = projects[0]
    return {
        "global_id": _s(p.GlobalId),
        "name": _s(p.Name),
        "long_name": _s(getattr(p, "LongName", None)),
        "description": _s(p.Description),
        "phase": _s(getattr(p, "Phase", None)),
        "count": len(projects),
    }


def _spatial(ifc: Any) -> list[SpatialNode]:
    """Project plus every IfcSpatialStructureElement (site, building / facility, facility part, storey, space)."""
    entities = [*ifc.by_type("IfcProject"), *ifc.by_type("IfcSpatialStructureElement")]
    entities.sort(key=lambda e: (SPATIAL_KIND_ORDER[spatial_kind(e)], e.id()))
    nodes: list[SpatialNode] = []
    for e in entities:
        parent = _aggregate_parent(e)
        nodes.append(
            SpatialNode(
                step_id=e.id(),
                global_id=_s(e.GlobalId),
                ifc_class=e.is_a(),
                name=_s(e.Name),
                long_name=_s(getattr(e, "LongName", None)),
                elevation=_f(getattr(e, "Elevation", None)) if e.is_a("IfcBuildingStorey") else None,
                parent_id=_s(parent.GlobalId) if parent is not None else None,
                parent_class=parent.is_a() if parent is not None else None,
                children=[_s(c.GlobalId) or f"#{c.id()}" for c in _aggregate_children(e)],
                kind=spatial_kind(e),
                parent_kind=spatial_kind(parent) if parent is not None else None,
                predefined_type=_s(getattr(e, "PredefinedType", None)),
            )
        )
    return nodes


def _aggregate_parent(e: Any) -> Any:
    for rel in getattr(e, "Decomposes", None) or ():
        if rel.is_a("IfcRelAggregates"):
            return rel.RelatingObject
    return None


def _aggregate_children(e: Any) -> Iterable[Any]:
    for rel in getattr(e, "IsDecomposedBy", None) or ():
        if rel.is_a("IfcRelAggregates"):
            yield from rel.RelatedObjects or ()


# ── elements ─────────────────────────────────────────────────────────────────


def _element(e: Any, units: dict[str, UnitInfo]) -> Element:
    containers = [rel.RelatingStructure for rel in getattr(e, "ContainedInStructure", None) or ()]
    source: str | None = "direct" if containers else None
    container = containers[0] if containers else None
    if container is None and e.is_a("IfcSpace"):
        container = _aggregate_parent(e)
        source = "aggregated" if container is not None else None
    if container is None:
        host = _host_of_filling(e)
        if host is not None:
            hc = [rel.RelatingStructure for rel in getattr(host, "ContainedInStructure", None) or ()]
            if hc:
                container, source = hc[0], "via-host"
    storey = _storey_of(container)
    etype = _type_of(e)
    props, quantities = _definitions(e, etype, units)
    return Element(
        step_id=e.id(),
        global_id=_s(e.GlobalId),
        ifc_class=e.is_a(),
        name=_s(e.Name),
        object_type=_s(getattr(e, "ObjectType", None)),
        tag=_s(getattr(e, "Tag", None)),
        predefined_type=_predefined_type(e, etype),
        type_name=_s(etype.Name) if etype is not None else None,
        long_name=_s(getattr(e, "LongName", None)),
        container_id=_s(container.GlobalId) if container is not None else None,
        container_class=container.is_a() if container is not None else None,
        container_name=_s(container.Name) if container is not None else None,
        container_source=source,
        containers=[_s(c.GlobalId) or f"#{c.id()}" for c in containers],
        storey_id=_s(storey.GlobalId) if storey is not None else None,
        storey_name=_s(storey.Name) if storey is not None else None,
        classifications=_classifications(e, etype),
        materials=_materials(e, etype),
        properties=props,
        quantities=quantities,
        type_id=_s(getattr(etype, "GlobalId", None)) if etype is not None else None,
        aggregate_parent_id=_gid_of(_aggregate_parent(e)) if not e.is_a("IfcSpace") else None,
        host_id=_gid_of(_host_of_filling(e)),
        documents=_documents(e, etype),
        has_representation=getattr(e, "Representation", None) is not None,
        representation_types=_representation_types(e),
        discipline=discipline_of(e),
    )


def _gid_of(e: Any) -> str | None:
    if e is None:
        return None
    return _s(getattr(e, "GlobalId", None)) or f"#{e.id()}"


def _documents(e: Any, etype: Any) -> list[str]:
    out: list[str] = []
    for rel in _associations(e, etype, "IfcRelAssociatesDocument"):
        d = rel.RelatingDocument
        if d is None:
            continue
        ident = getattr(d, "Identification", None) or getattr(d, "ItemReference", None)
        ident = ident or getattr(d, "DocumentId", None)
        label = _s(ident) or _s(getattr(d, "Name", None)) or _s(getattr(d, "Location", None)) or f"#{d.id()}"
        if label not in out:
            out.append(label)
    return out


def _representation_types(e: Any) -> list[str]:
    rep = getattr(e, "Representation", None)
    if rep is None:
        return []
    out = []
    for r in getattr(rep, "Representations", None) or ():
        label = f"{r.RepresentationIdentifier or '?'}:{r.RepresentationType or '?'}"
        if label not in out:
            out.append(label)
    return out


def _host_of_filling(e: Any) -> Any:
    for rel in getattr(e, "FillsVoids", None) or ():
        opening = rel.RelatingOpeningElement
        for vrel in getattr(opening, "VoidsElements", None) or ():
            return vrel.RelatingBuildingElement
    return None


def _storey_of(container: Any) -> Any:
    seen = 0
    node = container
    while node is not None and seen < 32:
        if node.is_a("IfcBuildingStorey"):
            return node
        node = _aggregate_parent(node)
        seen += 1
    return None


def _type_of(e: Any) -> Any:
    for rel in getattr(e, "IsTypedBy", None) or ():  # IFC4
        return rel.RelatingType
    for rel in getattr(e, "IsDefinedBy", None) or ():  # IFC2X3
        if rel.is_a("IfcRelDefinesByType"):
            return rel.RelatingType
    return None


def _predefined_type(e: Any, etype: Any) -> str | None:
    value = getattr(e, "PredefinedType", None)
    if value in (None, "NOTDEFINED") and etype is not None:
        value = getattr(etype, "PredefinedType", None) or value
    if value == "USERDEFINED":
        return _s(getattr(e, "ObjectType", None)) or "USERDEFINED"
    return _s(value)


# ── properties and quantities ────────────────────────────────────────────────


def _definitions(
    e: Any, etype: Any, units: dict[str, UnitInfo]
) -> tuple[dict[str, dict[str, Any]], list[Quantity]]:
    props: dict[str, dict[str, Any]] = {}
    quantities: list[Quantity] = []
    type_defs = list(getattr(etype, "HasPropertySets", None) or ()) if etype is not None else []
    occ_defs = [
        rel.RelatingPropertyDefinition
        for rel in getattr(e, "IsDefinedBy", None) or ()
        if rel.is_a("IfcRelDefinesByProperties")
    ]
    seen_q: set[tuple[str, str]] = set()
    # occurrence first: it overrides type values
    for definition in occ_defs + type_defs:
        if definition is None:
            continue
        if definition.is_a("IfcPropertySet"):
            target = props.setdefault(str(definition.Name or "(unnamed)"), {})
            for p in definition.HasProperties or ():
                key = str(p.Name)
                if key not in target:
                    target[key] = _property_value(p)
        elif definition.is_a("IfcElementQuantity"):
            for q in definition.Quantities or ():
                qk = (str(definition.Name), str(q.Name))
                if qk in seen_q:
                    continue
                seen_q.add(qk)
                parsed = _quantity(q, str(definition.Name or "(unnamed)"), units)
                if parsed is not None:
                    quantities.append(parsed)
    return props, quantities


def _property_value(p: Any) -> Any:
    if p.is_a("IfcPropertySingleValue"):
        return _plain(p.NominalValue)
    if p.is_a("IfcPropertyEnumeratedValue"):
        return [_plain(v) for v in p.EnumerationValues or ()] or None
    if p.is_a("IfcPropertyListValue"):
        return [_plain(v) for v in p.ListValues or ()] or None
    if p.is_a("IfcPropertyBoundedValue"):
        return {"lower": _plain(p.LowerBoundValue), "upper": _plain(p.UpperBoundValue)}
    if p.is_a("IfcComplexProperty"):
        return {str(sub.Name): _property_value(sub) for sub in p.HasProperties or ()}
    return None


def _plain(v: Any) -> Any:
    if v is None:
        return None
    value = getattr(v, "wrappedValue", v)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _quantity(q: Any, qset: str, units: dict[str, UnitInfo]) -> Quantity | None:
    spec = next((v for k, v in _QUANTITY_KIND.items() if q.is_a(k)), None)
    if spec is None:
        return None
    kind, attr, unit_type = spec
    raw = getattr(q, attr, None)
    value = float(raw) if isinstance(raw, (int, float)) and math.isfinite(float(raw)) else None
    info = unit_info(getattr(q, "Unit", None)) or (units.get(unit_type) if unit_type else None)
    unit = (info.symbol or info.name) if info else None
    si = value * info.si_scale if value is not None and info and info.si_scale is not None else None
    if kind == "count":
        si = value
    return Quantity(name=str(q.Name), value=value, kind=kind, unit=unit, si_value=si, quantity_set=qset)


# ── classifications and materials ────────────────────────────────────────────


def _associations(e: Any, etype: Any, rel_class: str) -> list[Any]:
    own = [r for r in getattr(e, "HasAssociations", None) or () if r.is_a(rel_class)]
    if own or etype is None:
        return own
    return [r for r in getattr(etype, "HasAssociations", None) or () if r.is_a(rel_class)]


def _classifications(e: Any, etype: Any) -> list[Classification]:
    out: list[Classification] = []
    for rel in _associations(e, etype, "IfcRelAssociatesClassification"):
        c = rel.RelatingClassification
        if c is None:
            continue
        if c.is_a("IfcClassificationReference"):
            ident = getattr(c, "Identification", None) or getattr(c, "ItemReference", None)
            src = getattr(c, "ReferencedSource", None)
            system = _s(getattr(src, "Name", None)) if src is not None else None
            out.append(Classification(system=system, identification=_s(ident), name=_s(c.Name)))
        elif c.is_a("IfcClassification"):
            out.append(Classification(system=_s(c.Name), identification=None, name=_s(c.Name)))
    return out


def _materials(e: Any, etype: Any) -> list[str]:
    names: list[str] = []
    for rel in _associations(e, etype, "IfcRelAssociatesMaterial"):
        for m in _material_items(rel.RelatingMaterial):
            name = _s(getattr(m, "Name", None))
            if name and name not in names:
                names.append(name)
    return names


def _material_items(m: Any) -> list[Any]:
    if m is None:
        return []
    if m.is_a("IfcMaterial"):
        return [m]
    if m.is_a("IfcMaterialLayerSetUsage"):
        return _material_items(m.ForLayerSet)
    if m.is_a("IfcMaterialLayerSet"):
        return [layer.Material for layer in m.MaterialLayers or () if layer.Material is not None]
    if m.is_a("IfcMaterialLayer"):
        return [m.Material] if m.Material is not None else []
    if m.is_a("IfcMaterialList"):
        return list(m.Materials or ())
    if m.is_a("IfcMaterialProfileSetUsage"):
        return _material_items(m.ForProfileSet)
    if m.is_a("IfcMaterialProfileSet"):
        return [p.Material for p in m.MaterialProfiles or () if p.Material is not None]
    if m.is_a("IfcMaterialConstituentSet"):
        return [c.Material for c in m.MaterialConstituents or () if c.Material is not None]
    if m.is_a("IfcMaterialProfile") or m.is_a("IfcMaterialConstituent"):
        return [m.Material] if m.Material is not None else []
    return []


# ── helpers ──────────────────────────────────────────────────────────────────


def _s(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _f(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None
