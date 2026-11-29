"""buildingSMART Information Delivery Specification (IDS) checks through IfcOpenShell's ``ifctester``.

BIMORA Open Source does not implement its own IDS engine: it reads the IDS file safely, hands it to ``ifctester``
(IfcOpenShell, LGPL-3.0-or-later, installed with ``pip install 'bimora-open-source[ids]'``) and turns the results
into BIMORA findings and summaries. ``ifctester`` implements IDS 1.0 (entity, attribute, classification, property,
material and partOf facets, applicability, cardinality and restrictions) and validates the IDS file against the
IDS 1.0 XML schema it ships with.

Safety: the IDS file is size-limited, must be UTF-8 encoded XML and may not contain a DOCTYPE or entity declaration
(no DTD processing, no external entities); only then is it parsed.

IDS results report whether the model meets the requirements written in the IDS. They are not buildingSMART
certification, code compliance or professional verification.
"""

from __future__ import annotations

import os
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bimora.errors import ConfigError, InputError
from bimora.ifc.loader import DEFAULT_MAX_BYTES, LoadedModel, load_model
from bimora.validation.engine import Finding

MAX_IDS_BYTES = 10 * 1024 * 1024
MAX_FAILURES_PER_REQUIREMENT = 5000
SUPPORTED_IDS_VERSIONS = ("1.0",)
DISCLAIMER = (
    "IDS check with IfcOpenShell ifctester. Shows whether the model meets the requirements written in the IDS file; "
    "not buildingSMART certification, code compliance or professional verification."
)


@dataclass
class IdsRequirement:
    facet: str  # Entity | Attribute | Classification | Property | Material | PartOf
    description: str
    cardinality: str  # required | optional | prohibited
    applicable: int
    passed: int
    failed: int
    status: bool


@dataclass
class IdsSpecification:
    name: str
    description: str | None
    identifier: str | None
    ifc_versions: list[str]
    applies_to_schema: bool
    cardinality: str  # required | optional | prohibited
    applicability: list[str]
    applicable: int
    passed: int
    failed: int
    status: bool
    requirements: list[IdsRequirement] = field(default_factory=list)


@dataclass
class IdsResult:
    file_name: str
    ids_file: str
    ids_info: dict[str, Any]
    specifications: list[IdsSpecification]
    findings: list[Finding]
    engine: str
    disclaimer: str = DISCLAIMER

    @property
    def status(self) -> bool:
        return all(s.status for s in self.specifications if s.applies_to_schema)

    @property
    def counts(self) -> dict[str, int]:
        c = Counter(f.severity for f in self.findings)
        return {s: c.get(s, 0) for s in ("info", "warning", "error", "critical")}

    def to_dict(self, max_findings: int | None = None) -> dict[str, Any]:
        findings = self.findings if max_findings is None else self.findings[:max_findings]
        return {
            "file": self.file_name,
            "ids": self.ids_file,
            "ids_info": self.ids_info,
            "engine": self.engine,
            "disclaimer": self.disclaimer,
            "status": "pass" if self.status else "fail",
            "summary": {
                "specifications": len(self.specifications),
                "specifications_passed": sum(1 for s in self.specifications if s.status),
                "specifications_not_applicable_to_schema": sum(
                    1 for s in self.specifications if not s.applies_to_schema
                ),
                "failed_checks": len(self.findings),
            },
            "counts": self.counts,
            "specifications": [asdict(s) for s in self.specifications],
            "findings": [f.to_dict() for f in findings],
        }


def ids_available() -> bool:
    try:
        import ifctester  # noqa: F401
    except ImportError:
        return False
    return True


