"""Optional geometry diagnostics with IfcOpenShell's geometry engine (``ifcopenshell.geom``).

For each element (and optionally each space) the body representation is triangulated in world coordinates (metres)
and checked for:

==========================  =========================================================================
issue                       meaning
==========================  =========================================================================
``no-representation``       the element has no shape representation at all
``no-body-representation``  representations exist, but none is a 3D body (only Axis, FootPrint …)
``empty-representation``    a body representation without representation items
``unsupported-representation``  a body representation type the engine does not triangulate (for example
                            ``Annotation2D``) and that failed to process
``extraction-failed``       the geometry engine raised an error for this element
``empty-geometry``          processing succeeded but produced no vertices or faces
``invalid-bounding-box``    non-finite coordinates, or minimum greater than maximum
``large-coordinates``       a vertex further from the origin than ``max_coordinate_m`` (default 100 km); such
                            models can lose precision in viewers and render engines
``degenerate-geometry``     the bounding box is (near) zero in at least one axis (a flat or line-like solid)
==========================  =========================================================================

These are **diagnostics of the geometry data** — they are not clash detection, not geometric alignment checks and
not engineering verification. Geometry processing is CPU-intensive; it is bounded by ``max_elements`` and
``time_budget_s`` (checked between elements: a single slow element is not interrupted), and elements that were not
checked because of a limit are reported.
"""

from __future__ import annotations

import math
import os
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bimora.ifc.loader import DEFAULT_MAX_BYTES, LoadedModel, load_model

#: Body representation types the IfcOpenShell geometry engine is documented to process.
BODY_TYPES = {
    "SweptSolid",
    "AdvancedSweptSolid",
    "Brep",
    "AdvancedBrep",
    "CSG",
    "Clipping",
    "SurfaceModel",
    "SolidModel",
    "Tessellation",
    "MappedRepresentation",
    "BoundingBox",
    "SectionedSpine",
    "AdvancedSurface",
    "Curve3D",
}
BODY_IDENTIFIERS = {"Body", "Facetation", "Body-Fallback"}
ISSUES = (
    "no-representation",
    "no-body-representation",
    "empty-representation",
    "unsupported-representation",
    "extraction-failed",
    "empty-geometry",
    "invalid-bounding-box",
    "large-coordinates",
    "degenerate-geometry",
)
SEVERITY = {
    "no-representation": "info",
    "no-body-representation": "info",
    "empty-representation": "warning",
    "unsupported-representation": "warning",
    "extraction-failed": "error",
    "empty-geometry": "warning",
    "invalid-bounding-box": "error",
    "large-coordinates": "warning",
    "degenerate-geometry": "warning",
}


@dataclass(frozen=True)
class GeometryLimits:
    max_elements: int = 20_000
    time_budget_s: float = 300.0
    max_coordinate_m: float = 100_000.0
    degenerate_tolerance_m: float = 1e-6
    include_spaces: bool = False


@dataclass(frozen=True)
class GeometryIssue:
    issue: str
    severity: str
    global_id: str | None
    ifc_class: str
    name: str | None
    step_id: int
    detail: str
    representation_types: list[str] = field(default_factory=list)


@dataclass
class GeometryResult:
    file_name: str
    checked: int
    with_geometry: int
    not_checked: int
    issues: list[GeometryIssue]
    bounds_m: dict[str, list[float]] | None
    elapsed_s: float
    limits: GeometryLimits
    stopped_by: str | None = None  # max_elements | time_budget_s
    disclaimer: str = (
        "Geometry data diagnostics with IfcOpenShell. Not clash detection, geometric alignment verification or "
        "engineering verification."
    )

    @property
    def counts(self) -> dict[str, int]:
        c = Counter(i.issue for i in self.issues)
        return {k: c[k] for k in ISSUES if c[k]}

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file_name,
            "disclaimer": self.disclaimer,
            "checked": self.checked,
            "with_geometry": self.with_geometry,
            "not_checked": self.not_checked,
            "stopped_by": self.stopped_by,
            "counts": self.counts,
            "bounds_m": self.bounds_m,
            "elapsed_s": round(self.elapsed_s, 3),
            "limits": asdict(self.limits),
            "issues": [asdict(i) for i in self.issues],
        }


