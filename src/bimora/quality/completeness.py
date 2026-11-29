"""Information completeness: how much of the *required* information a model contains.

Requirements come from the validation configuration / profile, so a score always refers to a stated set of
requirements:

=====================  ==================================================================================
dimension              one check per …
=====================  ==================================================================================
``properties``         element x required property (``required_properties``); satisfied when the property
                       exists with a non-empty value
``classification``     element of a class in ``classification_required_for``; satisfied by ≥ 1 reference
``material``           element of a class in ``material_required_for``; satisfied by ≥ 1 material
``spatial``            element (satisfied when it is on a storey, or — in models without buildings — in a facility
                       part or another spatial structure) and space (satisfied when it is on a storey)
``quantities``         element x required quantity group (``required_quantities``); satisfied when one quantity
                       of the group is declared with a positive value
``asset_identifier``   element of a class in ``asset_identifier_required_for``; satisfied by a value from
                       ``asset_identifier_sources``
``documents``          element of a class in ``document_required_for``; satisfied by ≥ 1 document reference
=====================  ==================================================================================

Score of a group (dimension, storey, class …) = satisfied checks / applicable checks x 100, rounded to one decimal.
The overall score is the same ratio over all checks (every check has the same weight). A group without applicable
checks has no score (``None``), never 100. The list of unsatisfied checks is always returned so every score can be
traced back to the missing information.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bimora.ifc.model import Element, ModelData
from bimora.validation.config import DEFAULT_CONFIG, load_config
from bimora.validation.rules_qa import asset_identifier

DIMENSIONS = (
    "properties",
    "classification",
    "material",
    "spatial",
    "quantities",
    "asset_identifier",
    "documents",
)
GROUPINGS = ("dimension", "project", "building", "storey", "space", "ifc_class", "discipline")
FORMULA = (
    "score = satisfied checks / applicable checks x 100 (one decimal); overall = same ratio over all checks; "
    "no applicable checks -> no score"
)


@dataclass(frozen=True)
class Check:
    dimension: str
    requirement: str
    satisfied: bool
    global_id: str | None
    ifc_class: str
    name: str | None
    storey: str | None
    building: str | None
    space: str | None
    discipline: str


@dataclass
class GroupScore:
    applicable: int = 0
    satisfied: int = 0

    @property
    def missing(self) -> int:
        return self.applicable - self.satisfied

    @property
    def score(self) -> float | None:
        return round(self.satisfied / self.applicable * 100, 1) if self.applicable else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "applicable": self.applicable,
            "satisfied": self.satisfied,
            "missing": self.missing,
            "score": self.score,
        }


@dataclass
class CompletenessResult:
    file_name: str
    profile: dict[str, Any]
    checks: list[Check]
    formula: str = FORMULA
    groups: dict[str, dict[str, GroupScore]] = field(default_factory=dict)

    @property
    def overall(self) -> GroupScore:
        g = GroupScore()
        for c in self.checks:
            g.applicable += 1
            g.satisfied += c.satisfied
        return g

    def missing(self, dimension: str | None = None) -> list[Check]:
        return [c for c in self.checks if not c.satisfied and (dimension is None or c.dimension == dimension)]

    def to_dict(self, include_checks: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "file": self.file_name,
            "profile": self.profile,
            "formula": self.formula,
            "overall": self.overall.to_dict(),
            "by": {k: {name: g.to_dict() for name, g in v.items()} for k, v in self.groups.items()},
            "missing": [asdict(c) for c in self.missing()],
            "note": "Scores measure the presence of the information required by the profile, not the correctness "
            "of values and not design quality.",
        }
        if include_checks:
            out["checks"] = [asdict(c) for c in self.checks]
        return out


def completeness(model: ModelData, config: dict[str, Any] | str | Path | None = None) -> CompletenessResult:
    """Measure information completeness of ``model`` against the requirements in ``config`` (profile)."""
    cfg = config if isinstance(config, dict) else load_config(config)
    cfg = {**DEFAULT_CONFIG, **cfg}
    nodes = {n.global_id: n for n in model.spatial if n.global_id}
    disciplines: dict[str, str] = cfg["disciplines"]
    has_buildings = bool(model.buildings)
    checks: list[Check] = []

    def building_of(storey_id: str | None, container_id: str | None) -> str | None:
        gid = storey_id or container_id
        seen = 0
        while gid and seen < 32:
            n = nodes.get(gid)
            if n is None:
                return None
            if n.kind == "facility":
                return n.name or n.global_id
            gid = n.parent_id
            seen += 1
        return None

    def add(e: Element, dimension: str, requirement: str, ok: bool) -> None:
        space = e.container_name if e.container_class == "IfcSpace" else None
        checks.append(
            Check(
                dimension=dimension,
                requirement=requirement,
                satisfied=ok,
                global_id=e.global_id,
                ifc_class=e.ifc_class,
                name=e.name,
                storey=e.storey_name,
                building=building_of(e.storey_id, e.container_id),
                space=e.name if e.ifc_class == "IfcSpace" else space,
                discipline=disciplines.get(e.ifc_class, e.discipline),
            )
        )

    req_props: dict[str, list[str]] = cfg["required_properties"]
    req_q: dict[str, list[list[str]]] = cfg["required_quantities"]
    cls_req = set(cfg["classification_required_for"])
    mat_req = set(cfg["material_required_for"])
    asset_req = set(cfg["asset_identifier_required_for"])
    doc_req = set(cfg["document_required_for"])
    sources: list[str] = cfg["asset_identifier_sources"]
    for e in [*model.elements, *model.spaces]:
        for ref in req_props.get(e.ifc_class, []):
            pset, _, prop = ref.partition(".")
            value = e.properties.get(pset, {}).get(prop)
            add(
                e, "properties", ref, value is not None and not (isinstance(value, str) and not value.strip())
            )
        if e.ifc_class in cls_req:
            add(e, "classification", "classification reference", bool(e.classifications))
        if e.ifc_class in mat_req and e.ifc_class != "IfcSpace":
            add(e, "material", "material", bool(e.materials))
        for group in req_q.get(e.ifc_class, []):
            ok = any(q.name in group and q.value is not None and q.value > 0 for q in e.quantities)
            add(e, "quantities", " | ".join(group), ok)
        if e.ifc_class in asset_req:
            add(e, "asset_identifier", " | ".join(sources), asset_identifier(e, sources) is not None)
        if e.ifc_class in doc_req:
            add(e, "documents", "document reference", bool(e.documents))
        if e.ifc_class == "IfcSpace" or has_buildings:
            add(e, "spatial", "building storey", e.storey_id is not None)
        else:
            add(e, "spatial", "spatial container", e.container_id is not None)
    result = CompletenessResult(
        file_name=model.file_name, profile=dict(cfg.get("profile") or {}), checks=checks
    )
    project_name = model.project.get("name") or model.file_name
    keys: dict[str, Callable[[Check], str | None]] = {
        "dimension": lambda c: c.dimension,
        "project": lambda _c: project_name,
        "building": lambda c: c.building or "(not in a building)",
        "storey": lambda c: c.storey or "(no storey)",
        "space": lambda c: c.space,
        "ifc_class": lambda c: c.ifc_class,
        "discipline": lambda c: c.discipline,
    }
    for grouping, key in keys.items():
        groups: dict[str, GroupScore] = defaultdict(GroupScore)
        if grouping == "dimension":
            for d in DIMENSIONS:
                groups[d]  # every dimension is listed, with score None when nothing applies
        for c in checks:
            k = key(c)
            if k is None:
                continue
            g = groups[k]
            g.applicable += 1
            g.satisfied += c.satisfied
        result.groups[grouping] = dict(sorted(groups.items()) if grouping != "dimension" else groups.items())
    return result


def render_text(result: CompletenessResult) -> str:
    o = result.overall
    lines = [
        f"{result.file_name}: information completeness against profile '{result.profile.get('name', 'default')}'",
        f"Overall: {_pct(o.score)} ({o.satisfied} of {o.applicable} required items present)",
        f"Formula: {result.formula}",
        "",
        f"{'Dimension':<20}{'present':>9}{'required':>10}{'score':>9}",
    ]
    for name, g in result.groups["dimension"].items():
        lines.append(f"{name:<20}{g.satisfied:>9}{g.applicable:>10}{_pct(g.score):>9}")
    for grouping in ("storey", "ifc_class", "discipline"):
        lines.append("")
        lines.append(f"{'By ' + grouping.replace('_', ' '):<28}{'present':>9}{'required':>10}{'score':>9}")
        for name, g in result.groups[grouping].items():
            lines.append(f"{name[:27]:<28}{g.satisfied:>9}{g.applicable:>10}{_pct(g.score):>9}")
    missing = result.missing()
    if missing:
        lines.append("")
        lines.append(f"Missing information ({len(missing)}):")
        for c in missing[:50]:
            lines.append(
                f"  {c.ifc_class} {c.global_id or ''} {c.name or ''}: {c.dimension} - {c.requirement}".rstrip()
            )
        if len(missing) > 50:
            lines.append(f"  ... {len(missing) - 50} more (use --json for the full list)")
    return "\n".join(lines)


def _pct(score: float | None) -> str:
    return "n/a" if score is None else f"{score:.1f}%"
