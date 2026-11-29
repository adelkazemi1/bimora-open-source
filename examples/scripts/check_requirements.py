"""Check a model against a project's information requirements and print a short, grouped summary.

    python examples/scripts/check_requirements.py examples/pavilion-ifc4-incomplete.ifc \
        --config examples/validation-config.toml

Exit code 1 when any error-level finding exists (useful in CI or a model-delivery checklist).
This is a data-quality check, not building-code compliance or professional verification.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from bimora import validate_model
from bimora.validation.engine import rule_catalog


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ifc", type=Path)
    ap.add_argument("--config", type=Path, default=None)
    args = ap.parse_args(argv)

    result = validate_model(args.ifc, config=args.config)
    titles = {r["rule_id"]: r["title"] for r in rule_catalog()}
    grouped: dict[str, list[str]] = defaultdict(list)
    for f in result.findings:
        grouped[f"{f.rule_id} {titles[f.rule_id]} [{f.severity}]"].append(
            f"{f.ifc_class or 'model'} {f.element_name or f.element_id or ''}".strip()
        )
    print(f"{args.ifc.name}: {result.counts['error']} errors, {result.counts['warning']} warnings")
    for group, items in sorted(grouped.items()):
        print(f"- {group}: {len(items)}")
        for item in items[:5]:
            print(f"    {item}")
        if len(items) > 5:
            print(f"    … and {len(items) - 5} more")
    print(result.disclaimer)
    return 1 if result.counts["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
