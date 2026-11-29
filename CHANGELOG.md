# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.0] — proposed, not released

BIM quality assurance and model intelligence. Builds on 0.2.0 (also not yet released).

### Added
- **Quality rules BIM013–BIM025** (opt-in through profiles): orphaned elements, missing storey assignment,
  containment in detached spatial structures, invalid property types, invalid quantity values (zero, fractional
  counts, configured ranges), inconsistent quantity units, incomplete space information, naming (whitespace,
  placeholders, configured conventions), broken relationships, invalid references, missing asset identifiers,
  missing document references, IfcOpenShell schema conformance (`--schema-check`).
- **Severity `critical`**; findings carry `category`, `source_file`, `step_id` and `rule_title`.
- **Relationship and reference integrity** (`ModelData.integrity`): mandatory relationship attributes, entity types
  checked against the schema, and a STEP text scan for `#id` references that the parser silently drops.
- **Validation profiles** (JSON, TOML, YAML with the `[yaml]` extra) with `extends` inheritance; nine built-in
  profiles (general, architecture, structure, mep, spaces, real-estate, visualization, facility-management,
  interoperability); new configuration keys `property_types`, `quantity_ranges`, `naming_conventions`,
  `storey_required_for`, `space_requirements`, `asset_identifier_required_for`, `asset_identifier_sources`,
  `document_required_for`, `disciplines`.
- **IDS 1.0 checks** through IfcOpenShell's ifctester (optional `[ids]` extra), with safe pre-parsing checks, and
  five example IDS files.
- **Information completeness** with a documented ratio formula, results by dimension, project, building, storey,
  space, class and discipline, and the list of missing information.
- **Revision comparison**: configurable numeric tolerances (`CompareOptions`), type-assignment and relationship
  (aggregation, host) changes, change types, uncertain matches (class changed; optional fallback matching by class,
  name and storey), measurement-system warning.
- **Federated analysis** of several models: inventory, cross-model duplicate GlobalIds, project, schema, unit,
  building and storey comparison (elevations in metres), coordinate-system metadata, optional parallel loading.
- **Geometry diagnostics** (optional) with resource limits.
- **BCF export** (2.1 and 3.0) of findings, with selection-only viewpoints (no invented cameras or snapshots).
- **Reports** in HTML (self-contained, searchable, filterable, network-blocking CSP), Markdown and CSV, plus optional
  completeness, IDS, comparison, geometry and timing sections in JSON reports.
- CLI: `quality`, `completeness`, `federate`, `geometry-check`, `issues`, `profiles`; `validate --profile / --ids /
  --schema-check / --fail-count`; `compare` tolerances and `--fallback-matching`; `report --format`; global
  `--quiet` and `--progress`.
- Python API: `quality_check`, `validate_ids`, `information_completeness`, `federate_models`,
  `geometry_diagnostics`, `export_issues`, `render_report`, `list_profiles`, `load_profile`, `CompareOptions`.
- Element records: `type_id`, `aggregate_parent_id`, `host_id`, `documents`, `has_representation`,
  `representation_types`, `discipline`; model records: `coordinates`, `integrity`, `entity_count`, `schema_issues`,
  cached `index`.
- Examples: fictional federated *Harbour Studio* (architecture, structure, MEP with geometry), a geometry-diagnostics
  fixture, IDS files and organisation profiles; reproducible benchmark script and first measurements.
- CI: optional extras installed in the test matrix, a job without optional extras, CLI smoke tests of the new
  commands, IDS check on the installed wheel.

### Changed
- `ValidationResult.counts` and validation JSON include `critical`; validation JSON adds `profile` and
  `by_category`; `rule_catalog()` entries add `category` and `default_enabled`. Default rules and findings are
  unchanged.
- `bimora rules` shows categories and which rules are opt-in.

### Fixed
- `examples/pavilion-ifc2x3-imperial.ifc` was not fully IFC2X3 schema-valid (10 errors reported by
  `ifcopenshell.validate`: missing representation context, classification source / edition, a classification
  associated with the project, interior / exterior flag of spaces, owner history of two relationships). The generator
  now writes a schema-valid file; this also affects the 0.1.0 example and should be carried into that release.

## [0.2.0] — proposed, not released

### Added
- **IFC4X3 (ADD2)** as a verified schema: facilities (`IfcBuilding`, `IfcBridge`, `IfcRoad`, `IfcRailway`,
  `IfcMarineFacility`) and facility parts in the hierarchy; every spatial node has a `kind`; elements record their
  container name; statistics by container; inspection counts facilities and facility parts.
- **IFC-ZIP** input (`.ifczip` or any ZIP with exactly one `.ifc`), read in memory with entry, size and
  compression-ratio limits.
- Example models: `pavilion-ifc4x3.ifc`, `footbridge-ifc4x3.ifc` (fictional infrastructure), `pavilion-ifc4.ifczip`.

### Changed
- Validation BIM003 / BIM007 accept infrastructure models without a building; storeys must belong to an
  `IfcBuilding`.
- A file whose schema the installed IfcOpenShell cannot read reports `UnsupportedSchemaError` instead of a parse error.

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
