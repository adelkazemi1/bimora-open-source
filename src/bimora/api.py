"""Public Python API.

Every function accepts either a path to an ``.ifc`` file or a :class:`~bimora.ifc.model.ModelData` that was
already extracted with :func:`read_model` (to avoid parsing the same file twice).

>>> from bimora import inspect_model, validate_model
>>> summary = inspect_model("examples/pavilion-ifc4.ifc")      # doctest: +SKIP
>>> results = validate_model("examples/pavilion-ifc4.ifc")     # doctest: +SKIP
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from bimora.ifc.extract import read_model
from bimora.ifc.loader import DEFAULT_MAX_BYTES
from bimora.ifc.model import ModelData
from bimora.interoperability import csv_export, json_export
from bimora.interoperability.compare import CompareOptions, ComparisonResult
from bimora.interoperability.compare import compare_models as _compare
from bimora.reporting import report as _report
from bimora.spatial import analysis
from bimora.validation.engine import Finding, ValidationResult, validate

if TYPE_CHECKING:  # imported lazily at run time (optional dependencies, start-up time)
    from bimora.geometry.diagnostics import GeometryLimits, GeometryResult
    from bimora.ids.check import IdsResult
    from bimora.quality.completeness import CompletenessResult
    from bimora.quality.federation import FederationResult

ModelSource = str | os.PathLike[str] | ModelData


def _model(
    source: ModelSource, *, max_bytes: int = DEFAULT_MAX_BYTES, allow_untested_schema: bool = False
) -> ModelData:
    if isinstance(source, ModelData):
        return source
    return read_model(Path(source), max_bytes=max_bytes, allow_untested_schema=allow_untested_schema)


def inspect_model(source: ModelSource, **load: Any) -> dict[str, Any]:
    """Schema, project, units, hierarchy counts, storeys, property / quantity sets, materials and classifications."""
    return _report.inspection_summary(_model(source, **load))


def validate_model(
    source: ModelSource, config: dict[str, Any] | str | Path | None = None, **load: Any
) -> ValidationResult:
    """Run the architectural data validation rules (see :mod:`bimora.validation.engine`).

    ``config`` is a merged configuration dict, a path to a JSON / TOML configuration file, or ``None``.
    The result is a data-quality check, not code compliance or professional verification.
    """
    return validate(_model(source, **load), config)


def extract_spaces(source: ModelSource, **load: Any) -> list[dict[str, Any]]:
    """Room inventory: number, name, storey, category and declared floor areas of every space."""
    return analysis.room_inventory(_model(source, **load))


def extract_properties(source: ModelSource, include_spaces: bool = True, **load: Any) -> list[dict[str, Any]]:
    """One row per property value: GlobalId, class, name, storey, property set, property, value."""
    return csv_export.property_rows(_model(source, **load), include_spaces=include_spaces)


def export_model(
    source: ModelSource,
    format: Literal["json", "csv"] = "json",
    output: str | Path | None = None,
    **load: Any,
) -> dict[str, Any] | dict[str, Path]:
    """Export to JSON (returns the document; writes it when ``output`` is a file path) or CSV (writes files into
    the ``output`` directory, default: current directory, and returns their paths)."""
    model = _model(source, **load)
    if format == "json":
        doc = json_export.model_to_json(model)
        if output is not None:
            json_export.write_json(doc, output)
        return doc
    if format == "csv":
        return csv_export.export_csv(model, output or ".")
    raise ValueError("format must be 'json' or 'csv'")


def compare_models(
    before: ModelSource, after: ModelSource, options: CompareOptions | None = None, **load: Any
) -> ComparisonResult:
    """Metadata comparison of two revisions matched by GlobalId (not geometry, not clash detection).

    ``options`` sets numeric tolerances and optional fallback matching (see :class:`CompareOptions`).
    """
    return _compare(_model(before, **load), _model(after, **load), options)


def build_report(
    source: ModelSource,
    config: dict[str, Any] | str | Path | None = None,
    area_unit: str = "m2",
    min_severity: str = "info",
    *,
    completeness: bool = False,
    compare_with: ModelSource | None = None,
    **load: Any,
) -> dict[str, Any]:
    """Inspection, spatial summaries and validation in one reproducible document.

    ``config`` may be a profile name. ``completeness=True`` adds the completeness section, ``compare_with`` a
    revision comparison (``source`` is the earlier revision). Render it with :func:`render_report`.
    """
    model = _model(source, **load)
    sections: dict[str, Any] = {}
    if completeness:
        from bimora.quality.completeness import completeness as _completeness

        sections["completeness"] = _completeness(model, config)
    if compare_with is not None:
        sections["comparison"] = _compare(model, _model(compare_with, **load))
    return _report.build_report(
        model, validate(model, config), area_unit=area_unit, min_severity=min_severity, **sections
    )


# ── v0.3.0: quality assurance ────────────────────────────────────────────────


def quality_check(
    source: ModelSource,
    profile: dict[str, Any] | str | Path | None = "general",
    *,
    schema_check: bool = False,
    **load: Any,
) -> ValidationResult:
    """Validation with a profile (default ``general``: every quality rule, BIM001-BIM025).

    ``schema_check=True`` (only when ``source`` is a path) also runs IfcOpenShell's schema validator (rule BIM025).
    """
    if not isinstance(source, ModelData) and schema_check:
        source = read_model(Path(source), schema_check=True, **load)
    return validate(_model(source, **load), profile)


def validate_ids(source: str | os.PathLike[str], ids_file: str | os.PathLike[str], **load: Any) -> IdsResult:
    """Check a model against a buildingSMART IDS 1.0 file (needs ``bimora-open-source[ids]``)."""
    from bimora.ids.check import check_ids

    return check_ids(source, ids_file, **load)


def information_completeness(
    source: ModelSource, profile: dict[str, Any] | str | Path | None = None, **load: Any
) -> CompletenessResult:
    """Share of the information required by ``profile`` that the model contains, with the missing items."""
    from bimora.quality.completeness import completeness

    return completeness(_model(source, **load), profile)


def federate_models(
    sources: Sequence[ModelSource],
    disciplines: Sequence[str | None] | None = None,
    *,
    jobs: int = 1,
    **load: Any,
) -> FederationResult:
    """Analyse several models together (identifiers, storeys, units, coordinate metadata). Files are not modified."""
    from bimora.quality.federation import federate, load_models

    paths = [s for s in sources if not isinstance(s, ModelData)]
    loaded = iter(load_models(paths, jobs=jobs, **load)) if paths else iter(())
    models = [s if isinstance(s, ModelData) else next(loaded) for s in sources]
    return federate(models, disciplines)


def geometry_diagnostics(
    source: str | os.PathLike[str], limits: GeometryLimits | None = None, **load: Any
) -> GeometryResult:
    """Optional geometry diagnostics with the IfcOpenShell geometry engine (not clash detection)."""
    from bimora.geometry.diagnostics import geometry_check

    return geometry_check(source, limits, **load)


def export_issues(
    findings: Iterable[Finding],
    output: str | Path | None = None,
    *,
    version: str = "2.1",
    **options: Any,
) -> bytes:
    """Write findings as a BCF 2.1 / 3.0 archive (selection-only viewpoints, no invented cameras). Returns bytes."""
    from bimora.interoperability.bcf_export import findings_to_bcf

    data, _ = findings_to_bcf(findings, output, version=version, **options)
    return data


def render_report(report: dict[str, Any], format: Literal["html", "markdown", "csv", "json"] = "html") -> str:
    """Render a document from :func:`build_report` as self-contained HTML, Markdown, findings CSV or JSON."""
    import json

    from bimora.reporting import render

    if format == "html":
        return render.to_html(report)
    if format == "markdown":
        return render.to_markdown(report)
    if format == "csv":
        return render.findings_csv(report)
    if format == "json":
        return json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    raise ValueError("format must be html, markdown, csv or json")