def read_ids(path: str | os.PathLike[str], max_bytes: int = MAX_IDS_BYTES) -> Any:
    """Read and schema-validate an IDS file (raises :class:`ConfigError` for unsafe or invalid files)."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"{p}: IDS file not found.")
    if p.stat().st_size > max_bytes:
        raise ConfigError(f"{p.name}: IDS file is larger than {max_bytes} bytes.")
    raw = p.read_bytes()
    text = _safe_xml_text(raw, p.name)
    try:
        from ifctester import ids as ids_mod
    except ImportError as exc:
        raise ConfigError(
            "IDS checks need IfcOpenShell's ifctester: pip install 'bimora-open-source[ids]'."
        ) from exc
    import xml.etree.ElementTree as ET

    del text  # checked above; ifctester re-reads the file so that xmlschema keeps the namespace prefixes
    try:
        return ids_mod.open(str(p), validate=True)
    except ET.ParseError as exc:
        raise ConfigError(f"{p.name}: not well-formed XML ({exc}).") from exc
    except Exception as exc:  # IdsXmlValidationError, xmlschema errors, unsupported content
        name = type(exc).__name__
        detail = " ".join(str(getattr(exc, "xml_error", exc)).split())[:300]
        raise ConfigError(f"{p.name}: not a valid IDS 1.0 file ({name}: {detail}).") from exc


def _safe_xml_text(raw: bytes, label: str) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:4096]:
        raise ConfigError(f"{label}: IDS files must be UTF-8 encoded XML (UTF-16 refused).")
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ConfigError(f"{label}: the IDS file contains a DTD or entity declaration (refused).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ConfigError(f"{label}: IDS files must be UTF-8 encoded.") from exc
    if not text.lstrip().startswith("<"):
        raise ConfigError(f"{label}: not an XML file.")
    return text


def check_ids(
    model: str | os.PathLike[str] | LoadedModel,
    ids_file: str | os.PathLike[str],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allow_untested_schema: bool = False,
    failure_severity: str = "error",
) -> IdsResult:
    """Check ``model`` against the IDS file. Each failed requirement of an entity becomes a :class:`Finding`."""
    spec_doc = read_ids(ids_file)
    loaded = (
        model
        if isinstance(model, LoadedModel)
        else load_model(
            Path(model),
            max_bytes=max_bytes,
            allow_untested_schema=allow_untested_schema,
            check_references=False,
        )
    )
    import ifctester

    spec_doc.validate(loaded.ifc)
    ids_name = Path(ids_file).name
    specs: list[IdsSpecification] = []
    findings: list[Finding] = []
    for n, spec in enumerate(spec_doc.specifications, 1):
        cardinality = _cardinality(spec)
        applies = bool(spec.is_ifc_version)
        applicable = len(spec.applicable_entities)
        reqs = []
        for req in spec.requirements:
            failures = list(req.failures)
            reqs.append(
                IdsRequirement(
                    facet=type(req).__name__,
                    description=_describe(req, spec),
                    cardinality=cardinality,
                    applicable=applicable,
                    passed=applicable - len(failures),
                    failed=len(failures),
                    status=bool(req.status),
                )
            )
            for failure in failures[:MAX_FAILURES_PER_REQUIREMENT]:
                el = failure["element"]
                findings.append(
                    Finding(
                        rule_id=f"IDS-{n:02d}",
                        severity=failure_severity,
                        element_id=_s(getattr(el, "GlobalId", None)) or f"#{el.id()}",
                        ifc_class=el.is_a(),
                        element_name=_s(getattr(el, "Name", None)),
                        description=f"{spec.name}: {_describe(req, spec)} - {failure['reason']}",
                        source_property=type(req).__name__,
                        recommendation=_s(spec.instructions)
                        or "Add or correct the information required by the IDS specification.",
                        category="ids",
                        source_file=loaded.path.name,
                        step_id=el.id(),
                        rule_title=spec.name,
                    )
                )
        failed_entities = len(spec.failed_entities)
        status = bool(spec.status) if spec.status is not None else True
        if cardinality == "required" and applies and applicable == 0:
            findings.append(
                Finding(
                    rule_id=f"IDS-{n:02d}",
                    severity=failure_severity,
                    element_id=None,
                    ifc_class=None,
                    element_name=None,
                    description=f"{spec.name}: required specification, but no element in the model is applicable "
                    f"({'; '.join(a for a in _applicability(spec))}).",
                    source_property="applicability",
                    recommendation="Add the required elements or check the IDS applicability.",
                    category="ids",
                    source_file=loaded.path.name,
                    rule_title=spec.name,
                )
            )
        if cardinality == "prohibited" and applies and applicable:
            for el in spec.applicable_entities[:MAX_FAILURES_PER_REQUIREMENT]:
                findings.append(
                    Finding(
                        rule_id=f"IDS-{n:02d}",
                        severity=failure_severity,
                        element_id=_s(getattr(el, "GlobalId", None)) or f"#{el.id()}",
                        ifc_class=el.is_a(),
                        element_name=_s(getattr(el, "Name", None)),
                        description=f"{spec.name}: prohibited by the IDS ({'; '.join(_applicability(spec))}).",
                        source_property="applicability",
                        recommendation=_s(spec.instructions)
                        or "Remove the element or correct its information.",
                        category="ids",
                        source_file=loaded.path.name,
                        step_id=el.id(),
                        rule_title=spec.name,
                    )
                )
        specs.append(
            IdsSpecification(
                name=str(spec.name),
                description=_s(spec.description),
                identifier=_s(getattr(spec, "identifier", None)),
                ifc_versions=list(spec.ifcVersion)
                if isinstance(spec.ifcVersion, (list, tuple))
                else [str(spec.ifcVersion)],
                applies_to_schema=applies,
                cardinality=cardinality,
                applicability=_applicability(spec),
                applicable=applicable,
                passed=applicable - failed_entities,
                failed=failed_entities,
                status=status if applies else True,
                requirements=reqs,
            )
        )
    return IdsResult(
        file_name=loaded.path.name,
        ids_file=ids_name,
        ids_info={
            k: v
            for k, v in spec_doc.info.items()
            if k in ("title", "version", "description", "purpose", "milestone", "date")
        },
        specifications=specs,
        findings=findings,
        engine=f"ifctester {getattr(ifctester, '__version__', '') or _version('ifctester')}".strip(),
    )


def _version(dist: str) -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(dist)
    except PackageNotFoundError:
        return ""


def _cardinality(spec: Any) -> str:
    lo, hi = spec.minOccurs, spec.maxOccurs
    if lo == 0 and hi == 0:
        return "prohibited"
    if isinstance(lo, int) and lo >= 1:
        return "required"
    return "optional"


def _applicability(spec: Any) -> list[str]:
    out = []
    for facet in spec.applicability:
        try:
            out.append(str(facet.to_string("applicability")))
        except Exception:
            out.append(type(facet).__name__)
    return out


def _describe(req: Any, spec: Any) -> str:
    try:
        return str(req.to_string("requirement", spec, req))
    except Exception:
        return type(req).__name__


def _s(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None
