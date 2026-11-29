# Roadmap

Only v0.1.0 is implemented. Everything below it is **planned**, not built, and may change with community
feedback. Dates are not committed.

## v0.1.0 — Foundation (this release)
- IFC metadata processing (IFC2X3, IFC4)
- Architectural data validation (12 configurable rules)
- Spatial utilities and unit conversion
- JSON and CSV export, field mapping, identifier mapping, asset manifests, BCF metadata reader
- Basic revision comparison by GlobalId
- CLI and Python API
- Automated tests and documentation

## v0.2.0 — Advanced interoperability (planned)
- Expanded IFC compatibility: IFC4X3, IFC-ZIP, tests with exports from common authoring tools (with files whose
  redistribution is permitted)
- Advanced property mapping (mapping templates, value lists)
- BCF utilities beyond reading metadata
- More configurable validation rules
- Additional export formats

## v0.3.0 — BIM quality assurance (planned)
- Advanced model quality checks
- Configurable information requirements (for example IDS-style requirements)
- Improved revision comparison (matching when GlobalIds change)
- Larger model support and performance optimisation

## v0.4.0 — Developer ecosystem (planned)
- Plugin architecture for rules and exporters
- Integration examples
- Expanded Python API
- Community-requested utilities

## v1.0.0 — Stable toolkit (planned)
- Stable public API with deprecation policy
- Comprehensive documentation
- Verified interoperability with documented test files
- Mature testing infrastructure
- Sustainable maintenance and contribution workflows
