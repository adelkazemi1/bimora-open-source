"""v0.3.0: BCF issue export, report rendering, CLI commands, Python API and example generators."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import re
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

import bimora
from bimora.cli import main
from bimora.ids.check import ids_available
from bimora.interoperability.bcf import read_bcf
from bimora.interoperability.bcf_export import findings_to_bcf
from bimora.reporting import render
from bimora.reporting.report import build_report
from bimora.validation.engine import Finding, validate
from tests.conftest import EXAMPLES, IFC4, INCOMPLETE, REVISION_B, ROOT

FED = EXAMPLES / "federated"
ARCH, STRUCT, MEP = (FED / f"harbour-{d}-ifc4.ifc" for d in ("architecture", "structure", "mep"))
IDS = EXAMPLES / "ids"
DATE = datetime(2026, 1, 1, tzinfo=UTC)
needs_ids = pytest.mark.skipif(not ids_available(), reason="ifctester not installed")


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def _finding(**kw: object) -> Finding:
    base = {
        "rule_id": "BIM999",
        "severity": "error",
        "element_id": "2mLeL5$ajMXeaJO$CnPh5X",
        "ifc_class": "IfcWall",
        "element_name": "Wall",
        "description": "Something is missing.",
        "source_property": "Pset_WallCommon.FireRating",
        "recommendation": "Add it.",
        "category": "properties",
        "source_file": "model.ifc",
    }
    base.update(kw)
    return Finding(**base)  # type: ignore[arg-type]


# ── BCF ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("version", ["2.1", "3.0"])
def test_bcf_round_trip(tmp_path: Path, incomplete, version: str) -> None:
    result = validate(incomplete, "general")
    out = tmp_path / f"issues-{version}.bcf"
    data, info = findings_to_bcf(
        result.findings,
        out,
        version=version,
        project_name="Pavilion",
        model_files=["m.ifc"],
        creation_date=DATE,
    )
    assert out.read_bytes() == data and info.topics == len(result.findings)
    back = read_bcf(out)
    assert back.version == version and back.warnings == []
    assert len(back.topics) == len(result.findings)
    assert len({t.guid for t in back.topics}) == len(back.topics)  # unique, even for identical descriptions
    assert all(t.status == "Open" and t.creation_date == "2026-01-01T00:00:00Z" for t in back.topics)
    with_element = [f for f in result.findings if f.element_id and not f.element_id.startswith("#")]
    assert sum(1 for t in back.topics if t.referenced_guids) == len(with_element) == info.viewpoints
    labels = {lbl for t in back.topics for lbl in t.labels}
    assert {"BIM013", "spatial", "pavilion-ifc4-incomplete.ifc"} <= labels
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
        assert "bcf.version" in names and ("extensions.xml" in names) == (version == "3.0")
        visinfo = [zf.read(n).decode() for n in names if n.endswith(".bcfv")]
        assert visinfo and not any("Camera" in v or "Bitmap" in v for v in visinfo)  # no invented views
        assert not any(n.endswith(".png") for n in names)


def test_bcf_is_deterministic_and_groups_by_rule(incomplete) -> None:
    findings = validate(incomplete, "general").findings
    a, _ = findings_to_bcf(findings, creation_date=DATE)
    b, _ = findings_to_bcf(findings, creation_date=DATE)
    assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()
    _grouped, info = findings_to_bcf(findings, group_by="rule", version="3.0", creation_date=DATE)
    assert info.topics == len({f.rule_id for f in findings})
    _limited, info = findings_to_bcf(findings, max_topics=3, creation_date=DATE)
    assert info.topics == 3 and info.skipped == len(findings) - 3
    with pytest.raises(ValueError):
        findings_to_bcf(findings, version="1.0")
    with pytest.raises(ValueError):
        findings_to_bcf(findings, group_by="storey")


def test_bcf_text_is_escaped_and_cleaned(tmp_path: Path) -> None:
    nasty = _finding(
        description="<script>alert(1)</script> & \x07bell ]]>", element_name="A \"quoted\" 'name'"
    )
    model_level = _finding(element_id=None, ifc_class=None, rule_id="BIM008")
    out = tmp_path / "x.bcf"
    findings_to_bcf([nasty, model_level], out, creation_date=DATE)
    back = read_bcf(out)
    assert len(back.topics) == 2
    titles = sorted(t.title or "" for t in back.topics)
    assert any("<script>" in t for t in titles)  # preserved as text, not markup
    assert not any("\x07" in t for t in titles)
    assert sorted(len(t.referenced_guids) for t in back.topics) == [0, 1]


def test_bcf_readable_by_ifcopenshell_bcf_client(tmp_path: Path, incomplete) -> None:
    bcfxml = pytest.importorskip("bcf.bcfxml")
    for version in ("2.1", "3.0"):
        out = tmp_path / f"i{version}.bcf"
        findings_to_bcf(validate(incomplete).findings, out, version=version, creation_date=DATE)
        with bcfxml.load(str(out)) as b:
            topics = b.get_topics()
            assert len(topics) == len(validate(incomplete).findings)
            t = next(iter(topics.values()))
            assert t.markup.topic.topic_status == "Open"


# ── reports ──────────────────────────────────────────────────────────────────


def _doc(model_path: Path = INCOMPLETE, **sections: object) -> dict:
    m = bimora.read_model(model_path)
    return build_report(m, validate(m, "general"), **sections)  # type: ignore[arg-type]


def test_report_without_sections_keeps_v1_structure(ifc4) -> None:
    doc = build_report(ifc4, validate(ifc4))
    assert set(doc) == {"format", "format_version", "generator", "inspection", "spatial", "validation"}
    assert doc["format_version"] == "1"


def test_full_report_sections(ifc4, revision_b) -> None:
    from bimora.quality.completeness import completeness

    doc = build_report(
        ifc4,
        validate(ifc4, "architecture"),
        completeness=completeness(ifc4, "architecture"),
        comparison=bimora.compare_models(ifc4, revision_b),
        statistics={"total_s": 0.1},
    )
    assert {"completeness", "comparison", "statistics", "integrity", "known_limitations"} <= set(doc)
    assert any("not clash detection" in x for x in doc["known_limitations"])


def test_html_report_is_self_contained_and_escaped() -> None:
    doc = _doc()
    doc["validation"]["findings"][0]["description"] = "</script><img src=x onerror=alert(1)>"
    html = render.to_html(doc)
    assert html.startswith("<!doctype html>") and "Content-Security-Policy" in html
    assert "connect-src 'none'" in html
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html)  # no external resources
    assert "<img src=x" not in html and "&lt;img src=x" in html
    data = html.split("id='findings-data'>", 1)[1].split("</script>", 1)[0]
    assert "<" not in data  # JSON data cannot close the script element
    assert len(json.loads(data)) == len(render.all_findings(doc))
    assert "Known limitations" in html


def test_markdown_and_csv_reports() -> None:
    doc = _doc()
    doc["validation"]["findings"][0]["description"] = "a | b *c* =1+1"
    md = render.to_markdown(doc)
    assert md.startswith("# BIM quality report: pavilion-ifc4-incomplete.ifc")
    assert "a \\| b \\*c\\* =1+1" in md and "## Known limitations" in md
    doc["validation"]["findings"][0]["description"] = "=HYPERLINK(1)"
    rows = list(csv.DictReader(io.StringIO(render.findings_csv(doc))))
    assert rows[0]["description"] == "'=HYPERLINK(1)" and set(rows[0]) == set(render.FINDING_FIELDS)


# ── CLI ──────────────────────────────────────────────────────────────────────


def test_cli_quality_exit_codes_and_thresholds(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "quality", str(IFC4))[0] == 0
    code, out, _ = run(capsys, "quality", str(INCOMPLETE))
    assert code == 1 and "(profile: general)" in out
    assert run(capsys, "quality", str(INCOMPLETE), "--fail-on", "critical")[0] == 0
    assert run(capsys, "quality", str(INCOMPLETE), "--fail-count", "100")[0] == 0
    assert run(capsys, "quality", str(INCOMPLETE), "--fail-on", "never")[0] == 0
    code, out, _ = run(capsys, "quality", str(INCOMPLETE), "--json", "--min-severity", "error")
    data = json.loads(out)
    assert data["profile"]["name"] == "general" and all(
        f["severity"] in ("error", "critical") for f in data["findings"]
    )
    assert run(capsys, "validate", str(IFC4), "--profile", "nope")[0] == 3
    assert run(capsys, "validate", str(IFC4), "--profile", "general", "--config", "x.json")[0] == 2
    code, out, _ = run(
        capsys, "validate", str(INCOMPLETE), "--schema-check", "--profile", "interoperability", "--json"
    )
    assert "BIM025" in json.loads(out)["rules_run"]


def test_cli_validate_without_profile_is_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "validate", str(INCOMPLETE), "--json")
    data = json.loads(out)
    assert code == 1 and data["counts"] == {"info": 0, "warning": 10, "error": 7, "critical": 0}
    assert data["rules_run"] == [f"BIM{n:03d}" for n in range(1, 13)]


@needs_ids
def test_cli_validate_with_ids(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "validate", str(IFC4), "--ids", str(IDS / "architectural-model.ids"))
    assert code == 1 and "[FAIL] Doors: fire rating" in out
    code, out, _ = run(capsys, "validate", str(ARCH), "--ids", str(IDS / "architectural-model.ids"), "--json")
    assert code == 0 and json.loads(out)["ids"]["status"] == "pass"
    bad = run(capsys, "validate", str(IFC4), "--ids", str(IFC4))
    assert bad[0] == 3 and "not an XML file" in bad[2]


def test_cli_completeness(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "completeness", str(IFC4), "--profile", "architecture")
    assert code == 0 and "Overall: 95.8%" in out
    assert run(capsys, "completeness", str(IFC4), "--profile", "architecture", "--min-score", "99")[0] == 1
    code, out, _ = run(capsys, "completeness", str(IFC4), "--json", "--checks")
    assert "checks" in json.loads(out)


def test_cli_compare_options(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys, "compare", str(IFC4), str(REVISION_B), "--json", "--quantity-tolerance", "NetFloorArea=5"
    )
    data = json.loads(out)
    assert data["options"]["quantity_tolerances"] == {"NetFloorArea": 5.0}
    room = next(d for d in data["changed"] if d["name"] == "102")
    assert not any(c["field"].startswith("quantity") for c in room["changes"])
    assert run(capsys, "compare", str(IFC4), str(REVISION_B), "--quantity-tolerance", "broken")[0] == 2
    code, out, _ = run(capsys, "compare", str(IFC4), str(REVISION_B), "--fallback-matching")
    assert code == 0 and "added 1" in out


def test_cli_federate_geometry_and_profiles(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys, "federate", str(ARCH), str(STRUCT), str(MEP), "--disciplines", "architecture,structure,mep"
    )
    assert code == 0 and "duplicate-id" in out
    assert run(capsys, "federate", str(ARCH), str(MEP), "--fail-on", "error")[0] == 1
    code, out, _ = run(capsys, "federate", str(ARCH), str(STRUCT), "--validate", "--json")
    assert code == 0 and len(json.loads(out)["validation"]) == 2
    assert run(capsys, "federate", str(ARCH), "--disciplines", "x")[0] == 2
    assert run(capsys, "federate", str(ARCH), str(MEP), "--disciplines", "architecture")[0] == 2
    geo = EXAMPLES / "geometry" / "geometry-diagnostics-ifc4.ifc"
    code, out, _ = run(capsys, "geometry-check", str(geo), "--json")
    assert code == 0 and json.loads(out)["counts"]["large-coordinates"] == 1
    assert run(capsys, "geometry-check", str(geo), "--fail-on", "warning")[0] == 1
    assert run(capsys, "geometry-check", str(geo), "--max-elements", "0")[0] == 2
    code, out, _ = run(capsys, "profiles", "--json")
    assert len(json.loads(out)) == 9
    code, out, _ = run(capsys, "rules", "--json")
    assert len(json.loads(out)) == 25


def test_cli_report_formats(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    for fmt, marker in (
        ("html", "<!doctype html>"),
        ("markdown", "# BIM quality report"),
        ("csv", "source_file,rule_id"),
    ):
        out = tmp_path / f"r.{fmt}"
        assert (
            run(capsys, "report", str(INCOMPLETE), "--format", fmt, "--profile", "general", "-o", str(out))[0]
            == 0
        )
        assert out.read_text(encoding="utf-8").startswith(marker)
    _code, out, _ = run(
        capsys,
        "report",
        str(IFC4),
        "--compare-with",
        str(REVISION_B),
        "--completeness",
        "--timings",
        "--geometry",
    )
    doc = json.loads(out)
    assert {"comparison", "completeness", "statistics", "geometry"} <= set(doc)
    assert doc["statistics"]["elements"] == 16 and doc["statistics"]["total_s"] >= 0


def test_cli_issues_and_quiet(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out = tmp_path / "i.bcf"
    code, _, err = run(capsys, "issues", str(INCOMPLETE), "-o", str(out), "--date", "2026-01-01T00:00:00")
    assert code == 0 and "BCF 2.1" in err and read_bcf(out).topics
    code, _, err = run(capsys, "--quiet", "issues", str(INCOMPLETE), "-o", str(out), "--bcf-version", "3.0")
    assert code == 0 and err == ""
    assert run(capsys, "issues", str(INCOMPLETE), "-o", str(out), "--date", "yesterday")[0] == 2
    code, _, err = run(capsys, "--progress", "quality", str(IFC4))
    assert "bimora: reading pavilion-ifc4.ifc" in err


@needs_ids
def test_cli_issues_with_ids(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out = tmp_path / "ids.bcf"
    assert run(capsys, "issues", str(MEP), "--ids", str(IDS / "mep-model.ids"), "-o", str(out))[0] == 0
    assert any("IDS-02" in t.labels for t in read_bcf(out).topics)


# ── API ──────────────────────────────────────────────────────────────────────


def test_python_api(tmp_path: Path) -> None:
    q = bimora.quality_check(INCOMPLETE)
    assert q.profile["name"] == "general" and q.counts["error"] == 11
    assert bimora.quality_check(INCOMPLETE, schema_check=True).by_rule()["BIM025"] == 1
    assert bimora.information_completeness(IFC4, "architecture").overall.score == 95.8
    fed = bimora.federate_models([ARCH, bimora.read_model(MEP)], ["architecture", "mep"])
    assert fed.counts["error"] == 1
    assert bimora.geometry_diagnostics(ARCH).issues == []
    data = bimora.export_issues(q.findings, tmp_path / "q.bcf", creation_date=DATE)
    assert data[:2] == b"PK"
    report = bimora.build_report(IFC4, "architecture", completeness=True, compare_with=REVISION_B)
    for fmt in ("html", "markdown", "csv", "json"):
        assert bimora.render_report(report, fmt)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        bimora.render_report(report, "pdf")  # type: ignore[arg-type]
    assert next(p["name"] for p in bimora.list_profiles()) == "architecture"
    assert bimora.load_profile("spaces")["profile"]["chain"] == ["general", "spaces"]
    # v0.1.0 calls keep working
    assert bimora.compare_models(IFC4, REVISION_B).summary["added"] == 1
    assert bimora.validate_model(INCOMPLETE).counts["error"] == 7


@needs_ids
def test_python_api_ids() -> None:
    r = bimora.validate_ids(IFC4, IDS / "architectural-model.ids")
    assert not r.status and len(r.findings) == 1


# ── example generators ───────────────────────────────────────────────────────


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _text(p: Path) -> str:
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


def _canonical(path: Path) -> list[str]:
    """Content of an IFC file independent of STEP instance numbering: every rooted entity written out with its
    referenced entities inlined (floats rounded to 6 decimals), sorted."""
    import ifcopenshell

    f = ifcopenshell.open(str(path))
    memo: dict[int, str] = {}

    def value(v: object) -> str:
        if isinstance(v, ifcopenshell.entity_instance):
            return entity(v)
        if isinstance(v, tuple):
            return "(" + ",".join(value(x) for x in v) + ")"
        if isinstance(v, float):
            return repr(round(v, 6) + 0.0)
        return repr(v)

    def entity(e: ifcopenshell.entity_instance) -> str:
        if e.id() == 0:  # inline values such as IfcLabel
            return f"{e.is_a()}({value(e.wrappedValue)})"
        if e.id() not in memo:
            memo[e.id()] = f"{e.is_a()}(" + ",".join(value(x) for x in e) + ")"
        return memo[e.id()]

    return sorted(entity(e) for e in f.by_type("IfcRoot"))


def test_qa_example_generator_reproduces_committed_files(tmp_path: Path) -> None:
    # Run as a script in its own interpreter, as documented. The STEP instance numbering of these files depends on
    # the platform (IfcOpenShell creates some placement instances in a different order on Linux / macOS than on
    # Windows), so the content is compared independent of instance numbers.
    import subprocess

    script = ROOT / "scripts" / "generate_qa_examples.py"
    done = subprocess.run(
        [sys.executable, str(script), "--out", str(tmp_path)], capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    for sub in ("federated", "geometry"):
        produced = sorted(p.name for p in (tmp_path / sub).glob("*.ifc"))
        assert produced == sorted(p.name for p in (EXAMPLES / sub).glob("*.ifc"))
        for name in produced:
            assert _canonical(tmp_path / sub / name) == _canonical(EXAMPLES / sub / name), name


def test_canonical_comparison_detects_content_changes(tmp_path: Path) -> None:
    src = EXAMPLES / "federated" / "harbour-mep-ifc4.ifc"
    changed = tmp_path / "changed.ifc"
    changed.write_text(
        _text(src).replace("'AHU-01',.AIRHANDLER.", "'AHU-02',.AIRHANDLER.", 1), encoding="utf-8"
    )
    assert _canonical(changed) != _canonical(src)
    import ifcopenshell

    original = ifcopenshell.open(str(src))
    copy_ = ifcopenshell.file(schema=original.schema)
    for e in reversed(original.by_type("IfcRoot")):  # same content, entities numbered in another order
        copy_.add(e)
    renumbered = tmp_path / "renumbered.ifc"
    copy_.write(str(renumbered))
    assert _text(renumbered) != _text(src)
    assert _canonical(renumbered) == _canonical(src)


def test_ids_example_generator_reproduces_committed_files(tmp_path: Path) -> None:
    assert _load_script("generate_ids_examples").main(["--out", str(tmp_path)]) == 0
    produced = sorted(p.name for p in tmp_path.glob("*.ids"))
    assert produced == sorted(p.name for p in IDS.glob("*.ids")) and len(produced) == 5
    for name in produced:
        assert _text(tmp_path / name) == _text(IDS / name), name


def test_new_examples_contain_no_personal_data() -> None:
    for p in [*FED.glob("*.ifc"), *(EXAMPLES / "geometry").glob("*.ifc"), *IDS.glob("*.ids")]:
        text = p.read_text(encoding="utf-8")
        assert "@" not in text, p.name
        assert "Example" in text or "example" in text, p.name
