# Automated BIM delivery pipelines

Every command returns a meaningful exit code and can write machine-readable output, so models can be checked
automatically whenever a new delivery arrives.

| Exit code | Meaning |
| --- | --- |
| `0` | success, no failing findings |
| `1` | check failed: findings at or above `--fail-on` (at least `--fail-count`), completeness below `--min-score`, changes with `--fail-on-changes` |
| `2` | usage error |
| `3` | input or configuration error (missing file, unsafe or invalid model / profile / IDS) |
| `4` | output error (cannot write) |

Global options before the command: `--quiet` (no progress or "wrote …" messages) and `--progress` (progress messages
even when standard error is not a terminal).

## A quality gate

```bash
bimora --quiet quality examples/pavilion-ifc4.ifc --profile architecture --fail-on error --json -o quality.json
bimora --quiet completeness examples/pavilion-ifc4.ifc --profile architecture --min-score 90 --json -o completeness.json
bimora --quiet report examples/pavilion-ifc4.ifc --profile architecture --format html -o quality-report.html
bimora --quiet issues examples/pavilion-ifc4.ifc --profile architecture --min-severity warning -o issues.bcf
```

## GitHub Actions

A workflow in *your* repository that checks every IFC file changed in a pull request (adapt paths and profile):

```yaml
name: BIM quality gate
on:
  pull_request:
    paths: ["models/**.ifc"]
permissions:
  contents: read
jobs:
  quality:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install "bimora-open-source[ids]"
      - name: Check models
        run: |
          for f in models/*.ifc; do
            bimora --quiet quality "$f" --profile architecture --ids requirements/architecture.ids \
              --fail-on error --json -o "reports/$(basename "$f" .ifc).json"
          done
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: quality-reports
          path: reports/
```

Pin actions to commit SHAs in production workflows, as this project does in its own CI. The package is not yet
published on PyPI; until it is, install from a local checkout or a released wheel.

## Python

```python
import sys

from bimora import information_completeness, quality_check

result = quality_check("examples/pavilion-ifc4.ifc", "architecture")
score = information_completeness("examples/pavilion-ifc4.ifc", "architecture").overall.score
failed = bool(result.at_least("error")) or (score is not None and score < 90)
print("quality gate:", "failed" if failed else "passed", file=sys.stderr)
```
