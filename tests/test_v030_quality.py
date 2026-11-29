"""v0.3.0: integrity checks, quality rules BIM013-BIM025, profiles and information completeness."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

from bimora import ConfigError, ModelData, read_model
from bimora.quality.completeness import DIMENSIONS, completeness, render_text
from bimora.validation.config import (
    DEFAULT_CONFIG,
    SEVERITIES,
    list_profiles,
    load_config,
    merge_config,
    profiles_dir,
)
from bimora.validation.engine import RULES, validate
from tests.conftest import EXAMPLES, IFC2X3, IFC4, INCOMPLETE

FED = EXAMPLES / "federated"
HAS_YAML = importlib.util.find_spec("yaml") is not None
needs_yaml = pytest.mark.skipif(not HAS_YAML, reason="PyYAML not installed")
ARCH, STRUCT, MEP = (FED / f"harbour-{d}-ifc4.ifc" for d in ("architecture", "structure", "mep"))

BROKEN = """#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'P',$,$,$,$,$,$);
#2=IFCWALL('1YvctVUKr0kugbFTf53O9L',$,'W',$,$,$,$,$,$);
#3=IFCRELCONTAINEDINSPATIALSTRUCTURE('2YvctVUKr0kugbFTf53O9L',$,$,$,(#2,#999),#1);
#4=IFCRELAGGREGATES('3YvctVUKr0kugbFTf53O9L',$,$,$,#888,(#2));
#5=IFCRELDEFINESBYPROPERTIES('4YvctVUKr0kugbFTf53O9L',$,'has #77 in text',$,(#2),#1);
#6=IFCRELASSOCIATESMATERIAL('5YvctVUKr0kugbFTf53O9L',$,$,$,(),$);"""


# ── integrity ────────────────────────────────────────────────────────────────


def test_integrity_detects_broken_invalid_and_unresolved_references(write_ifc) -> None:
    m = read_model(write_ifc(BROKEN))
    kinds = sorted((i.kind, i.step_id, i.attribute) for i in m.integrity)
    assert ("broken-relationship", 4, "RelatingObject") in kinds
    assert ("broken-relationship", 6, "RelatedObjects") in kinds
    assert ("broken-relationship", 6, "RelatingMaterial") in kinds
    assert ("invalid-reference", 3, "RelatingStructure") in kinds  # IfcProject is not a spatial element
    assert ("invalid-reference", 5, "RelatingPropertyDefinition") in kinds
    unresolved = sorted(i.detail for i in m.integrity if i.kind == "unresolved-reference")
    assert unresolved == [
        "#3 refers to #999, which is not defined in the file.",
        "#4 refers to #888, which is not defined in the file.",
    ]  # '#77' inside a string literal is not a reference
    owner = next(i for i in m.integrity if i.kind == "unresolved-reference" and i.step_id == 3)
    assert (
        owner.ifc_class == "IfcRelContainedInSpatialStructure" and owner.global_id == "2YvctVUKr0kugbFTf53O9L"
    )
    result = validate(m, "general")
    crit = [f for f in result.findings if f.severity == "critical"]
    assert {f.rule_id for f in crit} == {"BIM021", "BIM022"}
    assert all(f.category == "relationships" and f.source_file == "t.ifc" for f in crit)


def test_reference_scan_can_be_disabled(write_ifc) -> None:
    m = read_model(write_ifc(BROKEN), check_references=False)
    assert not [i for i in m.integrity if i.kind == "unresolved-reference"]


def test_examples_have_no_integrity_issues() -> None:
    for p in [IFC4, IFC2X3, ARCH, STRUCT, MEP, EXAMPLES / "footbridge-ifc4x3.ifc"]:
        assert read_model(p).integrity == [], p.name


def test_committed_examples_are_schema_valid_except_intentional_errors() -> None:
    for p in [*EXAMPLES.glob("*.ifc"), *FED.glob("*.ifc")]:
        issues = read_model(p, schema_check=True).schema_issues
        if p.name == "pavilion-ifc4-incomplete.ifc":
            assert issues is not None and len(issues) == 1  # the intentional duplicate GlobalId
        else:
            assert issues == [], (p.name, issues)
    geo = read_model(EXAMPLES / "geometry" / "geometry-diagnostics-ifc4.ifc", schema_check=True)
    assert [i["attribute"] for i in geo.schema_issues or []] == ["Items"]


