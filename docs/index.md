# BIMORA Open Source

An open-source Python toolkit that reads IFC building models and turns them into checkable, usable data.

!!! note "Status"
    v0.1.0 is the first release (alpha). The API may change before v1.0.0.

## What you can do with it

| Task | Command |
| --- | --- |
| See what a model contains | `bimora inspect model.ifc` |
| Check information quality (names, units, properties, quantities, classifications, materials) | `bimora validate model.ifc` |
| List rooms and declared areas | `bimora spaces model.ifc` |
| Export to JSON or CSV | `bimora export model.ifc --format json` |
| See what changed between two revisions | `bimora compare a.ifc b.ifc` |
| Produce one combined report | `bimora report model.ifc --output report.json` |

Everything is also available from Python — see the [Python API](python-api.md).

!!! warning "What it is not"
    Validation is an automated data-quality check — **not** building-code compliance checking, engineering approval
    or professional design verification. Revision comparison is metadata only — **not** clash detection.

## Supported formats

IFC2X3, IFC4 and IFC4X3 (ADD2) in STEP encoding (`.ifc`) or as IFC-ZIP (`.ifczip`), tested with files generated
by IfcOpenShell; IFC4X3 infrastructure facilities (bridges, roads, …) are part of the hierarchy. BCF 2.1 / 3.0
metadata (read-only). ifcXML is not supported.
Native Revit, Archicad or Navisworks files are not supported — export IFC from those tools.

## Next steps

- [Getting started](getting-started.md) — install and run your first commands.
- [Example datasets](examples.md) — the fictional pavilion models used throughout the docs.
- [Your first contribution](first-contribution.md) — help improve the toolkit.
