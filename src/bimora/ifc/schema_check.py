"""Schema conformance check with IfcOpenShell's validator (``ifcopenshell.validate``).

Checks attribute types, mandatory attributes, aggregate sizes and inverse cardinalities against the EXPRESS schema.
EXPRESS ``WHERE`` rules and functions are not evaluated (``express_rules=False``), so a file without findings is
not thereby fully schema-valid. Optional because it visits every instance.
"""

from __future__ import annotations

import re
from typing import Any

MAX_SCHEMA_ISSUES = 1000
_INSTANCE = re.compile(r"^#(\d+)=(\w+)\(")
_GUID = re.compile(r"^#\d+=\w+\('([0-9A-Za-z_$]{22})'")


def schema_issues(ifc: Any, limit: int = MAX_SCHEMA_ISSUES) -> list[dict[str, Any]]:
    """Schema errors as plain dicts: step_id, ifc_class, global_id, attribute, message."""
    import ifcopenshell.validate

    validate: Any = ifcopenshell.validate  # untyped module

    logger = validate.json_logger()
    validate.validate(ifc, logger, express_rules=False)
    out: list[dict[str, Any]] = []
    for s in logger.statements[:limit]:
        instance = str(s.get("instance") or "")
        step = _INSTANCE.match(instance)
        guid = _GUID.match(instance)
        message = " ".join(str(s.get("message") or "").split())
        if "Value:" in message:  # the validator appends the full instance; keep the explanation only
            message = message.split("Value:", 1)[0].strip()
        attribute = s.get("attribute")
        out.append(
            {
                "step_id": int(step.group(1)) if step else None,
                "ifc_class": step.group(2) if step else None,
                "global_id": guid.group(1) if guid else None,
                "attribute": str(attribute) if attribute else None,
                "message": f"Schema: {message}" + (f" [{attribute}]" if attribute else ""),
            }
        )
    return out
