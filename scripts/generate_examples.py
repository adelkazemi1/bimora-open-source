"""Generate the example IFC files in ``examples/`` from scratch.

The building is a small FICTIONAL two-storey pavilion written for this project. No client model, proprietary
design or third-party file is used. Geometry is intentionally omitted: the examples exercise metadata, hierarchy,
properties, quantities, materials and classifications only.

Every GlobalId, timestamp and header field is fixed, so running the script twice produces identical files:

    python scripts/generate_examples.py            # writes into examples/
    python scripts/generate_examples.py --out DIR  # writes into DIR
"""

from __future__ import annotations

import argparse
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.classification
import ifcopenshell.api.context
import ifcopenshell.api.feature
import ifcopenshell.api.material
import ifcopenshell.api.owner
import ifcopenshell.api.owner.settings
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit
import ifcopenshell.guid

NAMESPACE = uuid.UUID("6f0f7a3e-7d3c-4b8e-9a51-0c6b2f1d4e21")  # arbitrary, fixed for this project
TIMESTAMP = "2026-01-01T00:00:00"
EPOCH = 1767225600  # 2026-01-01T00:00:00Z
CLASSIFICATION = "BIMORA OS Example Classification"  # fictional system used only by these examples


def gid(key: str) -> str:
    """Deterministic IFC GlobalId (22 characters) for a stable key."""
    return str(ifcopenshell.guid.compress(uuid.uuid5(NAMESPACE, key).hex))


@dataclass
class Variant:
    """Switches used to derive the revision and the intentionally incomplete examples."""

    schema: str = "IFC4"
    imperial: bool = False
    revision: str = "A"
    incomplete: bool = False
    tweaks: dict[str, Any] = field(default_factory=dict)


# ── model description (metric values; converted when the variant is imperial) ──
STOREYS = [("GF", "Ground Floor", 0.0), ("L1", "First Floor", 3.5)]
SPACES = [
    ("GF", "G01", "Lobby", 42.5, 46.0, "SP-CIRC"),
    ("GF", "G02", "Office", 28.0, 30.5, "SP-WORK"),
    ("L1", "101", "Studio", 55.0, 59.0, "SP-WORK"),
    ("L1", "102", "Meeting Room", 18.75, 20.25, "SP-MEET"),
]
WALL_SIDES = [("N", 12.0), ("E", 8.0), ("S", 12.0), ("W", 8.0)]
WINDOWS = [
    ("GF", "GF-W1", 1.5, 1.2),
    ("GF", "GF-W2", 1.5, 1.2),
    ("L1", "L1-W1", 2.4, 1.5),
    ("L1", "L1-W2", 2.4, 1.5),
]
DOORS = [("GF", "GF-D1", 1.0, 2.1, "EI 30"), ("L1", "L1-D1", 0.9, 2.1, None)]
FT = 0.3048

#: Attributes declared as SET (unordered) in the IFC schema that the generator populates.
SET_ATTRIBUTES = [
    ("IfcUnitAssignment", "Units"),
    ("IfcRelAggregates", "RelatedObjects"),
    ("IfcRelContainedInSpatialStructure", "RelatedElements"),
    ("IfcRelDefinesByProperties", "RelatedObjects"),
    ("IfcRelAssociatesMaterial", "RelatedObjects"),
    ("IfcRelAssociatesClassification", "RelatedObjects"),
    ("IfcPropertySet", "HasProperties"),
    ("IfcElementQuantity", "Quantities"),
]


def build(variant: Variant) -> ifcopenshell.file:
    run = _Runner(variant)
    return run.build()


