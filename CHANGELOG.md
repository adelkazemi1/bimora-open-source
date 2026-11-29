# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] — not yet released

First release of the toolkit (alpha).

### Added
- Safe IFC loading: size limit, content-based format detection (STEP only; IFC-ZIP and ifcXML refused),
  schema detection, verified schemas IFC2X3 and IFC4, opt-in for untested schemas.
- Extraction of project metadata, header, units, spatial hierarchy, storeys, spaces, elements, GlobalIds,
  property sets (with type inheritance), declared quantities with units, materials and classifications.
- Validation engine with 12 configurable rules (BIM001–BIM012), JSON / TOML configuration, severity filtering.
- Spatial utilities: hierarchy, floors, room inventory, space categories, grouping, statistics, area totals,
  containment relationships, exact metric / imperial conversion.
- Interoperability: JSON export with JSON Schema, CSV exports with CSV-injection protection, field mapping,
  property / value / unit normalisation, GlobalId ↔ UUID mapping, asset manifests, read-only BCF 2.1 / 3.0 reader.
- Revision comparison by GlobalId.
- `bimora` CLI (inspect, validate, spaces, properties, export, compare, report, ids, bcf, manifest, convert, rules).
- Typed Python API, deterministic example models and generator, pytest suite, GitHub Actions workflows.
- `--redact-header` option (CLI) and `read_model(redact_header=True)` to remove author / organisation names
  taken from IFC headers.
- Example scripts: room schedule, information-requirements check, revision change report.
- Manual, approval-gated release workflow (Trusted Publishing to TestPyPI / PyPI) and release guide.

### Fixed (during release-candidate audit)
- Documentation wrongly stated that quantities defined on element types are not read; they are (occurrence values
  take precedence).
- README links are absolute so they work on PyPI.
- `examples/pavilion-ifc2x3-imperial.ifc` was not fully IFC2X3 schema-valid (10 errors from `ifcopenshell.validate`:
  missing representation context, classification source / edition, a classification associated with the project,
  interior / exterior flag of spaces, owner history of two relationships). The generator now writes a schema-valid
  file, and a test checks every example with the validator.
