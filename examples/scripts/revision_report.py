"""Write a Markdown change report between two IFC revisions (matched by GlobalId).

    python examples/scripts/revision_report.py examples/pavilion-ifc4.ifc \
        examples/pavilion-ifc4-revision-b.ifc changes.md

Metadata comparison only — geometry is not compared and this is not clash detection.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from bimora import compare_models


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args(argv)

    r = compare_models(args.before, args.after)
    s = r.summary
    lines = [
        f"# Changes: {r.file_a} → {r.file_b}",
        "",
        f"Added **{s['added']}**, removed **{s['removed']}**, changed **{s['changed']}**, unchanged {s['unchanged']}.",
        "",
        "_Metadata comparison by IFC GlobalId; geometry is not compared._",
        "",
    ]
    lines += [f"> Warning: {w}" for w in r.warnings]
    if r.added:
        lines += ["## Added", "", "| Class | Name | Storey |", "| --- | --- | --- |"]
        lines += [f"| {a['ifc_class']} | {a['name'] or ''} | {a['storey'] or ''} |" for a in r.added]
        lines.append("")
    if r.removed:
        lines += ["## Removed", "", "| Class | Name | Storey |", "| --- | --- | --- |"]
        lines += [f"| {x['ifc_class']} | {x['name'] or ''} | {x['storey'] or ''} |" for x in r.removed]
        lines.append("")
    if r.changed:
        lines += ["## Changed", "", "| Element | Field | Before | After |", "| --- | --- | --- | --- |"]
        for d in r.changed:
            for c in d.changes:
                lines.append(f"| {d.ifc_class} {d.name or ''} | {c.field} | {c.before} | {c.after} |")
        lines.append("")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"report written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
