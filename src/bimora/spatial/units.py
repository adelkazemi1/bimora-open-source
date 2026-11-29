"""Metric / imperial unit conversion with exact definitions.

All factors are exact by definition (international yard and pound agreement, 1959):
1 ft = 0.3048 m, 1 in = 0.0254 m. Area and volume factors are the squares and cubes.
"""

from __future__ import annotations

from typing import Literal

Kind = Literal["length", "area", "volume"]

#: Size of one unit expressed in the SI base unit of its kind (m, m², m³).
_TO_SI: dict[Kind, dict[str, float]] = {
    "length": {
        "m": 1.0,
        "mm": 1e-3,
        "cm": 1e-2,
        "km": 1e3,
        "ft": 0.3048,
        "in": 0.0254,
        "yd": 0.9144,
        "mi": 1609.344,
    },
    "area": {
        "m2": 1.0,
        "mm2": 1e-6,
        "cm2": 1e-4,
        "ha": 1e4,
        "km2": 1e6,
        "ft2": 0.3048**2,
        "in2": 0.0254**2,
        "yd2": 0.9144**2,
        "acre": 4046.8564224,
    },
    "volume": {
        "m3": 1.0,
        "mm3": 1e-9,
        "cm3": 1e-6,
        "l": 1e-3,
        "ft3": 0.3048**3,
        "in3": 0.0254**3,
        "yd3": 0.9144**3,
    },
}

_ALIASES = {
    "metre": "m",
    "meter": "m",
    "millimetre": "mm",
    "millimeter": "mm",
    "centimetre": "cm",
    "centimeter": "cm",
    "foot": "ft",
    "feet": "ft",
    "inch": "in",
    "sqm": "m2",
    "m²": "m2",
    "sqft": "ft2",
    "ft²": "ft2",
    "sq ft": "ft2",
    "m³": "m3",
    "ft³": "ft3",
    "cu ft": "ft3",
    "litre": "l",
    "liter": "l",
}


def normalize_unit(unit: str) -> str:
    """Canonical short symbol for a unit name (``"Meter"`` → ``"m"``, ``"sq ft"`` → ``"ft2"``)."""
    u = unit.strip().lower()
    return _ALIASES.get(u, u)


def kind_of(unit: str) -> Kind:
    """Return whether a unit measures length, area or volume. Raises ``ValueError`` for unknown units."""
    u = normalize_unit(unit)
    for kind, table in _TO_SI.items():
        if u in table:
            return kind
    raise ValueError(f"Unknown unit: {unit!r}")


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convert ``value`` between two units of the same kind.

    >>> round(convert(10, "m", "ft"), 4)
    32.8084
    >>> convert(1, "ft2", "m2")
    0.09290304
    """
    a, b = normalize_unit(from_unit), normalize_unit(to_unit)
    ka, kb = kind_of(a), kind_of(b)
    if ka != kb:
        raise ValueError(f"Cannot convert {ka} ({from_unit}) to {kb} ({to_unit}).")
    return value * _TO_SI[ka][a] / _TO_SI[kb][b]


def to_si(value: float, unit: str) -> float:
    """Convert to the SI base unit of the unit's kind (m, m², m³)."""
    kind = kind_of(unit)
    return convert(value, unit, {"length": "m", "area": "m2", "volume": "m3"}[kind])


def supported_units(kind: Kind | None = None) -> list[str]:
    """List the canonical unit symbols known to :func:`convert`."""
    kinds: list[Kind] = [kind] if kind else ["length", "area", "volume"]
    return [u for k in kinds for u in _TO_SI[k]]
