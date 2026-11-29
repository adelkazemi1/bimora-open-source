"""Export validation findings as BCF coordination issues (BCF-XML 2.1 or 3.0 ``.bcf`` archives).

Each topic carries a title, a description (explanation and suggested action), the severity as priority, the rule,
category and source model as labels, status ``Open`` and a reference to the source model file. When a finding
concerns an element with a GlobalId, the topic gets a viewpoint that *selects* that element. The viewpoint contains
the component selection only: no camera and no snapshot are written, because the toolkit does not compute views —
it never invents camera positions or images. Model-level findings have no viewpoint.

Topic GUIDs are derived from the finding (rule, model, element, description), so exporting the same findings again
produces the same topics. Read the result back with :func:`bimora.interoperability.bcf.read_bcf`.
"""

from __future__ import annotations

import io
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bimora import __version__
from bimora.validation.engine import Finding

BCF_VERSIONS = ("2.1", "3.0")
MAX_TOPICS = 5000
_NS = uuid.UUID("3b1f5d0e-2a64-4c1b-9b57-6c3c0e9b8f10")  # fixed namespace for topic / viewpoint GUIDs
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
PRIORITY = {"critical": "Critical", "error": "Error", "warning": "Warning", "info": "Information"}


@dataclass(frozen=True)
class BcfExportResult:
    path: Path | None
    version: str
    topics: int
    viewpoints: int
    skipped: int  # findings not exported because of max_topics


def findings_to_bcf(
    findings: Iterable[Finding],
    output: str | Path | None = None,
    *,
    version: str = "2.1",
    project_name: str | None = None,
    model_files: Sequence[str] = (),
    ifc_project_id: str | None = None,
    group_by: str = "finding",
    author: str = "bimora-open-source",
    creation_date: datetime | None = None,
    max_topics: int = MAX_TOPICS,
) -> tuple[bytes, BcfExportResult]:
    """Build a BCF archive from findings. Returns the archive bytes (and writes them to ``output`` if given).

    Args:
        group_by: ``finding`` (one topic per finding) or ``rule`` (one topic per rule and model, selecting every
            affected element).
        author: CreationAuthor of the topics (BCF requires one).
        creation_date: CreationDate of the topics; default: now (UTC).
    """
    if version not in BCF_VERSIONS:
        raise ValueError(f"BCF version must be one of {', '.join(BCF_VERSIONS)}")
    if group_by not in ("finding", "rule"):
        raise ValueError("group_by must be 'finding' or 'rule'")
    date = (creation_date or datetime.now(UTC)).replace(microsecond=0)
    stamp = date.strftime("%Y-%m-%dT%H:%M:%S") + ("Z" if date.tzinfo is not None else "")
    items = list(findings)
    topics = _topics(items, group_by)
    seen: dict[str, int] = {}
    for topic in topics:  # identical findings (same rule, element and text) still get distinct topics
        n = seen.get(topic["guid"], 0)
        seen[topic["guid"]] = n + 1
        if n:
            topic["guid"] = _guid(topic["guid"], n)
    skipped = max(0, len(topics) - max_topics)
    topics = topics[:max_topics]
    buf = io.BytesIO()
    viewpoints = 0
    zip_time = (date.year, date.month, date.day, date.hour, date.minute, date.second)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        _write(zf, "bcf.version", _version_xml(version), zip_time)
        if project_name:
            _write(zf, "project.bcfp", _project_xml(project_name, version), zip_time)
        if version == "3.0":
            _write(
                zf,
                "extensions.xml",
                _extensions_xml(sorted({lb for t in topics for lb in t["labels"]})),
                zip_time,
            )
        for t in topics:
            guid = t["guid"]
            has_vp = bool(t["guids"])
            viewpoints += has_vp
            _write(
                zf,
                f"{guid}/markup.bcf",
                _markup_xml(t, version, stamp, author, model_files, ifc_project_id),
                zip_time,
            )
            if has_vp:
                _write(zf, f"{guid}/viewpoint.bcfv", _visinfo_xml(t), zip_time)
    data = buf.getvalue()
    out_path = None
    if output is not None:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
    return data, BcfExportResult(out_path, version, len(topics), viewpoints, skipped)


def _guid(*parts: Any) -> str:
    return str(uuid.uuid5(_NS, "\x1f".join(str(p) for p in parts)))


def _clean(text: Any) -> str:
    return _CONTROL.sub("", str(text or ""))


