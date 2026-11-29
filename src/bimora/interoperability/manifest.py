"""Architectural asset manifests (format ``bimora-os.asset-manifest`` v1).

A manifest lists delivered files (drawings, renderings, models …) with their SHA-256 hash and size, and may link
each asset to IFC GlobalIds. It is a generic, tool-neutral format defined by this project.

Safety: paths are stored relative to the manifest root with forward slashes; absolute paths, ``..`` segments
and symbolic links are refused, and the number of files is limited.
"""

from __future__ import annotations

import hashlib
import mimetypes
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from bimora.errors import InputError
from bimora.ifc.model import Element, ModelData, SpatialNode
from bimora.interoperability.json_export import validate_json

FORMAT = "bimora-os.asset-manifest"
MAX_FILES = 10_000


def create_manifest(
    root: str | Path, links: dict[str, list[str]] | None = None, patterns: Iterable[str] = ("**/*",)
) -> dict[str, Any]:
    """Scan ``root`` (no symbolic links) and build a manifest. ``links`` maps relative paths to GlobalIds."""
    base = Path(root).resolve()
    if not base.is_dir():
        raise InputError(f"{root}: not a directory.")
    assets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pattern in patterns:
        for p in sorted(base.glob(pattern)):
            if p.is_symlink() or not p.is_file():
                continue
            if base not in p.resolve().parents:
                continue  # reached through a symbolic-link directory: outside the manifest root
            rel = p.relative_to(base).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            if len(assets) >= MAX_FILES:
                raise InputError(f"More than {MAX_FILES} files under {root}.")
            assets.append(
                {
                    "path": rel,
                    "sha256": _sha256(p),
                    "size_bytes": p.stat().st_size,
                    "media_type": mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                    "links": sorted(set((links or {}).get(rel, []))),
                }
            )
    return {"format": FORMAT, "format_version": "1", "assets": assets}


def check_manifest(
    manifest: Any, root: str | Path | None = None, model: ModelData | None = None
) -> list[str]:
    """Problems with a manifest: schema errors, unsafe paths, missing / changed files, unknown GlobalIds."""
    problems = validate_json(manifest, "asset-manifest")
    if problems:
        return problems
    base = Path(root).resolve() if root is not None else None
    items: list[SpatialNode | Element] = [*model.spatial, *model.elements] if model is not None else []
    known = {i.global_id for i in items} if model is not None else None
    for asset in manifest["assets"]:
        rel = asset["path"]
        if not is_safe_relative(rel):
            problems.append(f"{rel}: unsafe path (absolute, '..' or backslash).")
            continue
        if base is not None:
            p = (base / rel).resolve()
            if base not in p.parents and p != base:
                problems.append(f"{rel}: resolves outside the manifest root.")
            elif p.is_symlink() or not p.is_file():
                problems.append(f"{rel}: file not found.")
            elif _sha256(p) != asset["sha256"]:
                problems.append(f"{rel}: SHA-256 does not match (file changed).")
        if known is not None:
            for gid in asset.get("links", []):
                if gid not in known:
                    problems.append(f"{rel}: linked GlobalId {gid} is not in the model.")
    return problems


def is_safe_relative(rel: str) -> bool:
    if not rel or "\\" in rel or rel.startswith("/") or ":" in rel.split("/")[0]:
        return False
    return ".." not in PurePosixPath(rel).parts


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
