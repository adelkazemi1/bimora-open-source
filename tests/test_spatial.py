from __future__ import annotations

import pytest

from bimora import ModelData
from bimora.spatial import analysis


def test_hierarchy_tree(ifc4: ModelData) -> None:
    tree = analysis.hierarchy(ifc4)
    assert tree["length_unit"] == "mm"
    project = tree["roots"][0]
    assert project["ifc_class"] == "IfcProject"
    building = project["children"][0]["children"][0]
    assert building["name"] == "Pavilion"
    storeys = {s["name"]: s for s in building["children"]}
    assert storeys["Ground Floor"]["element_count"] == 8
    assert {c["name"] for c in storeys["First Floor"]["children"]} == {"101", "102"}


def test_floors_ordered_by_elevation(ifc4: ModelData) -> None:
    rows = analysis.floors(ifc4)
    assert [r["name"] for r in rows] == ["Ground Floor", "First Floor"]
    assert rows[1]["elevation"] == 3500.0 and rows[1]["elevation_unit"] == "mm"
    assert [r["space_count"] for r in rows] == [2, 2]


def test_room_inventory(ifc4: ModelData) -> None:
    rooms = {r["number"]: r for r in analysis.room_inventory(ifc4)}
    assert rooms["101"]["name"] == "Studio"
    assert rooms["101"]["storey"] == "First Floor"
    assert rooms["101"]["NetFloorArea"] == {"value": 55.0, "unit": "m2", "m2": 55.0, "source": "declared"}
    assert rooms["101"]["category"] == "BIMORA OS Example Classification:SP-WORK"


def test_area_summary_is_a_sum_of_declared_quantities(ifc4: ModelData) -> None:
    s = analysis.area_summary(ifc4)
    assert s["calculated"] == "sum of declared quantities"
    assert s["total"]["NetFloorArea"] == pytest.approx(42.5 + 28.0 + 55.0 + 18.75)
    assert s["per_storey"]["Ground Floor"]["NetFloorArea"] == pytest.approx(70.5)
    assert s["spaces_without_declared_area"] == []


def test_area_summary_in_square_feet_matches_imperial_file(ifc4: ModelData, ifc2x3: ModelData) -> None:
    metric = analysis.area_summary(ifc4, "ft2")["total"]["NetFloorArea"]
    imperial = analysis.area_summary(ifc2x3, "ft2")["total"]["NetFloorArea"]
    assert metric == pytest.approx(imperial, rel=1e-4)


def test_missing_areas_are_listed_not_estimated(incomplete: ModelData) -> None:
    s = analysis.area_summary(incomplete)
    assert len(s["spaces_without_declared_area"]) == 1
    # this file deliberately declares areas in square feet (mixed units): totals are converted, not re-read as m2
    assert s["total"]["NetFloorArea"] == pytest.approx((42.5 + 55.0 + 18.75) * 0.09290304, rel=1e-4)


def test_space_classes(ifc4: ModelData) -> None:
    groups = analysis.space_classes(ifc4)
    assert sorted(groups["BIMORA OS Example Classification:SP-WORK"]) == ["101", "G02"]
    assert groups["BIMORA OS Example Classification:SP-CIRC"] == ["G01"]


def test_element_statistics(ifc4: ModelData) -> None:
    stats = analysis.element_statistics(ifc4)
    assert stats["total"] == 16
    assert stats["by_class"]["IfcWall"] == 8
    assert stats["by_storey"] == {"First Floor": 8, "Ground Floor": 8}
    assert stats["by_storey_and_class"]["Ground Floor"]["IfcDoor"] == 1
    assert stats["openings"] == 1


def test_grouping(ifc4: ModelData) -> None:
    assert len(analysis.group_elements(ifc4, "ifc_class")["IfcWindow"]) == 4
    assert len(analysis.group_elements(ifc4, "storey")["First Floor"]) == 8
    assert len(analysis.group_elements(ifc4, "material")["Concrete C30/37"]) == 10
    assert analysis.group_elements(ifc4, "type") == {"(no type)": [e.global_id for e in ifc4.elements]}
    with pytest.raises(ValueError, match="by must be"):
        analysis.group_elements(ifc4, "colour")


def test_spatial_relationships(ifc4: ModelData) -> None:
    rel = {r["name"]: r for r in analysis.spatial_relationships(ifc4)}
    assert rel["Door GF-D1"]["relationship"] == "via-host"
    assert rel["Window GF-W1"]["relationship"] == "direct"
    assert rel["Window GF-W1"]["container_class"] == "IfcBuildingStorey"
