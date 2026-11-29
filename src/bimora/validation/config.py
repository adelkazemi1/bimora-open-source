"""Validation configuration: defaults plus optional user overrides from JSON or TOML."""

from __future__ import annotations

import copy
import json
import tomllib
from pathlib import Path
from typing import Any

from bimora.errors import ConfigError

SEVERITIES = ("info", "warning", "error")
MAX_CONFIG_BYTES = 1024 * 1024

#: Built-in defaults. Requirements are deliberately modest; projects set their own information requirements.
DEFAULT_CONFIG: dict[str, Any] = {
    "rules": {},
    "required_properties": {
        "IfcWall": [
            "Pset_WallCommon.IsExternal",
            "Pset_WallCommon.LoadBearing",
            "Pset_WallCommon.FireRating",
        ],
        "IfcDoor": ["Pset_DoorCommon.IsExternal"],
        "IfcWindow": ["Pset_WindowCommon.IsExternal"],
        "IfcSpace": ["Pset_SpaceCommon.Reference"],
    },
    # each inner list is "any of": at least one of the quantities must be declared with a valid value
    "required_quantities": {
        "IfcSpace": [["NetFloorArea", "GrossFloorArea"]],
        "IfcWall": [["NetSideArea", "GrossSideArea"], ["Length"]],
        "IfcSlab": [["GrossArea", "NetArea"]],
    },
    "classification_required_for": ["IfcWall", "IfcSlab", "IfcSpace", "IfcDoor", "IfcWindow"],
    "material_required_for": [
        "IfcWall",
        "IfcSlab",
        "IfcDoor",
        "IfcWindow",
        "IfcColumn",
        "IfcBeam",
        "IfcRoof",
    ],
}

_KEYS = set(DEFAULT_CONFIG)


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Return the effective configuration: defaults merged with the file at ``path`` (``.json`` or ``.toml``).

    Top-level keys in the user file replace the default value for that key, except ``rules``, which is merged
    per rule id. Unknown keys are rejected so that typos do not silently disable checks.
    """
    config = copy.deepcopy(DEFAULT_CONFIG)
    if path is None:
        return config
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"{p}: configuration file not found.")
    if p.stat().st_size > MAX_CONFIG_BYTES:
        raise ConfigError(f"{p.name}: configuration file is larger than {MAX_CONFIG_BYTES} bytes.")
    try:
        if p.suffix.lower() == ".toml":
            user = tomllib.loads(p.read_text(encoding="utf-8"))
        elif p.suffix.lower() == ".json":
            user = json.loads(p.read_text(encoding="utf-8"))
        else:
            raise ConfigError(f"{p.name}: use a .json or .toml configuration file.")
    except (json.JSONDecodeError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{p.name}: invalid configuration ({exc}).") from exc
    return merge_config(config, user)


def merge_config(base: dict[str, Any], user: Any) -> dict[str, Any]:
    """Validate ``user`` and merge it into a copy of ``base``."""
    if not isinstance(user, dict):
        raise ConfigError("The configuration must be an object / table.")
    unknown = set(user) - _KEYS
    if unknown:
        raise ConfigError(f"Unknown configuration keys: {', '.join(sorted(unknown))}.")
    out = copy.deepcopy(base)
    for key, value in user.items():
        if key == "rules":
            if not isinstance(value, dict):
                raise ConfigError("'rules' must map rule ids to settings.")
            for rule_id, settings in value.items():
                if not isinstance(settings, dict) or set(settings) - {"enabled", "severity"}:
                    raise ConfigError(f"rules.{rule_id}: only 'enabled' and 'severity' may be set.")
                if "severity" in settings and settings["severity"] not in SEVERITIES:
                    raise ConfigError(f"rules.{rule_id}.severity must be one of {', '.join(SEVERITIES)}.")
                if "enabled" in settings and not isinstance(settings["enabled"], bool):
                    raise ConfigError(f"rules.{rule_id}.enabled must be true or false.")
                out["rules"][rule_id] = {**out["rules"].get(rule_id, {}), **settings}
        elif key in ("required_properties", "required_quantities"):
            if not isinstance(value, dict) or not all(isinstance(v, list) for v in value.values()):
                raise ConfigError(f"'{key}' must map IFC classes to lists.")
            if key == "required_properties":
                for cls, props in value.items():
                    if not all(isinstance(p, str) and "." in p for p in props):
                        raise ConfigError(f"required_properties.{cls}: use 'PropertySet.Property' strings.")
            else:
                for cls, groups in value.items():
                    if not all(
                        isinstance(g, list) and g and all(isinstance(q, str) for q in g) for g in groups
                    ):
                        raise ConfigError(f"required_quantities.{cls}: use lists of quantity names.")
            out[key] = value
        else:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ConfigError(f"'{key}' must be a list of IFC class names.")
            out[key] = value
    return out
