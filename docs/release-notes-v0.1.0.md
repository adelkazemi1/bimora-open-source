# BIMORA Open Source v0.1.0 — release notes (draft, unpublished)

First release of an open-source Python toolkit for IFC metadata, architectural data validation, spatial
summaries, data exchange and revision comparison. Alpha: the API may change before v1.0.0.

## Highlights
- `bimora` command-line tool with 12 commands and a typed Python API.
- IFC2X3 and IFC4 (STEP) metadata extraction: hierarchy, spaces, elements, GlobalIds, property sets,
  declared quantities with units, materials, classifications.
- 12 configurable validation rules with structured findings and recommendations.
- Room inventory and area totals from declared quantities; exact metric / imperial conversion.
- JSON export with JSON Schema, CSV export, field mapping, identifier mapping, asset manifests, BCF metadata.
- Revision comparison by GlobalId.

## Verified
- Test suite: see the approval package for the exact counts and coverage of this build.
- Tested locally on Windows 11 with Python 3.12.10 and IfcOpenShell 0.9.0.post1.
- GitHub Actions workflows are included but have **not run yet**.

## Known limitations
- Verified only with IfcOpenShell-generated example files; authoring-tool exports are untested.
- No geometry processing; quantities are declared values only. Type-level quantities are not read.
- IFC-ZIP, ifcXML and IFC4X3 are not supported by default.
- Validation is a data-quality check, not code compliance or professional verification.
- Comparison is metadata-only, not clash detection, and depends on stable GlobalIds.

## Install
See README → Installation. Not published on PyPI.
