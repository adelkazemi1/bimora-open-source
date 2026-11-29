"""IFC → JSON metadata export and JSON Schema validation of exported documents."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from bimora import __version__
from bimora.ifc.model import ModelData

FORMAT = "bimora-os.model"
FORMAT_VERSION = "1"


def model_to_json(model: ModelData) -> dict[str, Any]:
    """Serialisable document with everything extracted from the model (format ``bimora-os.model`` v1)."""
    data = model.to_dict()
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "generator": f"bimora-open-source {__version__}",
        "file": {
            "name": data["file_name"],
            "schema": data["schema"],
            "size_bytes": data["size_bytes"],
            "header": data["header"],
        },
        "project": data["project"],
        "units": data["units"],
        "measurement_system": data["measurement_system"],
        "spatial": data["spatial"],
        "spaces": data["spaces"],
        "elements": data["elements"],
        "opening_count": data["opening_count"],
    }


def schema(name: str = "model") -> dict[str, Any]:
    """Load a bundled JSON Schema (``model`` or ``asset-manifest``)."""
    text = resources.files("bimora.schemas").joinpath(f"{name}.schema.json").read_text(encoding="utf-8")
    loaded: dict[str, Any] = json.loads(text)
    return loaded


def validate_json(document: Any, schema_name_or_path: str | Path = "model") -> list[str]:
    """Validate a document against a bundled schema name or a schema file. Returns error messages (empty = valid)."""
    from jsonschema import Draft202012Validator

    if isinstance(schema_name_or_path, Path) or str(schema_name_or_path).endswith(".json"):
        sch = json.loads(Path(schema_name_or_path).read_text(encoding="utf-8"))
    else:
        sch = schema(str(schema_name_or_path))
    validator = Draft202012Validator(sch)
    errors = sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '(root)'}: {e.message}" for e in errors[:200]]


def write_json(document: Any, path: str | Path) -> Path:
    """Write JSON with UTF-8 encoding and stable key order."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(document, indent=2, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
    return p
