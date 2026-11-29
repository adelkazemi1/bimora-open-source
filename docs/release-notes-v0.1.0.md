# BIMORA Open Source v0.1.0 — release notes (draft, unpublished)

First release of an open-source Python toolkit for IFC metadata, architectural data validation, spatial
summaries, data exchange and revision comparison. **Alpha:** the API may change before v1.0.0.

## Highlights
- `bimora` command-line tool (inspect, validate, spaces, properties, export, compare, report, ids, bcf, manifest,
  convert, rules) and a typed Python API.
- IFC2X3 and IFC4 (STEP) extraction: spatial hierarchy, spaces, elements, GlobalIds, property sets and declared
  quantities (including values inherited from types), units, materials, classifications.
- 12 configurable data-quality rules with structured findings and recommendations (JSON / TOML configuration).
- Room inventory and area totals from declared quantities; exact metric / imperial conversion.
- JSON export with a published JSON Schema, CSV export (formula-injection safe), field mapping, GlobalId ↔ UUID
  mapping, asset manifests, read-only BCF 2.1 / 3.0 reader.
- Revision comparison by GlobalId.
- `--redact-header` removes author and organisation names taken from IFC headers.
- Example models (fictional, generated, reproducible) and example scripts: room schedule, requirements check,
  revision change report.

## Verification
- Test suite run locally (Windows 11, Python 3.12.10, IfcOpenShell 0.9.0.post1) and on GitHub Actions for the
  release-candidate commit: Linux, Windows and macOS × Python 3.11, 3.12, 3.13 — all passing; lint, strict type
  checking, dependency audit, secret scanning and package build passing. Exact test counts and coverage are listed
  in the pull request for the release commit.

## Known limitations
- Verified with IfcOpenShell-generated example files; exports from commercial authoring tools are not yet verified.
- No geometry processing; quantities are declared values only.
- IFC-ZIP, ifcXML and IFC4X3 are not supported by default (IFC4X3 can be opened with `--allow-untested-schema`).
- Validation is a data-quality check, not building-code compliance or professional verification.
- Comparison is metadata-only, not clash detection, and depends on stable GlobalIds.
- Models are processed in memory (default size limit 256 MB).

## Install

```bash
python -m pip install bimora-open-source
```

(Available once published to PyPI; until then install from the repository — see README.)
