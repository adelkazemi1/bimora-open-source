"""v0.3.0: revision comparison options, federated analysis, geometry diagnostics, IDS checks."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from bimora import CompareOptions, ConfigError, InputError, ModelData, read_model
from bimora.geometry.diagnostics import GeometryLimits, geometry_check, render_text
from bimora.ids.check import check_ids, ids_available, read_ids
from bimora.interoperability.compare import compare_models
from bimora.quality.federation import federate, load_models
from bimora.quality.federation import render_text as federation_text
from tests.conftest import EXAMPLES, IFC2X3, IFC4

FED = EXAMPLES / "federated"
ARCH, STRUCT, MEP = (FED / f"harbour-{d}-ifc4.ifc" for d in ("architecture", "structure", "mep"))
GEOMETRY = EXAMPLES / "geometry" / "geometry-diagnostics-ifc4.ifc"
IDS = EXAMPLES / "ids"
needs_ids = pytest.mark.skipif(not ids_available(), reason="ifctester not installed")


# ── comparison ───────────────────────────────────────────────────────────────


def test_change_types_relationships_and_type_assignment(ifc4: ModelData) -> None:
    after = copy.deepcopy(ifc4)
    door = next(e for e in after.elements if e.host_id)
    door.host_id = "another-wall"
    wall = next(e for e in after.elements if e.ifc_class == "IfcWall")
    wall.aggregate_parent_id = "assembly"
    wall.type_id = "new-type"
    wall.name = "Renamed wall"
    r = compare_models(ifc4, after)
    assert r.summary["changed"] == 2
    assert r.changes_by_type == {"name": 1, "type": 1, "relationship": 2}
    fields = {c.field for d in r.changed for c in d.changes}
    assert fields == {"relationship:host", "relationship:aggregate", "type:assignment", "identity:name"}
    doc = r.to_dict()
    assert doc["changes_by_type"] and all("change_type" in c for d in doc["changed"] for c in d["changes"])


def test_tolerances_are_configurable(ifc4: ModelData) -> None:
    after = copy.deepcopy(ifc4)
    space = after.spaces[0]
    q = next(x for x in space.quantities if x.name == "NetFloorArea")
    q.value, q.si_value = q.value + 0.004, q.si_value + 0.004
    assert compare_models(ifc4, after).summary["changed"] == 1
    loose = CompareOptions(quantity_tolerances={"NetFloorArea": 0.01})
    assert compare_models(ifc4, after, loose).summary["changed"] == 0
    assert compare_models(ifc4, after, CompareOptions(rel_tol=1e-3)).summary["changed"] == 0


def test_unit_normalisation_between_metric_and_imperial(ifc4: ModelData, ifc2x3: ModelData) -> None:
    r = compare_models(ifc4, ifc2x3, CompareOptions(rel_tol=1e-4))
    assert r.summary["changed"] == 0  # same quantities once both are in SI units
    assert any("Measurement systems differ" in w for w in r.warnings)


def test_uncertain_matches(ifc4: ModelData) -> None:
    regenerated = copy.deepcopy(ifc4)
    for i, e in enumerate([*regenerated.elements, *regenerated.spaces]):
        e.global_id = f"{i:022d}"
    plain = compare_models(ifc4, regenerated)
    assert plain.summary["added"] == 20 and plain.uncertain == []
    fb = compare_models(ifc4, regenerated, CompareOptions(fallback_matching=True))
    assert fb.summary["added"] == fb.summary["removed"] == 0
    assert len(fb.uncertain) == 20
    assert all(d.match == "uncertain" and d.before_global_id != d.global_id for d in fb.uncertain)
    reclassed = copy.deepcopy(ifc4)
    reclassed.elements[0].ifc_class = "IfcCurtainWall"
    r = compare_models(ifc4, reclassed)
    assert len(r.uncertain) == 1 and "class changed" in r.uncertain[0].match_reason
    assert r.summary["changed"] == 0


# ── federation ───────────────────────────────────────────────────────────────


def test_federated_analysis_of_the_example_set() -> None:
    models = load_models([ARCH, STRUCT, MEP])
    r = federate(models, ["architecture", "structure", "mep"])
    checks = sorted((f.check, f.severity) for f in r.findings)
    assert checks == [
        ("coordinates", "warning"),
        ("coordinates", "warning"),
        ("duplicate-id", "error"),
        ("project", "info"),
        ("storeys", "warning"),
        ("units", "warning"),
    ]
    dup = next(f for f in r.findings if f.check == "duplicate-id")
    assert dup.models == ["harbour-architecture-ifc4.ifc", "harbour-mep-ifc4.ifc"]
    level1 = next(row for row in r.storey_matrix if row["storey"] == "Level 1")
    assert level1["elevation_m"] == {
        "harbour-architecture-ifc4.ifc": 3.6,
        "harbour-structure-ifc4.ifc": 3.55,
        "harbour-mep-ifc4.ifc": 3.6,
    }
    assert [m["discipline"] for m in r.models] == ["architecture", "structure", "mep"]
    assert all(f.models for f in r.findings)  # every finding names its source models
    assert "not geometric alignment verification" in r.disclaimer
    assert "Level 1" in federation_text(r)


def test_federation_derives_disciplines_and_rejects_bad_input() -> None:
    models = load_models([ARCH, MEP])
    r = federate(models)
    assert [m["discipline"] for m in r.models] == ["architecture", "mep"]
    assert r.models[0]["discipline_source"] == "derived from element classes"
    with pytest.raises(ValueError):
        federate(models[:1])
    with pytest.raises(ValueError):
        federate(models, ["architecture", "plumbing"])
    same = federate([read_model(IFC4), read_model(IFC4)])
    assert [f.check for f in same.findings].count("duplicate-id") == 20
    assert same.models[1]["model"] == "pavilion-ifc4.ifc (2)"


def test_parallel_loading_gives_the_same_result() -> None:
    serial = federate(load_models([ARCH, STRUCT]))
    parallel = federate(load_models([ARCH, STRUCT], jobs=2))
    assert serial.to_dict() == parallel.to_dict()


def test_mixed_schema_and_unit_federation(ifc4: ModelData, ifc2x3: ModelData) -> None:
    r = federate([ifc4, ifc2x3])
    assert {f.check for f in r.findings} >= {"schema", "units", "duplicate-id"}
    ground = next(row for row in r.storey_matrix if row["storey"] == "First Floor")
    assert ground["elevation_m"]["pavilion-ifc4.ifc"] == pytest.approx(3.5)
    assert ground["elevation_m"]["pavilion-ifc2x3-imperial.ifc"] == pytest.approx(3.5, abs=1e-3)


# ── geometry ─────────────────────────────────────────────────────────────────


def test_geometry_diagnostics_fixture() -> None:
    r = geometry_check(GEOMETRY)
    assert r.counts == {
        "no-representation": 1,
        "no-body-representation": 1,
        "empty-representation": 1,
        "unsupported-representation": 1,
        "large-coordinates": 1,
        "degenerate-geometry": 1,
    }
    by_name = {i.name: i.issue for i in r.issues}
    assert by_name["Wall far from the origin"] == "large-coordinates"
    assert by_name["Zero-thickness wall"] == "degenerate-geometry"
    assert "Valid wall" not in by_name
    assert r.checked == 7 and r.with_geometry == 3 and r.not_checked == 0
    assert r.bounds_m == {"min": [0.0, 0.0, 0.0], "max": [5000005.0, 2.0, 3.0]}
    assert "Not clash detection" in render_text(r)


def test_geometry_limits_and_clean_model() -> None:
    limited = geometry_check(GEOMETRY, GeometryLimits(max_elements=2))
    assert limited.checked == 2 and limited.not_checked == 5 and limited.stopped_by == "max_elements"
    raised = geometry_check(GEOMETRY, GeometryLimits(max_coordinate_m=1e7))
    assert "large-coordinates" not in raised.counts
    clean = geometry_check(ARCH)
    assert clean.issues == [] and clean.with_geometry == 14
    assert clean.bounds_m is not None and clean.bounds_m["max"][2] == pytest.approx(7.0)
    assert geometry_check(IFC4).counts == {"no-representation": 16}  # metadata-only example


# ── IDS ──────────────────────────────────────────────────────────────────────


@needs_ids
def test_ids_examples_are_valid_ids_files() -> None:
    for p in IDS.glob("*.ids"):
        assert read_ids(p).specifications, p.name


@needs_ids
def test_ids_results_against_examples() -> None:
    r = check_ids(IFC4, IDS / "architectural-model.ids")
    assert not r.status
    failing = list(r.findings)
    assert len(failing) == 1 and failing[0].element_name == "Door L1-D1"
    assert failing[0].rule_id == "IDS-02" and failing[0].category == "ids"
    assert "FireRating" in failing[0].description
    assert check_ids(ARCH, IDS / "architectural-model.ids").status
    assert check_ids(STRUCT, IDS / "structural-model.ids").status
    mep = check_ids(MEP, IDS / "asset-information-delivery.ids")
    assert {f.element_name for f in mep.findings} == {"Supply diffuser L00-2", "Supply diffuser L01-2"}
    d = mep.to_dict()
    assert d["status"] == "fail" and d["engine"].startswith("ifctester")
    assert "not buildingSMART certification" in d["disclaimer"]


@needs_ids
def test_ids_required_and_prohibited_specifications(write_ifc) -> None:
    r = check_ids(STRUCT, IDS / "architectural-model.ids")
    required = [f for f in r.findings if "required specification" in f.description]
    assert {f.rule_id for f in required} == {"IDS-01", "IDS-03"}
    incomplete = check_ids(EXAMPLES / "pavilion-ifc4-incomplete.ifc", IDS / "architectural-model.ids")
    assert any(
        "prohibited" in f.description and f.ifc_class == "IfcBuildingElementProxy"
        for f in incomplete.findings
    )
    r2x3 = check_ids(IFC2X3, IDS / "mep-model.ids")
    assert all(not s.applies_to_schema for s in r2x3.specifications) and r2x3.status


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b'<?xml version="1.0"?><!DOCTYPE ids [<!ENTITY x "y">]><ids/>', "DTD or entity"),
        (b"<ids><unclosed></ids>", "not well-formed|not a valid IDS"),
        (
            b'<?xml version="1.0"?><ids xmlns="http://standards.buildingsmart.org/IDS"><info/></ids>',
            "not a valid IDS",
        ),
        (b"\xff\xfe<\x00i\x00d\x00s\x00", "UTF-8"),
        (b"\xc3\x28 not utf8", "UTF-8|not an XML"),
        (b"plain text", "not an XML"),
    ],
)
@needs_ids
def test_unsafe_or_invalid_ids_files_are_refused(tmp_path: Path, content: bytes, message: str) -> None:
    p = tmp_path / "bad.ids"
    p.write_bytes(content)
    with pytest.raises(ConfigError, match=message):
        read_ids(p)


def test_ids_file_limits(tmp_path: Path) -> None:
    with pytest.raises(InputError):
        read_ids(tmp_path / "missing.ids")
    big = tmp_path / "big.ids"
    big.write_bytes(b"<ids>" + b" " * 2048 + b"</ids>")
    with pytest.raises(ConfigError, match="larger than"):
        read_ids(big, max_bytes=1024)


def test_missing_ifctester_gives_a_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real_import = builtins.__import__

    def fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name.startswith("ifctester"):
            raise ImportError("no ifctester")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ConfigError, match=r"bimora-open-source\[ids\]"):
        read_ids(IDS / "mep-model.ids")
    assert ids_available() is False
