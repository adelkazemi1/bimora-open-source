"""Command-line interface: ``bimora <command> …`` (run ``bimora --help``).

Exit codes: 0 success · 1 check failed (validation findings at or above ``--fail-on``, changes with
``--fail-on-changes``, manifest problems) · 2 usage error · 3 input or configuration error · 4 output error.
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
SEVERITIES = ("info", "warning", "error")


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
    sub = p.add_subparsers(title="commands", metavar="<command>")

    def model_cmd(name: str, help_text: str) -> argparse.ArgumentParser:
        c = sub.add_parser(name, help=help_text, description=help_text)
        c.add_argument("file", type=Path, help="IFC file (.ifc, STEP encoding)")
        _load_options(c)
        return c

    c = model_cmd("inspect", "Summarise schema, project, units, hierarchy and element counts.")
    _output_options(c)
    c.set_defaults(handler=cmd_inspect)

    c = model_cmd("validate", "Run the architectural data validation rules.")
    c.add_argument("--config", type=Path, help="validation configuration (.json or .toml)")
    c.add_argument(
        "--min-severity", choices=SEVERITIES, default="info", help="hide findings below this severity"
    )
    c.add_argument(
        "--fail-on",
        choices=(*SEVERITIES, "never"),
        default="error",
        help="exit with 1 when findings of this severity or worse exist (default: error)",
    )
    _output_options(c)
    c.set_defaults(handler=cmd_validate)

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
    _load_options(c)
    _output_options(c)
    c.set_defaults(handler=cmd_compare)

    c = model_cmd("report", "Inspection, spatial summaries and validation in one JSON report.")
    c.add_argument("--config", type=Path, help="validation configuration (.json or .toml)")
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

    c = sub.add_parser("rules", help="List the validation rules and their default severities.")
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


def _output_options(c: argparse.ArgumentParser) -> None:
    c.add_argument("--json", action="store_true", help="machine-readable JSON output")
    c.add_argument("--output", "-o", type=Path, help="write the output to this file instead of stdout")


def _load(args: argparse.Namespace, path: Path) -> Any:
    from bimora.ifc.extract import read_model

    if args.max_size_mb <= 0:
        raise ValueError("--max-size-mb must be positive")
    return read_model(
        path,
        max_bytes=int(args.max_size_mb * 1024 * 1024),
        allow_untested_schema=args.allow_untested_schema,
        redact_header=args.redact_header,
    )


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
    print(f"wrote {out}", file=sys.stderr)


# ── commands ─────────────────────────────────────────────────────────────────


def cmd_inspect(args: argparse.Namespace) -> int:
    from bimora.reporting.report import inspection_summary, render_text

    summary = inspection_summary(_load(args, args.file))
    _emit(args, summary, render_text(summary))
    return EXIT_OK


def cmd_validate(args: argparse.Namespace) -> int:
    from bimora.validation.engine import validate

    result = validate(_load(args, args.file), args.config)
    data = result.to_dict(args.min_severity)
    lines = [
        f"{result.file_name}: " + ", ".join(f"{n} {s}" for s, n in reversed(result.counts.items())),
        data["disclaimer"],
        "",
    ]
    for f in result.at_least(args.min_severity):
        where = f"{f.ifc_class or 'model'} {f.element_id or ''}".strip()
        lines.append(f"[{f.severity.upper():7}] {f.rule_id} {where}: {f.description}")
        lines.append(f"          -> {f.recommendation}")
    _emit(args, data, "\n".join(lines))
    if args.fail_on != "never" and result.at_least(args.fail_on):
        return EXIT_CHECK_FAILED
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
    from bimora.interoperability.compare import compare_models

    result = compare_models(_load(args, args.before), _load(args, args.after))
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
    _emit(args, result.to_dict(), "\n".join(lines))
    changed = s["added"] or s["removed"] or s["changed"]
    return EXIT_CHECK_FAILED if args.fail_on_changes and changed else EXIT_OK


def cmd_report(args: argparse.Namespace) -> int:
    from bimora.reporting.report import build_report
    from bimora.validation.engine import validate

    model = _load(args, args.file)
    doc = build_report(
        model, validate(model, args.config), area_unit=args.area_unit, min_severity=args.min_severity
    )
    _write(args.output, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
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
            print(f"{r['rule_id']}  {r['default_severity']:<8} {r['title']}")
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