class _Runner:
    def __init__(self, v: Variant) -> None:
        self.v = v
        # owner-history settings are module globals in IfcOpenShell: reset them so one variant cannot leak into the next
        ifcopenshell.api.owner.settings.factory_reset()
        self.f = ifcopenshell.api.project.create_file(version=v.schema)
        self._keys: dict[int, str] = {}

    # value helpers ---------------------------------------------------------
    def length(self, metres: float) -> float:
        if self.v.imperial:
            return round(metres / FT, 4)
        return round(metres * 1000.0, 3)  # millimetres

    def area(self, m2: float) -> float:
        return round(m2 / FT**2, 3) if self.v.imperial else m2

    def volume(self, m3: float) -> float:
        return round(m3 / FT**3, 3) if self.v.imperial else m3

    def new(self, cls: str, key: str, name: str | None, **kw: Any) -> Any:
        e = ifcopenshell.api.root.create_entity(self.f, ifc_class=cls, name=name, **kw)
        self._keys[e.id()] = key
        return e

    def material(self, name: str, category: str) -> Any:
        """IfcMaterial; the Category attribute exists only from IFC4 on."""
        if self.v.schema == "IFC2X3":
            return ifcopenshell.api.material.add_material(self.f, name=name)
        return ifcopenshell.api.material.add_material(self.f, name=name, category=category)

    # model -----------------------------------------------------------------
    def build(self) -> ifcopenshell.file:
        v, f = self.v, self.f
        if v.schema == "IFC2X3":
            self._owner_history_settings()
        project = self.new("IfcProject", "project", "BIMORA OS Example Pavilion")
        project.Description = "Fictional example building generated by scripts/generate_examples.py"
        project.Phase = f"Revision {v.revision}"
        self._units()
        site = self.new("IfcSite", "site", "Example Site")
        building_name = None if v.incomplete else "Pavilion"
        building = self.new("IfcBuilding", "building", building_name)
        ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
        ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)

        storeys: dict[str, Any] = {}
        for code, name, elev in STOREYS:
            nm = None if (v.incomplete and code == "L1") else name
            s = self.new("IfcBuildingStorey", f"storey-{code}", nm)
            s.Elevation = self.length(elev)
            storeys[code] = s
        ifcopenshell.api.aggregate.assign_object(f, products=list(storeys.values()), relating_object=building)

        classification = ifcopenshell.api.classification.add_classification(f, classification=CLASSIFICATION)
        if v.schema == "IFC2X3":
            self._ifc2x3_classification(classification)
        spaces: dict[str, Any] = {}
        for storey, number, long_name, net, gross, cls_code in self._spaces():
            sp = self.new("IfcSpace", f"space-{number}", number)
            sp.LongName = long_name
            if v.schema == "IFC2X3":
                sp.InteriorOrExteriorSpace = "INTERNAL"  # mandatory in IFC2X3
            if v.incomplete and number == "G02":
                sp.Name, sp.LongName = None, None
            ifcopenshell.api.aggregate.assign_object(f, products=[sp], relating_object=storeys[storey])
            pset = ifcopenshell.api.pset.add_pset(f, product=sp, name="Pset_SpaceCommon")
            ifcopenshell.api.pset.edit_pset(
                f, pset=pset, properties={"Reference": number, "IsExternal": False}
            )
            if not (v.incomplete and number == "G02"):
                qto = ifcopenshell.api.pset.add_qto(f, product=sp, name="Qto_SpaceBaseQuantities")
                ifcopenshell.api.pset.edit_qto(
                    f,
                    qto=qto,
                    properties={"NetFloorArea": self.area(net), "GrossFloorArea": self.area(gross)},
                )
            ifcopenshell.api.classification.add_reference(
                f, products=[sp], identification=cls_code, name=long_name, classification=classification
            )
            spaces[number] = sp

        concrete = self.material("Concrete C30/37", "concrete")
        insulation = self.material("Mineral wool insulation", "insulation")
        timber = self.material("Oak veneer", "wood")
        glass = self.material("Double glazing", "glass")
        wall_set = ifcopenshell.api.material.add_material_set(
            f, name="EXT-WALL-300", set_type="IfcMaterialLayerSet"
        )
        for mat, thickness in ((concrete, 0.2), (insulation, 0.1)):
            layer = ifcopenshell.api.material.add_layer(f, layer_set=wall_set, material=mat)
            layer.LayerThickness = self.length(thickness)

        walls: dict[str, Any] = {}
        for code, _name, _elev in STOREYS:
            members = []
            for side, length in WALL_SIDES:
                key = f"wall-{code}-{side}"
                if key in self.v.tweaks.get("remove", ()):
                    continue
                w = self.new("IfcWall", key, f"{code} external wall {side}")
                fire = self.v.tweaks.get("fire", {}).get(key, "REI 60")
                pset = ifcopenshell.api.pset.add_pset(f, product=w, name="Pset_WallCommon")
                props: dict[str, Any] = {"IsExternal": True, "LoadBearing": True, "FireRating": fire}
                if v.incomplete and key == "wall-GF-E":
                    props["FireRating"] = None
                ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=props)
                if v.incomplete and key == "wall-GF-N":
                    # a property that exists but carries no value (edit_pset drops None, so add it directly)
                    empty = f.createIfcPropertySingleValue("AcousticRating", None, None, None)
                    pset.HasProperties = [*pset.HasProperties, empty]
                qto = ifcopenshell.api.pset.add_qto(f, product=w, name="Qto_WallBaseQuantities")
                height = 3.5
                net_side = length * height
                quantities = {
                    "Length": self.length(length),
                    "Height": self.length(height),
                    "Width": self.length(0.3),
                    "NetSideArea": self.area(net_side),
                    "NetVolume": self.volume(round(net_side * 0.3, 4)),
                }
                if v.incomplete and key == "wall-GF-S":
                    quantities["NetVolume"] = -1.0
                ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=quantities)
                if not (v.incomplete and key in ("wall-GF-E", "wall-GF-S")):
                    ifcopenshell.api.material.assign_material(
                        f, products=[w], type="IfcMaterialLayerSet", material=wall_set
                    )
                code_ref = self.v.tweaks.get("wall_class", {}).get(key, "EF-25-10")
                if not (v.incomplete and key == "wall-GF-E"):
                    ifcopenshell.api.classification.add_reference(
                        f,
                        products=[w],
                        identification=code_ref,
                        name="External walls",
                        classification=classification,
                    )
                walls[key] = w
                members.append(w)
            ifcopenshell.api.spatial.assign_container(f, products=members, relating_structure=storeys[code])

        slabs = []
        for code, _name, _elev in STOREYS:
            s = self.new("IfcSlab", f"slab-{code}", f"{code} floor slab", predefined_type="FLOOR")
            qto = ifcopenshell.api.pset.add_qto(f, product=s, name="Qto_SlabBaseQuantities")
            ifcopenshell.api.pset.edit_qto(
                f,
                qto=qto,
                properties={
                    "GrossArea": self.area(96.0),
                    "Width": self.length(0.25),
                    "GrossVolume": self.volume(24.0),
                },
            )
            ifcopenshell.api.material.assign_material(f, products=[s], type="IfcMaterial", material=concrete)
            ifcopenshell.api.classification.add_reference(
                f, products=[s], identification="EF-20-05", name="Floors", classification=classification
            )
            ifcopenshell.api.spatial.assign_container(f, products=[s], relating_structure=storeys[code])
            slabs.append(s)

        for storey, key, width, height in WINDOWS:
            if key in self.v.tweaks.get("remove", ()):
                continue
            target = self.v.tweaks.get("move", {}).get(key, storey)
            w = self.new("IfcWindow", f"window-{key}", f"Window {key}")
            pset = ifcopenshell.api.pset.add_pset(f, product=w, name="Pset_WindowCommon")
            ifcopenshell.api.pset.edit_pset(
                f, pset=pset, properties={"IsExternal": True, "ThermalTransmittance": 1.1}
            )
            qto = ifcopenshell.api.pset.add_qto(f, product=w, name="Qto_WindowBaseQuantities")
            ifcopenshell.api.pset.edit_qto(
                f,
                qto=qto,
                properties={
                    "Width": self.length(width),
                    "Height": self.length(height),
                    "Area": self.area(round(width * height, 4)),
                },
            )
            ifcopenshell.api.material.assign_material(f, products=[w], type="IfcMaterial", material=glass)
            ifcopenshell.api.classification.add_reference(
                f, products=[w], identification="EF-30-20", name="Windows", classification=classification
            )
            if not v.incomplete:
                ifcopenshell.api.spatial.assign_container(f, products=[w], relating_structure=storeys[target])

        doors = list(DOORS) + list(self.v.tweaks.get("add_doors", ()))
        for storey, key, width, height, fire in doors:
            d = self.new("IfcDoor", f"door-{key}", f"Door {key}")
            pset = ifcopenshell.api.pset.add_pset(f, product=d, name="Pset_DoorCommon")
            props = {"IsExternal": storey == "GF"}
            if fire:
                props["FireRating"] = fire
            ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=props)
            qto = ifcopenshell.api.pset.add_qto(f, product=d, name="Qto_DoorBaseQuantities")
            ifcopenshell.api.pset.edit_qto(
                f,
                qto=qto,
                properties={
                    "Width": self.length(width),
                    "Height": self.length(height),
                    "Area": self.area(round(width * height, 4)),
                },
            )
            ifcopenshell.api.material.assign_material(f, products=[d], type="IfcMaterial", material=timber)
            ifcopenshell.api.classification.add_reference(
                f, products=[d], identification="EF-30-10", name="Doors", classification=classification
            )
            host = walls.get(f"wall-{storey}-S")
            if key == "GF-D1" and host is not None:
                # hosted door: placed in an opening of the south wall, no direct containment (exercises "via-host")
                opening = self.new("IfcOpeningElement", f"opening-{key}", f"Opening for {key}")
                ifcopenshell.api.feature.add_feature(f, feature=opening, element=host)
                ifcopenshell.api.feature.add_filling(f, opening=opening, element=d)
            else:
                ifcopenshell.api.spatial.assign_container(f, products=[d], relating_structure=storeys[storey])

        if v.incomplete:
            # an element that copies another element's GlobalId (duplicate identifiers)
            dup = self.new("IfcBuildingElementProxy", "proxy-dup", "Duplicated identifier proxy")
            self._keys[dup.id()] = "wall-GF-N"
            ifcopenshell.api.spatial.assign_container(f, products=[dup], relating_structure=storeys["GF"])
        if v.schema == "IFC2X3":
            self._ifc2x3_conformance(project)
        self._finalise()
        return f

    def _ifc2x3_classification(self, classification: Any) -> None:
        """IFC2X3: Source and Edition are mandatory, and IfcClassification may not be associated with the project
        (IfcClassificationNotationSelect admits notations and references only)."""
        classification.Source = "BIMORA Open Source examples"
        classification.Edition = "1"
        for rel in list(self.f.get_inverse(classification)):
            if rel.is_a("IfcRelAssociatesClassification"):
                self.f.remove(rel)

    def _ifc2x3_conformance(self, project: Any) -> None:
        """IFC2X3: IfcProject.RepresentationContexts and IfcRoot.OwnerHistory are mandatory."""
        f = self.f
        if not project.RepresentationContexts:
            ifcopenshell.api.context.add_context(f, context_type="Model")
        history = project.OwnerHistory
        for e in f.by_type("IfcRoot"):
            if e.OwnerHistory is None:
                e.OwnerHistory = history

    def _spaces(self) -> list[tuple[str, str, str, float, float, str]]:
        out = []
        for storey, number, long_name, net, gross, code in SPACES:
            change = self.v.tweaks.get("spaces", {}).get(number)
            if change:
                long_name = change.get("long_name", long_name)
                net = change.get("net", net)
                storey = change.get("storey", storey)
            out.append((storey, number, long_name, net, gross, code))
        return out

    def _units(self) -> None:
        f = self.f
        if self.v.imperial:
            length = ifcopenshell.api.unit.add_conversion_based_unit(f, name="foot")
            area = ifcopenshell.api.unit.add_conversion_based_unit(f, name="square foot")
            volume = ifcopenshell.api.unit.add_conversion_based_unit(f, name="cubic foot")
        else:
            length = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT", prefix="MILLI")
            area = ifcopenshell.api.unit.add_si_unit(f, unit_type="AREAUNIT")
            volume = ifcopenshell.api.unit.add_si_unit(f, unit_type="VOLUMEUNIT")
            if self.v.incomplete:
                area = ifcopenshell.api.unit.add_conversion_based_unit(f, name="square foot")
        ifcopenshell.api.unit.assign_unit(f, units=[length, area, volume])

    def _owner_history_settings(self) -> None:
        f = self.f
        person = f.createIfcPerson(None, "Generator", "Example", None, None, None, None, None)
        org = f.createIfcOrganization(None, "BIMORA Open Source examples", None, None, None)
        pao = f.createIfcPersonAndOrganization(person, org, None)
        app = f.createIfcApplication(
            org, "0.1.0", "bimora-open-source example generator", "bimora-os-examples"
        )
        user: Callable[[Any], Any] = lambda _f: pao  # noqa: E731
        application: Callable[[Any], Any] = lambda _f: app  # noqa: E731
        ifcopenshell.api.owner.settings.get_user = user
        ifcopenshell.api.owner.settings.get_application = application

    def _finalise(self) -> None:
        finalise_file(self.f, self._keys)


