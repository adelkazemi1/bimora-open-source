"""Shared fixtures. The example models in ``examples/`` are generated deterministically by
``scripts/generate_examples.py``; ``test_examples.py`` checks that the committed files match the generator."""

from __future__ import annotations

from pathlib import Path

import pytest

from bimora import ModelData, read_model

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
IFC4 = EXAMPLES / "pavilion-ifc4.ifc"
IFC2X3 = EXAMPLES / "pavilion-ifc2x3-imperial.ifc"
REVISION_B = EXAMPLES / "pavilion-ifc4-revision-b.ifc"
INCOMPLETE = EXAMPLES / "pavilion-ifc4-incomplete.ifc"

STEP_HEADER = (
    "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition'),'2;1');\n"
    "FILE_NAME('t.ifc','2026-01-01T00:00:00',('a'),('o'),'p','s','');\nFILE_SCHEMA(('{schema}'));\nENDSEC;\n"
)


@pytest.fixture(scope="session")
def ifc4() -> ModelData:
    return read_model(IFC4)


@pytest.fixture(scope="session")
def ifc2x3() -> ModelData:
    return read_model(IFC2X3)


@pytest.fixture(scope="session")
def revision_b() -> ModelData:
    return read_model(REVISION_B)


@pytest.fixture(scope="session")
def incomplete() -> ModelData:
    return read_model(INCOMPLETE)


@pytest.fixture
def write_ifc(tmp_path: Path):
    """Write a small STEP file with the given schema and DATA section."""

    def _write(data: str, schema: str = "IFC4", name: str = "t.ifc") -> Path:
        p = tmp_path / name
        p.write_text(
            STEP_HEADER.format(schema=schema) + "DATA;\n" + data + "\nENDSEC;\nEND-ISO-10303-21;\n",
            encoding="utf-8",
        )
        return p

    return _write
