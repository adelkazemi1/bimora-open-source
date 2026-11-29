from __future__ import annotations

import csv
import io
import json
import uuid
import zipfile
from pathlib import Path

import ifcopenshell.guid
import pytest

from bimora import ConfigError, InputError, ModelData, ParseError, UnsupportedFormatError
from bimora.interoperability import bcf, csv_export, identifiers, json_export, manifest, mapping

# ── JSON ─────────────────────────────────────────────────────────────────────


def test_json_export_matches_schema(ifc4: ModelData, ifc2x3: ModelData, incomplete: ModelData) -> None:
    for model in (ifc4, ifc2x3, incomplete):
        doc = json_export.model_to_json(model)
        assert json_export.validate_json(doc) == []
        assert doc["format"] == "bimora-os.model" and doc["format_version"] == "1"
        json.dumps(doc)  # serialisable


def test_json_schema_rejects_tampered_documents(ifc4: ModelData) -> None:
    doc = json_export.model_to_json(ifc4)
    doc["format"] = "something-else"
    doc["elements"][0]["quantities"][0]["kind"] = "temperature"
    errors = json_export.validate_json(doc)
    assert any(e.startswith("format") for e in errors)
    assert any("quantities/0/kind" in e for e in errors)


def test_json_schema_from_file_and_write(tmp_path: Path, ifc4: ModelData) -> None:
    schema_path = tmp_path / "s.json"
    schema_path.write_text(json.dumps({"type": "object", "required": ["x"]}))
    assert json_export.validate_json({}, schema_path) == ["(root): 'x' is a required property"]
    out = json_export.write_json(json_export.model_to_json(ifc4), tmp_path / "sub" / "m.json")
    assert json.loads(out.read_text(encoding="utf-8"))["file"]["schema"] == "IFC4"


# ── CSV ──────────────────────────────────────────────────────────────────────


def test_csv_exports(tmp_path: Path, ifc4: ModelData) -> None:
    paths = csv_export.export_csv(ifc4, tmp_path)
    elements = list(csv.DictReader(paths["elements"].open(encoding="utf-8")))
    assert len(elements) == 16 + 4  # elements + spaces
    wall = next(r for r in elements if r["name"] == "GF external wall N")
    assert wall["materials"] == "Concrete C30/37; Mineral wool insulation"
    assert wall["classifications"] == "BIMORA OS Example Classification:EF-25-10"
    props = list(csv.DictReader(paths["properties"].open(encoding="utf-8")))
    fire = [r for r in props if r["property"] == "FireRating" and r["name"] == "GF external wall N"]
    assert fire[0]["value"] == "REI 60"
    assert any(r["value"] == "TRUE" for r in props if r["property"] == "IsExternal")
    qty = list(csv.DictReader(paths["quantities"].open(encoding="utf-8")))
    length = next(r for r in qty if r["name"] == "GF external wall N" and r["quantity"] == "Length")
    assert (length["value"], length["unit"], length["source"]) == ("12000.0", "mm", "declared")


@pytest.mark.parametrize("text", ["=1+1", "+SUM(A1)", "-2+3", "@cmd", "\tx", "\rx"])
def test_csv_injection_is_neutralised(text: str) -> None:
    assert csv_export.safe_cell(text) == "'" + text
    out = csv_export.to_csv([{"a": text}], ["a"])
    rows = list(csv.reader(io.StringIO(out, newline="")))
    assert rows[1] == ["'" + text]


def test_csv_cells_keep_numbers_and_render_structures() -> None:
    assert csv_export.safe_cell(-5) == -5
    assert csv_export.safe_cell(None) == ""
    assert csv_export.safe_cell(False) == "FALSE"
    assert csv_export.safe_cell({"b": 1}) == '{"b": 1}'


# ── mapping and normalisation ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Fire Rating", "fire_rating"),
        ("fireRating", "fire_rating"),
        ("FIRE_RATING", "fire_rating"),
        (" Is-External ", "is_external"),
    ],
)
def test_property_name_normalisation(raw: str, expected: str) -> None:
    assert mapping.normalize_property_name(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (".T.", True),
        ("no", False),
        ("42", 42),
        ("4.50", 4.5),
        ("1e3", 1000.0),
        ("  text ", "text"),
        (7, 7),
        (None, None),
    ],
)
def test_value_normalisation(raw: object, expected: object) -> None:
    assert mapping.normalize_value(raw) == expected


def test_unit_normalisation(ifc2x3: ModelData) -> None:
    wall = next(e for e in ifc2x3.elements if e.name == "GF external wall N")
    q = wall.quantity("Length")
    assert q is not None
    si = mapping.normalize_quantity(q, "si")
    assert si["unit"] == "m" and si["value"] == pytest.approx(12.0, abs=1e-4)
    imp = mapping.normalize_quantity(q, "imperial")
    assert imp["unit"] == "ft" and imp["value"] == pytest.approx(q.value)


