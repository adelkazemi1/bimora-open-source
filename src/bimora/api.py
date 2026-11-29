"""Public Python API.

Every function accepts either a path to an ``.ifc`` file or a :class:`~bimora.ifc.model.ModelData` that was
already extracted with :func:`read_model` (to avoid parsing the same file twice).

>>> from bimora import inspect_model, validate_model
>>> summary = inspect_model("examples/pavilion-ifc4.ifc")      # doctest: +SKIP
>>> results = validate_model("examples/pavilion-ifc4.ifc")     # doctest: +SKIP
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

from bimora.ifc.extract import read_model
from bimora.ifc.loader import DEFAULT_MAX_BYTES
from bimora.ifc.model import ModelData
from bimora.interoperability import csv_export, json_export
from bimora.interoperability.compare import ComparisonResult
from bimora.interoperability.compare import compare_models as _compare
from bimora.reporting import report as _report
from bimora.spatial import analysis
from bimora.validation.engine import ValidationResult, validate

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


def compare_models(before: ModelSource, after: ModelSource, **load: Any) -> ComparisonResult:
    """Metadata comparison of two revisions matched by GlobalId (not geometry, not clash detection)."""
    return _compare(_model(before, **load), _model(after, **load))


def build_report(
    source: ModelSource,
    config: dict[str, Any] | str | Path | None = None,
    area_unit: str = "m2",
    min_severity: str = "info",
    **load: Any,
) -> dict[str, Any]:
    """Inspection, spatial summaries and validation in one reproducible document."""
    model = _model(source, **load)
    return _report.build_report(
        model, validate(model, config), area_unit=area_unit, min_severity=min_severity
    )