def test_coordinates_and_documents_and_disciplines() -> None:
    arch, mep, struct = read_model(ARCH), read_model(MEP), read_model(STRUCT)
    assert arch.coordinates["projected_crs"]["name"] == "EPSG:25832"
    assert arch.coordinates["map_conversion"]["eastings"] == 500000.0
    assert mep.coordinates["map_conversion"] is None
    ahu = next(e for e in mep.elements if e.ifc_class == "IfcUnitaryEquipment")
    assert ahu.documents == ["DS-AHU-01"] and ahu.discipline == "mep"
    assert {e.discipline for e in struct.elements if e.ifc_class != "IfcSlab"} == {
        "structure"
    }  # slabs: class default architecture
    wall = next(e for e in arch.elements if e.ifc_class == "IfcWall")
    assert wall.has_representation and wall.representation_types == ["Body:SweptSolid"]
    assert wall.discipline == "architecture"


def test_model_index_is_cached_and_not_copied(ifc4: ModelData) -> None:
    idx = ifc4.index
    assert ifc4.index is idx and len(idx.by_global_id) == 20
    clone = copy.deepcopy(ifc4)
    clone.elements[0].global_id = "changed"
    assert "changed" in clone.index.by_global_id  # the copy builds its own index
    clone.elements[0].global_id = "changed-again"
    clone.reindex()
    assert "changed-again" in clone.index.by_global_id


# ── rules ────────────────────────────────────────────────────────────────────


def test_default_rules_unchanged_and_new_rules_opt_in(ifc4: ModelData) -> None:
    assert [r.rule_id for r in RULES if r.default_enabled] == [f"BIM{n:03d}" for n in range(1, 13)]
    assert [r.rule_id for r in RULES if not r.default_enabled] == [f"BIM{n:03d}" for n in range(13, 26)]
    assert validate(ifc4).rules_run == [f"BIM{n:03d}" for n in range(1, 13)]
    general = validate(ifc4, "general")
    assert "BIM013" in general.rules_run and "BIM025" not in general.rules_run  # schema check not run
    assert general.findings == []
    assert SEVERITIES == ("info", "warning", "error", "critical")


def test_orphaned_and_storey_assignment(incomplete: ModelData, ifc4: ModelData) -> None:
    r = validate(incomplete, "general")
    orphans = [f for f in r.findings if f.rule_id == "BIM013"]
    assert {f.ifc_class for f in orphans} == {"IfcWindow"} and len(orphans) == 4
    m = copy.deepcopy(ifc4)
    site = m.by_class("IfcSite")[0]
    wall = next(e for e in m.elements if e.ifc_class == "IfcWall")
    wall.container_id, wall.container_class, wall.container_name = site.global_id, "IfcSite", site.name
    wall.storey_id = wall.storey_name = None
    found = [f for f in validate(m, "general").findings if f.rule_id == "BIM014"]
    assert len(found) == 1 and "IfcSite" in found[0].description


def test_detached_container_and_types_and_quantities(ifc4: ModelData) -> None:
    m = copy.deepcopy(ifc4)
    storey = m.storeys[0]
    storey.parent_id = "not-in-model"
    wall = next(e for e in m.elements if e.ifc_class == "IfcWall" and e.storey_id == storey.global_id)
    wall.properties["Pset_WallCommon"]["IsExternal"] = "yes"
    wall.quantities[0].value = 0.0
    door = next(e for e in m.elements if e.ifc_class == "IfcDoor")
    cfg = merge_config(load_config("general"), {"quantity_ranges": {"IfcDoor.Width": [1.5, None]}})
    by_rule = validate(m, cfg).by_rule()
    assert by_rule["BIM015"] >= 1
    findings = validate(m, cfg).findings
    typ = next(f for f in findings if f.rule_id == "BIM016")
    assert "a string ('yes'); the profile expects boolean" in typ.description
    assert any(f.rule_id == "BIM017" and "is zero" in f.description for f in findings)
    assert any(
        f.rule_id == "BIM017" and f.element_id == door.global_id and "outside" in f.description
        for f in findings
    )


