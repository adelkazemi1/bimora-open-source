"""v0.2.0: IFC-ZIP input and IFC4X3 (ADD2) support."""

from __future__ import annotations

import copy
import zipfile
from pathlib import Path

import pytest

from bimora import (
    FileTooLargeError,
    ModelData,
    ParseError,
    UnsupportedFormatError,
    load_model,
    read_model,
    sniff_schema,
)
from bimora.cli import main
from bimora.interoperability.compare import compare_models
from bimora.interoperability.json_export import model_to_json, validate_json
from bimora.validation.engine import validate
from tests.conftest import EXAMPLES, IFC4

IFC4X3_PAVILION = EXAMPLES / "pavilion-ifc4x3.ifc"
FOOTBRIDGE = EXAMPLES / "footbridge-ifc4x3.ifc"
IFCZIP = EXAMPLES / "pavilion-ifc4.ifczip"


def _zip(path: Path, entries: dict[str, bytes], method: int = zipfile.ZIP_DEFLATED) -> Path:
    with zipfile.ZipFile(path, "w", method) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


# ── IFC-ZIP ──────────────────────────────────────────────────────────────────


def test_ifczip_example_opens_like_the_plain_file() -> None:
    zipped, plain = read_model(IFCZIP), read_model(IFC4)
    assert zipped.container == "ifczip" and plain.container == "step"
    assert sniff_schema(IFCZIP) == "IFC4"
    assert zipped.declared_schema == "IFC4"
    assert {e.global_id for e in zipped.elements} == {e.global_id for e in plain.elements}
    assert validate(zipped).findings == []
    assert compare_models(plain, zipped).summary["changed"] == 0


def test_ifczip_example_contains_the_generated_model() -> None:
    with zipfile.ZipFile(IFCZIP) as zf:
        assert zf.namelist() == ["pavilion-ifc4.ifc"]
        # compare with normalised line endings: Git may check the plain file out with CRLF on Windows
        assert zf.read("pavilion-ifc4.ifc") == IFC4.read_bytes().replace(b"\r\n", b"\n")
        assert b"\r\n" not in zf.read("pavilion-ifc4.ifc")
        assert zf.infolist()[0].create_system == 3


def test_ifczip_extension_is_not_needed(tmp_path: Path) -> None:
    p = _zip(tmp_path / "model.bin", {"m.ifc": IFC4.read_bytes()})
    assert read_model(p).container == "ifczip"


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ({}, "exactly one .ifc file"),
        ({"a.ifc": b"x", "b.ifc": b"y"}, "exactly one .ifc file"),
        ({"readme.txt": b"no model"}, "exactly one .ifc file"),
    ],
)
def test_ifczip_needs_exactly_one_model(tmp_path: Path, entries: dict[str, bytes], message: str) -> None:
    p = _zip(tmp_path / "bad.ifczip", entries)
    with pytest.raises(UnsupportedFormatError, match=message):
        load_model(p)


def test_ifczip_content_is_checked_like_a_plain_file(tmp_path: Path) -> None:
    xml = _zip(tmp_path / "xml.ifczip", {"m.ifc": b'<?xml version="1.0"?><ifcXML/>'})
    with pytest.raises(UnsupportedFormatError, match="XML"):
        load_model(xml)
    nested = _zip(
        tmp_path / "nested.ifczip", {"m.ifc": _zip(tmp_path / "inner.zip", {"x.ifc": b"x"}).read_bytes()}
    )
    with pytest.raises(UnsupportedFormatError, match="nested"):
        load_model(nested)
    junk = _zip(tmp_path / "junk.ifczip", {"m.ifc": b"hello"})
    with pytest.raises(UnsupportedFormatError, match="ISO-10303-21"):
        load_model(junk)


def test_ifczip_size_and_ratio_limits(tmp_path: Path) -> None:
    p = _zip(tmp_path / "big.ifczip", {"m.ifc": IFC4.read_bytes()})
    with pytest.raises(FileTooLargeError, match="expands"):
        load_model(p, max_bytes=IFC4.stat().st_size - 1)
    bomb = _zip(tmp_path / "bomb.ifczip", {"m.ifc": b"ISO-10303-21;\n" + b" " * (8 * 1024 * 1024)})
    with pytest.raises(ParseError, match="compression ratio"):
        load_model(bomb)


