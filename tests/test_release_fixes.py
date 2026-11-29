"""Regression tests for the release-readiness audit and the example scripts."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.type
import ifcopenshell.api.unit
import pytest

from bimora import read_model
from bimora.cli import main
from bimora.ifc.model import redact_header
from tests.conftest import EXAMPLES, IFC4, INCOMPLETE, REVISION_B, ROOT


def test_quantities_declared_on_a_type_are_read(tmp_path: Path) -> None:
    f = ifcopenshell.api.project.create_file(version="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="P")
    ifcopenshell.api.unit.assign_unit(f)
    door_type = ifcopenshell.api.root.create_entity(f, ifc_class="IfcDoorType", name="DT")
    qto = ifcopenshell.api.pset.add_qto(f, product=door_type, name="Qto_DoorBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={"Width": 900.0, "Height": 2100.0})
    door = ifcopenshell.api.root.create_entity(f, ifc_class="IfcDoor", name="D")
    ifcopenshell.api.type.assign_type(f, related_objects=[door], relating_type=door_type)
    own = ifcopenshell.api.pset.add_qto(f, product=door, name="Qto_DoorBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=own, properties={"Width": 1000.0})
    p = tmp_path / "t.ifc"
    f.write(str(p))
    q = {x.name: x.value for x in read_model(p).elements[0].quantities}
    assert q == {"Width": 1000.0, "Height": 2100.0}  # occurrence value wins, type value fills the gap


def test_header_redaction() -> None:
    header = {"author": ["Jane Doe"], "organization": ["Studio"], "authorization": "J. Doe", "name": "x.ifc"}
    out = redact_header(header)
    assert out == {
        "author": ["(redacted)"],
        "organization": ["(redacted)"],
        "authorization": "(redacted)",
        "name": "x.ifc",
    }
    assert header["author"] == ["Jane Doe"]  # input unchanged
    model = read_model(IFC4, redact_header=True)
    assert model.header["author"] == ["(redacted)"]
    assert model.header["originating_system"]  # non-personal fields kept


def test_redact_header_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["inspect", str(IFC4), "--json", "--redact-header"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["header"]["author"] == ["(redacted)"]
    assert data["header"]["organization"] == ["(redacted)"]


def test_readme_links_are_absolute() -> None:
    import re

    text = (ROOT / "README.md").read_text(encoding="utf-8")
    relative = [
        m for m in re.findall(r"\]\(([^)]+)\)", text) if not m.startswith(("http://", "https://", "#"))
    ]
    assert relative == [], "README links must be absolute so they work on PyPI"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_room_schedule_example(tmp_path: Path) -> None:
    out = tmp_path / "rooms.csv"
    assert _script("room_schedule").main([str(IFC4), str(out), "--unit", "ft2"]) == 0
    rows = list(csv.reader(out.open(encoding="utf-8")))
    assert rows[0][4] == "Net area (ft2)"
    studio = next(r for r in rows if r[1] == "101")
    assert float(studio[4]) == pytest.approx(55.0 / 0.09290304, abs=0.01)


def test_check_requirements_example(capsys: pytest.CaptureFixture[str]) -> None:
    script = _script("check_requirements")
    assert script.main([str(IFC4)]) == 0
    assert script.main([str(INCOMPLETE), "--config", str(EXAMPLES / "validation-config.toml")]) == 1
    out = capsys.readouterr().out
    assert "BIM002 Duplicate identifier [error]" in out
    assert "not building-code compliance" in out.lower()


def test_revision_report_example(tmp_path: Path) -> None:
    out = tmp_path / "changes.md"
    assert _script("revision_report").main([str(IFC4), str(REVISION_B), str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "Added **1**, removed **2**, changed **4**" in text
    assert "| IfcWall GF external wall N | property:Pset_WallCommon.FireRating | REI 60 | REI 90 |" in text


def test_bcf_example_is_reproducible_and_references_the_pavilion(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "generate_bcf_example", ROOT / "scripts" / "generate_bcf_example.py"
    )
    assert spec and spec.loader
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.main(["--out", str(tmp_path)]) == 0
    committed = EXAMPLES / "pavilion-issues-bcf21.bcf"
    assert (tmp_path / committed.name).read_bytes() == committed.read_bytes()

    from bimora.interoperability.bcf import read_bcf

    model = read_model(IFC4)
    known = {e.global_id for e in [*model.elements, *model.spaces]}
    topics = read_bcf(committed).topics
    assert len(topics) == 2
    assert all(g in known for t in topics for g in t.referenced_guids)
