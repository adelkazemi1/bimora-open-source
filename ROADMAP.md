# Roadmap

v0.1.0, v0.2.0 and v0.3.0 are implemented on development branches and not yet released. Everything from v0.4.0 on
is **planned**, not built. Priorities will follow real user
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

## v0.3.0 — BIM Quality Assurance (implemented, not released)
Advanced validation (BIM013–BIM025, critical severity, relationship / reference integrity, optional schema check),
validation profiles, IDS 1.0 through ifctester, information completeness, comparison tolerances and uncertain
matches, federated model analysis, geometry diagnostics, BCF issue export and HTML / Markdown / CSV reports.

Still open from earlier plans:

| Item | Done when |
| --- | --- |
| Real-world export testing (Revit, Archicad, Tekla, …) with files whose redistribution is permitted | documented results per authoring tool and source / licence per file |
| BCF export validated against the official buildingSMART XSD | XSD validation in the test suite |
| Benchmarks on large public models (hundreds of MB) | results with model provenance and licence documented |

## v0.4.0 — Developer Ecosystem (planned)
| Item | Done when |
| --- | --- |
| Plugin architecture for third-party rules, exporters and report sections (entry points) | an external package adds a rule without changes to the toolkit |
| Integration adapters (for example a JSON side-car keyed by GlobalId for visualisation tools) | documented format, round-trip tests |
| Extensible rule definitions in data (rule packs) | a rule pack loads from a profile; tests |
| Developer examples and an optional local application interface | examples run in CI |

## v0.5.0 — Advanced Spatial Intelligence (planned)
| Item | Done when |
| --- | --- |
| Spatial graph: rooms, doors and connections (`IfcRelSpaceBoundary`, door placement) | room connectivity on example models matches a hand-made reference |
| Richer model relationships (systems, zones, assemblies) | extraction and comparison tests |
| Additional interoperability utilities requested by users | an issue with a concrete use case, tests |

## v0.6.0 — BIM Automation (planned)
| Item | Done when |
| --- | --- |
| Automated quality gates with stored baselines (fail only on new findings) | baseline file format, CI example |
| Batch processing of folders and delivery packages | progress, limits and a combined report |
| Reusable delivery workflows (profile + IDS + report + BCF) | a documented workflow file runs in CI |

## v1.0.0 — Stable public release
Stable API with a deprecation policy, mature documentation, verified compatibility with documented real-world
files, reliable governance and sustainable maintenance.

## Later — integrations (exploratory, no commitment)
- **Architectural visualization workflows:** export of element metadata keyed by GlobalId for visualization tools
  (for example glTF extras or a JSON side-car that render engines can read), so materials, rooms and statuses can
  be shown in viewers. Geometry conversion itself stays with dedicated tools (IfcOpenShell / IfcConvert).
- **Building-intelligence workflows:** a stable, documented data model (`bimora-os.model`) and report format that
  downstream analytics or AI tools can consume, with provenance and units preserved.

## Maintenance notes
- Material for MkDocs (documentation theme) announces end of life on 2027-05-05; plan a migration to its
  successor or another static-site generator before then.
- Track IfcOpenShell releases; the toolkit currently tests against 0.9.x.