def _topics(findings: list[Finding], group_by: str) -> list[dict[str, Any]]:
    if group_by == "finding":
        out = []
        for f in findings:
            guids = [f.element_id] if f.element_id and not f.element_id.startswith("#") else []
            out.append(
                {
                    "guid": _guid(
                        "finding",
                        f.source_file,
                        f.rule_id,
                        f.element_id,
                        f.step_id,
                        f.ifc_class,
                        f.description,
                    ),
                    "title": _title(f),
                    "description": f"{f.description}\n\nSuggested action: {f.recommendation}"
                    + (f"\nSource property: {f.source_property}" if f.source_property else "")
                    + (
                        f"\nElement: {f.ifc_class} {f.element_id or ''} {f.element_name or ''}".rstrip()
                        if f.ifc_class
                        else ""
                    ),
                    "severity": f.severity,
                    "labels": [x for x in (f.rule_id, f.category, f.source_file) if x],
                    "guids": guids,
                }
            )
        return out
    groups: dict[tuple[str | None, str], list[Finding]] = defaultdict(list)
    for f in findings:
        groups[(f.source_file, f.rule_id)].append(f)
    out = []
    rank = {"info": 0, "warning": 1, "error": 2, "critical": 3}
    for (source, rule), fs in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        guids = sorted({f.element_id for f in fs if f.element_id and not f.element_id.startswith("#")})
        worst = max(fs, key=lambda f: rank.get(f.severity, 0)).severity
        lines = [f"{len(fs)} finding(s) of {rule} {fs[0].rule_title or ''}".rstrip() + ":"]
        lines += [f"- {f.ifc_class or 'model'} {f.element_id or ''}: {f.description}" for f in fs[:200]]
        if len(fs) > 200:
            lines.append(f"- ... {len(fs) - 200} more")
        lines.append(f"\nSuggested action: {fs[0].recommendation}")
        out.append(
            {
                "guid": _guid("rule", source, rule),
                "title": f"{rule} {fs[0].rule_title or fs[0].category}: {len(fs)} finding(s)",
                "description": "\n".join(lines),
                "severity": worst,
                "labels": [x for x in (rule, fs[0].category, source) if x],
                "guids": guids,
            }
        )
    return out


def _title(f: Finding) -> str:
    subject = f.element_name or f.ifc_class or "Model"
    text = f"{f.rule_id} {subject}: {f.description}"
    return text if len(text) <= 120 else text[:117] + "..."


def _write(zf: zipfile.ZipFile, name: str, root: ET.Element, date_time: tuple[int, ...]) -> None:
    info = zipfile.ZipInfo(name, date_time=date_time)  # type: ignore[arg-type]
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o644 << 16
    ET.indent(root)
    zf.writestr(
        info, b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n"
    )


def _sub(parent: ET.Element, tag: str, text: Any = None, **attrib: str) -> ET.Element:
    el = ET.SubElement(parent, tag, {k: _clean(v) for k, v in attrib.items()})
    if text is not None:
        el.text = _clean(text)
    return el


def _version_xml(version: str) -> ET.Element:
    root = ET.Element("Version", {"VersionId": version})
    if version == "2.1":
        _sub(root, "DetailedVersion", "2.1")
    return root


def _project_xml(name: str, version: str) -> ET.Element:
    if version == "2.1":
        root = ET.Element("ProjectExtension")
        _sub(_sub(root, "Project", ProjectId=_guid("project", name)), "Name", name)
        _sub(root, "ExtensionSchema", "")
        return root
    root = ET.Element("ProjectInfo")
    _sub(_sub(root, "Project", ProjectId=_guid("project", name)), "Name", name)
    return root


def _extensions_xml(labels: list[str]) -> ET.Element:
    root = ET.Element("Extensions")
    for group, item, values in (
        ("TopicTypes", "TopicType", ["Issue"]),
        ("TopicStatuses", "TopicStatus", ["Open", "Closed"]),
        ("Priorities", "Priority", list(PRIORITY.values())),
        ("TopicLabels", "TopicLabel", labels),
    ):
        g = _sub(root, group)
        for v in values:
            _sub(g, item, v)
    return root


def _markup_xml(
    t: dict[str, Any], version: str, stamp: str, author: str, files: Sequence[str], ifc_project_id: str | None
) -> ET.Element:
    root = ET.Element("Markup")
    if files:
        header = _sub(root, "Header")
        parent = _sub(header, "Files") if version == "3.0" else header
        for f in files:
            attrs = {"IsExternal": "true"} if version == "3.0" else {"isExternal": "true"}
            if ifc_project_id:
                attrs["IfcProject"] = ifc_project_id
            el = _sub(parent, "File", **attrs)
            _sub(el, "Filename", Path(f).name)
    topic = _sub(root, "Topic", Guid=t["guid"], TopicType="Issue", TopicStatus="Open")
    _sub(topic, "Title", t["title"])
    _sub(topic, "Priority", PRIORITY.get(t["severity"], t["severity"]))
    if version == "3.0":
        labels = _sub(topic, "Labels")
        for label in t["labels"]:
            _sub(labels, "Label", label)
    else:
        for label in t["labels"]:
            _sub(topic, "Labels", label)
    _sub(topic, "CreationDate", stamp)
    _sub(topic, "CreationAuthor", author)
    _sub(topic, "Description", t["description"])
    if t["guids"]:
        vp_guid = _guid("viewpoint", t["guid"])
        if version == "3.0":
            vps = _sub(topic, "Viewpoints")
            vp = _sub(vps, "ViewPoint", Guid=vp_guid)
        else:
            vp = _sub(root, "Viewpoints", Guid=vp_guid)
        _sub(vp, "Viewpoint", "viewpoint.bcfv")
    return root


def _visinfo_xml(t: dict[str, Any]) -> ET.Element:
    root = ET.Element("VisualizationInfo", {"Guid": _guid("viewpoint", t["guid"])})
    comps = _sub(root, "Components")
    sel = _sub(comps, "Selection")
    for g in t["guids"]:
        c = _sub(sel, "Component", IfcGuid=g)
        _sub(c, "OriginatingSystem", f"bimora-open-source {__version__}")
    _sub(comps, "Visibility", DefaultVisibility="true")
    return root
