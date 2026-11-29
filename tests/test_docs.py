"""Every `bimora …` command and every Python example in README.md and docs/ must run.

Placeholders used in the documentation (model.ifc, revision-a.ifc, issues.bcf, deliverables/ …) are mapped to the
example files; outputs are written into a temporary directory.
"""

from __future__ import annotations

import contextlib
import io
import re
import shlex
from pathlib import Path

import pytest

from bimora.cli import main
from tests.conftest import EXAMPLES, IFC4, REVISION_B, ROOT

DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
FENCE = re.compile(r"```(bash|python)\n(.*?)```", re.DOTALL)


def _blocks(lang: str) -> list[tuple[str, str]]:
    out = []
    for doc in DOCS:
        for m in FENCE.finditer(doc.read_text(encoding="utf-8")):
            if m.group(1) == lang:
                out.append((doc.name, m.group(2)))
    return out


def _commands() -> list[tuple[str, str]]:
    cmds = []
    for name, block in _blocks("bash"):
        for line in block.splitlines():
            line = line.split("  #")[0].strip()
            if line.startswith("bimora "):
                cmds.append((name, line))
    return cmds


COMMANDS = _commands()


def _missing_extra(text: str) -> str | None:
    """Name of an optional extra the documented example needs but this environment lacks."""
    import importlib.util

    if ("--ids" in text or ".ids" in text or "validate_ids" in text) and importlib.util.find_spec(
        "ifctester"
    ) is None:
        return "ids"
    if (".yaml" in text or ".yml" in text) and importlib.util.find_spec("yaml") is None:
        return "yaml"
    return None


def test_documentation_contains_commands() -> None:
    names = {c.split()[1] for _, c in COMMANDS if len(c.split()) > 1}
    assert {"inspect", "validate", "spaces", "properties", "export", "compare", "report"} <= names


@pytest.mark.parametrize(("doc", "command"), COMMANDS, ids=[f"{d}:{c}" for d, c in COMMANDS])
def test_documented_command_runs(
    doc: str, command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_interoperability import _bcf

    if _missing_extra(command):
        pytest.skip(f"needs the optional [{_missing_extra(command)}] extra")
    deliverables = tmp_path / "deliverables"
    deliverables.mkdir()
    (deliverables / "plan.pdf").write_bytes(b"%PDF placeholder")
    bcf_file = _bcf(tmp_path, "2.1")
    replacements = {
        "examples/": str(EXAMPLES).replace("\\", "/") + "/",
        "revision-a.ifc": str(IFC4),
        "revision-b.ifc": str(REVISION_B),
        "model.ifc": str(IFC4),
        "issues.bcf": str(bcf_file),
    }
    args = []
    for token in shlex.split(command)[1:]:
        for placeholder, value in replacements.items():
            if token == placeholder or token.startswith("examples/"):
                token = token.replace(placeholder, value) if token.startswith("examples/") else value
        args.append(token)
    if args[:2] == ["manifest", "check"]:
        main(["manifest", "create", str(deliverables), "--output", str(tmp_path / "manifest.json")])
    monkeypatch.chdir(tmp_path)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
        try:
            code = main(args)
        except SystemExit as exc:  # --version / --help exit through argparse
            code = int(exc.code or 0)
    assert code in (0, 1), f"{doc}: `{command}` exited {code}: {err.getvalue()}"


@pytest.mark.parametrize(("doc", "code"), _blocks("python"), ids=[d for d, _ in _blocks("python")])
def test_documented_python_runs(doc: str, code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if _missing_extra(code):
        pytest.skip(f"needs the optional [{_missing_extra(code)}] extra")
    if "model.ifc" in code and "examples/" not in code:
        code = code.replace('"model.ifc"', f'r"{IFC4}"')
    # run in a temporary folder so examples that write files never write into the repository
    code = code.replace('"examples/', 'r"' + str(EXAMPLES).replace("\\", "/") + "/")
    monkeypatch.chdir(tmp_path)
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(code, doc, "exec"), {})