def test_field_mapping_export(tmp_path: Path, ifc4: ModelData) -> None:
    spec = {
        "columns": {
            "global_id": "GUID",
            "name": "Name",
            "Pset_WallCommon.FireRating": "fire_rating",
            "quantity:Length": "length_m",
        },
        "units": "si",
    }
    rows = mapping.mapped_rows(ifc4, spec, include_spaces=False)
    wall = next(r for r in rows if r["Name"] == "GF external wall N")
    assert wall == {
        "GUID": wall["GUID"],
        "Name": "GF external wall N",
        "fire_rating": "REI 60",
        "length_m": pytest.approx(12.0),
    }
    door = next(r for r in rows if r["Name"] == "Door GF-D1")
    assert door["fire_rating"] is None
    p = tmp_path / "map.json"
    p.write_text(json.dumps(spec))
    out = mapping.export_mapped_csv(ifc4, mapping.load_mapping(p), tmp_path / "mapped.csv")
    header = out.read_text(encoding="utf-8").splitlines()[0]
    assert header == "GUID,Name,fire_rating,length_m"


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"columns": {}},
        {"columns": {"a": 1}},
        {"columns": {"a": "b"}, "units": "furlongs"},
        {"columns": {"a": "b"}, "x": 1},
    ],
)
def test_invalid_mappings(bad: object) -> None:
    with pytest.raises(ConfigError):
        mapping.check_mapping(bad)


def test_unknown_mapping_field(ifc4: ModelData) -> None:
    with pytest.raises(ConfigError, match="Unknown field"):
        mapping.mapped_rows(ifc4, {"columns": {"nonsense": "x"}})


# ── identifiers ──────────────────────────────────────────────────────────────


def test_guid_uuid_round_trip_matches_ifcopenshell() -> None:
    for _ in range(50):
        u = uuid.uuid4()
        g = identifiers.uuid_to_guid(u)
        assert g == ifcopenshell.guid.compress(u.hex)
        assert identifiers.guid_to_uuid(g) == str(u)
    with pytest.raises(ValueError):
        identifiers.guid_to_uuid("too-short")


def test_identifier_map(ifc4: ModelData) -> None:
    rows = identifiers.identifier_map(ifc4)
    assert len(rows) == len(ifc4.spatial) + len(ifc4.elements)
    assert all(r["uuid"] for r in rows)
    assert len({r["global_id"] for r in rows}) == len(rows)


# ── asset manifests ──────────────────────────────────────────────────────────


def _assets(tmp_path: Path) -> Path:
    root = tmp_path / "delivery"
    (root / "renders").mkdir(parents=True)
    (root / "renders" / "lobby.jpg").write_bytes(b"\xff\xd8 not really a jpeg")
    (root / "plan.pdf").write_bytes(b"%PDF-1.7 placeholder")
    return root


def test_manifest_create_and_check(tmp_path: Path, ifc4: ModelData) -> None:
    root = _assets(tmp_path)
    lobby = next(s for s in ifc4.spaces if s.name == "G01").global_id
    m = manifest.create_manifest(root, links={"renders/lobby.jpg": [lobby or ""]})
    assert [a["path"] for a in m["assets"]] == ["plan.pdf", "renders/lobby.jpg"]
    assert m["assets"][1]["links"] == [lobby]
    assert manifest.check_manifest(m, root=root, model=ifc4) == []
    (root / "plan.pdf").write_bytes(b"changed")
    m["assets"][1]["links"] = ["0000000000000000000000"]
    problems = manifest.check_manifest(m, root=root, model=ifc4)
    assert any("SHA-256" in p for p in problems)
    assert any("not in the model" in p for p in problems)


@pytest.mark.parametrize("bad", ["../outside.txt", "/etc/passwd", "C:/x.txt", "a\\b.txt", "a/../../b"])
def test_manifest_refuses_unsafe_paths(tmp_path: Path, bad: str) -> None:
    root = _assets(tmp_path)
    m = {
        "format": "bimora-os.asset-manifest",
        "format_version": "1",
        "assets": [{"path": bad, "sha256": "0" * 64, "size_bytes": 1}],
    }
    problems = manifest.check_manifest(m, root=root)
    assert problems and "unsafe path" in problems[0]


def test_manifest_schema_errors_and_bad_root(tmp_path: Path) -> None:
    assert manifest.check_manifest({"format": "x"})
    with pytest.raises(InputError):
        manifest.create_manifest(tmp_path / "missing")


# ── BCF ──────────────────────────────────────────────────────────────────────

TOPIC = "2f8c1a1e-0000-4000-8000-000000000001"