def finalise_file(f: ifcopenshell.file, keys: dict[int, str], auto_prefix: str = "auto") -> None:
    """Fixed GlobalIds, sorted SET attributes, fixed owner history and header: byte-identical output."""
    # IfcOpenShell fills some SET attributes from Python sets, whose order can differ between processes.
    # Sort the unordered SET aggregates by entity id so files are byte-identical (LISTs keep their order).
    for cls, attr in SET_ATTRIBUTES:
        for e in f.by_type(cls):
            items = getattr(e, attr, None)
            if items and len(items) > 1:
                setattr(e, attr, sorted(items, key=lambda x: x.id()))
    counter = 0
    for e in sorted(f.by_type("IfcRoot"), key=lambda x: x.id()):
        key = keys.get(e.id())
        if key is None:
            counter += 1
            key = f"{auto_prefix}-{e.is_a()}-{counter}"
        e.GlobalId = gid(key)
    for oh in f.by_type("IfcOwnerHistory"):
        oh.CreationDate = EPOCH
        oh.LastModifiedDate = None
    fn = f.header.file_name
    fn.name = "bimora-os-example.ifc"
    fn.time_stamp = TIMESTAMP
    fn.author = ("BIMORA Open Source example generator",)
    fn.organization = ("BIMORA Open Source",)
    fn.preprocessor_version = "IfcOpenShell"
    fn.originating_system = "bimora-open-source scripts/generate_examples.py"
    fn.authorization = "None"


