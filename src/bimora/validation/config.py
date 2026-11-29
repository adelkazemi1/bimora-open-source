"""Validation configuration and profiles: defaults plus optional overrides from JSON, TOML or YAML.

A *profile* is a configuration file with optional metadata (``name``, ``title``, ``description``, ``extends``).
Built-in profiles live in ``bimora/profiles``; an organisation profile can extend one of them::

    {"name": "acme-architecture", "extends": "architecture",
     "required_properties": {"IfcDoor": ["Pset_DoorCommon.FireRating"]}}

Profiles are configurable information requirements. They are not certified standards, building codes or
regulatory requirements.
"""

from __future__ import annotations

import copy
import json
import re
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

from bimora.errors import ConfigError

#: Severity levels, least to most severe.
SEVERITIES = ("info", "warning", "error", "critical")
MAX_CONFIG_BYTES = 1024 * 1024
MAX_EXTENDS_DEPTH = 8
META_KEYS = ("name", "title", "description", "extends", "version", "note")
PROPERTY_TYPES = ("string", "boolean", "integer", "number", "logical", "list")
SPACE_FIELDS = ("name", "long_name", "storey", "area", "category", "height")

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
    # ── v0.3.0 keys (used by rules BIM013-BIM025 and by the completeness analysis) ──
    # expected value type of a property ("PropertySet.Property": string | boolean | integer | number | logical | list)
    "property_types": {
        "Pset_WallCommon.IsExternal": "boolean",
        "Pset_WallCommon.LoadBearing": "boolean",
        "Pset_WallCommon.FireRating": "string",
        "Pset_DoorCommon.IsExternal": "boolean",
        "Pset_WindowCommon.IsExternal": "boolean",
        "Pset_SpaceCommon.Reference": "string",
    },
    # inclusive [min, max] of declared quantities in SI units (m, m2, m3, kg, s): "IfcClass.QuantityName"
    "quantity_ranges": {},
    # regular expressions that names must match, by IFC class ("IfcSpace.LongName" checks the LongName)
    "naming_conventions": {},
    # classes that must be on a building storey when the model contains buildings
    "storey_required_for": [
        "IfcWall",
        "IfcSlab",
        "IfcDoor",
        "IfcWindow",
        "IfcColumn",
        "IfcBeam",
        "IfcStair",
        "IfcRailing",
        "IfcCovering",
        "IfcFurnishingElement",
    ],
    # information every space should carry (name, long_name, storey, area, category, height)
    "space_requirements": ["storey", "category"],
    # asset identifiers: classes that need one, and where an identifier may come from
    "asset_identifier_required_for": [],
    "asset_identifier_sources": ["Tag", "Pset_ManufacturerOccurrence.SerialNumber"],
    # classes that should reference a document (IfcRelAssociatesDocument)
    "document_required_for": [],
    # override the discipline of a class: {"IfcSlab": "structure"}
    "disciplines": {},
}

_KEYS = set(DEFAULT_CONFIG)
_CLASS_LISTS = (
    "classification_required_for",
    "material_required_for",
    "storey_required_for",
    "asset_identifier_required_for",
    "document_required_for",
)
_DISCIPLINES = ("architecture", "structure", "mep", "civil", "other")


def profiles_dir() -> Path:
    return Path(str(resources.files("bimora") / "profiles"))


