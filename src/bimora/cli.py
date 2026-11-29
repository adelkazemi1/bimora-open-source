"""Command-line interface: ``bimora <command> …`` (run ``bimora --help``).

Exit codes: 0 success · 1 check failed (findings at or above ``--fail-on`` — at least ``--fail-count`` of them —,
changes with ``--fail-on-changes``, completeness below ``--min-score``, manifest problems) · 2 usage error · 3 input
or configuration error · 4 output error.

Progress messages (on a terminal, or with ``--progress``) and "wrote …" notes go to stderr; ``--quiet`` (before the
command) silences them.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bimora import __version__
from bimora.errors import BimoraError
from bimora.ifc.loader import DEFAULT_MAX_BYTES, VERIFIED_SCHEMAS

EXIT_OK, EXIT_CHECK_FAILED, EXIT_USAGE, EXIT_INPUT, EXIT_OUTPUT = 0, 1, 2, 3, 4
SEVERITIES = ("info", "warning", "error", "critical")
_STATE = {"quiet": False, "progress": False}


class _OutputError(Exception):
    pass


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``bimora`` command."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    parser = build_parser()
    args = parser.parse_args(argv)
    _STATE["quiet"] = bool(getattr(args, "quiet", False))
    _STATE["progress"] = bool(getattr(args, "progress", False)) or (
        not _STATE["quiet"] and hasattr(sys.stderr, "isatty") and sys.stderr.isatty()
    )
    if not getattr(args, "handler", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        code: int = args.handler(args)
        return code
    except BimoraError as exc:
        print(f"bimora: error: {exc}", file=sys.stderr)
        return EXIT_INPUT
    except _OutputError as exc:
        print(f"bimora: error: {exc}", file=sys.stderr)
        return EXIT_OUTPUT
    except ValueError as exc:
        print(f"bimora: error: {exc}", file=sys.stderr)
        return EXIT_USAGE


# ── parser ───────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bimora",
        description="BIMORA Open Source: inspect, validate, summarise, export and compare IFC models. "
        f"Verified schemas: {', '.join(sorted(VERIFIED_SCHEMAS))}. Validation is a data-quality check, not code "
        "compliance or professional verification.",
        epilog="Exit codes: 0 ok, 1 check failed, 2 usage error, 3 input/config error, 4 output error.",
    )
    p.add_argument("--version", action="version", version=f"bimora-open-source {__version__}")
    p.add_argument("--quiet", "-q", action="store_true", help="no progress or 'wrote' messages on stderr")
    p.add_argument(
        "--progress", action="store_true", help="progress messages on stderr (default: only on a terminal)"
    )
    sub = p.add_subparsers(title="commands", metavar="<command>")

    def model_cmd(name: str, help_text: str) -> argparse.ArgumentParser:
        c = sub.add_parser(name, help=help_text, description=help_text)
        c.add_argument("file", type=Path, help="IFC file (.ifc, STEP encoding)")
        _load_options(c)
        return c

    c = model_cmd("inspect", "Summarise schema, project, units, hierarchy and element counts.")
    _output_options(c)
    c.set_defaults(handler=cmd_inspect)

    c = model_cmd("validate", "Run the data validation rules (optionally with a profile and an IDS file).")
    _qa_options(c, default_profile=None)
    _output_options(c)
    c.set_defaults(handler=cmd_validate)

    c = model_cmd(
        "quality", "BIM quality assurance: every quality rule (profile 'general' unless --profile is given)."
    )
    _qa_options(c, default_profile="general")
    _output_options(c)
    c.set_defaults(handler=cmd_validate)

    c = model_cmd("completeness", "Information completeness against the requirements of a profile.")
    c.add_argument("--config", type=Path, help="configuration file (.json, .toml or .yaml)")
    c.add_argument(
        "--profile", help="built-in profile name or profile file (default: the default requirements)"
    )
    c.add_argument("--min-score", type=float, help="exit with 1 when the overall score is below this (0-100)")
    c.add_argument("--checks", action="store_true", help="include every individual check in the JSON output")
    _output_options(c)
    c.set_defaults(handler=cmd_completeness)

    c = model_cmd("spaces", "Room inventory with declared floor areas, plus area totals per storey.")
    c.add_argument("--area-unit", choices=("m2", "ft2"), default="m2", help="unit of the area totals")
    c.add_argument("--csv", action="store_true", help="write the room inventory as CSV")
    _output_options(c)
    c.set_defaults(handler=cmd_spaces)

    c = model_cmd("properties", "List property values (one row per element / property).")
    c.add_argument("--ifc-class", help="only this IFC class (for example IfcWall)")
    c.add_argument("--pset", help="only this property set")
    c.add_argument("--csv", action="store_true", help="write CSV instead of JSON / text")
    _output_options(c)
    c.set_defaults(handler=cmd_properties)

    c = model_cmd("export", "Export metadata to JSON or CSV.")
    c.add_argument("--format", choices=("json", "csv"), required=True)
    c.add_argument(
        "--output",
        "-o",
        type=Path,
        help="JSON: output file (default: stdout). CSV: output directory (default: current directory)",
    )
    c.add_argument(
        "--mapping", type=Path, help="CSV field mapping (JSON): writes one mapped CSV file to --output"
    )
    c.set_defaults(handler=cmd_export)

    c = sub.add_parser(
        "compare", help="Compare two revisions by GlobalId (metadata only, not clash detection)."
    )
    c.add_argument("before", type=Path)
    c.add_argument("after", type=Path)
    c.add_argument("--fail-on-changes", action="store_true", help="exit with 1 when any difference is found")
    c.add_argument(
        "--rel-tol", type=float, default=1e-6, help="relative tolerance for numbers (default 1e-6)"
    )
    c.add_argument("--abs-tol", type=float, default=1e-12, help="absolute tolerance, SI units for quantities")
    c.add_argument(
        "--quantity-tolerance",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="absolute tolerance (SI units) for one quantity, for example NetFloorArea=0.01 (repeatable)",
    )
    c.add_argument(
        "--fallback-matching",
        action="store_true",
        help="pair unmatched elements by class, name and storey (reported as uncertain matches)",
    )
    _load_options(c)
    _output_options(c)
    c.set_defaults(handler=cmd_compare)

    c = sub.add_parser(
        "federate", help="Analyse several models together (identifiers, storeys, units, coordinate metadata)."
    )
    c.add_argument("files", type=Path, nargs="+", help="two or more IFC models")
    c.add_argument(
        "--disciplines",
        help="comma-separated discipline per model, for example architecture,structure,mep",
    )
    c.add_argument("--jobs", type=int, default=1, help="read models in parallel worker processes")
    c.add_argument("--validate", action="store_true", help="also run the quality rules on each model")
    c.add_argument("--profile", default="general", help="profile for --validate (default: general)")
    c.add_argument("--fail-on", choices=(*SEVERITIES, "never"), default="never")
    _load_options(c)
    _output_options(c)
    c.set_defaults(handler=cmd_federate)

    c = model_cmd(
        "geometry-check", "Geometry diagnostics with the IfcOpenShell geometry engine (optional, slower)."
    )
    c.add_argument("--max-elements", type=int, default=20000)
    c.add_argument("--time-budget", type=float, default=300.0, help="seconds (checked between elements)")
    c.add_argument(
        "--max-coordinate", type=float, default=100000.0, help="metres from the origin (default 100 km)"
    )
    c.add_argument("--include-spaces", action="store_true")
    c.add_argument("--fail-on", choices=(*SEVERITIES, "never"), default="never")
    _output_options(c)
    c.set_defaults(handler=cmd_geometry)

    c = model_cmd("issues", "Export validation (and IDS) findings as BCF coordination issues.")
    c.add_argument("--format", choices=("bcf",), default="bcf")
    c.add_argument("--bcf-version", choices=("2.1", "3.0"), default="2.1")
    c.add_argument("--profile", default="general", help="validation profile (default: general)")
    c.add_argument("--config", type=Path)
    c.add_argument("--ids", type=Path, help="also export the failures of this IDS file")
    c.add_argument("--min-severity", choices=SEVERITIES, default="warning")
    c.add_argument("--group-by", choices=("finding", "rule"), default="finding")
    c.add_argument("--author", default="bimora-open-source", help="CreationAuthor of the topics")
    c.add_argument("--date", help="CreationDate (ISO 8601, default: now) - for reproducible archives")
    c.add_argument("--max-topics", type=int, default=5000)
    c.add_argument("--output", "-o", type=Path, required=True, help="BCF archive to write (.bcf)")
    c.set_defaults(handler=cmd_issues)

    c = sub.add_parser("profiles", help="List the built-in validation profiles.")
    c.add_argument("--json", action="store_true")
    c.set_defaults(handler=cmd_profiles)

    c = model_cmd(
        "report", "Inspection, spatial summaries and validation in one report (JSON, HTML, Markdown, CSV)."
    )
    c.add_argument("--format", choices=("json", "html", "markdown", "csv"), default="json")
    c.add_argument("--config", type=Path, help="validation configuration (.json, .toml or .yaml)")
    c.add_argument("--profile", help="validation profile (built-in name or file)")
    c.add_argument("--ids", type=Path, help="include an IDS check")
    c.add_argument(
        "--compare-with", type=Path, metavar="REVISION", help="include a comparison with this revision"
    )
    c.add_argument("--geometry", action="store_true", help="include geometry diagnostics")
    c.add_argument(
        "--completeness",
        action="store_true",
        help="include information completeness (always included in HTML and Markdown)",
    )
    c.add_argument("--schema-check", action="store_true", help="run IfcOpenShell's schema validator (BIM025)")
    c.add_argument(
        "--timings", action="store_true", help="include processing times (report is then not reproducible)"
    )
    c.add_argument("--area-unit", choices=("m2", "ft2"), default="m2")
    c.add_argument("--min-severity", choices=SEVERITIES, default="info")
    c.add_argument("--output", "-o", type=Path, help="write the report to this file (default: stdout)")
    c.set_defaults(handler=cmd_report)

    c = model_cmd("ids", "Identifier map: GlobalId, UUID, STEP id, class, name, tag.")
    c.add_argument("--csv", action="store_true")
    _output_options(c)
    c.set_defaults(handler=cmd_ids)

    c = sub.add_parser("bcf", help="Read topic metadata from a BCF 2.1 / 3.0 archive.")
    c.add_argument("file", type=Path)
    c.add_argument("--no-people", action="store_true", help="redact author and assignee fields")
    _output_options(c)
    c.set_defaults(handler=cmd_bcf)

    c = sub.add_parser("manifest", help="Create or check an asset manifest.")
    msub = c.add_subparsers(title="actions", metavar="<action>")
    mc = msub.add_parser("create", help="Hash the files under a folder into a manifest.")
    mc.add_argument("root", type=Path)
    mc.add_argument("--output", "-o", type=Path, help="manifest file (default: stdout)")
    mc.set_defaults(handler=cmd_manifest_create)
    mk = msub.add_parser("check", help="Check a manifest against its files and optionally an IFC model.")
    mk.add_argument("manifest", type=Path)
    mk.add_argument("--root", type=Path, help="folder the manifest paths are relative to")
    mk.add_argument("--model", type=Path, help="IFC model whose GlobalIds the links must exist in")
    mk.set_defaults(handler=cmd_manifest_check)

    c = sub.add_parser("convert", help="Convert a length, area or volume between metric and imperial units.")
    c.add_argument("value", type=float)
    c.add_argument("from_unit")
    c.add_argument("to_unit")
    c.set_defaults(handler=cmd_convert)

    c = sub.add_parser("rules", help="List the validation rules, categories and default severities.")
    c.add_argument("--json", action="store_true")
    c.set_defaults(handler=cmd_rules)
    return p


def _load_options(c: argparse.ArgumentParser) -> None:
    c.add_argument(
        "--max-size-mb",
        type=float,
        default=DEFAULT_MAX_BYTES / 1024 / 1024,
        help="refuse files larger than this (default: 256)",
    )
    c.add_argument(
        "--allow-untested-schema",
        action="store_true",
        help="try schemas other than the verified ones (results not verified)",
    )
    c.add_argument(
        "--redact-header",
        action="store_true",
        help="replace author / organisation names from the IFC header with '(redacted)' in the output",
    )


def _qa_options(c: argparse.ArgumentParser, default_profile: str | None) -> None:
    c.add_argument(
        "--config", type=Path, help="validation configuration / profile file (.json, .toml or .yaml)"
    )
    c.add_argument(
        "--profile",
        default=default_profile,
        help="built-in profile (see 'bimora profiles') or profile file"
        + (f" (default: {default_profile})" if default_profile else ""),
    )
    c.add_argument("--ids", type=Path, help="also check an IDS 1.0 file (needs bimora-open-source[ids])")
    c.add_argument(
        "--schema-check", action="store_true", help="run IfcOpenShell's schema validator (rule BIM025)"
    )
    c.add_argument(
        "--min-severity", choices=SEVERITIES, default="info", help="hide findings below this severity"
    )
    c.add_argument(
        "--fail-on",
        choices=(*SEVERITIES, "never"),
        default="error",
        help="exit with 1 when findings of this severity or worse exist (default: error)",
    )
    c.add_argument(
        "--fail-count",
        type=int,
        default=1,
        help="number of findings at or above --fail-on needed to fail (default: 1)",
    )


def _output_options(c: argparse.ArgumentParser) -> None:
    c.add_argument("--json", action="store_true", help="machine-readable JSON output")
    c.add_argument("--output", "-o", type=Path, help="write the output to this file instead of stdout")


def _load(args: argparse.Namespace, path: Path) -> Any:
    return _open(args, path)[1]


def _open(args: argparse.Namespace, path: Path, schema_check: bool = False) -> tuple[Any, Any]:
    """Open once; return (LoadedModel, ModelData) so IDS and geometry checks reuse the parsed file."""
    from bimora.ifc.extract import extract
    from bimora.ifc.loader import load_model
    from bimora.ifc.model import redact_header

    if args.max_size_mb <= 0:
        raise ValueError("--max-size-mb must be positive")
    _progress(f"reading {path.name}")
    loaded = load_model(
        path, max_bytes=int(args.max_size_mb * 1024 * 1024), allow_untested_schema=args.allow_untested_schema
    )
    model = extract(loaded, schema_check=schema_check)
    if args.redact_header:
        model.header = redact_header(model.header)
    return loaded, model


def _progress(message: str) -> None:
    if _STATE["progress"] and not _STATE["quiet"]:
        print(f"bimora: {message}", file=sys.stderr)


def _config(args: argparse.Namespace) -> Any:
    from bimora.validation.config import load_config

    profile = getattr(args, "profile", None)
    config = getattr(args, "config", None)
    if profile and config:
        raise ValueError("use either --profile or --config, not both")
    return load_config(config or profile)


def _failed(findings: list[Any], fail_on: str, fail_count: int = 1) -> bool:
    if fail_on == "never":
        return False
    rank = {s: i for i, s in enumerate(SEVERITIES)}
    return sum(1 for f in findings if rank[f.severity] >= rank[fail_on]) >= max(1, fail_count)


# ── output ───────────────────────────────────────────────────────────────────


def _emit(args: argparse.Namespace, data: Any, text: str | None = None) -> None:
    """Write JSON (``--json`` or ``--output *.json``) or text to ``--output`` or stdout."""
    out: Path | None = getattr(args, "output", None)
    as_json = (
        getattr(args, "json", False) or text is None or (out is not None and out.suffix.lower() == ".json")
    )
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n" if as_json else (text or "") + "\n"
    _write(out, payload)


def _write(out: Path | None, payload: str) -> None:
    if out is None:
        sys.stdout.write(payload)
        return
    if out.exists() and out.is_dir():
        raise _OutputError(f"{out} is a directory.")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload, encoding="utf-8", newline="")
    except OSError as exc:
        raise _OutputError(f"cannot write {out}: {exc.strerror or exc}") from exc
    if not _STATE["quiet"]:
        print(f"wrote {out}", file=sys.stderr)


# ── commands ─────────────────────────────────────────────────────────────────


def cmd_inspect(args: argparse.Namespace) -> int:
    from bimora.reporting.report import inspection_summary, render_text

    summary = inspection_summary(_load(args, args.file))
    _emit(args, summary, render_text(summary))
    return EXIT_OK


def cmd_validate(args: argparse.Namespace) -> int:
    from bimora.validation.engine import validate

    cfg = _config(args)
    loaded, model = _open(args, args.file, schema_check=args.schema_check)
    _progress(f"validating with profile '{cfg['profile']['name']}'")
    result = validate(model, cfg)
    data = result.to_dict(args.min_severity)
    findings = list(result.findings)
    ids_result = None
    if args.ids:
        from bimora.ids.check import check_ids

        _progress(f"checking {args.ids.name}")
        ids_result = check_ids(loaded, args.ids)
        data["ids"] = ids_result.to_dict()
        findings += ids_result.findings
    rank = {s: i for i, s in enumerate(SEVERITIES)}
    shown = [f for f in result.findings if rank[f.severity] >= rank[args.min_severity]]
    prof = result.profile
    lines = [
        f"{result.file_name}: "
        + ", ".join(f"{n} {s}" for s, n in reversed(result.counts.items()))
        + f" (profile: {prof.get('name')})",
        data["disclaimer"],
        "",
    ]
    for f in shown:
        where = f"{f.ifc_class or 'model'} {f.element_id or ''}".strip()
        lines.append(f"[{f.severity.upper():8}] {f.rule_id} {where}: {f.description}")
        lines.append(f"           -> {f.recommendation}")
    if ids_result is not None:
        lines.append("")
        lines.append(
            f"IDS {ids_result.ids_file} ({ids_result.engine}): {'pass' if ids_result.status else 'fail'}"
        )
        for s in ids_result.specifications:
            state = "pass" if s.status else "FAIL"
            note = "" if s.applies_to_schema else " (not for this schema)"
            lines.append(f"  [{state}] {s.name}: {s.passed}/{s.applicable} applicable entities pass{note}")
        for f in ids_result.findings:
            if rank[f.severity] >= rank[args.min_severity]:
                lines.append(
                    f"[{f.severity.upper():8}] {f.rule_id} {f.ifc_class or 'model'} {f.element_id or ''}: {f.description}"
                )
    _emit(args, data, "\n".join(lines))
    return EXIT_CHECK_FAILED if _failed(findings, args.fail_on, args.fail_count) else EXIT_OK


def cmd_completeness(args: argparse.Namespace) -> int:
    from bimora.quality.completeness import completeness, render_text

    result = completeness(_load(args, args.file), _config(args))
    _emit(args, result.to_dict(include_checks=args.checks), render_text(result))
    score = result.overall.score
    if args.min_score is not None and (score is None or score < args.min_score):
        return EXIT_CHECK_FAILED
    return EXIT_OK


def cmd_federate(args: argparse.Namespace) -> int:
    from bimora.quality.federation import federate, load_models, render_text

    if len(args.files) < 2:
        raise ValueError("federate needs at least two models")
    disciplines = None
    if args.disciplines:
        disciplines = [d.strip() or None for d in args.disciplines.split(",")]
        if len(disciplines) != len(args.files):
            raise ValueError("--disciplines needs one value per model")
    if args.max_size_mb <= 0:
        raise ValueError("--max-size-mb must be positive")
    models = load_models(
        args.files,
        jobs=args.jobs,
        progress=_progress,
        max_bytes=int(args.max_size_mb * 1024 * 1024),
        allow_untested_schema=args.allow_untested_schema,
        redact_header=args.redact_header,
    )
    result = federate(models, disciplines)
    data = result.to_dict()
    findings: list[Any] = list(result.findings)
    text = render_text(result)
    if args.validate:
        from bimora.validation.config import load_config
        from bimora.validation.engine import validate

        cfg = load_config(args.profile)
        data["validation"] = []
        extra = []
        for m in models:
            v = validate(m, cfg)
            findings += v.findings
            data["validation"].append(v.to_dict())
            extra.append(f"  {m.file_name}: " + ", ".join(f"{n} {s}" for s, n in reversed(v.counts.items())))
        text += f"\n\nValidation per model (profile {cfg['profile']['name']}):\n" + "\n".join(extra)
    _emit(args, data, text)
    return EXIT_CHECK_FAILED if _failed(findings, args.fail_on) else EXIT_OK


def cmd_geometry(args: argparse.Namespace) -> int:
    from bimora.geometry.diagnostics import GeometryLimits, geometry_check, render_text
    from bimora.ifc.loader import load_model

    if args.max_size_mb <= 0:
        raise ValueError("--max-size-mb must be positive")
    if args.max_elements <= 0 or args.time_budget <= 0 or args.max_coordinate <= 0:
        raise ValueError("--max-elements, --time-budget and --max-coordinate must be positive")
    _progress(f"reading {args.file.name}")
    loaded = load_model(
        args.file,
        max_bytes=int(args.max_size_mb * 1024 * 1024),
        allow_untested_schema=args.allow_untested_schema,
        check_references=False,
    )
    limits = GeometryLimits(
        max_elements=args.max_elements,
        time_budget_s=args.time_budget,
        max_coordinate_m=args.max_coordinate,
        include_spaces=args.include_spaces,
    )
    result = geometry_check(loaded, limits, progress=_progress)
    _emit(args, result.to_dict(), render_text(result))
    return EXIT_CHECK_FAILED if _failed(result.issues, args.fail_on) else EXIT_OK


def cmd_issues(args: argparse.Namespace) -> int:
    from datetime import datetime

    from bimora.interoperability.bcf_export import findings_to_bcf
    from bimora.validation.engine import validate

    cfg = _config(args)
    loaded, model = _open(args, args.file)
    result = validate(model, cfg)
    rank = {s: i for i, s in enumerate(SEVERITIES)}
    findings = [f for f in result.findings if rank[f.severity] >= rank[args.min_severity]]
    if args.ids:
        from bimora.ids.check import check_ids

        findings += [
            f for f in check_ids(loaded, args.ids).findings if rank[f.severity] >= rank[args.min_severity]
        ]
    date = None
    if args.date:
        try:
            date = datetime.fromisoformat(args.date)
        except ValueError as exc:
            raise ValueError(
                "--date must be an ISO 8601 date / time, for example 2026-01-01T00:00:00"
            ) from exc
    try:
        _, info = findings_to_bcf(
            findings,
            args.output,
            version=args.bcf_version,
            project_name=model.project.get("name"),
            model_files=[model.file_name],
            ifc_project_id=model.project.get("global_id"),
            group_by=args.group_by,
            author=args.author,
            creation_date=date,
            max_topics=args.max_topics,
        )
    except OSError as exc:
        raise _OutputError(f"cannot write {args.output}: {exc}") from exc
    if not _STATE["quiet"]:
        print(
            f"wrote {args.output} (BCF {info.version}: {info.topics} topic(s), {info.viewpoints} with an element "
            f"selection{f', {info.skipped} not exported (--max-topics)' if info.skipped else ''})",
            file=sys.stderr,
        )
    return EXIT_OK


def cmd_profiles(args: argparse.Namespace) -> int:
    from bimora.validation.config import list_profiles

    profiles = list_profiles()
    if args.json:
        print(json.dumps(profiles, indent=2))
    else:
        for pr in profiles:
            print(f"{pr['name']:<22}{pr['title']}")
        print("\nProfiles are configurable information requirements, not certified standards.")
    return EXIT_OK


def cmd_spaces(args: argparse.Namespace) -> int:
    from bimora.interoperability.csv_export import to_csv
    from bimora.spatial.analysis import area_summary, room_inventory

    model = _load(args, args.file)
    rooms = room_inventory(model)
    if args.csv:
        flat = [
            {k: v for k, v in r.items() if k not in ("NetFloorArea", "GrossFloorArea")}
            | {f"{q}": (r[q]["value"] if r[q] else None) for q in ("NetFloorArea", "GrossFloorArea")}
            | {"area_unit": next((r[q]["unit"] for q in ("NetFloorArea", "GrossFloorArea") if r[q]), None)}
            for r in rooms
        ]
        fields = [
            "global_id",
            "number",
            "name",
            "storey",
            "category",
            "NetFloorArea",
            "GrossFloorArea",
            "area_unit",
        ]
        _write(args.output, to_csv(flat, fields))
        return EXIT_OK
    areas = area_summary(model, args.area_unit)
    lines = [f"{'Number':<10}{'Name':<24}{'Storey':<18}{'Net area':>14}{'Gross area':>14}"]
    for r in rooms:
        net, gross = r["NetFloorArea"], r["GrossFloorArea"]
        lines.append(
            f"{(r['number'] or '-'):<10}{(r['name'] or '-')[:23]:<24}{(r['storey'] or '-')[:17]:<18}"
            f"{_q(net):>14}{_q(gross):>14}"
        )
    lines.append(
        f"Totals ({areas['calculated']}, {args.area_unit}): net {areas['total']['NetFloorArea']}, gross {areas['total']['GrossFloorArea']}"
    )
    if areas["spaces_without_declared_area"]:
        lines.append(f"Spaces without a declared area: {len(areas['spaces_without_declared_area'])}")
    _emit(args, {"rooms": rooms, "areas": areas}, "\n".join(lines))
    return EXIT_OK


def _q(q: dict[str, Any] | None) -> str:
    return "-" if not q or q["value"] is None else f"{q['value']:g} {q['unit'] or ''}".strip()


def cmd_properties(args: argparse.Namespace) -> int:
    from bimora.interoperability.csv_export import PROPERTY_FIELDS, property_rows, to_csv

    rows = property_rows(_load(args, args.file))
    if args.ifc_class:
        rows = [r for r in rows if r["ifc_class"] == args.ifc_class]
    if args.pset:
        rows = [r for r in rows if r["property_set"] == args.pset]
    if args.csv:
        _write(args.output, to_csv(rows, PROPERTY_FIELDS))
        return EXIT_OK
    text = "\n".join(
        f"{r['global_id']}  {r['ifc_class']:<16} {r['property_set']}.{r['property']} = {r['value']!r}"
        for r in rows
    )
    _emit(args, rows, text or "(no properties)")
    return EXIT_OK


def cmd_export(args: argparse.Namespace) -> int:
    from bimora.interoperability import csv_export, json_export, mapping

    model = _load(args, args.file)
    if args.mapping:
        if args.format != "csv":
            raise ValueError("--mapping is only used with --format csv")
        out = args.output or Path(f"{Path(model.file_name).stem}.mapped.csv")
        if out.is_dir():
            out = out / f"{Path(model.file_name).stem}.mapped.csv"
        try:
            path = mapping.export_mapped_csv(model, mapping.load_mapping(args.mapping), out)
        except OSError as exc:
            raise _OutputError(f"cannot write {out}: {exc}") from exc
        print(f"wrote {path}", file=sys.stderr)
        return EXIT_OK
    if args.format == "json":
        _write(args.output, json.dumps(json_export.model_to_json(model), indent=2, ensure_ascii=False) + "\n")
        return EXIT_OK
    target = args.output or Path(".")
    if target.exists() and not target.is_dir():
        raise _OutputError(
            f"{target} exists and is not a directory (CSV export writes three files into a directory)."
        )
    try:
        paths = csv_export.export_csv(model, target)
    except OSError as exc:
        raise _OutputError(f"cannot write into {target}: {exc}") from exc
    for p in paths.values():
        print(f"wrote {p}", file=sys.stderr)
    return EXIT_OK


def cmd_compare(args: argparse.Namespace) -> int:
    from bimora.interoperability.compare import CompareOptions, compare_models

    tolerances = {}
    for item in args.quantity_tolerance:
        name, sep, value = item.partition("=")
        try:
            tolerances[name.strip()] = float(value)
        except ValueError:
            sep = ""
        if not sep or not name.strip():
            raise ValueError(f"--quantity-tolerance expects NAME=VALUE, got '{item}'")
    options = CompareOptions(
        rel_tol=args.rel_tol,
        abs_tol=args.abs_tol,
        quantity_tolerances=tolerances,
        fallback_matching=args.fallback_matching,
    )
    result = compare_models(_load(args, args.before), _load(args, args.after), options)
    s = result.summary
    lines = [
        f"{result.file_a} -> {result.file_b} (metadata by GlobalId; not geometry / clash detection)",
        f"added {s['added']}, removed {s['removed']}, changed {s['changed']}, unchanged {s['unchanged']}",
    ]
    lines += [f"warning: {w}" for w in result.warnings]
    lines += [f"+ {a['ifc_class']} {a['global_id']} {a['name'] or ''}" for a in result.added]
    lines += [f"- {r['ifc_class']} {r['global_id']} {r['name'] or ''}" for r in result.removed]
    for d in result.changed:
        lines.append(f"~ {d.ifc_class} {d.global_id} {d.name or ''}")
        lines += [f"    {c.field}: {c.before!r} -> {c.after!r}" for c in d.changes]
    for d in result.uncertain:
        lines.append(f"? {d.ifc_class} {d.global_id} {d.name or ''} (uncertain: {d.match_reason})")
        lines += [f"    {c.field}: {c.before!r} -> {c.after!r}" for c in d.changes]
    _emit(args, result.to_dict(), "\n".join(lines))
    changed = s["added"] or s["removed"] or s["changed"]
    return EXIT_CHECK_FAILED if args.fail_on_changes and changed else EXIT_OK


def cmd_report(args: argparse.Namespace) -> int:
    import time

    from bimora.reporting import render
    from bimora.reporting.report import build_report
    from bimora.validation.engine import validate

    timings: dict[str, Any] = {}
    t0 = time.perf_counter()
    cfg = _config(args)
    loaded, model = _open(args, args.file, schema_check=args.schema_check)
    timings["load_and_extract_s"] = time.perf_counter() - t0
    t = time.perf_counter()
    validation = validate(model, cfg)
    timings["validation_s"] = time.perf_counter() - t
    sections: dict[str, Any] = {}
    if args.completeness or args.format in ("html", "markdown"):
        from bimora.quality.completeness import completeness

        t = time.perf_counter()
        sections["completeness"] = completeness(model, cfg)
        timings["completeness_s"] = time.perf_counter() - t
    if args.ids:
        from bimora.ids.check import check_ids

        t = time.perf_counter()
        sections["ids"] = check_ids(loaded, args.ids)
        timings["ids_s"] = time.perf_counter() - t
    if args.compare_with:
        from bimora.interoperability.compare import compare_models

        t = time.perf_counter()
        sections["comparison"] = compare_models(model, _load(args, args.compare_with))
        timings["comparison_s"] = time.perf_counter() - t
    if args.geometry:
        from bimora.geometry.diagnostics import geometry_check

        t = time.perf_counter()
        sections["geometry"] = geometry_check(loaded, progress=_progress)
        timings["geometry_s"] = time.perf_counter() - t
    stats = None
    if args.timings:
        timings["total_s"] = time.perf_counter() - t0
        stats = {k: round(v, 3) for k, v in timings.items()} | {
            "entities": model.entity_count,
            "elements": len(model.elements),
            "findings": len(validation.findings),
        }
    doc = build_report(
        model,
        validation,
        area_unit=args.area_unit,
        min_severity=args.min_severity,
        statistics=stats,
        **sections,
    )
    if args.format == "json":
        payload = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    elif args.format == "html":
        payload = render.to_html(doc)
    elif args.format == "markdown":
        payload = render.to_markdown(doc)
    else:
        payload = render.findings_csv(doc)
    _write(args.output, payload)
    return EXIT_OK


def cmd_ids(args: argparse.Namespace) -> int:
    from bimora.interoperability.csv_export import to_csv
    from bimora.interoperability.identifiers import identifier_map

    rows = identifier_map(_load(args, args.file))
    if args.csv:
        _write(args.output, to_csv(rows, ["global_id", "uuid", "step_id", "ifc_class", "name", "tag"]))
        return EXIT_OK
    _emit(
        args,
        rows,
        "\n".join(
            f"{r['global_id']}  {r['uuid']}  #{r['step_id']:<6} {r['ifc_class']:<20} {r['name'] or ''}"
            for r in rows
        ),
    )
    return EXIT_OK


def cmd_bcf(args: argparse.Namespace) -> int:
    from bimora.interoperability.bcf import read_bcf

    summary = read_bcf(args.file)
    data = summary.to_dict(include_people=not args.no_people)
    lines = [f"{summary.file_name}: BCF {summary.version or '?'}, {len(summary.topics)} topic(s)"]
    for t in data["topics"]:
        lines.append(
            f"  [{t['status'] or '-'}] {t['title'] or '(untitled)'} - {t['comment_count']} comment(s), {len(t['referenced_guids'])} element(s)"
        )
    lines += [f"warning: {w}" for w in summary.warnings]
    _emit(args, data, "\n".join(lines))
    return EXIT_OK


def cmd_manifest_create(args: argparse.Namespace) -> int:
    from bimora.interoperability.manifest import create_manifest

    _write(args.output, json.dumps(create_manifest(args.root), indent=2) + "\n")
    return EXIT_OK


def cmd_manifest_check(args: argparse.Namespace) -> int:
    from bimora.errors import ConfigError
    from bimora.ifc.extract import read_model
    from bimora.interoperability.manifest import check_manifest

    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"{args.manifest}: file not found.") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{args.manifest.name}: invalid JSON ({exc}).") from exc
    model = read_model(args.model) if args.model else None
    problems = check_manifest(manifest, root=args.root, model=model)
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)", file=sys.stderr)
    return EXIT_CHECK_FAILED if problems else EXIT_OK


def cmd_convert(args: argparse.Namespace) -> int:
    from bimora.spatial.units import convert

    print(f"{convert(args.value, args.from_unit, args.to_unit):.10g} {args.to_unit}")
    return EXIT_OK


def cmd_rules(args: argparse.Namespace) -> int:
    from bimora.validation.engine import rule_catalog

    rules = rule_catalog()
    if args.json:
        print(json.dumps(rules, indent=2))
    else:
        for r in rules:
            opt = "" if r["default_enabled"] else "  (profiles / quality)"
            print(f"{r['rule_id']}  {r['default_severity']:<9}{r['category']:<15}{r['title']}{opt}")
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
