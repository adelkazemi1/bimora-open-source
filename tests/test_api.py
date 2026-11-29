from __future__ import annotations

from pathlib import Path

import pytest

import bimora
from bimora import (
    build_report,
    compare_models,
    export_model,
    extract_properties,
    extract_spaces,
    inspect_model,
    read_model,
    validate_model,
)
from tests.conftest import IFC4, INCOMPLETE, REVISION_B


def test_documented_quick_start() -> None:
    summary = inspect_model(IFC4)
    results = validate_model(IFC4)
    assert summary["schema"] == "IFC4"
    assert summary["counts"]["elements"] == 16
    assert results.findings == []


def test_functions_accept_paths_strings_and_model_data() -> None:
    model = read_model(IFC4)
    assert inspect_model(model) == inspect_model(str(IFC4))
    assert len(extract_spaces(model)) == 4
    assert len(extract_properties(model, include_spaces=False)) == len(
        extract_properties(IFC4, include_spaces=False)
    )


def test_inspection_contents() -> None:
    s = inspect_model(IFC4)
    assert s["property_sets"] == [
        "Pset_DoorCommon",
        "Pset_SpaceCommon",
        "Pset_WallCommon",
        "Pset_WindowCommon",
    ]
    assert "Qto_WallBaseQuantities" in s["quantity_sets"]
    assert s["materials"] == ["Concrete C30/37", "Double glazing", "Mineral wool insulation", "Oak veneer"]
    assert s["classification_systems"] == ["BIMORA OS Example Classification"]
    assert [x["name"] for x in s["storeys"]] == ["Ground Floor", "First Floor"]


def test_export_model(tmp_path: Path) -> None:
    doc = export_model(IFC4, "json", tmp_path / "m.json")
    assert isinstance(doc, dict) and doc["format"] == "bimora-os.model"
    assert (tmp_path / "m.json").is_file()
    paths = export_model(IFC4, "csv", tmp_path / "csv")
    assert set(paths) == {"elements", "properties", "quantities"}
    with pytest.raises(ValueError, match="format"):
        export_model(IFC4, "xml")  # type: ignore[arg-type]


def test_compare_and_report() -> None:
    assert compare_models(IFC4, REVISION_B).summary["added"] == 1
    report = build_report(INCOMPLETE, area_unit="ft2")
    assert report["validation"]["counts"]["error"] == 7
    assert report["spatial"]["areas"]["unit"] == "ft2"
    assert build_report(IFC4) == build_report(IFC4)  # reproducible: no timestamps


def test_validate_with_config_path(tmp_path: Path) -> None:
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        "classification_required_for = []\nmaterial_required_for = []\n[rules.BIM007]\nenabled = false\n"
    )
    result = validate_model(INCOMPLETE, cfg)
    assert {"BIM007", "BIM009", "BIM010"}.isdisjoint(result.by_rule())


def test_public_names_and_version() -> None:
    assert bimora.__version__ == "0.3.0"
    for name in bimora.__all__:
        assert hasattr(bimora, name), name
