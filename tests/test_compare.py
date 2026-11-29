from __future__ import annotations

import copy

from bimora import ModelData
from bimora.interoperability.compare import compare_models


def test_revision_b_changes(ifc4: ModelData, revision_b: ModelData) -> None:
    r = compare_models(ifc4, revision_b)
    assert r.summary == {
        "added": 1,
        "removed": 2,
        "changed": 4,
        "unchanged": 14,
        "changed_by_category": {
            "classification": 2,
            "identity": 1,
            "property": 1,
            "quantity": 1,
            "spatial": 1,
        },
    }
    assert [a["name"] for a in r.added] == ["Door L1-D2"]
    assert sorted(x["name"] for x in r.removed) == ["L1 external wall W", "Window GF-W2"]
    changes = {d.name: {c.field: (c.before, c.after) for c in d.changes} for d in r.changed}
    assert changes["GF external wall N"] == {"property:Pset_WallCommon.FireRating": ("REI 60", "REI 90")}
    assert changes["Window L1-W2"] == {"spatial:storey": ("First Floor", "Ground Floor")}
    assert changes["GF external wall E"]["classification"][1] == [
        "BIMORA OS Example Classification:EF-25-30 (External walls)"
    ]
    room = changes["102"]
    assert room["identity:long_name"] == ("Meeting Room", "Board Room")
    assert room["quantity:Qto_SpaceBaseQuantities.NetFloorArea"] == ("18.75 m2", "21.0 m2")
    assert r.warnings == []
    d = r.to_dict()
    assert "not clash detection" in d["method"]


def test_identical_models_have_no_differences(ifc4: ModelData) -> None:
    r = compare_models(ifc4, ifc4)
    assert r.summary["added"] == r.summary["removed"] == r.summary["changed"] == 0


def test_schema_change_with_same_identifiers(ifc4: ModelData, ifc2x3: ModelData) -> None:
    r = compare_models(ifc4, ifc2x3)
    assert any("Schemas differ" in w for w in r.warnings)
    assert r.summary["added"] == r.summary["removed"] == 0
    # imperial values round to 4 decimals of a foot, so tiny quantity differences remain visible
    assert set(r.summary["changed_by_category"]) <= {"quantity"}


def test_regenerated_identifiers_raise_a_warning(ifc4: ModelData) -> None:
    other = copy.deepcopy(ifc4)
    for i, e in enumerate([*other.elements, *other.spaces]):
        e.global_id = f"{i:022d}"
    r = compare_models(ifc4, other)
    assert r.summary["added"] == r.summary["removed"] == 20
    assert any("regenerated" in w for w in r.warnings)


def test_duplicate_identifiers_are_reported(incomplete: ModelData) -> None:
    r = compare_models(incomplete, incomplete)
    assert any("duplicated GlobalIds" in w for w in r.warnings)
