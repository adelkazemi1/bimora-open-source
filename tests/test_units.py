from __future__ import annotations

import pytest

from bimora import convert
from bimora.spatial.units import kind_of, normalize_unit, supported_units, to_si


@pytest.mark.parametrize(
    ("value", "a", "b", "expected"),
    [
        (1, "ft", "m", 0.3048),
        (1, "in", "mm", 25.4),
        (1, "m", "ft", 1 / 0.3048),
        (1, "ft2", "m2", 0.09290304),
        (1, "ft3", "m3", 0.028316846592),
        (1, "acre", "m2", 4046.8564224),
        (1000, "mm", "m", 1.0),
        (1, "m3", "l", 1000.0),
        (2.5, "Meter", "Millimetre", 2500.0),
        (10, "sq ft", "m²", 0.9290304),
    ],
)
def test_exact_conversions(value: float, a: str, b: str, expected: float) -> None:
    assert convert(value, a, b) == pytest.approx(expected, rel=1e-12)


def test_round_trip() -> None:
    assert convert(convert(123.456, "m2", "ft2"), "ft2", "m2") == pytest.approx(123.456, rel=1e-12)


def test_incompatible_kinds_are_refused() -> None:
    with pytest.raises(ValueError, match="Cannot convert"):
        convert(1, "m", "m2")


def test_unknown_unit() -> None:
    with pytest.raises(ValueError, match="Unknown unit"):
        convert(1, "cubit", "m")


def test_helpers() -> None:
    assert normalize_unit(" Feet ") == "ft"
    assert kind_of("ft3") == "volume"
    assert to_si(1, "ft") == pytest.approx(0.3048)
    assert "acre" in supported_units("area")
    assert "m" in supported_units()