def test_quantity_units_space_information_and_naming(ifc4: ModelData) -> None:
    m = copy.deepcopy(ifc4)
    m.spaces[0].quantities[0].unit = "ft2"
    m.spaces[1].storey_id = None
    m.spaces[1].object_type = None
    m.spaces[1].classifications = []
    m.elements[0].name = " Wall "
    m.elements[1].name = "Default"
    cfg = merge_config(load_config("general"), {"naming_conventions": {"IfcBuildingStorey": "Level \\d+"}})
    r = validate(m, cfg)
    assert any(f.rule_id == "BIM018" and "ft2 in a metric project" in f.description for f in r.findings)
    assert any(f.rule_id == "BIM019" and "no storey" in f.description for f in r.findings)
    names = [f.description for f in r.findings if f.rule_id == "BIM020"]
    assert any("repeated spaces" in d for d in names) and any("placeholder" in d for d in names)
    assert sum("naming convention" in d for d in names) == 2  # 'Ground Floor' and 'First Floor'


def test_asset_and_document_rules_with_fm_profile() -> None:
    r = validate(read_model(MEP), "facility-management")
    assets = [f for f in r.findings if f.rule_id == "BIM023"]
    assert {f.element_name for f in assets} == {"Supply diffuser L00-2", "Supply diffuser L01-2"}
    assert not [f for f in r.findings if f.rule_id == "BIM024"]  # the AHU has its data sheet


def test_schema_rule_reports_ifcopenshell_errors(write_ifc) -> None:
    p = write_ifc(
        "#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,$,$,$,$,$,$,$);\n#2=IFCWALL($,$,'W',$,$,$,$,$,$);"
    )
    m = read_model(p, schema_check=True)
    r = validate(m, "interoperability")
    schema = [f for f in r.findings if f.rule_id == "BIM025"]
    assert schema and all(f.description.startswith("Schema:") for f in schema)
    assert any(f.step_id == 2 and "GlobalId" in (f.source_property or "") for f in schema)


def test_findings_carry_category_source_and_step(incomplete: ModelData) -> None:
    f = validate(incomplete, "general").findings[0]
    assert f.category and f.source_file == "pavilion-ifc4-incomplete.ifc" and f.rule_title
    d = validate(incomplete).to_dict()
    assert d["profile"]["name"] == "default" and d["by_category"]


# ── profiles ─────────────────────────────────────────────────────────────────


def test_builtin_profiles() -> None:
    names = [p["name"] for p in list_profiles()]
    assert names == [
        "architecture",
        "facility-management",
        "general",
        "interoperability",
        "mep",
        "real-estate",
        "spaces",
        "structure",
        "visualization",
    ]
    for name in names:
        assert load_config(name)["profile"]["name"] == name
        raw = json.loads((profiles_dir() / f"{name}.json").read_text(encoding="utf-8"))
        assert "Not a certified standard" in raw["note"]
    assert load_config("real-estate")["profile"]["chain"] == ["general", "spaces", "real-estate"]


@needs_yaml
def test_organisation_profiles_extend_builtin(tmp_path: Path) -> None:
    yaml_profile = tmp_path / "studio.yaml"
    yaml_profile.write_text(
        "name: studio\nextends: architecture\nrequired_properties:\n  IfcDoor: [Pset_DoorCommon.AcousticRating]\n"
        "rules:\n  BIM020: {enabled: false}\n",
        encoding="utf-8",
    )
    cfg = load_config(yaml_profile)
    assert cfg["profile"]["chain"] == ["general", "architecture", "studio"]
    assert cfg["required_properties"]["IfcDoor"] == ["Pset_DoorCommon.AcousticRating"]
    assert cfg["rules"]["BIM020"] == {"enabled": False} and cfg["rules"]["BIM013"] == {"enabled": True}
    child = tmp_path / "child.json"
    child.write_text(json.dumps({"extends": "studio.yaml", "space_requirements": ["name"]}), encoding="utf-8")
    assert load_config(child)["profile"]["chain"] == ["general", "architecture", "studio", "child"]
    toml = tmp_path / "t.toml"
    toml.write_text('extends = "spaces"\n[rules.BIM019]\nseverity = "critical"\n', encoding="utf-8")
    assert load_config(toml)["rules"]["BIM019"]["severity"] == "critical"


