from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from bimora.cli import main
from tests.conftest import IFC2X3, IFC4, INCOMPLETE, REVISION_B


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_version_and_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "0.3.0" in capsys.readouterr().out
    assert main([]) == 2
    assert "inspect" in capsys.readouterr().out


def test_usage_error_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["export", str(IFC4), "--format", "xml"])
    assert exc.value.code == 2
    capsys.readouterr()


def test_inspect_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "inspect", str(IFC4))
    assert code == 0 and "Schema:      IFC4" in out and "IfcWall" in out
    code, out, _ = run(capsys, "inspect", str(IFC2X3), "--json")
    data = json.loads(out)
    assert data["schema"] == "IFC2X3" and data["measurement_system"] == "imperial"


def test_validate_exit_codes_and_filters(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, out, _ = run(capsys, "validate", str(IFC4))
    assert code == 0 and "0 error, 0 warning" in out
    code, out, _ = run(capsys, "validate", str(INCOMPLETE))
    assert code == 1 and "BIM002" in out and "not building-code compliance" in out.lower()
    code, out, _ = run(
        capsys, "validate", str(INCOMPLETE), "--fail-on", "never", "--json", "--min-severity", "error"
    )
    data = json.loads(out)
    assert code == 0 and {f["severity"] for f in data["findings"]} == {"error"}
    cfg = tmp_path / "relaxed.json"
    cfg.write_text(json.dumps({"rules": {r: {"enabled": False} for r in ("BIM002", "BIM007", "BIM008")}}))
    code, _, _ = run(capsys, "validate", str(INCOMPLETE), "--config", str(cfg))
    assert code == 0
    code, _, _ = run(capsys, "validate", str(INCOMPLETE), "--config", str(cfg), "--fail-on", "warning")
    assert code == 1


def test_spaces(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, out, _ = run(capsys, "spaces", str(IFC4))
    assert code == 0 and "Studio" in out and "net 144.25" in out
    code, out, _ = run(capsys, "spaces", str(IFC4), "--json", "--area-unit", "ft2")
    assert json.loads(out)["areas"]["unit"] == "ft2"
    target = tmp_path / "rooms.csv"
    code, _, err = run(capsys, "spaces", str(IFC4), "--csv", "--output", str(target))
    rows = list(csv.DictReader(target.open(encoding="utf-8")))
    assert code == 0 and len(rows) == 4 and rows[0]["area_unit"] == "m2" and "wrote" in err


def test_properties(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "properties", str(IFC4), "--ifc-class", "IfcDoor", "--json")
    rows = json.loads(out)
    assert code == 0 and {r["ifc_class"] for r in rows} == {"IfcDoor"}
    code, out, _ = run(capsys, "properties", str(IFC4), "--pset", "Pset_WallCommon", "--csv")
    assert out.splitlines()[0] == "global_id,ifc_class,name,storey,property_set,property,value"
    assert len(out.splitlines()) == 1 + 8 * 3
    code, out, _ = run(capsys, "properties", str(IFC4), "--pset", "Nope")
    assert out.strip() == "(no properties)"


def test_export_json_and_csv(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, out, _ = run(capsys, "export", str(IFC4), "--format", "json")
    assert code == 0 and json.loads(out)["format"] == "bimora-os.model"
    target = tmp_path / "out" / "model.json"
    code, _, _ = run(capsys, "export", str(IFC4), "--format", "json", "--output", str(target))
    assert json.loads(target.read_text(encoding="utf-8"))["file"]["schema"] == "IFC4"
    code, _, err = run(capsys, "export", str(IFC4), "--format", "csv", "--output", str(tmp_path / "csv"))
    assert code == 0 and sorted(p.name for p in (tmp_path / "csv").iterdir()) == [
        "pavilion-ifc4.elements.csv",
        "pavilion-ifc4.properties.csv",
        "pavilion-ifc4.quantities.csv",
    ]
    code, _, err = run(capsys, "export", str(IFC4), "--format", "csv", "--output", str(target))
    assert code == 4 and "not a directory" in err


def test_export_with_mapping(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    spec = tmp_path / "map.json"
    spec.write_text(json.dumps({"columns": {"global_id": "id", "Pset_WallCommon.FireRating": "fire"}}))
    out = tmp_path / "mapped.csv"
    code, _, _ = run(
        capsys, "export", str(IFC4), "--format", "csv", "--mapping", str(spec), "--output", str(out)
    )
    assert code == 0 and out.read_text(encoding="utf-8").startswith("id,fire")
    code, _, err = run(capsys, "export", str(IFC4), "--format", "json", "--mapping", str(spec))
    assert code == 2 and "only used with --format csv" in err


def test_compare(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "compare", str(IFC4), str(REVISION_B))
    assert code == 0 and "added 1, removed 2, changed 4" in out and "REI 90" in out
    code, out, _ = run(capsys, "compare", str(IFC4), str(REVISION_B), "--json", "--fail-on-changes")
    assert code == 1 and json.loads(out)["summary"]["added"] == 1
    code, _, _ = run(capsys, "compare", str(IFC4), str(IFC4), "--fail-on-changes")
    assert code == 0


def test_report(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    target = tmp_path / "report.json"
    code, _, _ = run(capsys, "report", str(INCOMPLETE), "--output", str(target), "--min-severity", "error")
    doc = json.loads(target.read_text(encoding="utf-8"))
    assert code == 0
    assert doc["format"] == "bimora-os.report"
    assert doc["validation"]["counts"]["error"] == 7 and len(doc["validation"]["findings"]) == 7
    assert doc["spatial"]["areas"]["calculated"] == "sum of declared quantities"
    code, out, _ = run(capsys, "report", str(IFC4))
    assert json.loads(out)["inspection"]["schema"] == "IFC4"


def test_ids(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "ids", str(IFC4), "--csv")
    assert code == 0 and out.splitlines()[0] == "global_id,uuid,step_id,ifc_class,name,tag"
    code, out, _ = run(capsys, "ids", str(IFC4))
    assert "IfcProject" in out


def test_bcf_command(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    from tests.test_interoperability import _bcf

    p = _bcf(tmp_path, "2.1")
    code, out, _ = run(capsys, "bcf", str(p))
    assert code == 0 and "BCF 2.1, 1 topic(s)" in out
    code, out, _ = run(capsys, "bcf", str(p), "--json", "--no-people")
    assert json.loads(out)["topics"][0]["creation_author"] == "(redacted)"


def test_manifest_commands(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    root = tmp_path / "assets"
    root.mkdir()
    (root / "a.txt").write_text("hello")
    m = tmp_path / "manifest.json"
    code, _, _ = run(capsys, "manifest", "create", str(root), "--output", str(m))
    assert code == 0 and json.loads(m.read_text())["assets"][0]["path"] == "a.txt"
    code, _, err = run(capsys, "manifest", "check", str(m), "--root", str(root), "--model", str(IFC4))
    assert code == 0 and "0 problem(s)" in err
    (root / "a.txt").write_text("changed")
    code, out, _ = run(capsys, "manifest", "check", str(m), "--root", str(root))
    assert code == 1 and "SHA-256" in out
    code, _, err = run(capsys, "manifest", "check", str(tmp_path / "missing.json"))
    assert code == 3


def test_convert_and_rules(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "convert", "1", "ft", "m")
    assert code == 0 and out.strip() == "0.3048 m"
    code, _, err = run(capsys, "convert", "1", "ft", "m2")
    assert code == 2 and "Cannot convert" in err
    code, out, _ = run(capsys, "rules", "--json")
    assert [r["rule_id"] for r in json.loads(out)][:2] == ["BIM001", "BIM002"]
    code, out, _ = run(capsys, "rules")
    assert "BIM012" in out


def test_input_errors_exit_3(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, _, err = run(capsys, "inspect", str(tmp_path / "missing.ifc"))
    assert code == 3 and "file not found" in err
    txt = tmp_path / "notes.ifc"
    txt.write_text("not ifc")
    code, _, err = run(capsys, "validate", str(txt))
    assert code == 3 and "ISO-10303-21" in err
    code, _, err = run(capsys, "inspect", str(IFC4), "--max-size-mb", "0.001")
    assert code == 3 and "exceeds the limit" in err
    code, _, err = run(capsys, "inspect", str(IFC4), "--max-size-mb", "0")
    assert code == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{")
    code, _, err = run(capsys, "validate", str(IFC4), "--config", str(bad))
    assert code == 3 and "invalid configuration" in err


def test_output_errors_exit_4(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, _, err = run(capsys, "inspect", str(IFC4), "--output", str(tmp_path))
    assert code == 4 and "is a directory" in err
