"""Metadata comparison between two revisions of an IFC model.

Elements and spaces are matched by IFC GlobalId. The comparison covers identity, names, property values,
classifications, materials, spatial assignment and declared quantities. It does **not** compare geometry and is
not clash detection.

Limitation: when an authoring tool regenerates GlobalIds between exports, matching fails and changed elements
appear as removed + added. A warning is raised when fewer than half of the elements can be matched.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from bimora.ifc.model import Element, ModelData

_REL_TOL = 1e-6


@dataclass
class Change:
    field: str
    before: Any
    after: Any


@dataclass
class ElementDiff:
    global_id: str
    ifc_class: str
    name: str | None
    changes: list[Change] = field(default_factory=list)

    @property
    def categories(self) -> list[str]:
        return sorted({c.field.split(":", 1)[0] for c in self.changes})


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

    @property
    def summary(self) -> dict[str, Any]:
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_a": self.file_a,
            "file_b": self.file_b,
            "schema_a": self.schema_a,
            "schema_b": self.schema_b,
            "method": "metadata comparison by IFC GlobalId (no geometry, not clash detection)",
            "summary": self.summary,
            "warnings": self.warnings,
            "added": self.added,
            "removed": self.removed,
            "changed": [asdict(d) | {"categories": d.categories} for d in self.changed],
        }


def compare_models(a: ModelData, b: ModelData) -> ComparisonResult:
    """Compare revision ``a`` (before) with revision ``b`` (after)."""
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
    added = [_brief(ib[g]) for g in sorted(set(ib) - set(ia))]
    removed = [_brief(ia[g]) for g in sorted(set(ia) - set(ib))]
    changed: list[ElementDiff] = []
    unchanged = 0
    common = sorted(set(ia) & set(ib))
    for g in common:
        diff = _diff(ia[g], ib[g])
        if diff.changes:
            changed.append(diff)
        else:
            unchanged += 1
    biggest = max(len(ia), len(ib))
    if biggest >= 10 and len(common) < biggest / 2:
        warnings.append(
            f"Only {len(common)} of {biggest} elements could be matched by GlobalId. The identifiers may have been "
            "regenerated between exports; added / removed results are then unreliable."
        )
    return ComparisonResult(
        a.file_name, b.file_name, a.schema, b.schema, added, removed, changed, unchanged, warnings
    )


def _index(m: ModelData) -> tuple[dict[str, Element], set[str]]:
    out: dict[str, Element] = {}
    dups: set[str] = set()
    for e in [*m.elements, *m.spaces]:
        if not e.global_id:
            continue
        if e.global_id in out:
            dups.add(e.global_id)
            continue
        out[e.global_id] = e
    return out, dups


def _brief(e: Element) -> dict[str, Any]:
    return {"global_id": e.global_id, "ifc_class": e.ifc_class, "name": e.name, "storey": e.storey_name}


def _diff(x: Element, y: Element) -> ElementDiff:
    d = ElementDiff(global_id=y.global_id or "", ifc_class=y.ifc_class, name=y.name)
    for attr in ("ifc_class", "name", "long_name", "object_type", "predefined_type", "type_name", "tag"):
        if getattr(x, attr) != getattr(y, attr):
            d.changes.append(Change(f"identity:{attr}", getattr(x, attr), getattr(y, attr)))
    if (x.storey_id, x.container_id) != (y.storey_id, y.container_id):
        d.changes.append(Change("spatial:storey", x.storey_name, y.storey_name))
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
            if not _same(va, vb):
                d.changes.append(Change(f"property:{pset}.{prop}", _show(va), _show(vb)))
    qa = {(q.quantity_set, q.name): q for q in x.quantities}
    qb = {(q.quantity_set, q.name): q for q in y.quantities}
    for key in sorted(set(qa) | set(qb)):
        a, b = qa.get(key), qb.get(key)
        av = None if a is None else (a.si_value if a.si_value is not None else a.value)
        bv = None if b is None else (b.si_value if b.si_value is not None else b.value)
        if not _same(av, bv):
            ref = b if b is not None else a
            unit = ref.unit if ref is not None else None
            d.changes.append(
                Change(
                    f"quantity:{key[0]}.{key[1]}",
                    None if a is None else a.value,
                    None if b is None else b.value,
                )
                if unit is None
                else Change(f"quantity:{key[0]}.{key[1]}", _with_unit(a), _with_unit(b))
            )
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


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=_REL_TOL, abs_tol=1e-12)
    if (
        isinstance(a, (int, float))
        and isinstance(b, (int, float))
        and not isinstance(a, bool)
        and not isinstance(b, bool)
    ):
        return math.isclose(float(a), float(b), rel_tol=_REL_TOL, abs_tol=1e-12)
    return bool(a == b) and type(a) is type(b)
