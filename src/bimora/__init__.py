"""BIMORA Open Source — IFC metadata extraction, BIM quality assurance (validation profiles, IDS, information
completeness, federated analysis, geometry diagnostics), spatial summaries, revision comparison and reports.

Quick start::

    from bimora import inspect_model, validate_model

    summary = inspect_model("model.ifc")
    results = validate_model("model.ifc")
    for finding in results.findings:
        print(finding.rule_id, finding.severity, finding.description)

Validation results are data-quality checks. They are not building-code compliance checking, engineering approval
or professional design verification.
"""

from __future__ import annotations

__version__ = "0.3.0"

from bimora.api import (
    build_report,
    compare_models,
    export_issues,
    export_model,
    extract_properties,
    extract_spaces,
    federate_models,
    geometry_diagnostics,
    information_completeness,
    inspect_model,
    quality_check,
    render_report,
    validate_ids,
    validate_model,
)
from bimora.errors import (
    BimoraError,
    ConfigError,
    FileTooLargeError,
    InputError,
    ParseError,
    UnsupportedFormatError,
    UnsupportedSchemaError,
)
from bimora.ifc.extract import read_model
from bimora.ifc.loader import VERIFIED_SCHEMAS, load_model, sniff_schema
from bimora.ifc.model import Element, ModelData, Quantity, SpatialNode
from bimora.interoperability.compare import CompareOptions
from bimora.spatial.units import convert
from bimora.validation.config import list_profiles, load_profile
from bimora.validation.engine import Finding, ValidationResult

__all__ = [
    "VERIFIED_SCHEMAS",
    "BimoraError",
    "CompareOptions",
    "ConfigError",
    "Element",
    "FileTooLargeError",
    "Finding",
    "InputError",
    "ModelData",
    "ParseError",
    "Quantity",
    "SpatialNode",
    "UnsupportedFormatError",
    "UnsupportedSchemaError",
    "ValidationResult",
    "__version__",
    "build_report",
    "compare_models",
    "convert",
    "export_issues",
    "export_model",
    "extract_properties",
    "extract_spaces",
    "federate_models",
    "geometry_diagnostics",
    "information_completeness",
    "inspect_model",
    "list_profiles",
    "load_model",
    "load_profile",
    "quality_check",
    "read_model",
    "render_report",
    "sniff_schema",
    "validate_ids",
    "validate_model",
]
