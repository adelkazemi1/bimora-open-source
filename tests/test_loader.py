from __future__ import annotations

from pathlib import Path

import ifcopenshell
import pytest

from bimora import (
    VERIFIED_SCHEMAS,
    FileTooLargeError,
    InputError,
    ParseError,
    UnsupportedFormatError,
    UnsupportedSchemaError,
    load_model,
    read_model,
    sniff_schema,
)
from tests.conftest import IFC2X3, IFC4


def test_verified_schemas() -> None:
    assert frozenset({"IFC2X3", "IFC4", "IFC4X3_ADD2"}) == VERIFIED_SCHEMAS


@pytest.mark.parametrize(("path", "schema"), [(IFC4, "IFC4"), (IFC2X3, "IFC2X3")])
def test_schema_detection(path: Path, schema: str) -> None:
    assert sniff_schema(path) == schema
    loaded = load_model(path)
    assert loaded.schema == schema
    assert loaded.size_bytes == path.stat().st_size
    assert loaded.header["time_stamp"] == "2026-01-01T00:00:00"


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="not found"):
        load_model(tmp_path / "missing.ifc")


def test_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="regular file"):
        load_model(tmp_path)


def test_empty_file(tmp_path: Path) -> None:
    p = tmp_path / "empty.ifc"
    p.write_bytes(b"")
    with pytest.raises(InputError, match="empty"):
        load_model(p)


def test_size_limit() -> None:
    with pytest.raises(FileTooLargeError):
        load_model(IFC4, max_bytes=100)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b'<?xml version="1.0"?><ifcXML/>', "XML"),
        (b"hello world", "ISO-10303-21"),
    ],
)
def test_non_step_content_is_refused_by_content(tmp_path: Path, content: bytes, message: str) -> None:
    p = tmp_path / "model.ifc"  # the extension alone is not trusted
    p.write_bytes(content)
    with pytest.raises(UnsupportedFormatError, match=message):
        load_model(p)


def test_missing_file_schema(tmp_path: Path) -> None:
    p = tmp_path / "noschema.ifc"
    p.write_text("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")
    with pytest.raises(ParseError, match="FILE_SCHEMA"):
        load_model(p)


def test_untested_schema_refused_unless_allowed(tmp_path: Path) -> None:
    # plain "IFC4X3" (the pre-ADD2 identifier) is not a verified schema
    m = ifcopenshell.file(schema="IFC4X3")
    m.createIfcProject(ifcopenshell.guid.new(), None, "X3")
    p = tmp_path / "x3.ifc"
    m.write(str(p))
    p.write_text(p.read_text().replace("'IFC4X3_ADD2'", "'IFC4X3'"))
    with pytest.raises(UnsupportedSchemaError, match="not been verified"):
        load_model(p)
    # allowed, but this IfcOpenShell build cannot read it: a clear schema error instead of a crash
    with pytest.raises(UnsupportedSchemaError, match="not supported by the installed IfcOpenShell"):
        read_model(p, allow_untested_schema=True)


def test_unparseable_body_raises_parse_error(tmp_path: Path) -> None:
    p = tmp_path / "broken.ifc"
    p.write_text("ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\nthis is not step\n")
    with pytest.raises(ParseError):
        load_model(p)


def test_partially_malformed_file_is_extracted_safely(write_ifc) -> None:
    # the parser skips broken entities; extraction must not crash on the incomplete remainder
    p = write_ifc("#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'P',$,$,$,$,(#2),#3);\n#2=GARBAGE(((((;")
    model = read_model(p)
    assert model.project["name"] == "P"
    assert model.elements == []
    assert model.units == {}
    assert model.measurement_system == "undeclared"