def build_footbridge() -> ifcopenshell.file:
    """A small FICTIONAL IFC4X3 footbridge: IfcBridge with deck and substructure parts (no geometry)."""
    ifcopenshell.api.owner.settings.factory_reset()
    f = ifcopenshell.api.project.create_file(version="IFC4X3")
    keys: dict[int, str] = {}

    def new(cls: str, key: str, name: str, **kw: Any) -> Any:
        e = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=name, **kw)
        keys[e.id()] = key
        return e

    def info(product: Any, pset: str, props: dict[str, Any], qto: str, quantities: dict[str, float]) -> None:
        ifcopenshell.api.pset.edit_pset(
            f, pset=ifcopenshell.api.pset.add_pset(f, product=product, name=pset), properties=props
        )
        ifcopenshell.api.pset.edit_qto(
            f, qto=ifcopenshell.api.pset.add_qto(f, product=product, name=qto), properties=quantities
        )

    project = new("IfcProject", "fb-project", "BIMORA OS Example Footbridge")
    project.Description = "Fictional example infrastructure model generated by scripts/generate_examples.py"
    units = [
        ifcopenshell.api.unit.add_si_unit(f, unit_type=t) for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")
    ]
    ifcopenshell.api.unit.assign_unit(f, units=units)
    site = new("IfcSite", "fb-site", "Example Riverside")
    bridge = new("IfcBridge", "fb-bridge", "River Footbridge", predefined_type="GIRDER")
    deck = new("IfcBridgePart", "fb-deck", "Deck", predefined_type="DECK")
    sub = new("IfcBridgePart", "fb-substructure", "Substructure", predefined_type="SUBSTRUCTURE")
    deck.UsageType, sub.UsageType = "LONGITUDINAL", "VERTICAL"
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(f, products=[bridge], relating_object=site)
    ifcopenshell.api.aggregate.assign_object(f, products=[deck, sub], relating_object=bridge)

    system = ifcopenshell.api.classification.add_classification(f, classification=CLASSIFICATION)
    steel = ifcopenshell.api.material.add_material(f, name="Steel S355", category="steel")
    concrete = ifcopenshell.api.material.add_material(f, name="Concrete C40/50", category="concrete")

    def classify(products: list[Any], code: str, name: str) -> None:
        ifcopenshell.api.classification.add_reference(
            f, products=products, identification=code, name=name, classification=system
        )

    girders = []
    for side in ("L", "R"):
        g = new("IfcBeam", f"fb-girder-{side}", f"Main girder {side}", predefined_type="BEAM")
        info(
            g,
            "Pset_BeamCommon",
            {"LoadBearing": True, "Reference": f"G-{side}"},
            "Qto_BeamBaseQuantities",
            {"Length": 24.0, "NetVolume": 0.42},
        )
        girders.append(g)
    slab = new("IfcSlab", "fb-deck-slab", "Deck slab", predefined_type="FLOOR")
    info(
        slab,
        "Pset_SlabCommon",
        {"LoadBearing": True},
        "Qto_SlabBaseQuantities",
        {"GrossArea": 72.0, "Width": 0.2, "GrossVolume": 14.4},
    )
    piers, footings = [], []
    for i in (1, 2):
        c = new("IfcColumn", f"fb-pier-{i}", f"Pier {i}", predefined_type="PIERSTEM")
        info(
            c,
            "Pset_ColumnCommon",
            {"LoadBearing": True, "Reference": f"P{i}"},
            "Qto_ColumnBaseQuantities",
            {"Length": 4.5, "NetVolume": 1.8},
        )
        piers.append(c)
        ft = new("IfcFooting", f"fb-footing-{i}", f"Footing {i}", predefined_type="PAD_FOOTING")
        info(
            ft,
            "Pset_FootingCommon",
            {"LoadBearing": True},
            "Qto_FootingBaseQuantities",
            {"Length": 3.0, "Width": 3.0, "NetVolume": 9.0},
        )
        footings.append(ft)

    ifcopenshell.api.material.assign_material(f, products=girders, type="IfcMaterial", material=steel)
    ifcopenshell.api.material.assign_material(
        f, products=[slab, *piers, *footings], type="IfcMaterial", material=concrete
    )
    classify(girders, "BR-10-20", "Main girders")
    classify([slab], "BR-10-30", "Deck slab")
    classify(piers, "BR-20-10", "Piers")
    classify(footings, "BR-20-20", "Footings")
    ifcopenshell.api.spatial.assign_container(f, products=[*girders, slab], relating_structure=deck)
    ifcopenshell.api.spatial.assign_container(f, products=[*piers, *footings], relating_structure=sub)
    finalise_file(f, keys, auto_prefix="fb-auto")
    return f


