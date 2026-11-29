from __future__ import annotations

from collections import Counter

import pytest

from bimora import ModelData


def test_project_metadata(ifc4: ModelData) -> None:
    assert ifc4.project["name"] == "BIMORA OS Example Pavilion"
    assert ifc4.project["phase"] == "Revision A"
    assert ifc4.project["count"] == 1
    assert ifc4.header["originating_system"] == "bimora-open-source scripts/generate_examples.py"


def test_metric_units(ifc4: ModelData) -> None:
    assert ifc4.measurement_system == "metric"
    assert ifc4.units["LENGTHUNIT"]["symbol"] == "mm"
    assert ifc4.units["LENGTHUNIT"]["si_scale"] == pytest.approx(0.001)
    assert ifc4.units["AREAUNIT"]["symbol"] == "m2"
    assert ifc4.units["VOLUMEUNIT"]["symbol"] == "m3"


def test_imperial_units(ifc2x3: ModelData) -> None:
    assert ifc2x3.measurement_system == "imperial"
    assert ifc2x3.units["LENGTHUNIT"]["symbol"] == "ft"
    assert ifc2x3.units["LENGTHUNIT"]["si_scale"] == pytest.approx(0.3048)
    assert ifc2x3.units["AREAUNIT"]["symbol"] == "ft2"
    assert ifc2x3.units["VOLUMEUNIT"]["symbol"] == "ft3"


def test_mixed_units_detected(incomplete: ModelData) -> None:
    assert incomplete.measurement_system == "mixed"


def test_hierarchy(ifc4: ModelData) -> None:
    counts = Counter(n.ifc_class for n in ifc4.spatial)
    assert counts == {"IfcProject": 1, "IfcSite": 1, "IfcBuilding": 1, "IfcBuildingStorey": 2, "IfcSpace": 4}
    building = ifc4.buildings[0]
    assert building.name == "Pavilion"
    assert building.parent_class == "IfcSite"
    assert {s.parent_id for s in ifc4.storeys} == {building.global_id}
    assert sorted((s.name, s.elevation) for s in ifc4.storeys) == [
        ("First Floor", 3500.0),
        ("Ground Floor", 0.0),
    ]


def test_spaces(ifc4: ModelData) -> None:
    by_number = {s.name: s for s in ifc4.spaces}
    assert set(by_number) == {"G01", "G02", "101", "102"}
    lobby = by_number["G01"]
    assert lobby.long_name == "Lobby"
    assert lobby.storey_name == "Ground Floor"
    assert lobby.container_source == "aggregated"
    net = lobby.quantity("NetFloorArea")
    assert net is not None
    assert (net.value, net.unit, net.si_value, net.source) == (42.5, "m2", 42.5, "declared")
    assert lobby.properties["Pset_SpaceCommon"] == {"Reference": "G01", "IsExternal": False}


def test_element_classification_and_counts(ifc4: ModelData) -> None:
    assert Counter(e.ifc_class for e in ifc4.elements) == {
        "IfcWall": 8,
        "IfcWindow": 4,
        "IfcDoor": 2,
        "IfcSlab": 2,
    }
    assert ifc4.opening_count == 1
    assert all(e.global_id and len(e.global_id) == 22 for e in ifc4.elements)
    slab = next(e for e in ifc4.elements if e.ifc_class == "IfcSlab")
    assert slab.predefined_type == "FLOOR"


def test_property_sets_quantities_materials(ifc4: ModelData) -> None:
    wall = next(e for e in ifc4.elements if e.name == "GF external wall N")
    assert wall.properties["Pset_WallCommon"] == {
        "IsExternal": True,
        "LoadBearing": True,
        "FireRating": "REI 60",
    }
    assert wall.materials == ["Concrete C30/37", "Mineral wool insulation"]
    assert [(c.system, c.identification) for c in wall.classifications] == [
        ("BIMORA OS Example Classification", "EF-25-10")
    ]
    length = wall.quantity("Length")
    assert length is not None
    assert (length.value, length.unit, length.si_value, length.kind) == (
        12000.0,
        "mm",
        pytest.approx(12.0),
        "length",
    )
    volume = wall.quantity("NetVolume")
    assert volume is not None and volume.unit == "m3" and volume.value == pytest.approx(12.6)


def test_door_in_opening_takes_the_storey_of_its_host_wall(ifc4: ModelData) -> None:
    door = next(e for e in ifc4.elements if e.name == "Door GF-D1")
    assert door.container_source == "via-host"
    assert door.storey_name == "Ground Floor"
    assert door.containers == []
    other = next(e for e in ifc4.elements if e.name == "Door L1-D1")
    assert other.container_source == "direct"


def test_imperial_quantities_convert_to_si(ifc2x3: ModelData) -> None:
    wall = next(e for e in ifc2x3.elements if e.name == "GF external wall N")
    length = wall.quantity("Length")
    assert length is not None
    assert length.unit == "ft"
    assert length.si_value == pytest.approx(12.0, abs=1e-4)
    lobby = next(s for s in ifc2x3.spaces if s.name == "G01")
    area = lobby.quantity("NetFloorArea")
    assert area is not None and area.unit == "ft2"
    assert area.si_value == pytest.approx(42.5, abs=1e-3)


def test_ifc2x3_and_ifc4_examples_extract_the_same_building(ifc4: ModelData, ifc2x3: ModelData) -> None:
    assert ifc2x3.schema == "IFC2X3"
    assert {e.global_id for e in ifc2x3.elements} == {e.global_id for e in ifc4.elements}
    assert {(e.global_id, e.storey_name) for e in ifc2x3.elements} == {
        (e.global_id, e.storey_name) for e in ifc4.elements
    }
    w4 = next(e for e in ifc4.elements if e.name == "GF external wall N")
    w3 = next(e for e in ifc2x3.elements if e.name == "GF external wall N")
    assert w3.materials == w4.materials
    assert [c.identification for c in w3.classifications] == [c.identification for c in w4.classifications]


def test_to_dict_roundtrip(ifc4: ModelData) -> None:
    d = ifc4.to_dict()
    assert d["schema"] == "IFC4"
    assert len(d["elements"]) == 16
