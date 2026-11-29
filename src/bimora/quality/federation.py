"""Federated analysis of several IFC models (for example architecture, structure and MEP of one project).

Reads every model, never merges or modifies them, and reports:

* an inventory per model (schema, project, units, hierarchy and element counts, discipline breakdown);
* identifier checks across models: GlobalIds used by more than one model, and shared / differing project GlobalIds;
* spatial hierarchy comparison: building, storey names and storey elevations (converted to metres) per model;
* unit consistency: length / area / volume units per model;
* coordinate-system metadata: map conversion, projected CRS, site reference and true north as declared.

Every finding names the source models it concerns. Comparing declared coordinate metadata is **not** a check that
the models are geometrically aligned; no geometry is read.
"""

from __future__ import annotations

import math
import os
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bimora.ifc.georef import DISCIPLINES
from bimora.ifc.model import ModelData
from bimora.validation.config import SEVERITIES

#: Two storey elevations are "the same level" when they differ by less than this (metres).
ELEVATION_TOLERANCE_M = 0.01


@dataclass(frozen=True)
class FederatedFinding:
    check: str  # duplicate-id | project | units | storeys | buildings | coordinates | schema
    severity: str
    description: str
    models: list[str]  # source model attribution (file names)
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class FederationResult:
    models: list[dict[str, Any]]
    findings: list[FederatedFinding]
    storey_matrix: list[dict[str, Any]]
    disclaimer: str = (
        "Federated metadata analysis. Source files are read only and never merged or modified. Coordinate metadata "
        "is compared as declared; this is not geometric alignment verification or clash detection."
    )

    @property
    def counts(self) -> dict[str, int]:
        c = Counter(f.severity for f in self.findings)
        return {s: c.get(s, 0) for s in SEVERITIES}

    def to_dict(self) -> dict[str, Any]:
        return {
            "disclaimer": self.disclaimer,
            "models": self.models,
            "counts": self.counts,
            "findings": [asdict(f) for f in self.findings],
            "storey_matrix": self.storey_matrix,
        }


def load_models(
    paths: Sequence[str | os.PathLike[str]],
    *,
    jobs: int = 1,
    progress: Callable[[str], None] | None = None,
    **load: Any,
) -> list[ModelData]:
    """Read several models; ``jobs > 1`` reads them in parallel worker processes."""
    from bimora.ifc.extract import read_model

    files = [Path(p) for p in paths]
    if jobs <= 1 or len(files) < 2:
        out = []
        for i, p in enumerate(files, 1):
            if progress:
                progress(f"reading {p.name} ({i}/{len(files)})")
            out.append(read_model(p, **load))
        return out
    with ProcessPoolExecutor(max_workers=min(jobs, len(files))) as pool:
        futures = [pool.submit(_read, str(p), load) for p in files]
        results = []
        for i, (p, fut) in enumerate(zip(files, futures, strict=True), 1):
            results.append(fut.result())
            if progress:
                progress(f"read {p.name} ({i}/{len(files)})")
        return results


def _read(path: str, load: dict[str, Any]) -> ModelData:
    from bimora.ifc.extract import read_model

    return read_model(path, **load)


def federate(
    models: Sequence[ModelData],
    disciplines: Sequence[str | None] | None = None,
    labels: Sequence[str] | None = None,
) -> FederationResult:
    """Analyse ``models`` together. ``disciplines`` (one per model) overrides the per-element discipline."""
    if len(models) < 2:
        raise ValueError("federated analysis needs at least two models")
    names = list(labels) if labels else _unique_names([m.file_name for m in models])
    discs = list(disciplines) if disciplines else [None] * len(models)
    if len(discs) != len(models) or len(names) != len(models):
        raise ValueError("give one discipline / label per model")
    for d in discs:
        if d is not None and d not in DISCIPLINES:
            raise ValueError(f"unknown discipline '{d}' (use {', '.join(DISCIPLINES)})")
    findings: list[FederatedFinding] = []
    inventory = [_inventory(m, n, d) for m, n, d in zip(models, names, discs, strict=True)]
    findings += _duplicate_ids(models, names)
    findings += _projects(models, names)
    findings += _schemas(models, names)
    findings += _units(models, names)
    findings += _buildings(models, names)
    matrix, storey_findings = _storeys(models, names)
    findings += storey_findings
    findings += _coordinates(models, names)
    rank = {s: i for i, s in enumerate(SEVERITIES)}
    findings.sort(key=lambda f: (-rank[f.severity], f.check, f.description))
    return FederationResult(models=inventory, findings=findings, storey_matrix=matrix)


def _unique_names(names: list[str]) -> list[str]:
    seen: Counter[str] = Counter()
    out = []
    for n in names:
        seen[n] += 1
        out.append(n if seen[n] == 1 else f"{n} ({seen[n]})")
    return out


