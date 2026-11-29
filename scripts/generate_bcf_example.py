"""Generate examples/pavilion-issues-bcf21.bcf — a small, fictional BCF 2.1 issue file for the pavilion examples.

The topics reference GlobalIds of examples/pavilion-ifc4.ifc. Timestamps and ZIP metadata are fixed, so the file
is byte-for-byte reproducible:

    python scripts/generate_bcf_example.py
"""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

ZIP_DATE = (2026, 1, 1, 0, 0, 0)
TOPICS = [
    {
        "guid": "6f0f7a3e-0000-4000-8000-000000000001",
        "title": "Fire rating of the ground-floor north wall to be confirmed",
        "type": "Issue",
        "status": "Open",
        "priority": "Normal",
        "label": "Architecture",
        "comment": "Pset_WallCommon.FireRating says REI 60; please confirm against the fire strategy.",
        "guids": ["2mLeL5$ajMXeaJO$CnPh5X"],
    },
    {
        "guid": "6f0f7a3e-0000-4000-8000-000000000002",
        "title": "Meeting room 102: check net floor area",
        "type": "Request",
        "status": "Closed",
        "priority": "Low",
        "label": "Spaces",
        "comment": "Area updated in revision B.",
        "guids": ["0D2WBFIafVvgX$oIIKh$BB"],
    },
]


def _markup(t: dict[str, object]) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Markup>\n"
        f'  <Topic Guid="{t["guid"]}" TopicType="{t["type"]}" TopicStatus="{t["status"]}">\n'
        f"    <Title>{t['title']}</Title>\n"
        f"    <Priority>{t['priority']}</Priority>\n"
        "    <CreationDate>2026-01-01T00:00:00Z</CreationDate>\n"
        "    <CreationAuthor>example-reviewer@example.test</CreationAuthor>\n"
        f"    <Labels>{t['label']}</Labels>\n"
        "  </Topic>\n"
        f'  <Comment Guid="{str(t["guid"])[:-1]}a">\n'
        "    <Date>2026-01-01T00:00:00Z</Date>\n"
        "    <Author>example-reviewer@example.test</Author>\n"
        f"    <Comment>{t['comment']}</Comment>\n"
        "  </Comment>\n"
        f'  <Viewpoints Guid="{str(t["guid"])[:-1]}b">\n'
        "    <Viewpoint>viewpoint.bcfv</Viewpoint>\n"
        "  </Viewpoints>\n"
        "</Markup>\n"
    )


def _viewpoint(t: dict[str, object]) -> str:
    components = "".join(f'<Component IfcGuid="{g}"/>' for g in t["guids"])  # type: ignore[attr-defined]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<VisualizationInfo Guid="{str(t["guid"])[:-1]}b"><Components><Selection>{components}</Selection></Components>'
        "</VisualizationInfo>\n"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "examples")
    args = ap.parse_args(argv)
    target = args.out / "pavilion-issues-bcf21.bcf"
    files = {
        "bcf.version": '<?xml version="1.0" encoding="UTF-8"?>\n<Version VersionId="2.1"><DetailedVersion>2.1</DetailedVersion></Version>\n'
    }
    for t in TOPICS:
        files[f"{t['guid']}/markup.bcf"] = _markup(t)
        files[f"{t['guid']}/viewpoint.bcfv"] = _viewpoint(t)
    args.out.mkdir(parents=True, exist_ok=True)
    # Platform-independent bytes: zipfile records the creating OS (0 on Windows, 3 elsewhere) and deflate output can
    # differ between zlib builds, so fix the OS field and store the (small) entries uncompressed.
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as zf:
        for name, text in files.items():
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            zf.writestr(info, text.encode("utf-8"))
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
