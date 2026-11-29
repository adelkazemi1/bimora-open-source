"""The committed example models must be exactly what the generator produces (provenance and determinism)."""

from __future__ import annotations

import difflib
import hashlib
import importlib.util
import sys
from pathlib import Path

from tests.conftest import EXAMPLES, ROOT


def _generator():
    spec = importlib.util.spec_from_file_location(
        "generate_examples", ROOT / "scripts" / "generate_examples.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["generate_examples"] = module
    spec.loader.exec_module(module)
    return module


def test_generator_reproduces_committed_examples(tmp_path: Path) -> None:
    gen = _generator()
    assert gen.main(["--out", str(tmp_path)]) == 0
    produced = sorted(p.name for p in tmp_path.glob("*.ifc"))
    assert produced == sorted(p.name for p in EXAMPLES.glob("*.ifc"))
    for name in produced:
        a = hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
        b = hashlib.sha256((EXAMPLES / name).read_bytes()).hexdigest()
        if a != b:
            diff = list(
                difflib.unified_diff(
                    (EXAMPLES / name).read_text().splitlines(),
                    (tmp_path / name).read_text().splitlines(),
                    lineterm="",
                    n=0,
                )
            )[:8]
            raise AssertionError(f"{name} differs from the generator output:\n" + "\n".join(diff))


def test_examples_contain_no_personal_or_client_data() -> None:
    for p in EXAMPLES.glob("*.ifc"):
        text = p.read_text(encoding="utf-8")
        assert "@" not in text.replace("IfcGuid", ""), p.name  # no e-mail addresses
        assert "BIMORA OS Example" in text or "Example" in text


def test_examples_are_schema_valid() -> None:
    """IfcOpenShell's schema validator accepts every example except the intentional duplicate GlobalId."""
    import ifcopenshell
    import ifcopenshell.validate

    for p in sorted(EXAMPLES.glob("*.ifc")):
        logger = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(ifcopenshell.open(str(p)), logger, express_rules=False)
        expected = 1 if p.name == "pavilion-ifc4-incomplete.ifc" else 0
        assert len(logger.statements) == expected, (p.name, [s.get("message") for s in logger.statements])