def _inventory(m: ModelData, label: str, discipline: str | None) -> dict[str, Any]:
    by_disc = Counter(discipline or e.discipline for e in m.elements)
    return {
        "model": label,
        "file": m.file_name,
        "discipline": discipline or (by_disc.most_common(1)[0][0] if by_disc else "other"),
        "discipline_source": "given" if discipline else "derived from element classes",
        "schema": m.schema,
        "project": {"name": m.project.get("name"), "global_id": m.project.get("global_id")},
        "measurement_system": m.measurement_system,
        "length_unit": (m.units.get("LENGTHUNIT") or {}).get("symbol")
        or (m.units.get("LENGTHUNIT") or {}).get("name"),
        "counts": {
            "sites": len(m.by_class("IfcSite")),
            "buildings": len(m.buildings),
            "facilities": len(m.facilities),
            "storeys": len(m.storeys),
            "spaces": len(m.spaces),
            "elements": len(m.elements),
        },
        "elements_by_discipline": dict(sorted(by_disc.items())),
        "elements_by_class": dict(sorted(Counter(e.ifc_class for e in m.elements).items())),
        "coordinates": m.coordinates,
    }


def _duplicate_ids(models: Sequence[ModelData], names: list[str]) -> list[FederatedFinding]:
    owners: dict[str, list[int]] = defaultdict(list)
    for i, m in enumerate(models):
        for gid in {e.global_id for e in [*m.elements, *m.spaces] if e.global_id}:
            owners[gid].append(i)
    out = []
    shared = {g: idx for g, idx in owners.items() if len(idx) > 1}
    for gid, idx in sorted(shared.items())[:500]:
        classes = []
        for i in idx:
            e = models[i].index.by_global_id.get(gid)
            classes.append(f"{names[i]}: {e.ifc_class if e else '?'} '{(e.name if e else '') or ''}'")
        out.append(
            FederatedFinding(
                "duplicate-id",
                "error",
                f"GlobalId {gid} is used in {len(idx)} models ({'; '.join(classes)}).",
                [names[i] for i in idx],
                {"global_id": gid},
            )
        )
    if len(shared) > 500:
        out.append(
            FederatedFinding(
                "duplicate-id",
                "error",
                f"{len(shared)} GlobalIds are shared between models (first 500 listed).",
                sorted({names[i] for idx in shared.values() for i in idx}),
                {"total": len(shared)},
            )
        )
    return out


def _projects(models: Sequence[ModelData], names: list[str]) -> list[FederatedFinding]:
    by_project = defaultdict(list)
    for m, n in zip(models, names, strict=True):
        by_project[(m.project.get("global_id"), m.project.get("name"))].append(n)
    if len(by_project) <= 1:
        return []
    detail = {n: {"global_id": k[0], "name": k[1]} for k, ns in by_project.items() for n in ns}
    project_names = {k[1] for k in by_project}
    if len(project_names) > 1:
        return [
            FederatedFinding(
                "project",
                "warning",
                f"The models declare {len(project_names)} different project names: "
                + ", ".join(sorted(str(p) for p in project_names))
                + ".",
                list(names),
                detail,
            )
        ]
    return [
        FederatedFinding(
            "project",
            "info",
            "The models share a project name but use different project GlobalIds (usual for separate discipline "
            "files).",
            list(names),
            detail,
        )
    ]


def _schemas(models: Sequence[ModelData], names: list[str]) -> list[FederatedFinding]:
    schemas = {n: m.schema for m, n in zip(models, names, strict=True)}
    if len(set(schemas.values())) > 1:
        return [
            FederatedFinding(
                "schema",
                "info",
                "The models use different IFC schemas: "
                + ", ".join(f"{n} {s}" for n, s in schemas.items())
                + ".",
                list(names),
                schemas,
            )
        ]
    return []


def _units(models: Sequence[ModelData], names: list[str]) -> list[FederatedFinding]:
    out = []
    for unit_type in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT"):
        values = {}
        for m, n in zip(models, names, strict=True):
            u = m.units.get(unit_type)
            values[n] = (u.get("symbol") or u.get("name")) if u else None
        if len(set(values.values())) > 1:
            out.append(
                FederatedFinding(
                    "units",
                    "warning",
                    f"{unit_type.replace('UNIT', '').title()} units differ between models: "
                    + ", ".join(f"{n} {v or 'undeclared'}" for n, v in values.items())
                    + ". Values are converted by SI scale; check that the difference is intended.",
                    list(names),
                    values,
                )
            )
    return out


