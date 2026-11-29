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
    container_name: str | None = None
    container_source: str | None = None  # "direct", "via-host" or None
    containers: list[str] = field(default_factory=list)  # every direct containing structure (GlobalIds)
    storey_id: str | None = None
    storey_name: str | None = None
    classifications: list[Classification] = field(default_factory=list)
    materials: list[str] = field(default_factory=list)
    properties: dict[str, dict[str, PropertyValue]] = field(default_factory=dict)
    quantities: list[Quantity] = field(default_factory=list)
    # v0.3.0
    type_id: str | None = None  # GlobalId of the assigned type object (IfcRelDefinesByType)
    aggregate_parent_id: str | None = None  # GlobalId of the element this one is a part of (IfcRelAggregates)
    host_id: str | None = None  # GlobalId of the element a door / window fills (IfcRelFillsElement)
    documents: list[str] = field(default_factory=list)  # IfcRelAssociatesDocument references (id or name)
    has_representation: bool = False
    representation_types: list[str] = field(default_factory=list)  # "Body:SweptSolid", "Axis:Curve2D" ...
    discipline: str = "other"  # architecture | structure | mep | civil | other (see DISCIPLINE_RULES)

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
class IntegrityIssue:
    """A relationship or reference problem found in the file (see :mod:`bimora.ifc.integrity`)."""

    kind: str  # broken-relationship | invalid-reference | unresolved-reference
    step_id: int
    ifc_class: str
    global_id: str | None
    attribute: str | None
    detail: str
    related: list[str] = field(default_factory=list)  # GlobalIds (or #ids) of the objects involved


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
    kind: str = "spatial"  # project, site, facility, facility-part, storey, space, spatial
    parent_kind: str | None = None
    predefined_type: str | None = None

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
    container: str = "step"  # step or ifczip
    declared_schema: str | None = None  # FILE_SCHEMA as written (for example IFC4X3_ADD2)
    # v0.3.0
    coordinates: dict[str, Any] = field(default_factory=dict)  # georeferencing metadata as declared
    integrity: list[IntegrityIssue] = field(default_factory=list)  # broken relationships / references
    entity_count: int = 0  # number of entity instances in the file
    schema_issues: list[dict[str, Any]] | None = None  # IfcOpenShell schema validation (None: not run)

    def __post_init__(self) -> None:
        self._index: ModelIndex | None = None

    @property
    def index(self) -> ModelIndex:
        """Lookup tables built once per model (by GlobalId, class and storey)."""
        if getattr(self, "_index", None) is None:
            self._index = ModelIndex.build(self)
        assert self._index is not None
        return self._index

    def reindex(self) -> None:
        """Drop the cached index (call after changing elements or spaces in place)."""
        self._index = None

    def __getstate__(self) -> dict[str, Any]:  # copies and pickles never carry a stale index
        state = dict(self.__dict__)
        state["_index"] = None
        return state

    def by_class(self, ifc_class: str) -> list[SpatialNode]:
        return [n for n in self.spatial if n.ifc_class == ifc_class]

    @property
    def storeys(self) -> list[SpatialNode]:
        return self.by_class("IfcBuildingStorey")

    @property
    def buildings(self) -> list[SpatialNode]:
        return self.by_class("IfcBuilding")

    @property
    def facilities(self) -> list[SpatialNode]:
        """Buildings and, in IFC4X3, other facilities (bridges, roads, railways, marine facilities)."""
        return [n for n in self.spatial if n.kind == "facility"]

    @property
    def facility_parts(self) -> list[SpatialNode]:
        return [n for n in self.spatial if n.kind == "facility-part"]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ModelIndex:
    """Lookup tables over a :class:`ModelData`. Built lazily and cached on the model."""

    def __init__(self) -> None:
        self.by_global_id: dict[str, Element] = {}
        self.duplicate_ids: set[str] = set()
        self.spatial_by_id: dict[str, SpatialNode] = {}
        self.elements_by_class: dict[str, list[Element]] = {}
        self.elements_by_storey: dict[str | None, list[Element]] = {}
        self.elements_by_container: dict[str | None, list[Element]] = {}

    @classmethod
    def build(cls, model: ModelData) -> ModelIndex:
        idx = cls()
        for n in model.spatial:
            if n.global_id:
                idx.spatial_by_id.setdefault(n.global_id, n)
        for e in [*model.elements, *model.spaces]:
            if e.global_id:
                if e.global_id in idx.by_global_id:
                    idx.duplicate_ids.add(e.global_id)
                else:
                    idx.by_global_id[e.global_id] = e
        for e in model.elements:
            idx.elements_by_class.setdefault(e.ifc_class, []).append(e)
            idx.elements_by_storey.setdefault(e.storey_id, []).append(e)
            idx.elements_by_container.setdefault(e.container_id, []).append(e)
        return idx