def _bcf(
    tmp_path: Path, version: str, files: dict[str, str | bytes] | None = None, name: str = "issues.bcf"
) -> Path:
    if files is None:
        if version == "2.1":
            markup = (
                f'<?xml version="1.0" encoding="UTF-8"?><Markup><Topic Guid="{TOPIC}" TopicType="Issue" TopicStatus="Open">'
                "<Title>Door clearance</Title><Priority>High</Priority><CreationDate>2026-01-02T10:00:00Z</CreationDate>"
                "<CreationAuthor>reviewer@example.test</CreationAuthor><AssignedTo>architect@example.test</AssignedTo>"
                "<Labels>Architecture</Labels></Topic>"
                '<Comment Guid="c1"><Comment>Please check</Comment></Comment>'
                '<Viewpoints Guid="v1"><Viewpoint>viewpoint.bcfv</Viewpoint></Viewpoints></Markup>'
            )
        else:
            markup = (
                f'<?xml version="1.0" encoding="UTF-8"?><Markup xmlns="http://example.test/bcf"><Topic Guid="{TOPIC}" TopicType="Issue" TopicStatus="Closed">'
                "<Title>Door clearance</Title><Priority>High</Priority><Labels><Label>Architecture</Label></Labels>"
                '<Comments><Comment Guid="c1"><Comment>ok</Comment></Comment><Comment Guid="c2"><Comment>done</Comment></Comment></Comments>'
                '<Viewpoints><ViewPoint Guid="v1"><Viewpoint>viewpoint.bcfv</Viewpoint></ViewPoint></Viewpoints></Topic></Markup>'
            )
        files = {
            "bcf.version": f'<?xml version="1.0"?><Version VersionId="{version}"/>',
            f"{TOPIC}/markup.bcf": markup,
            f"{TOPIC}/viewpoint.bcfv": '<VisualizationInfo><Components><Selection><Component IfcGuid="2mLeL5$ajMXeaJO$CnPh5X"/></Selection></Components></VisualizationInfo>',
        }
    p = tmp_path / name
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, data in files.items():
            zf.writestr(n, data)
    return p


@pytest.mark.parametrize("version", ["2.1", "3.0"])
def test_bcf_reader(tmp_path: Path, version: str) -> None:
    summary = bcf.read_bcf(_bcf(tmp_path, version))
    assert summary.version == version
    assert len(summary.topics) == 1
    t = summary.topics[0]
    assert (t.guid, t.title, t.topic_type, t.priority, t.labels) == (
        TOPIC,
        "Door clearance",
        "Issue",
        "High",
        ["Architecture"],
    )
    assert t.viewpoint_count == 1
    assert t.referenced_guids == ["2mLeL5$ajMXeaJO$CnPh5X"]
    assert t.comment_count == (1 if version == "2.1" else 2)


def test_bcf_people_can_be_redacted(tmp_path: Path) -> None:
    data = bcf.read_bcf(_bcf(tmp_path, "2.1")).to_dict(include_people=False)
    assert data["topics"][0]["creation_author"] == "(redacted)"
    assert data["topics"][0]["assigned_to"] == "(redacted)"


def test_bcf_refuses_dtd_and_entities(tmp_path: Path) -> None:
    xxe = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><Version VersionId="&e;"/>'
    with pytest.raises(ParseError, match="DTD"):
        bcf.read_bcf(_bcf(tmp_path, "2.1", {"bcf.version": xxe}))


def test_bcf_refuses_utf16_xml(tmp_path: Path) -> None:
    utf16 = '<?xml version="1.0" encoding="UTF-16"?><Version VersionId="2.1"/>'.encode("utf-16")
    with pytest.raises(ParseError, match="UTF-8"):
        bcf.read_bcf(_bcf(tmp_path, "2.1", {"bcf.version": utf16}))


def test_bcf_compression_bomb_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ParseError, match="compression ratio"):
        bcf.read_bcf(_bcf(tmp_path, "2.1", {"bcf.version": b"0" * (5 * 1024 * 1024)}))


def test_bcf_too_many_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bcf, "MAX_ENTRIES", 3)
    files = {f"f{i}.txt": "x" for i in range(5)}
    with pytest.raises(ParseError, match="too many entries"):
        bcf.read_bcf(_bcf(tmp_path, "2.1", files))


def test_bcf_traversal_entries_are_ignored_and_nothing_is_extracted(tmp_path: Path) -> None:
    files = {"bcf.version": '<Version VersionId="2.1"/>', "../evil/markup.bcf": "<Markup/>"}
    summary = bcf.read_bcf(_bcf(tmp_path, "2.1", files))
    assert summary.topics == []
    assert not (tmp_path.parent / "evil").exists()


def test_bcf_input_errors(tmp_path: Path) -> None:
    with pytest.raises(InputError):
        bcf.read_bcf(tmp_path / "missing.bcf")
    not_zip = tmp_path / "x.bcf"
    not_zip.write_text("hello")
    with pytest.raises(UnsupportedFormatError):
        bcf.read_bcf(not_zip)
    damaged = tmp_path / "d.bcf"
    damaged.write_bytes(b"PK\x03\x04garbage")
    with pytest.raises(ParseError, match="damaged"):
        bcf.read_bcf(damaged)
    bad_xml = _bcf(
        tmp_path, "2.1", {"bcf.version": "<Version", f"{TOPIC}/markup.bcf": "<Markup><Topic"}, name="b.bcf"
    )
    with pytest.raises(ParseError, match="well-formed"):
        bcf.read_bcf(bad_xml)


def test_bcf_missing_version_and_topic_are_warnings(tmp_path: Path) -> None:
    summary = bcf.read_bcf(_bcf(tmp_path, "2.1", {f"{TOPIC}/markup.bcf": "<Markup/>"}))
    assert summary.version is None
    assert any("bcf.version" in w for w in summary.warnings)
    assert any("no Topic" in w for w in summary.warnings)