def _buildings(models: Sequence[ModelData], names: list[str]) -> list[FederatedFinding]:
    sets = {
        n: sorted({b.name or "(unnamed)" for b in m.facilities}) for m, n in zip(models, names, strict=True)
    }
    if len({tuple(v) for v in sets.values()}) > 1:
        return [
            FederatedFinding(
                "buildings",
                "warning",
                "Building / facility names differ between models: "
                + "; ".join(f"{n}: {', '.join(v) or 'none'}" for n, v in sets.items())
                + ".",
                list(names),
                sets,
            )
        ]
    return []


def _storeys(
    models: Sequence[ModelData], names: list[str]
) -> tuple[list[dict[str, Any]], list[FederatedFinding]]:
    """Storey matrix by name with elevations in metres; findings for missing storeys and differing elevations."""
    levels: dict[str, dict[str, float | None]] = defaultdict(dict)
    for m, n in zip(models, names, strict=True):
        scale = (m.units.get("LENGTHUNIT") or {}).get("si_scale")
        for s in m.storeys:
            key = s.name or "(unnamed)"
            elev = s.elevation * scale if s.elevation is not None and scale else None
            levels[key][n] = round(elev, 6) if elev is not None else None
    findings = []
    matrix = []
    for storey, per_model in sorted(levels.items(), key=lambda kv: _min_elev(kv[1])):
        matrix.append({"storey": storey, "elevation_m": {n: per_model.get(n) for n in names}})
        present = [n for n in names if n in per_model]
        missing = [n for n in names if n not in per_model]
        if missing and len(present) >= 1:
            findings.append(
                FederatedFinding(
                    "storeys",
                    "info",
                    f"Storey '{storey}' is in {', '.join(present)} but not in {', '.join(missing)}.",
                    present + missing,
                    {"storey": storey},
                )
            )
        elevations = [v for v in per_model.values() if v is not None]
        if len(elevations) > 1 and max(elevations) - min(elevations) > ELEVATION_TOLERANCE_M:
            findings.append(
                FederatedFinding(
                    "storeys",
                    "warning",
                    f"Storey '{storey}' has different elevations: "
                    + ", ".join(f"{n} {v:g} m" for n, v in per_model.items() if v is not None)
                    + f" (tolerance {ELEVATION_TOLERANCE_M} m).",
                    present,
                    {"storey": storey, "elevation_m": per_model},
                )
            )
    return matrix, findings


def _min_elev(values: dict[str, float | None]) -> float:
    present = [v for v in values.values() if v is not None]
    return min(present) if present else math.inf


def _coordinates(models: Sequence[ModelData], names: list[str]) -> list[FederatedFinding]:
    out = []
    for key, label in (
        ("map_conversion", "Map conversion (IfcMapConversion)"),
        ("projected_crs", "Projected CRS"),
        ("site_reference", "Site reference latitude / longitude / elevation"),
        ("true_north", "True north"),
        ("world_origin", "World coordinate system origin"),
    ):
        values = {n: m.coordinates.get(key) for m, n in zip(models, names, strict=True)}
        declared = {n: v for n, v in values.items() if v is not None}
        if not declared:
            continue
        if len(declared) < len(values):
            out.append(
                FederatedFinding(
                    "coordinates",
                    "warning" if key in ("map_conversion", "projected_crs") else "info",
                    f"{label} is declared in {', '.join(declared)} but not in "
                    f"{', '.join(n for n in names if n not in declared)}.",
                    list(names),
                    {"values": values},
                )
            )
        if len({repr(_rounded(v)) for v in declared.values()}) > 1:
            out.append(
                FederatedFinding(
                    "coordinates",
                    "warning",
                    f"{label} differs between models (metadata as declared; not a geometric alignment check).",
                    list(declared),
                    {"values": declared},
                )
            )
    return out


def _rounded(v: Any) -> Any:
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, dict):
        return {k: _rounded(x) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return [_rounded(x) for x in v]
    return v


def render_text(r: FederationResult) -> str:
    lines = [r.disclaimer, ""]
    lines.append(f"{'Model':<34}{'Discipline':<14}{'Schema':<9}{'Units':<8}{'Storeys':>8}{'Elements':>10}")
    for m in r.models:
        lines.append(
            f"{m['model'][:33]:<34}{m['discipline']:<14}{m['schema']:<9}{(m['length_unit'] or '-'):<8}"
            f"{m['counts']['storeys']:>8}{m['counts']['elements']:>10}"
        )
    if r.storey_matrix:
        lines.append("")
        lines.append("Storeys (elevation in m):")
        for row in r.storey_matrix:
            cells = ", ".join(f"{n}: {'-' if v is None else f'{v:g}'}" for n, v in row["elevation_m"].items())
            lines.append(f"  {row['storey']:<24}{cells}")
    lines.append("")
    lines.append("Findings: " + ", ".join(f"{n} {s}" for s, n in reversed(r.counts.items())))
    for f in r.findings:
        lines.append(f"[{f.severity.upper():8}] {f.check}: {f.description}")
    return "\n".join(lines)
