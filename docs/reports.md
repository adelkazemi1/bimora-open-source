# Reports

`bimora report` combines model information, validation, information completeness, IDS results, revision
comparison, geometry diagnostics and processing statistics in one document.

```bash
bimora report examples/pavilion-ifc4-incomplete.ifc --format html --profile general -o quality-report.html
bimora report examples/pavilion-ifc4.ifc --format markdown --profile architecture --compare-with examples/pavilion-ifc4-revision-b.ifc -o report.md
bimora report examples/pavilion-ifc4-incomplete.ifc --format csv --profile general -o findings.csv
bimora report examples/federated/harbour-architecture-ifc4.ifc --geometry --completeness --timings -o report.json
```

| Format | Content |
| --- | --- |
| `json` (default) | the full report document (`bimora-os.report`, format version 1) |
| `html` | one self-contained page with searchable and filterable findings |
| `markdown` | the same sections as tables, for pull requests and wikis |
| `csv` | the findings (validation and IDS), CSV-injection safe |

Sections: model information, validation profile and summary, findings by severity and category, information
completeness (always in HTML / Markdown, with `--completeness` in JSON), IDS (`--ids`), revision comparison
(`--compare-with`), geometry diagnostics (`--geometry`), processing statistics (`--timings`), source models and known
limitations. Without `--timings` a report contains no timestamps, so the same input gives the same report.

## Privacy and safety of HTML reports

* Everything is inline: no fonts, scripts, styles or images are loaded from anywhere.
* A Content-Security-Policy forbids network access (`default-src 'none'; connect-src 'none'`), so opening the report
  cannot send model information anywhere.
* Model text is HTML-escaped; the findings data is embedded as JSON with `<`, `>` and `&` escaped, so names in a
  model cannot inject markup or script.
* The page works without JavaScript (first 200 findings as a static table); with JavaScript, search and the
  severity / category filters cover all findings.

## PDF

No PDF writer is included: generating PDF would add a rendering dependency with its own licence and security
surface. The HTML report has print styles, so a browser's *Print → Save as PDF* produces a PDF locally.

## Python

```python
from bimora import build_report, render_report

report = build_report("examples/pavilion-ifc4.ifc", "architecture", completeness=True)
html = render_report(report, "html")
print(len(html), report["completeness"]["overall"]["score"])
```