def write_ifczip(source: Path, target: Path) -> None:
    """IFC-ZIP archive holding one model, with fixed metadata (creating OS, timestamp, permissions).

    Line endings are normalised to LF so the archived content is the same whichever platform generated it
    (Git may check the plain example files out with CRLF on Windows)."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo(source.name, date_time=(2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.create_system = 3
        info.external_attr = 0o644 << 16
        zf.writestr(info, source.read_bytes().replace(b"\r\n", b"\n"))


EXAMPLES: dict[str, Variant] = {
    "pavilion-ifc4.ifc": Variant(schema="IFC4"),
    "pavilion-ifc2x3-imperial.ifc": Variant(schema="IFC2X3", imperial=True),
    "pavilion-ifc4-revision-b.ifc": Variant(
        schema="IFC4",
        revision="B",
        tweaks={
            "remove": ["window-GF-W2", "wall-L1-W"],
            "fire": {"wall-GF-N": "REI 90"},
            "wall_class": {"wall-GF-E": "EF-25-30"},
            "spaces": {"102": {"long_name": "Board Room", "net": 21.0}},
            "move": {"L1-W2": "GF"},
            "add_doors": [("L1", "L1-D2", 0.9, 2.1, "EI 30")],
        },
    ),
    "pavilion-ifc4-incomplete.ifc": Variant(schema="IFC4", incomplete=True),
    "pavilion-ifc4x3.ifc": Variant(schema="IFC4X3"),
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "examples")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, variant in EXAMPLES.items():
        # "remove" keys address windows without the prefix used for the GlobalId keys
        tweaks = dict(variant.tweaks)
        tweaks["remove"] = [k.removeprefix("window-") for k in tweaks.get("remove", [])]
        model = build(Variant(variant.schema, variant.imperial, variant.revision, variant.incomplete, tweaks))
        model.write(str(args.out / name))
        print(f"wrote {args.out / name}")
    build_footbridge().write(str(args.out / "footbridge-ifc4x3.ifc"))
    print(f"wrote {args.out / 'footbridge-ifc4x3.ifc'}")
    # IFC-ZIP: content is reproducible; archive bytes may vary with the zlib build (compare contents, not bytes)
    write_ifczip(args.out / "pavilion-ifc4.ifc", args.out / "pavilion-ifc4.ifczip")
    print(f"wrote {args.out / 'pavilion-ifc4.ifczip'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
