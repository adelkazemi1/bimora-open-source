"""Plain data records extracted from an IFC model. They hold no reference to the parser and can be serialised."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PropertyValue = Any  # str | int | float | bool | None | list[...] | dict[...]


@dataclass
class Quantity:
    """A quantity declared in the file (``IfcElementQuantity``). Never computed from geometry."""

    name: str
    value: float | None
    kind: str  # length | area | volume | count | weight | time
    unit: str | None  # symbol (m, m2, ft2 …) or unit name; None for counts
    si_value: float | None  # value in SI base units when the unit scale is known
    quantity_set: str
    source: str = "declared"


@dataclass
class Classification:
    system: str | None
    identification: str | None
    name: str | None


@dataclass
class Element:
    """An element or space with its identifiers, location in the hierarchy and information."""

    step_id: int
    global_id: str | None
    ifc_class: str
    name: str | None
    object_type: str | None = None
    tag: str | None = None
    predefined_type: str | None = None
    type_name: str | None = None
    long_name: str | None = None
    container_id: str | None = None
    container_class: str | None = None
    container_source: str | None = None  # "direct", "via-host" or None
    containers: list[str] = field(default_factory=list)  # every direct containing structure (GlobalIds)
    storey_id: str | None = None
    storey_name: str | None = None
    classifications: list[Classification] = field(default_factory=list)
    materials: list[str] = field(default_factory=list)
    properties: dict[str, dict[str, PropertyValue]] = field(default_factory=dict)
    quantities: list[Quantity] = field(default_factory=list)

    def quantity(self, name: str) -> Quantity | None:
        """First declared quantity with this name (case-sensitive, any quantity set)."""
        return next((q for q in self.quantities if q.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


#: Header fields that can identify people or organisations.
PERSONAL_HEADER_FIELDS = ("author", "organization", "authorization")


def redact_header(header: dict[str, Any]) -> dict[str, Any]:
    """Copy of an IFC header with author, organisation and authorisation replaced by ``"(redacted)"``."""
    out = dict(header)
    for key in PERSONAL_HEADER_FIELDS:
        value = out.get(key)
        if value:
            out[key] = ["(redacted)"] if isinstance(value, list) else "(redacted)"
    return out


@dataclass
class SpatialNode:
    """A project, site, building, storey or space in the aggregation hierarchy."""

    step_id: int
    global_id: str | None
    ifc_class: str
    name: str | None
    long_name: str | None = None
    elevation: float | None = None  # IfcBuildingStorey.Elevation as declared (project length unit)
    parent_id: str | None = None
    parent_class: str | None = None
    children: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ModelData:
    """Everything the toolkit extracts from one IFC file."""

    file_name: str
    schema: str
    size_bytes: int
    header: dict[str, Any]
    project: dict[str, Any]
    units: dict[str, dict[str, Any]]
    measurement_system: str
    spatial: list[SpatialNode]
    spaces: list[Element]
    elements: list[Element]
    opening_count: int = 0
    warnings: list[str] = field(default_factory=list)

    def by_class(self, ifc_class: str) -> list[SpatialNode]:
        return [n for n in self.spatial if n.ifc_class == ifc_class]

    @property
    def storeys(self) -> list[SpatialNode]:
        return self.by_class("IfcBuildingStorey")

    @property
    def buildings(self) -> list[SpatialNode]:
        return self.by_class("IfcBuilding")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
