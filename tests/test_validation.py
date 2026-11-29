from __future__ import annotations

import json
from pathlib import Path

import pytest

from bimora import ConfigError, ModelData
from bimora.validation.config import DEFAULT_CONFIG, load_config, merge_config
from bimora.validation.engine import DISCLAIMER, rule_catalog, validate


def test_complete_examples_have_no_findings(
    ifc4: ModelData, ifc2x3: ModelData, revision_b: ModelData
) -> None:
    for model in (ifc4, ifc2x3, revision_b):
        result = validate(model)
        assert result.findings == [], [f.description for f in result.findings]
        assert result.rules_run == [r["rule_id"] for r in rule_catalog() if r["default_enabled"]]


def test_incomplete_example_triggers_every_rule_family(incomplete: ModelData) -> None:
    result = validate(incomplete)
    assert result.by_rule() == {
        "BIM002": 2,
        "BIM003": 1,
        "BIM004": 1,
        "BIM005": 1,
        "BIM006": 1,
        "BIM007": 4,
        "BIM008": 1,
        "BIM009": 1,
        "BIM010": 2,
        "BIM011": 1,
        "BIM012": 2,
    }
    assert result.counts == {"info": 0, "warning": 10, "error": 7, "critical": 0}
    # errors first
    assert [f.severity for f in result.findings[:7]] == ["error"] * 7


def test_finding_structure(incomplete: ModelData) -> None:
    result = validate(incomplete)
    dup = [f for f in result.findings if f.rule_id == "BIM002"]
    assert {f.ifc_class for f in dup} == {"IfcWall", "IfcBuildingElementProxy"}
    assert all(f.element_id == dup[0].element_id for f in dup)
    empty = next(f for f in result.findings if f.rule_id == "BIM006")
    assert empty.source_property == "Pset_WallCommon.AcousticRating"
    assert empty.recommendation
    negative = next(f for f in result.findings if f.rule_id == "BIM012" and "negative" in f.description)
    assert negative.source_property == "Qto_WallBaseQuantities.NetVolume"
    units = next(f for f in result.findings if f.rule_id == "BIM008")
    assert units.element_id is None and "mix metric and imperial" in units.description
    d = result.to_dict()
    assert set(d["findings"][0]) == {
        "rule_id",
        "severity",
        "element_id",
        "ifc_class",
        "element_name",
        "description",
        "source_property",
        "recommendation",
        # added in v0.3.0
        "category",
        "source_file",
        "step_id",
        "rule_title",
    }


def test_disclaimer_is_always_present(ifc4: ModelData) -> None:
    d = validate(ifc4).to_dict()
    assert d["disclaimer"] == DISCLAIMER
    assert "not building-code compliance" in DISCLAIMER.lower()


def test_min_severity_filter(incomplete: ModelData) -> None:
    result = validate(incomplete)
    assert len(result.to_dict("error")["findings"]) == 7
    assert len(result.at_least("warning")) == 17


def test_rules_can_be_disabled_and_reclassified(incomplete: ModelData) -> None:
    cfg = merge_config(
        DEFAULT_CONFIG, {"rules": {"BIM009": {"enabled": False}, "BIM010": {"severity": "error"}}}
    )
    result = validate(incomplete, cfg)
    assert "BIM009" not in result.rules_run
    assert all(f.severity == "error" for f in result.findings if f.rule_id == "BIM010")


def test_custom_requirements(ifc4: ModelData) -> None:
    cfg = merge_config(
        DEFAULT_CONFIG,
        {
            "required_properties": {"IfcDoor": ["Pset_DoorCommon.FireRating"]},
            "required_quantities": {"IfcWindow": [["Perimeter"]]},
            "classification_required_for": [],
            "material_required_for": [],
        },
    )
    result = validate(ifc4, cfg)
    assert result.by_rule() == {"BIM011": 1, "BIM012": 4}


def test_config_files(tmp_path: Path, incomplete: ModelData) -> None:
    toml = tmp_path / "rules.toml"
    toml.write_text('[rules.BIM002]\nenabled = false\n\n[rules.BIM005]\nseverity = "error"\n')
    result = validate(incomplete, toml)
    assert "BIM002" not in result.by_rule()
    assert all(f.severity == "error" for f in result.findings if f.rule_id == "BIM005")
    js = tmp_path / "rules.json"
    js.write_text(json.dumps({"material_required_for": []}))
    assert "BIM010" not in validate(incomplete, js).by_rule()


@pytest.mark.parametrize(
    "bad",
    [
        {"unknown": 1},
        {"rules": {"BIM001": {"severity": "fatal"}}},
        {"rules": {"BIM001": {"enabled": "no"}}},
        {"rules": {"BIM001": {"other": True}}},
        {"required_properties": {"IfcWall": ["NoDot"]}},
        {"required_quantities": {"IfcWall": ["Length"]}},
        {"material_required_for": "IfcWall"},
        [],
    ],
)
def test_invalid_configuration_is_rejected(bad: object) -> None:
    with pytest.raises(ConfigError):
        merge_config(DEFAULT_CONFIG, bad)


def test_config_file_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.json")
    ini = tmp_path / "rules.ini"
    ini.write_text("a: 1")
    with pytest.raises(ConfigError, match=r"\.json, \.toml or \.yaml"):
        load_config(ini)
    broken = tmp_path / "broken.json"
    broken.write_text("{")
    with pytest.raises(ConfigError, match="invalid configuration"):
        load_config(broken)


def test_invalid_global_id_is_reported(ifc4: ModelData) -> None:
    import copy

    model = copy.deepcopy(ifc4)
    model.elements[0].global_id = "not-a-guid"
    model.elements[1].global_id = None
    result = validate(model)
    assert result.by_rule().get("BIM001") == 2


def test_missing_units_and_hierarchy_problems(ifc4: ModelData) -> None:
    import copy

    model = copy.deepcopy(ifc4)
    model.units = {}
    model.spatial = [n for n in model.spatial if n.ifc_class != "IfcBuilding"]
    for s in model.storeys:
        s.parent_class, s.parent_kind = "IfcSite", "site"
    result = validate(model)
    rules = result.by_rule()
    assert rules["BIM008"] == 1
    assert rules["BIM003"] == 1  # no building at all
    assert rules["BIM007"] == 2  # storeys under a site