def list_profiles() -> list[dict[str, str]]:
    """Built-in profiles: name, title, description."""
    out = []
    for p in sorted(profiles_dir().glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        out.append(
            {"name": p.stem, "title": data.get("title", p.stem), "description": data.get("description", "")}
        )
    return out


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Return the effective configuration: defaults merged with the file at ``path``.

    ``path`` is a ``.json``, ``.toml``, ``.yaml`` / ``.yml`` file, or the name of a built-in profile. Top-level keys
    replace the inherited value for that key, except ``rules``, which is merged per rule id. Unknown keys are
    rejected so that typos do not silently disable checks.
    """
    config = copy.deepcopy(DEFAULT_CONFIG)
    config["profile"] = {"name": "default", "title": "Default rules", "chain": []}
    if path is None:
        return config
    return _resolve(path, config, depth=0)


def load_profile(name_or_path: str | Path) -> dict[str, Any]:
    """Configuration for a built-in profile name (``architecture``) or a profile file."""
    return load_config(name_or_path)


def _resolve(ref: str | Path, base: dict[str, Any], depth: int) -> dict[str, Any]:
    if depth > MAX_EXTENDS_DEPTH:
        raise ConfigError("Profile 'extends' chain is too deep (or circular).")
    p = _locate(ref)
    user = _read(p)
    if not isinstance(user, dict):
        raise ConfigError(f"{p.name}: the configuration must be an object / table.")
    meta = {k: user.pop(k) for k in META_KEYS if k in user}
    if "extends" in meta:
        parent = meta["extends"]
        if not isinstance(parent, str) or not parent:
            raise ConfigError(f"{p.name}: 'extends' must be a profile name or a relative file path.")
        parent_ref: str | Path = parent if _is_builtin(parent) else p.parent / parent
        base = _resolve(parent_ref, base, depth + 1)
    out = merge_config(base, user)
    name = str(meta.get("name") or p.stem)
    out["profile"] = {
        "name": name,
        "title": str(meta.get("title") or name),
        "description": str(meta.get("description") or ""),
        "version": str(meta["version"]) if "version" in meta else None,
        "chain": [*base.get("profile", {}).get("chain", []), name],
        "source": "built-in" if p.parent == profiles_dir() else p.name,
    }
    return out


def _is_builtin(ref: str) -> bool:
    return re.fullmatch(r"[a-z0-9-]+", ref) is not None and (profiles_dir() / f"{ref}.json").is_file()


def _locate(ref: str | Path) -> Path:
    if isinstance(ref, str) and _is_builtin(ref):
        return profiles_dir() / f"{ref}.json"
    p = Path(ref)
    if not p.is_file():
        names = ", ".join(x["name"] for x in list_profiles())
        raise ConfigError(f"{p}: configuration file or profile not found (built-in profiles: {names}).")
    return p


def _read(p: Path) -> Any:
    if p.stat().st_size > MAX_CONFIG_BYTES:
        raise ConfigError(f"{p.name}: configuration file is larger than {MAX_CONFIG_BYTES} bytes.")
    suffix = p.suffix.lower()
    if suffix not in (".toml", ".json", ".yaml", ".yml"):
        raise ConfigError(f"{p.name}: use a .json, .toml or .yaml configuration file.")
    try:
        text = p.read_text(encoding="utf-8")
        if suffix == ".toml":
            return tomllib.loads(text)
        if suffix == ".json":
            return json.loads(text)
    except (json.JSONDecodeError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{p.name}: invalid configuration ({exc}).") from exc
    try:
        import yaml
    except ImportError as exc:
        raise ConfigError(
            f"{p.name}: YAML profiles need PyYAML (pip install 'bimora-open-source[yaml]')."
        ) from exc
    try:
        return yaml.safe_load(text)  # safe_load: plain data only, no Python object construction
    except yaml.YAMLError as exc:
        raise ConfigError(f"{p.name}: invalid YAML ({exc}).") from exc


def merge_config(base: dict[str, Any], user: Any) -> dict[str, Any]:
    """Validate ``user`` and merge it into a copy of ``base``."""
    if not isinstance(user, dict):
        raise ConfigError("The configuration must be an object / table.")
    user = {k: v for k, v in user.items() if k not in META_KEYS}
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
        elif key == "property_types":
            _check_map(key, value, lambda k, v: "." in k and v in PROPERTY_TYPES, "'Pset.Property' to a type")
            out[key] = value
        elif key == "quantity_ranges":
            _check_map(key, value, _valid_range, "'IfcClass.Quantity' to [min, max]")
            out[key] = value
        elif key == "naming_conventions":
            _check_map(key, value, lambda _k, v: isinstance(v, str), "IFC classes to regular expressions")
            for cls, pattern in value.items():
                try:
                    re.compile(pattern)
                except re.error as exc:
                    raise ConfigError(
                        f"naming_conventions.{cls}: invalid regular expression ({exc})."
                    ) from exc
            out[key] = value
        elif key == "disciplines":
            _check_map(
                key, value, lambda _k, v: v in _DISCIPLINES, f"IFC classes to {' | '.join(_DISCIPLINES)}"
            )
            out[key] = value
        elif key == "space_requirements":
            if not isinstance(value, list) or not all(v in SPACE_FIELDS for v in value):
                raise ConfigError(f"'space_requirements' must list fields from: {', '.join(SPACE_FIELDS)}.")
            out[key] = value
        elif key == "asset_identifier_sources":
            if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
                raise ConfigError(
                    "'asset_identifier_sources' must list 'Tag' or 'PropertySet.Property' strings."
                )
            out[key] = value
        else:  # class lists
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ConfigError(f"'{key}' must be a list of IFC class names.")
            out[key] = value
    return out


def _valid_range(_key: str, value: Any) -> bool:
    if not isinstance(value, list) or len(value) != 2:
        return False
    if not all(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)) for v in value):
        return False
    lo, hi = value
    return lo is None or hi is None or lo <= hi


def _check_map(key: str, value: Any, valid: Any, shape: str) -> None:
    if not isinstance(value, dict) or not all(isinstance(k, str) and valid(k, v) for k, v in value.items()):
        raise ConfigError(f"'{key}' must map {shape}.")
