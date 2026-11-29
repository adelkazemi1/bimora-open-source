"""Inspect built distributions (sdist and wheel) for files that must never be published.

    python scripts/check_dist.py dist

Fails (exit 1) when a distribution contains environment files, keys, databases, virtual environments, local
tool folders, caches or private review material, or when required files are missing.
"""

from __future__ import annotations

import re
import sys
import tarfile
import zipfile
from pathlib import Path

FORBIDDEN = [
    r"(^|/)\.env(\.|$)",
    r"(^|/)\.venv/",
    r"(^|/)\.tools/",
    r"(^|/)\.git/",
    r"(^|/)__pycache__/",
    r"\.pyc$",
    r"(^|/)\.(pytest|mypy|ruff)_cache/",
    r"\.(pem|key|p12|pfx|sqlite|sqlite3|db)$",
    r"(^|/)id_(rsa|ed25519)",
    r"private",
    r"(^|/)\.coverage",
    r"(^|/)htmlcov/",
]
REQUIRED_WHEEL = [
    "bimora/__init__.py",
    "bimora/cli.py",
    "bimora/py.typed",
    "bimora/schemas/model.schema.json",
    "bimora/profiles/general.json",
    "bimora/profiles/architecture.json",
]
REQUIRED_SDIST = [
    "LICENSE",
    "README.md",
    "pyproject.toml",
    "src/bimora/__init__.py",
    "examples/pavilion-ifc4.ifc",
    "examples/ids/architectural-model.ids",
    "examples/federated/harbour-mep-ifc4.ifc",
]
MAX_BYTES = 5 * 1024 * 1024


def names(path: Path) -> list[str]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as zf:
            return zf.namelist()
    with tarfile.open(path) as tf:
        return [m.name.split("/", 1)[1] if "/" in m.name else m.name for m in tf.getmembers() if m.isfile()]


def check(path: Path) -> list[str]:
    problems = []
    if path.stat().st_size > MAX_BYTES:
        problems.append(f"{path.name}: larger than {MAX_BYTES} bytes")
    files = names(path)
    for n in files:
        for pattern in FORBIDDEN:
            if re.search(pattern, n, re.IGNORECASE):
                problems.append(f"{path.name}: forbidden file {n}")
    required = REQUIRED_WHEEL if path.suffix == ".whl" else REQUIRED_SDIST
    for r in required:
        if r not in files:
            problems.append(f"{path.name}: missing {r}")
    if path.suffix == ".whl" and not any(n.endswith(".dist-info/licenses/LICENSE") for n in files):
        problems.append(f"{path.name}: LICENSE not included")
    return problems


def main(argv: list[str]) -> int:
    folder = Path(argv[1] if len(argv) > 1 else "dist")
    dists = sorted([*folder.glob("*.whl"), *folder.glob("*.tar.gz")])
    if not dists:
        print(f"no distributions in {folder}")
        return 1
    problems = [p for d in dists for p in check(d)]
    for d in dists:
        print(f"{d.name}: {len(names(d))} files, {d.stat().st_size} bytes")
    for p in problems:
        print(f"PROBLEM {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
