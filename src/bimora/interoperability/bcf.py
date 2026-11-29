"""Read-only BCF (BIM Collaboration Format) metadata reader for BCF-XML 2.1 and 3.0 archives.

Reads topics (issues) with title, type, status, priority, dates, labels, comment and viewpoint counts, and the
IFC GlobalIds referenced by viewpoint component selections. Snapshots and geometry are not read.

Safety: archives are read in memory (nothing is extracted to disk); the number of entries, the size of each
entry, the total uncompressed size and the compression ratio are limited; XML containing a DOCTYPE or ENTITY
declaration is refused (no DTD processing, no external entities).
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bimora.errors import FileTooLargeError, InputError, ParseError, UnsupportedFormatError

MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_ENTRY_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 200 * 1024 * 1024
MAX_RATIO = 200


@dataclass
class BcfTopic:
    guid: str | None
    title: str | None
    topic_type: str | None
    status: str | None
    priority: str | None
    creation_date: str | None
    creation_author: str | None
    assigned_to: str | None
    due_date: str | None
    labels: list[str] = field(default_factory=list)
    comment_count: int = 0
    viewpoint_count: int = 0
    referenced_guids: list[str] = field(default_factory=list)


@dataclass
class BcfSummary:
    file_name: str
    version: str | None
    topics: list[BcfTopic]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self, include_people: bool = True) -> dict[str, Any]:
        data = asdict(self)
        if not include_people:
            for t in data["topics"]:
                for key in ("creation_author", "assigned_to"):
                    if t[key]:
                        t[key] = "(redacted)"
        return data


def read_bcf(path: str | Path, max_bytes: int = MAX_ARCHIVE_BYTES) -> BcfSummary:
    """Read topic metadata from a ``.bcf`` / ``.bcfzip`` archive."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"{p}: file not found.")
    size = p.stat().st_size
    if size > max_bytes:
        raise FileTooLargeError(f"{p.name}: {size} bytes exceeds the limit of {max_bytes} bytes.")
    data = p.read_bytes()
    if not data.startswith(b"PK"):
        raise UnsupportedFormatError(f"{p.name}: not a BCF archive (BCF files are ZIP archives).")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ParseError(f"{p.name}: damaged ZIP archive.") from exc
    with zf:
        entries = _checked_entries(zf, p.name)
        files = {i.filename: i for i in entries}
        warnings: list[str] = []
        version = None
        if "bcf.version" in files:
            root = _xml(zf, files["bcf.version"], p.name)
            version = root.get("VersionId") or _text(root, "DetailedVersion")
        else:
            warnings.append("bcf.version is missing.")
        topics = []
        for name in sorted(n for n in files if n.endswith("/markup.bcf") and n.count("/") == 1):
            folder = name.split("/")[0]
            try:
                topics.append(_topic(zf, files, folder, p.name))
            except ParseError as exc:
                warnings.append(str(exc))
    return BcfSummary(file_name=p.name, version=version, topics=topics, warnings=warnings)


def _checked_entries(zf: zipfile.ZipFile, label: str) -> list[zipfile.ZipInfo]:
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise ParseError(f"{label}: too many entries ({len(infos)}).")
    total = 0
    for i in infos:
        if i.file_size > MAX_ENTRY_BYTES:
            raise ParseError(f"{label}: entry {i.filename} is too large.")
        if i.compress_size and i.file_size / i.compress_size > MAX_RATIO and i.file_size > 1024 * 1024:
            raise ParseError(f"{label}: entry {i.filename} has a suspicious compression ratio.")
        total += i.file_size
        if total > MAX_TOTAL_BYTES:
            raise ParseError(f"{label}: archive expands to more than {MAX_TOTAL_BYTES} bytes.")
    return [
        i
        for i in infos
        if not i.is_dir() and ".." not in i.filename.split("/") and not i.filename.startswith("/")
    ]


def _xml(zf: zipfile.ZipFile, info: zipfile.ZipInfo, label: str) -> ET.Element:
    with zf.open(info) as fh:
        raw = fh.read(MAX_ENTRY_BYTES + 1)
    if len(raw) > MAX_ENTRY_BYTES:
        raise ParseError(f"{label}: entry {info.filename} is too large.")
    if b"\x00" in raw[:4096]:
        raise ParseError(f"{label}: {info.filename} is not UTF-8 / ASCII encoded XML (refused).")
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ParseError(f"{label}: {info.filename} contains a DTD or entity declaration (refused).")
    try:
        root = ET.fromstring(raw)  # noqa: S314 — DTD/ENTITY declarations rejected above
    except ET.ParseError as exc:
        raise ParseError(f"{label}: {info.filename} is not well-formed XML.") from exc
    _strip_namespaces(root)
    return root


def _topic(zf: zipfile.ZipFile, files: dict[str, zipfile.ZipInfo], folder: str, label: str) -> BcfTopic:
    markup = _xml(zf, files[f"{folder}/markup.bcf"], label)
    topic = markup.find("Topic")
    if topic is None:
        raise ParseError(f"{label}: {folder}/markup.bcf has no Topic.")
    # BCF 2.1: Comment / Viewpoints directly under Markup; BCF 3.0: Topic/Comments/Comment, Topic/Viewpoints/ViewPoint
    comments = markup.findall("Comment") + topic.findall("Comments/Comment")
    viewpoints = markup.findall("Viewpoints") + topic.findall("Viewpoints/ViewPoint")
    labels = [
        lbl.text.strip()
        for lbl in topic.findall("Labels") + topic.findall("Labels/Label")
        if lbl.text and lbl.text.strip()
    ]
    guids: list[str] = []
    for vp in viewpoints:
        ref = _text(vp, "Viewpoint")
        if not ref:
            continue
        vp_name = f"{folder}/{ref}"
        if "/" in ref or vp_name not in files:
            continue
        vis = _xml(zf, files[vp_name], label)
        for comp in vis.iter("Component"):
            g = comp.get("IfcGuid")
            if g and g not in guids:
                guids.append(g)
    return BcfTopic(
        guid=topic.get("Guid"),
        title=_text(topic, "Title"),
        topic_type=topic.get("TopicType"),
        status=topic.get("TopicStatus"),
        priority=_text(topic, "Priority"),
        creation_date=_text(topic, "CreationDate"),
        creation_author=_text(topic, "CreationAuthor"),
        assigned_to=_text(topic, "AssignedTo"),
        due_date=_text(topic, "DueDate"),
        labels=labels,
        comment_count=len(comments),
        viewpoint_count=len(viewpoints),
        referenced_guids=guids,
    )


def _text(node: ET.Element, path: str) -> str | None:
    found = node.find(path)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def _strip_namespaces(root: ET.Element) -> None:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