def geometry_check(
    source: str | os.PathLike[str] | LoadedModel,
    limits: GeometryLimits | None = None,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allow_untested_schema: bool = False,
    progress: Callable[[str], None] | None = None,
) -> GeometryResult:
    """Run the geometry diagnostics on a model (path or an already opened :class:`LoadedModel`)."""
    import ifcopenshell.geom

    geom: Any = ifcopenshell.geom  # untyped C++ bindings
    lim = limits or GeometryLimits()
    loaded = (
        source
        if isinstance(source, LoadedModel)
        else load_model(
            Path(source),
            max_bytes=max_bytes,
            allow_untested_schema=allow_untested_schema,
            check_references=False,
        )
    )
    ifc = loaded.ifc
    settings = geom.settings()
    settings.set("use-world-coords", True)
    products = [
        e
        for e in ifc.by_type("IfcElement")
        if not e.is_a("IfcFeatureElement") and not e.is_a("IfcVirtualElement")
    ]
    if lim.include_spaces:
        products += list(ifc.by_type("IfcSpace"))
    products.sort(key=lambda e: e.id())
    issues: list[GeometryIssue] = []
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    start = time.perf_counter()
    checked = with_geometry = 0
    stopped_by = None
    for n, e in enumerate(products):
        if checked >= lim.max_elements:
            stopped_by = "max_elements"
            break
        if time.perf_counter() - start > lim.time_budget_s:
            stopped_by = "time_budget_s"
            break
        if progress and n and n % 500 == 0:
            progress(f"geometry: {n} of {len(products)} elements")
        checked += 1
        reps = _representations(e)
        labels = [f"{ident}:{rtype}" for ident, rtype, _ in reps]

        def add(kind: str, detail: str, e: Any = e, labels: list[str] = labels) -> None:
            issues.append(
                GeometryIssue(
                    kind, SEVERITY[kind], _s(e.GlobalId), e.is_a(), _s(e.Name), e.id(), detail, labels
                )
            )

        if not reps:
            add("no-representation", "The element has no shape representation.")
            continue
        bodies = [r for r in reps if r[0] in BODY_IDENTIFIERS or r[0] is None]
        if not bodies:
            add("no-body-representation", f"No 3D body representation ({', '.join(labels)}).")
            continue
        if all(r[2] == 0 for r in bodies):
            add("empty-representation", "The body representation has no representation items.")
            continue
        try:
            shape: Any = geom.create_shape(settings, e)
        except Exception as exc:  # the engine raises RuntimeError with a message
            unsupported = [r[1] or "?" for r in bodies if r[1] not in BODY_TYPES]
            if unsupported:
                add(
                    "unsupported-representation",
                    f"Representation type {', '.join(unsupported)} could not be processed.",
                )
            else:
                add("extraction-failed", _short(str(exc)) or type(exc).__name__)
            continue
        verts = shape.geometry.verts
        faces = shape.geometry.faces
        if not verts or not faces:
            add(
                "empty-geometry",
                f"Processing produced {len(verts) // 3} vertices and {len(faces) // 3} faces.",
            )
            continue
        with_geometry += 1
        xs, ys, zs = verts[0::3], verts[1::3], verts[2::3]
        emin = [min(xs), min(ys), min(zs)]
        emax = [max(xs), max(ys), max(zs)]
        if not all(math.isfinite(v) for v in emin + emax) or any(
            a > b for a, b in zip(emin, emax, strict=True)
        ):
            add("invalid-bounding-box", f"Bounding box {emin} - {emax} is not valid.")
            continue
        far = max(max(abs(v) for v in emin), max(abs(v) for v in emax))
        if far > lim.max_coordinate_m:
            add(
                "large-coordinates",
                f"Geometry lies up to {far:,.0f} m from the origin (limit {lim.max_coordinate_m:,.0f} m).",
            )
        extent = [b - a for a, b in zip(emin, emax, strict=True)]
        flat = [axis for axis, d in zip("xyz", extent, strict=True) if d <= lim.degenerate_tolerance_m]
        if flat:
            add(
                "degenerate-geometry",
                f"Bounding box has zero extent in {', '.join(flat)} ({_fmt(extent)} m).",
            )
        for i in range(3):
            lo[i] = min(lo[i], emin[i])
            hi[i] = max(hi[i], emax[i])
    not_checked = len(products) - checked
    bounds = (
        {"min": [round(v, 6) + 0.0 for v in lo], "max": [round(v, 6) + 0.0 for v in hi]}
        if with_geometry
        else None
    )
    return GeometryResult(
        file_name=loaded.path.name,
        checked=checked,
        with_geometry=with_geometry,
        not_checked=not_checked,
        issues=issues,
        bounds_m=bounds,
        elapsed_s=time.perf_counter() - start,
        limits=lim,
        stopped_by=stopped_by,
    )


def _representations(e: Any) -> list[tuple[str | None, str | None, int]]:
    rep = getattr(e, "Representation", None)
    if rep is None:
        return []
    out = []
    for r in getattr(rep, "Representations", None) or ():
        out.append((_s(r.RepresentationIdentifier), _s(r.RepresentationType), len(r.Items or ())))
    return out


def _s(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _short(message: str) -> str:
    first = message.strip().splitlines()[0] if message.strip() else ""
    return first.split(" Product:")[0][:200]


def _fmt(values: list[float]) -> str:
    return " x ".join(f"{v:.6g}" for v in values)


def render_text(r: GeometryResult) -> str:
    lines = [
        f"{r.file_name}: geometry diagnostics ({r.checked} checked, {r.with_geometry} with body geometry"
        + (f", {r.not_checked} not checked: limit {r.stopped_by}" if r.not_checked else "")
        + ")",
        r.disclaimer,
    ]
    if r.bounds_m:
        lines.append(f"Model bounds (m): min {_fmt(r.bounds_m['min'])}  max {_fmt(r.bounds_m['max'])}")
    lines.append("Issues: " + (", ".join(f"{k} {v}" for k, v in r.counts.items()) or "none"))
    for i in r.issues:
        lines.append(
            f"[{i.severity.upper():7}] {i.issue} {i.ifc_class} {i.global_id or '#' + str(i.step_id)} {i.name or ''}: {i.detail}"
        )
    return "\n".join(lines)
