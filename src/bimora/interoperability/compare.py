"""Metadata comparison between two revisions of an IFC model.

Elements and spaces are matched by IFC GlobalId. The comparison covers identity, names, property values,
classifications, materials, spatial containment, relationships (aggregation, door / window host), type assignment and
declared quantities. It does **not** compare geometry and is not clash detection.

Matches are *confirmed* when the GlobalId and the IFC class agree. A GlobalId match whose class changed (other than
a known schema rename) is reported as *uncertain*. With ``CompareOptions(fallback_matching=True)``, elements left
unmatched are paired by class, name and storey when that combination is unique in both revisions; such pairs are
also *uncertain* and are listed separately instead of as added + removed.

Numbers: quantities are compared in SI units (``si_value``) so that a model exported in feet compares correctly with
one exported in metres. Property values are compared as stored, because IFC property values carry no unit of their
own beyond the project units; a unit change of the project therefore shows up in numeric properties.

Limitation: when an authoring tool regenerates GlobalIds between exports, matching fails and changed elements
appear as removed + added. A warning is raised when fewer than half of the elements can be matched.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from bimora.ifc.model import Element, ModelData

_REL_TOL = 1e-6
_ABS_TOL = 1e-12
#: Class renames between IFC2X3 / IFC4 / IFC4X3 that do not make a match uncertain.
_EQUIVALENT_CLASSES = {
    frozenset({"IfcWall", "IfcWallStandardCase"}),
    frozenset({"IfcSlab", "IfcSlabStandardCase"}),
    frozenset({"IfcBeam", "IfcBeamStandardCase"}),
    frozenset({"IfcColumn", "IfcColumnStandardCase"}),
    frozenset({"IfcDoor", "IfcDoorStandardCase"}),
    frozenset({"IfcWindow", "IfcWindowStandardCase"}),
    frozenset({"IfcMember", "IfcMemberStandardCase"}),
    frozenset({"IfcPlate", "IfcPlateStandardCase"}),
}
#: Change types reported in ``changes_by_type``.
CHANGE_TYPES = (
    "name",
    "identity",
    "type",
    "classification",
    "material",
    "property",
    "quantity",
    "spatial",
    "relationship",
)


@dataclass(frozen=True)
class CompareOptions:
    """Comparison settings.

    Attributes:
        rel_tol: relative tolerance for numbers (properties and quantities).
        abs_tol: absolute tolerance for numbers; for quantities in SI units (m, m2, m3, kg, s).
        quantity_tolerances: absolute tolerance (SI units) per quantity name, for example ``{"NetFloorArea": 0.01}``.
        fallback_matching: pair unmatched elements by class, name and storey (reported as uncertain).
    """

    rel_tol: float = _REL_TOL
    abs_tol: float = _ABS_TOL
    quantity_tolerances: dict[str, float] = field(default_factory=dict)
    fallback_matching: bool = False


def change_type(name: str) -> str:
    """Change type of a change field: ``identity:name`` → ``name``, ``property:Pset.X`` → ``property`` …"""
    prefix, _, rest = name.partition(":")
    if prefix == "identity":
        if rest in ("name", "long_name"):
            return "name"
        if rest == "type_name":
            return "type"
        return "identity"
    return prefix if prefix in CHANGE_TYPES else "identity"


@dataclass
class Change:
    field: str
    before: Any
    after: Any

    @property
    def change_type(self) -> str:
        return change_type(self.field)


@dataclass
class ElementDiff:
    global_id: str
    ifc_class: str
    name: str | None
    changes: list[Change] = field(default_factory=list)
    match: str = "confirmed"  # confirmed | uncertain
    match_reason: str = "same GlobalId and class"
    before_global_id: str | None = None  # set when the before element had another GlobalId (fallback match)

    @property
    def categories(self) -> list[str]:
        return sorted({c.field.split(":", 1)[0] for c in self.changes})

    @property
    def change_types(self) -> list[str]:
        return sorted({c.change_type for c in self.changes})


@dataclass
class ComparisonResult:
    file_a: str
    file_b: str
    schema_a: str
    schema_b: str
    added: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    changed: list[ElementDiff]
    unchanged_count: int
    warnings: list[str]
    uncertain: list[ElementDiff] = field(default_factory=list)
    options: CompareOptions = field(default_factory=CompareOptions)

    @property
    def summary(self) -> dict[str, Any]:
        """Counts of confirmed results (same keys as v0.1.0)."""
        cats: dict[str, int] = {}
        for d in self.changed:
            for c in d.categories:
                cats[c] = cats.get(c, 0) + 1
        return {
            "added": len(self.added),
            "removed": len(self.removed),
            "changed": len(self.changed),
            "unchanged": self.unchanged_count,
            "changed_by_category": dict(sorted(cats.items())),
        }

    @property
    def changes_by_type(self) -> dict[str, int]:
        """Number of changed elements per change type (one element can have several types)."""
        c = Counter(t for d in self.changed for t in d.change_types)
        return {t: c[t] for t in CHANGE_TYPES if c[t]}

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_a": self.file_a,
            "file_b": self.file_b,
            "schema_a": self.schema_a,
            "schema_b": self.schema_b,
            "method": "metadata comparison by IFC GlobalId (no geometry, not clash detection)",
            "options": asdict(self.options),
            "summary": self.summary,
            "changes_by_type": self.changes_by_type,
            "uncertain_count": len(self.uncertain),
            "warnings": self.warnings,
            "added": self.added,
            "removed": self.removed,
            "changed": [_diff_dict(d) for d in self.changed],
            "uncertain": [_diff_dict(d) for d in self.uncertain],
        }


def _diff_dict(d: ElementDiff) -> dict[str, Any]:
    out = asdict(d) | {"categories": d.categories, "change_types": d.change_types}
    for c, raw in zip(out["changes"], d.changes, strict=True):
        c["change_type"] = raw.change_type
    return out


def compare_models(a: ModelData, b: ModelData, options: CompareOptions | None = None) -> ComparisonResult:
    """Compare revision ``a`` (before) with revision ``b`` (after)."""
    opts = options or CompareOptions()
    warnings: list[str] = []
    ia, dup_a = _index(a)
    ib, dup_b = _index(b)
    for label, dups in (("A", dup_a), ("B", dup_b)):
        if dups:
            warnings.append(
                f"Revision {label} contains {len(dups)} duplicated GlobalIds; only the first occurrence is compared."
            )
    if a.schema != b.schema:
        warnings.append(f"Schemas differ ({a.schema} → {b.schema}); class names may change between schemas.")
    if a.measurement_system != b.measurement_system:
        warnings.append(
            f"Measurement systems differ ({a.measurement_system} → {b.measurement_system}); quantities are compared "
            "in SI units, numeric property values as stored."
        )
    only_a = sorted(set(ia) - set(ib))
    only_b = sorted(set(ib) - set(ia))
    uncertain: list[ElementDiff] = []
    if opts.fallback_matching:
        pairs = _fallback_pairs([ia[g] for g in only_a], [ib[g] for g in only_b])
        for x, y in pairs:
            d = _diff(x, y, opts)
            d.match, d.match_reason = "uncertain", "different GlobalId; matched by class, name and storey"
            d.before_global_id = x.global_id
            uncertain.append(d)
        paired_a = {x.global_id for x, _ in pairs}
        paired_b = {y.global_id for _, y in pairs}
        only_a = [g for g in only_a if g not in paired_a]
        only_b = [g for g in only_b if g not in paired_b]
    added = [_brief(ib[g]) for g in only_b]
    removed = [_brief(ia[g]) for g in only_a]
    changed: list[ElementDiff] = []
    unchanged = 0
    common = sorted(set(ia) & set(ib))
    for g in common:
        x, y = ia[g], ib[g]
        diff = _diff(x, y, opts)
        if x.ifc_class != y.ifc_class and frozenset({x.ifc_class, y.ifc_class}) not in _EQUIVALENT_CLASSES:
            diff.match = "uncertain"
            diff.match_reason = f"same GlobalId but the class changed ({x.ifc_class} → {y.ifc_class})"
            uncertain.append(diff)
        elif diff.changes:
            changed.append(diff)
        else:
            unchanged += 1
    biggest = max(len(ia), len(ib))
    if biggest >= 10 and len(common) < biggest / 2:
        warnings.append(
            f"Only {len(common)} of {biggest} elements could be matched by GlobalId. The identifiers may have been "
            "regenerated between exports; added / removed results are then unreliable."
            + ("" if opts.fallback_matching else " Fallback matching (class, name and storey) may help.")
        )
    return ComparisonResult(
        a.file_name,
        b.file_name,
        a.schema,
        b.schema,
        added,
        removed,
        changed,
        unchanged,
        warnings,
        uncertain,
        opts,
    )


def _match_key(e: Element) -> tuple[str, str, str] | None:
    return (e.ifc_class, e.name, e.storey_name or "") if e.name else None


def _fallback_pairs(xs: list[Element], ys: list[Element]) -> list[tuple[Element, Element]]:
    """Pairs whose (class, name, storey) is unique among the unmatched elements of both revisions."""
    ka = Counter(k for k in map(_match_key, xs) if k)
    kb = Counter(k for k in map(_match_key, ys) if k)
    by_b: dict[tuple[str, str, str], Element] = {}
    for y in ys:
        k = _match_key(y)
        if k is not None and kb[k] == 1:
            by_b[k] = y
    pairs = []
    for x in xs:
        k = _match_key(x)
        if k is not None and ka[k] == 1 and k in by_b:
            pairs.append((x, by_b[k]))
    return pairs


def _index(m: ModelData) -> tuple[dict[str, Element], set[str]]:
    idx = m.index
    return idx.by_global_id, set(idx.duplicate_ids)


def _brief(e: Element) -> dict[str, Any]:
    return {"global_id": e.global_id, "ifc_class": e.ifc_class, "name": e.name, "storey": e.storey_name}


def _diff(x: Element, y: Element, opts: CompareOptions) -> ElementDiff:
    d = ElementDiff(global_id=y.global_id or "", ifc_class=y.ifc_class, name=y.name)
    for attr in ("ifc_class", "name", "long_name", "object_type", "predefined_type", "type_name", "tag"):
        if getattr(x, attr) != getattr(y, attr):
            d.changes.append(Change(f"identity:{attr}", getattr(x, attr), getattr(y, attr)))
    if x.type_id != y.type_id and x.type_name == y.type_name:
        d.changes.append(Change("type:assignment", x.type_id, y.type_id))
    if (x.storey_id, x.container_id) != (y.storey_id, y.container_id):
        d.changes.append(Change("spatial:storey", x.storey_name, y.storey_name))
    if x.aggregate_parent_id != y.aggregate_parent_id:
        d.changes.append(Change("relationship:aggregate", x.aggregate_parent_id, y.aggregate_parent_id))
    if x.host_id != y.host_id:
        d.changes.append(Change("relationship:host", x.host_id, y.host_id))
    ca = sorted((c.system or "", c.identification or "", c.name or "") for c in x.classifications)
    cb = sorted((c.system or "", c.identification or "", c.name or "") for c in y.classifications)
    if ca != cb:
        d.changes.append(Change("classification", [_cls_label(c) for c in ca], [_cls_label(c) for c in cb]))
    if sorted(x.materials) != sorted(y.materials):
        d.changes.append(Change("material", x.materials, y.materials))
    for pset in sorted(set(x.properties) | set(y.properties)):
        pa, pb = x.properties.get(pset, {}), y.properties.get(pset, {})
        for prop in sorted(set(pa) | set(pb)):
            va, vb = pa.get(prop, _MISSING), pb.get(prop, _MISSING)
            if not _same(va, vb, opts.rel_tol, opts.abs_tol):
                d.changes.append(Change(f"property:{pset}.{prop}", _show(va), _show(vb)))
    qa = {(q.quantity_set, q.name): q for q in x.quantities}
    qb = {(q.quantity_set, q.name): q for q in y.quantities}
    for key in sorted(set(qa) | set(qb)):
        a, b = qa.get(key), qb.get(key)
        av = None if a is None else (a.si_value if a.si_value is not None else a.value)
        bv = None if b is None else (b.si_value if b.si_value is not None else b.value)
        if not _same(av, bv, opts.rel_tol, opts.quantity_tolerances.get(key[1], opts.abs_tol)):
            ref = b if b is not None else a
            unit = ref.unit if ref is not None else None
            if unit is None:
                d.changes.append(
                    Change(
                        f"quantity:{key[0]}.{key[1]}",
                        None if a is None else a.value,
                        None if b is None else b.value,
                    )
                )
            else:
                d.changes.append(Change(f"quantity:{key[0]}.{key[1]}", _with_unit(a), _with_unit(b)))
    return d


def _cls_label(c: tuple[str, str, str]) -> str:
    code = ":".join(filter(None, c[:2]))
    return f"{code} ({c[2]})" if c[2] else code


class _Missing:
    def __repr__(self) -> str:
        return "<missing>"


_MISSING = _Missing()


def _show(v: Any) -> Any:
    return None if v is _MISSING else v


def _with_unit(q: Any) -> Any:
    return None if q is None else f"{q.value} {q.unit}" if q.unit else q.value


def _same(a: Any, b: Any, rel_tol: float = _REL_TOL, abs_tol: float = _ABS_TOL) -> bool:
    if (
        isinstance(a, (int, float))
        and isinstance(b, (int, float))
        and not isinstance(a, bool)
        and not isinstance(b, bool)
    ):
        return math.isclose(float(a), float(b), rel_tol=rel_tol, abs_tol=abs_tol)
    return bool(a == b) and type(a) is type(b)
