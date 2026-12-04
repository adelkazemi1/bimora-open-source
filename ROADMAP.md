# Roadmap

Only v0.1.0 is implemented. Everything below it is **planned**, not built. Priorities will follow real user
feedback; versions are released when they are ready, not on fixed dates. Each item lists how "done" is verified.

## v0.1.0 — Foundation (release candidate)
IFC2X3 / IFC4 metadata extraction, 12 configurable validation rules, spatial summaries and unit conversion, JSON /
CSV export, field and identifier mapping, asset manifests, BCF metadata reader, revision comparison by GlobalId,
CLI and Python API, example datasets and scripts, documentation site, CI on Linux / Windows / macOS.

## v0.2.0 — Broader IFC support
IFC4X3 (ADD2) and IFC-ZIP are implemented and tested on a development branch (not yet released).

| Item | Done when |
| --- | --- |
| **IFC4X3** (ADD2) as a verified schema: facility hierarchy (`IfcFacility`, `IfcFacilityPart`), new spatial and element classes | example models in IFC4X3, extraction / validation / comparison tests pass, schema moved to the verified list |
| **IFC-ZIP** (`.ifczip`) input with the same safety limits as BCF (in-memory, size / ratio / entry limits) | tests with valid, oversized and malicious archives |
| Real-world export testing with files whose redistribution is permitted (or kept private for local testing) | documented results per authoring tool, failures fixed or listed as known limitations |
| Configurable validation rules moved to data (rule packs) | a rule pack can be added without code changes |
| Additional export formats where users ask for them (for example XLSX via an optional extra) | requested in an issue, tested |

## v0.3.0 — Information requirements and better comparison
| Item | Done when |
| --- | --- |
| **Configurable information requirements** — read buildingSMART IDS (Information Delivery Specification) files, or an equivalent simple format, and report per requirement | IDS sample files from the buildingSMART repository (where licensing allows) pass / fail as expected |
| **Improved revision comparison** — match elements when GlobalIds change (by class + storey + name / tag / type), with a confidence and an explanation per match | synthetic revisions with regenerated GlobalIds are matched correctly; unmatched elements reported |
| Comparison of property-set completeness between revisions | tests on the pavilion revisions |
| Larger models: streaming / lower-memory extraction, progress output | benchmark on a large public model documented |

## Later — integrations (exploratory, no commitment)
- **Architectural visualization workflows:** export of element metadata keyed by GlobalId for visualization tools
  (for example glTF extras or a JSON side-car that render engines can read), so materials, rooms and statuses can
  be shown in viewers. Geometry conversion itself stays with dedicated tools (IfcOpenShell / IfcConvert).
- **Building-intelligence workflows:** a stable, documented data model (`bimora-os.model`) and report format that
  downstream analytics or AI tools can consume, with provenance and units preserved.
- Plugin interface for third-party validation rules and exporters.

## Maintenance notes
- Material for MkDocs (documentation theme) announces end of life on 2027-05-05; plan a migration to its
  successor or another static-site generator before then.
- Track IfcOpenShell releases; the toolkit currently tests against 0.9.x.

## v1.0.0 — Stable toolkit
Stable public API with a deprecation policy, verified interoperability with documented test files, mature tests
and contribution workflows.
