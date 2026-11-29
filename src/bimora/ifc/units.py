"""Project units declared in an IFC model (``IfcProject.UnitsInContext``).

Only what the file declares is reported. When a unit is missing, the result says so — no default is assumed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_PREFIX = {
    "EXA": 1e18,
    "PETA": 1e15,
    "TERA": 1e12,
    "GIGA": 1e9,
    "MEGA": 1e6,
    "KILO": 1e3,
    "HECTO": 1e2,
    "DECA": 1e1,
    "DECI": 1e-1,
    "CENTI": 1e-2,
    "MILLI": 1e-3,
    "MICRO": 1e-6,
    "NANO": 1e-9,
    "PICO": 1e-12,
    "FEMTO": 1e-15,
    "ATTO": 1e-18,
}
_DIMENSION = {"LENGTHUNIT": 1, "AREAUNIT": 2, "VOLUMEUNIT": 3}
_IMPERIAL_WORDS = ("FOOT", "FEET", "INCH", "YARD", "MILE", "POUND", "ACRE", "GALLON", "OUNCE")
_SYMBOLS = {
    ("LENGTHUNIT", 1.0): "m",
    ("LENGTHUNIT", 1e-3): "mm",
    ("LENGTHUNIT", 1e-2): "cm",
    ("LENGTHUNIT", 0.3048): "ft",
    ("LENGTHUNIT", 0.0254): "in",
    ("AREAUNIT", 1.0): "m2",
    ("AREAUNIT", 1e-6): "mm2",
    ("AREAUNIT", 0.3048**2): "ft2",
    ("VOLUMEUNIT", 1.0): "m3",
    ("VOLUMEUNIT", 1e-9): "mm3",
    ("VOLUMEUNIT", 0.3048**3): "ft3",
}


@dataclass(frozen=True)
class UnitInfo:
    """One declared unit."""

    unit_type: str  # e.g. LENGTHUNIT
    name: str  # e.g. "MILLI METRE" or "FOOT"
    si_scale: float | None  # size of one unit in the SI base unit (m, m², m³, kg, s …), None if not derivable
    system: str  # "metric", "imperial" or "other"
    symbol: str | None  # short symbol when recognised (m, mm, ft …)

    def as_dict(self) -> dict[str, Any]:
        return {
            "unit_type": self.unit_type,
            "name": self.name,
            "si_scale": self.si_scale,
            "system": self.system,
            "symbol": self.symbol,
        }


def unit_info(unit: Any) -> UnitInfo | None:
    """Describe an ``IfcNamedUnit`` (SI or conversion-based). Returns ``None`` for other unit kinds."""
    if unit is None or not hasattr(unit, "is_a"):
        return None
    if unit.is_a("IfcSIUnit"):
        utype = str(unit.UnitType)
        prefix = str(unit.Prefix) if unit.Prefix else ""
        dim = _DIMENSION.get(utype, 1)
        scale = _PREFIX.get(prefix, 1.0) ** dim
        if str(unit.Name) == "GRAM":
            scale /= 1000.0  # the SI base unit of mass is the kilogram
        name = f"{prefix} {unit.Name}".strip()
        return UnitInfo(utype, name, scale, "metric", _symbol(utype, scale))
    if unit.is_a("IfcConversionBasedUnit"):
        utype = str(unit.UnitType)
        name = str(unit.Name or "")
        cscale = _conversion_scale(unit)
        system = "imperial" if any(w in name.upper() for w in _IMPERIAL_WORDS) else "other"
        return UnitInfo(utype, name, cscale, system, _symbol(utype, cscale) if cscale else None)
    return None


def project_units(ifc: Any) -> dict[str, UnitInfo]:
    """Units of the project's ``IfcUnitAssignment`` keyed by unit type (LENGTHUNIT, AREAUNIT, …)."""
    projects = ifc.by_type("IfcProject")
    if not projects or not projects[0].UnitsInContext:
        return {}
    out: dict[str, UnitInfo] = {}
    for u in projects[0].UnitsInContext.Units or ():
        info = unit_info(u)
        if info and info.unit_type not in out:
            out[info.unit_type] = info
    return out


def measurement_system(units: dict[str, UnitInfo]) -> str:
    """``metric``, ``imperial``, ``mixed`` or ``undeclared`` for the length / area / volume units."""
    systems = {units[t].system for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT") if t in units}
    if not systems:
        return "undeclared"
    if len(systems) == 1:
        return next(iter(systems))
    return "mixed"


def _conversion_scale(unit: Any) -> float | None:
    try:
        factor = unit.ConversionFactor
        value = float(factor.ValueComponent.wrappedValue)
        inner = unit_info(factor.UnitComponent)
        if inner is None or inner.si_scale is None:
            return None
        return value * inner.si_scale
    except (AttributeError, TypeError, ValueError):
        return None


def _symbol(utype: str, scale: float) -> str | None:
    for (t, s), sym in _SYMBOLS.items():
        if t == utype and abs(s - scale) <= abs(s) * 1e-6:
            return sym
    return None
