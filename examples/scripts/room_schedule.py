"""Room schedule: one CSV row per space with storey, category and declared floor areas.

    python examples/scripts/room_schedule.py examples/pavilion-ifc4.ifc rooms.csv --unit ft2

Areas come from the quantities declared in the file (for example Qto_SpaceBaseQuantities.NetFloorArea).
Spaces without a declared area are listed with empty area cells, never estimated.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from bimora import convert, read_model
from bimora.interoperability.csv_export import safe_cell
from bimora.spatial.analysis import room_inventory


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ifc", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--unit", choices=("m2", "ft2"), default="m2")
    args = ap.parse_args(argv)

    rooms = room_inventory(read_model(args.ifc))
    rooms.sort(key=lambda r: (r["storey"] or "", r["number"] or ""))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["Storey", "Number", "Name", "Category", f"Net area ({args.unit})", f"Gross area ({args.unit})"]
        )
        for r in rooms:
            areas = [
                round(convert(r[q]["m2"], "m2", args.unit), 2) if r[q] and r[q]["m2"] is not None else ""
                for q in ("NetFloorArea", "GrossFloorArea")
            ]
            writer.writerow(
                [safe_cell(v) for v in (r["storey"], r["number"], r["name"], r["category"], *areas)]
            )
    print(f"{len(rooms)} rooms written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
