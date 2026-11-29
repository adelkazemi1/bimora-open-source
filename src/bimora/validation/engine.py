"""Rule-based architectural data validation.

.. important::
   Validation checks the completeness and consistency of the information in a model against configurable
   rules. It is **not** building-code compliance checking, engineering approval or professional design
   verification, and a model without findings is not thereby approved for any purpose.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bimora.ifc.model import Element, ModelData
from bimora.validation import rules_qa as qa
from bimora.validation.config import DEFAULT_CONFIG, SEVERITIES, load_config

DISCLAIMER = (
    "Automated data-quality checks only. Not building-code compliance, engineering approval or professional "
    "design verification."
)
_GUID_RE = re.compile(r"^[0-9A-Za-z_$]{22}$")
_RANK = {s: i for i, s in enumerate(SEVERITIES)}


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    element_id: str | None
    ifc_class: str | None
    element_name: str | None
    description: str
    source_property: str | None
    recommendation: str
    # v0.3.0
    category: str = ""  # identifiers, spatial, properties, quantities, units, classification, material, ...
    source_file: str | None = None  # model the finding comes from
    step_id: int | None = None  # STEP instance id (#123) of the subject
    rule_title: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    severity: str
    check: Callable[[ModelData, dict[str, Any]], Iterable[tuple[Any, str, str | None, str]]]
    category: str = "general"
    default_enabled: bool = True  # False: opt-in (enabled by profiles)


@dataclass
class ValidationResult:
    file_name: str
    findings: list[Finding]
    rules_run: list[str]
    config: dict[str, Any] = field(default_factory=dict)
    disclaimer: str = DISCLAIMER

    @property
    def counts(self) -> dict[str, int]:
        c = Counter(f.severity for f in self.findings)
        return {s: c.get(s, 0) for s in SEVERITIES}

    @property
    def profile(self) -> dict[str, Any]:
        return dict(self.config.get("profile") or {"name": "default", "title": "Default rules", "chain": []})

    def by_rule(self) -> dict[str, int]:
        return dict(sorted(Counter(f.rule_id for f in self.findings).items()))

    def by_category(self) -> dict[str, int]:
        return dict(sorted(Counter(f.category for f in self.findings).items()))

    def at_least(self, severity: str) -> list[Finding]:
        """Findings with this severity or a more severe one."""
        return [f for f in self.findings if _RANK[f.severity] >= _RANK[severity]]

    def to_dict(self, min_severity: str = "info") -> dict[str, Any]:
        return {
            "file": self.file_name,
            "disclaimer": self.disclaimer,
            "profile": self.profile,
            "rules_run": self.rules_run,
            "counts": self.counts,
            "by_rule": self.by_rule(),
            "by_category": self.by_category(),
            "findings": [f.to_dict() for f in self.at_least(min_severity)],
        }


# ── rule implementations: each yields (subject, description, source_property, recommendation) ──


def _all_items(m: ModelData) -> Iterator[Any]:
    yield from m.spatial
    yield from m.elements
    # spaces appear in m.spatial (hierarchy) and m.spaces (information); identifiers are checked once


def _missing_ids(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    for item in _all_items(m):
        gid = item.global_id
        if not gid:
            yield (
                item,
                "Entity has no GlobalId.",
                "GlobalId",
                "Assign a unique 22-character IFC GlobalId in the authoring tool.",
            )
        elif not _GUID_RE.match(gid):
            yield (
                item,
                f"GlobalId '{gid}' is not a valid 22-character IFC GlobalId.",
                "GlobalId",
                "Re-export so that GlobalIds use the IFC base64 encoding.",
            )


def _duplicate_ids(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    seen: dict[str, list[Any]] = defaultdict(list)
    for item in _all_items(m):
        if item.global_id:
            seen[item.global_id].append(item)
    for gid, items in seen.items():
        if len(items) > 1:
            classes = ", ".join(f"{i.ifc_class} #{i.step_id}" for i in items)
            for item in items:
                yield (
                    item,
                    f"GlobalId '{gid}' is used by {len(items)} entities ({classes}).",
                    "GlobalId",
                    "Give every entity its own GlobalId; duplicates break revision comparison and issue tracking.",
                )


def _building_names(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    if not m.facilities:
        yield (
            None,
            "The model contains no IfcBuilding (or, in IFC4X3, other IfcFacility such as a bridge or road).",
            None,
            "Add a building or facility to the spatial structure (Project → Site → Building / Facility).",
        )
    for b in m.facilities:
        if not b.name:
            label = "Building" if b.ifc_class == "IfcBuilding" else f"Facility ({b.ifc_class})"
            yield (
                b,
                f"{label} has no name.",
                "Name",
                "Name the building or facility in the authoring tool's project information.",
            )


def _storey_names(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    for s in m.storeys:
        if not s.name:
            yield (
                s,
                "Building storey has no name.",
                "Name",
                "Name every level (for example 'Ground Floor', 'Level 01').",
            )


def _room_names(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    for sp in m.spaces:
        if not sp.name and not sp.long_name:
            yield (
                sp,
                "Space has neither a Name (number) nor a LongName.",
                "Name / LongName",
                "Give each room a number (Name) and a descriptive LongName.",
            )
        elif not sp.long_name:
            yield (
                sp,
                f"Space '{sp.name}' has no LongName.",
                "LongName",
                "Add a descriptive room name (LongName).",
            )


def _missing_values(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    for e in [*m.elements, *m.spaces]:
        for pset, props in e.properties.items():
            for name, value in props.items():
                if value is None or (isinstance(value, str) and not value.strip()):
                    yield (
                        e,
                        f"Property '{pset}.{name}' is present but has no value.",
                        f"{pset}.{name}",
                        "Enter the value or remove the empty property.",
                    )


def _spatial_relationships(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    projects = m.by_class("IfcProject")
    if len(projects) != 1:
        yield (
            None,
            f"The model contains {len(projects)} IfcProject entities (exactly one is expected).",
            None,
            "Export a single project per file.",
        )
    # expected aggregation parents, by spatial kind (IFC4X3 adds facilities and facility parts)
    expected_parent: dict[str, tuple[set[str], str]] = {
        "site": ({"project"}, "IfcProject"),
        "facility": ({"site", "project", "facility"}, "IfcSite or IfcProject"),
        "facility-part": ({"facility", "facility-part"}, "a facility or facility part"),
        "storey": ({"facility"}, "IfcBuilding"),
        "space": (
            {"storey", "facility", "facility-part", "space", "site"},
            "a storey, building, facility part or space",
        ),
    }
    for n in m.spatial:
        rule = expected_parent.get(n.kind)
        if rule is None:
            continue
        kinds, label = rule
        bad_storey_parent = n.kind == "storey" and n.parent_class not in (None, "IfcBuilding")
        if n.parent_class is None:
            yield (
                n,
                f"{n.ifc_class} is not part of the spatial hierarchy (no IfcRelAggregates parent).",
                "Decomposes",
                f"Aggregate it under {label}.",
            )
        elif n.parent_kind not in kinds or bad_storey_parent:
            yield (
                n,
                f"{n.ifc_class} is aggregated under {n.parent_class}; expected {label}.",
                "Decomposes",
                "Fix the spatial hierarchy in the authoring tool.",
            )
    for e in m.elements:
        if len(e.containers) > 1:
            yield (
                e,
                f"Element is contained in {len(e.containers)} spatial structures.",
                "ContainedInStructure",
                "Contain each element in exactly one storey or space.",
            )
        elif e.container_id is None:
            yield (
                e,
                "Element is not contained in any storey or space.",
                "ContainedInStructure",
                "Assign the element to a building storey.",
            )


def _units(m: ModelData, _c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    if not m.units:
        yield (
            None,
            "The project declares no units (IfcUnitAssignment).",
            "IfcProject.UnitsInContext",
            "Export with project units assigned.",
        )
        return
    for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT"):
        if t not in m.units:
            yield (
                None,
                f"No project {t} is declared.",
                "IfcProject.UnitsInContext",
                "Declare length, area and volume units.",
            )
    if m.measurement_system == "mixed":
        detail = ", ".join(
            f"{k}={v['name']}"
            for k, v in sorted(m.units.items())
            if k in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")
        )
        yield (
            None,
            f"Length, area and volume units mix metric and imperial ({detail}).",
            "IfcProject.UnitsInContext",
            "Use one measurement system for length, area and volume.",
        )


def _classifications(m: ModelData, c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    classes = set(c["classification_required_for"])
    for e in [*m.elements, *m.spaces]:
        if e.ifc_class in classes and not e.classifications:
            yield (
                e,
                f"{e.ifc_class} has no classification reference.",
                "HasAssociations (IfcRelAssociatesClassification)",
                "Assign a classification code from the project's classification system.",
            )


def _materials(m: ModelData, c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    classes = set(c["material_required_for"])
    for e in m.elements:
        if e.ifc_class in classes and not e.materials:
            yield (
                e,
                f"{e.ifc_class} has no material assigned.",
                "HasAssociations (IfcRelAssociatesMaterial)",
                "Assign a material or material layer set.",
            )


def _psets(m: ModelData, c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    required: dict[str, list[str]] = c["required_properties"]
    for e in [*m.elements, *m.spaces]:
        for ref in required.get(e.ifc_class, []):
            pset, _, prop = ref.partition(".")
            if pset not in e.properties:
                yield (
                    e,
                    f"Property set '{pset}' is missing (required: {ref}).",
                    ref,
                    f"Add {pset} with {prop}.",
                )
            elif prop not in e.properties[pset]:
                yield e, f"Property '{ref}' is missing.", ref, f"Add {prop} to {pset}."


def _quantities(m: ModelData, c: dict[str, Any]) -> Iterator[tuple[Any, str, str | None, str]]:
    required: dict[str, list[list[str]]] = c["required_quantities"]
    for e in [*m.elements, *m.spaces]:
        for q in e.quantities:
            if q.value is None:
                yield (
                    e,
                    f"Quantity '{q.quantity_set}.{q.name}' has no numeric value.",
                    f"{q.quantity_set}.{q.name}",
                    "Re-export base quantities.",
                )
            elif q.value < 0:
                yield (
                    e,
                    f"Quantity '{q.quantity_set}.{q.name}' is negative ({q.value}).",
                    f"{q.quantity_set}.{q.name}",
                    "Check the element and re-export quantities.",
                )
        for group in required.get(e.ifc_class, []):
            if not any(q.name in group and q.value is not None and q.value > 0 for q in e.quantities):
                yield (
                    e,
                    f"None of the quantities {', '.join(group)} is declared with a positive value.",
                    " / ".join(group),
                    "Enable base quantities (for example Qto_*BaseQuantities) in the IFC export.",
                )


RULES: list[Rule] = [
    Rule("BIM001", "Missing or invalid element identifier", "error", _missing_ids, "identifiers"),
    Rule("BIM002", "Duplicate identifier", "error", _duplicate_ids, "identifiers"),
    Rule("BIM003", "Missing building or facility name", "warning", _building_names, "naming"),
    Rule("BIM004", "Missing floor name", "warning", _storey_names, "naming"),
    Rule("BIM005", "Missing room name", "warning", _room_names, "spaces"),
    Rule("BIM006", "Missing property value", "warning", _missing_values, "properties"),
    Rule("BIM007", "Invalid spatial relationship", "error", _spatial_relationships, "spatial"),
    Rule("BIM008", "Inconsistent or missing units", "error", _units, "units"),
    Rule("BIM009", "Missing classification", "warning", _classifications, "classification"),
    Rule("BIM010", "Missing material", "warning", _materials, "material"),
    Rule("BIM011", "Incomplete property set", "warning", _psets, "properties"),
    Rule("BIM012", "Invalid or missing quantity", "warning", _quantities, "quantities"),
    # v0.3.0 quality-assurance rules: opt-in, enabled by profiles and `bimora quality`
    Rule("BIM013", "Orphaned element", "error", qa.orphaned, "spatial", False),
    Rule("BIM014", "Missing building storey assignment", "warning", qa.storey_assignment, "spatial", False),
    Rule(
        "BIM015",
        "Containment in a detached spatial structure",
        "error",
        qa.detached_container,
        "spatial",
        False,
    ),
    Rule("BIM016", "Invalid property type", "warning", qa.property_types, "properties", False),
    Rule("BIM017", "Invalid quantity value", "warning", qa.quantity_values, "quantities", False),
    Rule("BIM018", "Inconsistent quantity unit", "info", qa.quantity_units, "units", False),
    Rule("BIM019", "Incomplete space information", "warning", qa.space_information, "spaces", False),
    Rule("BIM020", "Inconsistent element naming", "info", qa.naming, "naming", False),
    Rule("BIM021", "Broken relationship", "critical", qa.broken_relationships, "relationships", False),
    Rule("BIM022", "Invalid reference", "critical", qa.invalid_references, "relationships", False),
    Rule("BIM023", "Missing asset identifier", "warning", qa.asset_identifiers, "assets", False),
    Rule("BIM024", "Missing document reference", "info", qa.documents, "documents", False),
    Rule(
        "BIM025",
        "Schema conformance (IfcOpenShell validator)",
        "error",
        qa.schema_conformance,
        "schema",
        False,
    ),
]


def rule_catalog() -> list[dict[str, Any]]:
    """Rule ids, titles, categories and default severities (for documentation and ``bimora rules``)."""
    return [
        {
            "rule_id": r.rule_id,
            "title": r.title,
            "default_severity": r.severity,
            "category": r.category,
            "default_enabled": r.default_enabled,
        }
        for r in RULES
    ]


def validate(model: ModelData, config: dict[str, Any] | str | Path | None = None) -> ValidationResult:
    """Run every enabled rule over ``model``.

    Args:
        model: extracted model data.
        config: a configuration dict (already merged), a path to a JSON / TOML file, or ``None`` for defaults.
    """
    cfg = config if isinstance(config, dict) else load_config(config)
    cfg = {**DEFAULT_CONFIG, **cfg}  # dicts written for earlier versions lack the v0.3.0 keys
    findings: list[Finding] = []
    run: list[str] = []
    for rule in RULES:
        settings = cfg["rules"].get(rule.rule_id, {})
        if settings.get("enabled", rule.default_enabled) is False:
            continue
        if rule.rule_id == "BIM025" and model.schema_issues is None:
            continue  # the schema check was not run for this model
        run.append(rule.rule_id)
        severity = settings.get("severity", rule.severity)
        for subject, description, source, recommendation in rule.check(model, cfg):
            step = getattr(subject, "step_id", None) if subject is not None else None
            findings.append(
                Finding(
                    rule_id=rule.rule_id,
                    severity=severity,
                    element_id=_attr(subject, "global_id") or (f"#{step}" if step else None),
                    ifc_class=_attr(subject, "ifc_class"),
                    element_name=_attr(subject, "name"),
                    description=description,
                    source_property=source,
                    recommendation=recommendation,
                    category=rule.category,
                    source_file=model.file_name,
                    step_id=step if isinstance(step, int) and step > 0 else None,
                    rule_title=rule.title,
                )
            )
    findings.sort(key=lambda f: (-_RANK[f.severity], f.rule_id, f.element_id or ""))
    return ValidationResult(file_name=model.file_name, findings=findings, rules_run=run, config=cfg)


def _attr(obj: Any, name: str) -> str | None:
    if obj is None:
        return None
    value = getattr(obj, name, None)
    return str(value) if value is not None else None


__all__ = ["DISCLAIMER", "RULES", "Element", "Finding", "ValidationResult", "rule_catalog", "validate"]