def test_ifczip_entry_limit_and_damage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import bimora.ifc.loader as loader

    monkeypatch.setattr(loader, "MAX_ZIP_ENTRIES", 3)
    many = _zip(tmp_path / "many.ifczip", {f"f{i}.txt": b"x" for i in range(5)})
    with pytest.raises(UnsupportedFormatError, match="entries"):
        load_model(many)
    damaged = tmp_path / "damaged.ifczip"
    damaged.write_bytes(b"PK\x03\x04garbage")
    with pytest.raises(ParseError, match="damaged"):
        load_model(damaged)


def test_ifczip_nothing_is_extracted_to_disk(tmp_path: Path) -> None:
    p = _zip(tmp_path / "t.ifczip", {"../escape.ifc": IFC4.read_bytes()})
    assert read_model(p).container == "ifczip"
    assert not (tmp_path.parent / "escape.ifc").exists()


# ── IFC4X3 ───────────────────────────────────────────────────────────────────


def test_ifc4x3_pavilion_matches_ifc4(ifc4: ModelData) -> None:
    m = read_model(IFC4X3_PAVILION)
    assert m.schema == "IFC4X3" and m.declared_schema == "IFC4X3_ADD2"
    assert {(e.global_id, e.storey_name, tuple(e.materials)) for e in m.elements} == {
        (e.global_id, e.storey_name, tuple(e.materials)) for e in ifc4.elements
    }
    assert [n.kind for n in m.spatial][:3] == ["project", "site", "facility"]
    assert validate(m).findings == []
    diff = compare_models(ifc4, m)
    assert diff.summary["added"] == diff.summary["removed"] == diff.summary["changed"] == 0
    assert any("Schemas differ" in w for w in diff.warnings)


def test_footbridge_facility_hierarchy() -> None:
    m = read_model(FOOTBRIDGE)
    kinds = [(n.ifc_class, n.kind, n.parent_kind) for n in m.spatial]
    assert kinds == [
        ("IfcProject", "project", None),
        ("IfcSite", "site", "project"),
        ("IfcBridge", "facility", "site"),
        ("IfcBridgePart", "facility-part", "facility"),
        ("IfcBridgePart", "facility-part", "facility"),
    ]
    assert [n.name for n in m.facilities] == ["River Footbridge"]
    assert {n.predefined_type for n in m.facility_parts} == {"DECK", "SUBSTRUCTURE"}
    assert m.buildings == [] and m.storeys == []
    girder = next(e for e in m.elements if e.name == "Main girder L")
    assert (girder.container_name, girder.container_class, girder.storey_name) == (
        "Deck",
        "IfcBridgePart",
        None,
    )
    assert girder.quantity("Length").value == 24.0  # type: ignore[union-attr]
    assert girder.materials == ["Steel S355"]


def test_infrastructure_model_validates_without_a_building() -> None:
    m = read_model(FOOTBRIDGE)
    assert validate(m).findings == []
    unnamed = copy.deepcopy(m)
    unnamed.facilities[0].name = None
    assert [f.description for f in validate(unnamed).findings if f.rule_id == "BIM003"] == [
        "Facility (IfcBridge) has no name."
    ]
    misplaced = copy.deepcopy(m)
    part = misplaced.facility_parts[0]
    part.parent_class, part.parent_kind = "IfcSite", "site"
    msgs = [f.description for f in validate(misplaced).findings if f.rule_id == "BIM007"]
    assert msgs == ["IfcBridgePart is aggregated under IfcSite; expected a facility or facility part."]


def test_storey_must_belong_to_a_building() -> None:
    m = copy.deepcopy(read_model(IFC4X3_PAVILION))
    storey = m.storeys[0]
    storey.parent_class, storey.parent_kind = "IfcBridge", "facility"
    assert any("expected IfcBuilding" in f.description for f in validate(m).findings if f.rule_id == "BIM007")


def test_ifc4x3_json_export_and_cli(capsys: pytest.CaptureFixture[str]) -> None:
    doc = model_to_json(read_model(FOOTBRIDGE))
    assert validate_json(doc) == []
    assert {n["kind"] for n in doc["spatial"]} == {"project", "site", "facility", "facility-part"}
    assert main(["inspect", str(FOOTBRIDGE)]) == 0
    out = capsys.readouterr().out
    assert "1 other facility(ies), 2 facility part(s)" in out
    assert main(["spaces", str(FOOTBRIDGE), "--json"]) == 0
    capsys.readouterr()