@pytest.mark.parametrize(
    "body",
    [
        {"property_types": {"NoDot": "boolean"}},
        {"property_types": {"P.X": "date"}},
        {"quantity_ranges": {"IfcSpace.NetFloorArea": [10, 1]}},
        {"quantity_ranges": {"IfcSpace.NetFloorArea": [True, 1]}},
        {"naming_conventions": {"IfcSpace": "("}},
        {"disciplines": {"IfcSlab": "plumbing"}},
        {"space_requirements": ["colour"]},
        {"asset_identifier_sources": [""]},
        {"storey_required_for": "IfcWall"},
        {"rules": {"BIM013": {"severity": "fatal"}}},
    ],
)
def test_invalid_v030_configuration_is_rejected(body: dict) -> None:
    with pytest.raises(ConfigError):
        merge_config(DEFAULT_CONFIG, body)


def test_profile_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="profile not found"):
        load_config("no-such-profile")
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text('{"extends": "b.json"}')
    b.write_text('{"extends": "a.json"}')
    with pytest.raises(ConfigError, match="too deep"):
        load_config(a)
    if HAS_YAML:
        bad = tmp_path / "bad.yaml"
        bad.write_text("rules: [unclosed", encoding="utf-8")
        with pytest.raises(ConfigError, match="invalid YAML"):
            load_config(bad)
        unsafe = tmp_path / "unsafe.yaml"
        unsafe.write_text("!!python/object/apply:os.system ['echo hi']\n", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(unsafe)


def test_yaml_profile_without_pyyaml_gives_a_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import builtins

    real_import = builtins.__import__

    def fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "yaml":
            raise ImportError("no yaml")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", fake_import)
    p = tmp_path / "p.yaml"
    p.write_text("name: x\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"bimora-open-source\[yaml\]"):
        load_config(p)


# ── completeness ─────────────────────────────────────────────────────────────


def test_completeness_formula_and_traceability(ifc4: ModelData) -> None:
    r = completeness(ifc4, "architecture")
    o = r.overall
    assert (o.satisfied, o.applicable) == (113, 118) and o.score == 95.8
    assert set(r.groups["dimension"]) == set(DIMENSIONS)
    assert r.groups["dimension"]["asset_identifier"].score is None  # nothing applicable: no score
    missing = r.missing()
    assert len(missing) == o.applicable - o.satisfied
    assert {c.requirement for c in missing} >= {"Pset_DoorCommon.FireRating", "Pset_SlabCommon.IsExternal"}
    assert sum(g.applicable for g in r.groups["storey"].values()) == o.applicable
    d = r.to_dict(include_checks=True)
    assert len(d["checks"]) == 118 and "satisfied checks / applicable checks" in d["formula"]
    assert "Missing information (5)" in render_text(r)


def test_completeness_by_discipline_building_and_space() -> None:
    r = completeness(read_model(MEP), "facility-management")
    assert r.groups["dimension"]["asset_identifier"].to_dict() == {
        "applicable": 7,
        "satisfied": 5,
        "missing": 2,
        "score": 71.4,
    }
    assert set(r.groups["discipline"]) == {"mep"}
    assert set(r.groups["building"]) == {"Harbour Studio"}
    cfg = merge_config(load_config(None), {"disciplines": {"IfcWall": "structure"}})
    assert "structure" in completeness(read_model(IFC4), cfg).groups["discipline"]
    assert completeness(read_model(INCOMPLETE)).overall.score is not None
