# CLI reference

`bimora <command> [options]` — run `bimora <command> --help` for the full option list.

Common options for commands that read an IFC file:

| Option | Meaning |
| --- | --- |
| `--max-size-mb N` | refuse files larger than N MB (default 256) |
| `--allow-untested-schema` | try schemas other than IFC2X3 / IFC4 / IFC4X3_ADD2 (results not verified) |
| `--redact-header` | replace author, organisation and authorisation from the IFC header with `(redacted)` |
| `--json` | machine-readable JSON instead of text |
| `--output PATH`, `-o` | write to a file instead of standard output (parent folders are created) |

Exit codes: `0` success · `1` check failed · `2` usage error · `3` input or configuration error · `4` output error.
Error messages go to standard error. Global options (before the command): `--quiet` / `-q` silences progress and
"wrote …" messages; `--progress` shows progress messages even when standard error is not a terminal. See
[automated pipelines](pipelines.md).

## Commands

| Command | Purpose | Notable options |
| --- | --- | --- |
| `bimora inspect FILE` | schema, project, units, hierarchy, element counts | `--json`, `--output` |
| `bimora validate FILE` | run the validation rules | `--profile NAME\|FILE`, `--config FILE`, `--ids FILE.ids`, `--schema-check`, `--min-severity info\|warning\|error\|critical`, `--fail-on SEVERITY\|never` (default `error`), `--fail-count N` |
| `bimora quality FILE` | every quality rule (profile `general` by default) | same options as `validate` |
| `bimora completeness FILE` | information completeness | `--profile`, `--config`, `--min-score N`, `--checks` |
| `bimora federate FILE FILE …` | analyse several models together | `--disciplines a,s,m`, `--jobs N`, `--validate`, `--profile`, `--fail-on` |
| `bimora geometry-check FILE` | geometry diagnostics | `--max-elements`, `--time-budget`, `--max-coordinate`, `--include-spaces`, `--fail-on` |
| `bimora issues FILE -o OUT.bcf` | findings as BCF issues | `--bcf-version 2.1\|3.0`, `--profile`, `--ids`, `--min-severity`, `--group-by finding\|rule`, `--author`, `--date`, `--max-topics` |
| `bimora profiles` | list built-in profiles | `--json` |
| `bimora spaces FILE` | room inventory and area totals | `--area-unit m2\|ft2`, `--csv` |
| `bimora properties FILE` | property values | `--ifc-class IfcWall`, `--pset Pset_WallCommon`, `--csv` |
| `bimora export FILE --format json\|csv` | JSON document or three CSV files | `--output` (JSON file / CSV folder), `--mapping FILE` (one mapped CSV) |
| `bimora compare BEFORE AFTER` | revision comparison by GlobalId | `--fail-on-changes`, `--rel-tol`, `--abs-tol`, `--quantity-tolerance NAME=VALUE`, `--fallback-matching` |
| `bimora report FILE` | combined report | `--format json\|html\|markdown\|csv`, `--profile`, `--config`, `--ids`, `--compare-with`, `--geometry`, `--completeness`, `--schema-check`, `--timings`, `--area-unit`, `--min-severity`, `--output` |
| `bimora ids FILE` | GlobalId / UUID / STEP id map | `--csv` |
| `bimora bcf FILE` | BCF 2.1 / 3.0 topic metadata | `--no-people` |
| `bimora manifest create ROOT` | hash the files under ROOT into a manifest | `--output` |
| `bimora manifest check MANIFEST` | verify a manifest | `--root DIR`, `--model FILE` (exit 1 on problems) |
| `bimora convert VALUE FROM TO` | metric / imperial conversion | — |
| `bimora rules` | list validation rules with category and default severity | `--json` |

## Examples

```bash
bimora inspect examples/pavilion-ifc4.ifc --json
bimora validate examples/pavilion-ifc4-incomplete.ifc --min-severity error --fail-on never
bimora validate examples/pavilion-ifc4.ifc --config examples/validation-config.toml
bimora spaces examples/pavilion-ifc2x3-imperial.ifc --csv --output rooms.csv
bimora properties examples/pavilion-ifc4.ifc --pset Pset_WallCommon --csv
bimora export examples/pavilion-ifc4.ifc --format csv --mapping examples/mapping.json --output mapped.csv
bimora compare examples/pavilion-ifc4.ifc examples/pavilion-ifc4-revision-b.ifc --json --output diff.json
bimora report examples/pavilion-ifc4-incomplete.ifc --area-unit ft2 --output report.json
bimora ids examples/pavilion-ifc4.ifc --csv --output ids.csv
bimora convert 1 acre m2
bimora rules
```

## Quality-assurance examples (v0.3.0)

```bash
bimora quality examples/pavilion-ifc4-incomplete.ifc --fail-on never
bimora validate examples/pavilion-ifc4.ifc --profile architecture --ids examples/ids/architectural-model.ids
bimora completeness examples/pavilion-ifc4.ifc --profile architecture
bimora compare examples/pavilion-ifc4.ifc examples/pavilion-ifc4-revision-b.ifc --quantity-tolerance NetFloorArea=0.01
bimora federate examples/federated/harbour-architecture-ifc4.ifc examples/federated/harbour-structure-ifc4.ifc examples/federated/harbour-mep-ifc4.ifc
bimora geometry-check examples/geometry/geometry-diagnostics-ifc4.ifc
bimora report examples/pavilion-ifc4-incomplete.ifc --format html --profile general -o report.html
bimora issues examples/pavilion-ifc4-incomplete.ifc --format bcf -o issues.bcf
bimora profiles
```
