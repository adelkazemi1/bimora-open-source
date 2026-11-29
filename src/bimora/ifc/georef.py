"""Coordinate-system metadata as declared in the file, and the discipline of an element.

Coordinates: ``IfcMapConversion`` / ``IfcProjectedCRS`` (IFC4, IFC4X3), the site reference latitude, longitude and
elevation, the world coordinate system of the model context and its true north. Values are reported as declared;
nothing is transformed, and comparing this metadata is **not** a check that models are geometrically aligned.
"""

from __future__ import annotations

import math
from typing import Any

#: Discipline of an element, decided by its IFC class (first matching rule wins). Configurable per profile
#: (``disciplines`` maps class names to a discipline) and per model in federated analysis.
DISCIPLINE_RULES: list[tuple[str, str]] = [
    ("IfcDistributionElement", "mep"),
    ("IfcBeam", "structure"),
    ("IfcColumn", "structure"),
    ("IfcFooting", "structure"),
    ("IfcPile", "structure"),
    ("IfcMember", "structure"),
    ("IfcPlate", "structure"),
    ("IfcReinforcingElement", "structure"),
    ("IfcTendon", "structure"),
    ("IfcBearing", "structure"),
    ("IfcCivilElement", "civil"),
    ("IfcGeographicElement", "civil"),
    ("IfcCourse", "civil"),
    ("IfcPavement", "civil"),
    ("IfcEarthworksElement", "civil"),
    ("IfcKerb", "civil"),
    ("IfcRail", "civil"),
    ("IfcTrackElement", "civil"),
    ("IfcBuildingElement", "architecture"),  # IFC2X3 / IFC4
    ("IfcBuiltElement", "architecture"),  # IFC4X3
    ("IfcFurnishingElement", "architecture"),
    ("IfcTransportElement", "architecture"),
    ("IfcSpace", "architecture"),
]
DISCIPLINES = ("architecture", "structure", "mep", "civil", "other")


def discipline_of(e: Any) -> str:
    for cls, discipline in DISCIPLINE_RULES:
        if e.is_a(cls):  # is_a() returns False for classes that do not exist in the file's schema
            return discipline
    return "other"


def coordinates(ifc: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "map_conversion": None,
        "projected_crs": None,
        "site_reference": None,
        "world_origin": None,
        "true_north": None,
    }
    contexts = [
        c
        for c in ifc.by_type("IfcGeometricRepresentationContext")
        if not c.is_a("IfcGeometricRepresentationSubContext")
    ]
    model_ctx = next(
        (c for c in contexts if (c.ContextType or "").lower() == "model"), contexts[0] if contexts else None
    )
    if model_ctx is not None:
        wcs = getattr(model_ctx, "WorldCoordinateSystem", None)
        loc = getattr(wcs, "Location", None) if wcs is not None else None
        if loc is not None:
            out["world_origin"] = [_num(c) for c in loc.Coordinates or ()]
        tn = getattr(model_ctx, "TrueNorth", None)
        if tn is not None:
            ratios = [float(r) for r in tn.DirectionRatios or ()]
            if len(ratios) >= 2 and any(ratios[:2]):
                angle = math.degrees(math.atan2(ratios[0], ratios[1]))
                out["true_north"] = {"direction": ratios, "angle_from_y_axis_deg": round(-angle, 9)}
    if ifc.schema != "IFC2X3":
        for mc in ifc.by_type("IfcMapConversion"):
            out["map_conversion"] = {
                "eastings": _num(mc.Eastings),
                "northings": _num(mc.Northings),
                "orthogonal_height": _num(mc.OrthogonalHeight),
                "x_axis_abscissa": _num(getattr(mc, "XAxisAbscissa", None)),
                "x_axis_ordinate": _num(getattr(mc, "XAxisOrdinate", None)),
                "scale": _num(getattr(mc, "Scale", None)),
            }
            crs = mc.TargetCRS
            if crs is not None:
                out["projected_crs"] = {
                    "name": _str(crs.Name),
                    "geodetic_datum": _str(getattr(crs, "GeodeticDatum", None)),
                    "vertical_datum": _str(getattr(crs, "VerticalDatum", None)),
                    "map_projection": _str(getattr(crs, "MapProjection", None)),
                    "map_zone": _str(getattr(crs, "MapZone", None)),
                }
            break
    sites = ifc.by_type("IfcSite")
    if sites:
        s = sites[0]
        lat, lon = _angle(getattr(s, "RefLatitude", None)), _angle(getattr(s, "RefLongitude", None))
        elev = _num(getattr(s, "RefElevation", None))
        if lat is not None or lon is not None or elev is not None:
            out["site_reference"] = {"latitude": lat, "longitude": lon, "elevation": elev}
    return out


def _angle(compound: Any) -> float | None:
    """IfcCompoundPlaneAngleMeasure (degrees, minutes, seconds, millionths) → decimal degrees."""
    if not compound:
        return None
    parts = [int(p) for p in compound] + [0, 0, 0, 0]
    d, m, s, u = parts[:4]
    value = abs(d) + abs(m) / 60 + abs(s) / 3600 + abs(u) / 3_600_000_000
    negative = any(p < 0 for p in parts[:4])
    return round(-value if negative else value, 9)


def _num(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _str(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None
