"""BIMORA Open Source — IFC metadata extraction, architectural data validation, spatial summaries and revision
comparison.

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

__version__ = "0.1.0"

from bimora.api import (
    build_report,
    compare_models,
    export_model,
    extract_properties,
    extract_spaces,
    inspect_model,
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
from bimora.spatial.units import convert
from bimora.validation.engine import Finding, ValidationResult

__all__ = [
    "VERIFIED_SCHEMAS",
    "BimoraError",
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
    "export_model",
    "extract_properties",
    "extract_spaces",
    "inspect_model",
    "load_model",
    "read_model",
    "sniff_schema",
    "validate_model",
]
