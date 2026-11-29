# Release notes v0.3.0 (proposed)

!!! note "Not released"
    These are proposed notes for a future release. v0.3.0 builds on v0.2.0, which builds on v0.1.0; none of them is
    released or published yet.

**BIMORA Open Source 0.3.0 — BIM quality assurance and model intelligence.**

## Highlights

* **Quality-assurance profiles.** 13 new rules (orphaned elements, storey assignment, invalid containment, property
  types, quantity values, units, space information, naming, broken relationships, invalid references, asset
  identifiers, documents, schema conformance), a `critical` severity, and nine built-in, configurable profiles that
  organisations can extend in JSON, TOML or YAML.
* **IDS 1.0** checks through IfcOpenShell's ifctester (optional `[ids]` extra), with five example IDS files.
* **Information completeness** with a transparent ratio formula and the list of missing information behind every
  score.
* **Federated analysis** of architecture, structure and MEP models: cross-model identifiers, storeys, units and
  coordinate metadata — with source attribution and without modifying any file.
* **Better revision comparison**: tolerances, unit-normalised quantities, relationship and type changes, uncertain
  matches.
* **Geometry diagnostics**, **BCF 2.1 / 3.0 issue export** and **HTML / Markdown / CSV reports**.

## Compatibility

`bimora validate` without a profile runs the same 12 rules with the same findings as before. Additive changes:
`critical` in severity counts, four new finding fields, `profile` and `by_category` in validation JSON, rule catalog
fields, YAML accepted for configuration. See the [Python API](python-api.md#compatibility-with-v010-v020).

## Verified

* 355 automated tests pass locally (Windows 11, Python 3.12.10, IfcOpenShell 0.9.0.post1, ifctester 0.9.0), coverage
  93 % (statements and branches); ruff and mypy --strict pass; the strict documentation build passes.
* CI on Linux, Windows and macOS with Python 3.11–3.13: recorded in the pull request once the branch is pushed.
* Every committed example IFC file except the intentionally broken ones passes IfcOpenShell's schema validator.
* BCF exports are read back by the toolkit and by IfcOpenShell's independent `bcf-client`.

## Known limitations

* Only IfcOpenShell-generated, fictional models were tested; exports from Revit, Archicad and other authoring tools
  have not been tested.
* IDS: IDS 1.0 only, through ifctester; no buildingSMART certification.
* BCF export is not validated against the official buildingSMART XSD; viewpoints hold a selection only (no camera,
  no snapshot).
* Geometry diagnostics are not clash detection or alignment verification; the time budget is checked between
  elements.
* Coordinate checks compare declared metadata only.
* No PDF output (print the HTML report to PDF in a browser).
* Benchmarks cover synthetic models up to 10 000 elements on one Windows machine.
* Validation, profiles, IDS and completeness are data-quality checks against configurable requirements — not
  building-code compliance, engineering approval or professional verification.
