"""Relationship and reference integrity checks on an opened IFC model.

Three kinds of problems are reported as :class:`~bimora.ifc.model.IntegrityIssue`:

``broken-relationship``
    An ``IfcRelationship`` whose mandatory relating object is missing or whose related set is empty.
``invalid-reference``
    An attribute of a relationship that points to an entity of a type the IFC schema does not allow there (for
    example ``IfcRelContainedInSpatialStructure.RelatingStructure`` pointing to an ``IfcProject``). IfcOpenShell
    accepts such files; the check compares each value with the attribute's declared entity type.
``unresolved-reference``
    A ``#id`` in the STEP text that no entity instance defines. IfcOpenShell silently drops these references while
    parsing, so they are detected with a scan of the raw text (string literals are skipped).

These are structural checks of the file's data. They do not judge whether a relationship is meaningful.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from bimora.ifc.model import IntegrityIssue

#: Stop reporting after this many issues of one kind (the counts in the summary remain exact).
MAX_ISSUES_PER_KIND = 1000

_STRING = re.compile(rb"'(?:[^']|'')*'")
_DEFINED = re.compile(rb"^[ \t]*#(\d+)[ \t]*=", re.MULTILINE)
_ENTITY = re.compile(rb"^[ \t]*#(\d+)[ \t]*=[ \t]*([A-Za-z0-9_]+)", re.MULTILINE)
_REF = re.compile(rb"#(\d+)")


def relationship_issues(ifc: Any) -> list[IntegrityIssue]:
    """Broken relationships and invalid references among ``IfcRelationship`` instances."""
    out: list[IntegrityIssue] = []
    counts = {"broken-relationship": 0, "invalid-reference": 0}
    layout: dict[str, list[tuple[str, str, bool, bool]]] = {}
    import ifcopenshell.ifcopenshell_wrapper as wrapper

    schema = wrapper.schema_by_name(ifc.schema_identifier)
    for rel in ifc.by_type("IfcRelationship"):
        cls = rel.is_a()
        if cls not in layout:
            layout[cls] = _layout(rel)
        for issue in _check_relationship(rel, layout[cls], schema):
            counts[issue.kind] += 1
            if counts[issue.kind] <= MAX_ISSUES_PER_KIND:
                out.append(issue)
    return out


def _layout(rel: Any) -> list[tuple[str, str, bool, bool]]:
    """(attribute, expected entity / select type, optional, aggregate) for each entity-valued attribute."""
    out = []
    for attr in rel.declaration.as_entity().all_attributes():
        name = attr.name()
        if name in ("GlobalId", "OwnerHistory", "Name", "Description"):
            continue
        expected = _entity_type_name(attr.type_of_attribute())
        if expected is not None:
            out.append((name, expected, bool(attr.optional()), _is_aggregate(attr.type_of_attribute())))
    return out


def _check_relationship(
    rel: Any, layout: list[tuple[str, str, bool, bool]], schema: Any
) -> Iterator[IntegrityIssue]:
    for name, expected, optional, aggregate in layout:
        value = getattr(rel, name, None)
        is_aggregate = aggregate or isinstance(value, tuple)
        if value is None or (is_aggregate and len(value) == 0):
            if not optional:
                yield IntegrityIssue(
                    kind="broken-relationship",
                    step_id=rel.id(),
                    ifc_class=rel.is_a(),
                    global_id=_gid(rel),
                    attribute=name,
                    detail=f"{rel.is_a()}.{name} is {'empty' if is_aggregate else 'missing'}.",
                    related=_related(rel),
                )
            continue
        items = value if isinstance(value, tuple) else (value,)
        for item in items:
            if item is None:
                continue
            if not hasattr(item, "is_a"):
                continue
            if not _is_compatible(item, expected, schema):
                yield IntegrityIssue(
                    kind="invalid-reference",
                    step_id=rel.id(),
                    ifc_class=rel.is_a(),
                    global_id=_gid(rel),
                    attribute=name,
                    detail=f"{rel.is_a()}.{name} refers to {item.is_a()} #{item.id()}; the schema expects "
                    f"{expected}.",
                    related=[_gid(item) or f"#{item.id()}"],
                )


def _entity_type_name(t: Any) -> str | None:
    """Name of the entity / select type an attribute refers to, or None for simple values."""
    for _ in range(8):
        kind = t.as_aggregation_type() if hasattr(t, "as_aggregation_type") else None
        if kind is not None:
            t = kind.type_of_element()
            continue
        named = t.as_named_type() if hasattr(t, "as_named_type") else None
        if named is None:
            return None
        decl = named.declared_type()
        if decl.as_entity() is not None:
            return str(decl.name())
        if decl.as_select_type() is not None:
            return str(decl.name())
        return None
    return None


def _is_aggregate(t: Any) -> bool:
    return hasattr(t, "as_aggregation_type") and t.as_aggregation_type() is not None


def _is_compatible(item: Any, expected: str, schema: Any) -> bool:
    try:
        decl = schema.declaration_by_name(expected)
    except Exception:  # unknown name in this schema version: do not report
        return True
    if decl is None:
        return True
    if decl.as_entity() is not None:
        return bool(item.is_a(expected))
    select = decl.as_select_type()
    if select is not None:
        return _in_select(item, select, 0)
    return True


def _in_select(item: Any, select: Any, depth: int) -> bool:
    if depth > 8:
        return True
    for member in select.select_list():
        if member.as_entity() is not None and item.is_a(member.name()):
            return True
        nested = member.as_select_type()
        if nested is not None and _in_select(item, nested, depth + 1):
            return True
        if member.as_type_declaration() is not None:  # defined types inside selects (values, not entities)
            continue
    return False


def _related(rel: Any) -> list[str]:
    out: list[str] = []
    for name in ("RelatedObjects", "RelatedElements", "RelatedBuildingElement", "RelatedOpeningElement"):
        value = getattr(rel, name, None) if _has_attr(rel, name) else None
        items = value if isinstance(value, tuple) else (value,) if value is not None else ()
        out += [_gid(i) or f"#{i.id()}" for i in items if i is not None and hasattr(i, "id")]
    return out[:20]


def _has_attr(e: Any, name: str) -> bool:
    try:
        return bool(e.declaration.as_entity().attribute_index(name) >= 0)
    except Exception:
        return False


def _gid(e: Any) -> str | None:
    try:
        value = e.GlobalId
    except AttributeError:
        return None
    return str(value) if value else None


def unresolved_references(data: bytes) -> list[IntegrityIssue]:
    """``#id`` references in the STEP text that no instance defines (string literals are ignored)."""
    start = data.find(b"DATA;")
    body = data[start:] if start >= 0 else data
    body = _STRING.sub(b"''", body)
    defined = {int(m) for m in _DEFINED.findall(body)}
    out: list[IntegrityIssue] = []
    seen: set[tuple[int, int]] = set()
    total = 0
    for m in _ENTITY.finditer(body):
        line_end = body.find(b";", m.end())
        segment = body[m.end() : line_end if line_end >= 0 else len(body)]
        for ref in _REF.findall(segment):
            rid = int(ref)
            if rid in defined:
                continue
            owner = int(m.group(1))
            if (owner, rid) in seen:
                continue
            seen.add((owner, rid))
            total += 1
            if total <= MAX_ISSUES_PER_KIND:
                out.append(
                    IntegrityIssue(
                        kind="unresolved-reference",
                        step_id=owner,
                        ifc_class=m.group(2).decode("ascii", "replace").upper(),
                        global_id=None,
                        attribute=None,
                        detail=f"#{owner} refers to #{rid}, which is not defined in the file.",
                        related=[f"#{rid}"],
                    )
                )
    return out
