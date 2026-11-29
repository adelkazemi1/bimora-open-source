# BCF issue export

`bimora issues` turns validation (and IDS) findings into BCF coordination issues that BCF-capable viewers and issue
trackers can import.

```bash
bimora issues examples/pavilion-ifc4-incomplete.ifc -o issues.bcf
bimora issues examples/pavilion-ifc4-incomplete.ifc --bcf-version 3.0 --group-by rule --min-severity error -o issues-v3.bcf
bimora issues examples/pavilion-ifc4-incomplete.ifc --date 2026-01-01T00:00:00 --author "QA pipeline" -o reproducible.bcf
```

| Topic field | Content |
| --- | --- |
| Guid | derived from rule, model, element and description (the same findings give the same topics) |
| Title | rule id, element name and finding |
| Description | explanation, suggested action, source property and element |
| Priority | `Critical`, `Error`, `Warning`, `Information` (the finding's severity) |
| TopicStatus / TopicType | `Open` / `Issue` |
| Labels | rule id, category, source model file |
| Header / Files | the source model file name and its `IfcProject` GlobalId |
| CreationDate / CreationAuthor | `--date` (default: now, UTC) / `--author` (default `bimora-open-source`) |
| Viewpoint | a component **selection** of the affected element(s) — only when the finding concerns an element with a GlobalId |

## Viewpoints: no invented views

A BCF viewpoint can hold a camera and a snapshot. The toolkit does not compute views, so it writes **neither**:
viewpoints contain only the selection of the affected elements, which BCF-capable viewers use to highlight and zoom
to them. Model-level findings (for example mixed units) have no viewpoint.

## Supported versions and verification

| | BCF 2.1 | BCF 3.0 |
| --- | --- | --- |
| Export (`bcf.version`, `markup.bcf`, `viewpoint.bcfv`; 3.0 also `extensions.xml`) | yes | yes |
| Read back with `bimora bcf` / `read_bcf` | yes | yes |
| Read with IfcOpenShell `bcf-client` 0.9.0 (independent implementation) | yes, in the test suite | yes, in the test suite |
| Validation against the official buildingSMART XSD | not done in the test suite | not done in the test suite |

`--group-by rule` creates one topic per rule and model that selects every affected element; `--max-topics` (default
5000) caps the archive and reports how many findings were not exported. Model text is cleaned of characters XML does
not allow and escaped by the XML writer.

```python
from bimora import export_issues, quality_check

result = quality_check("examples/pavilion-ifc4-incomplete.ifc")
data = export_issues(result.findings, "issues.bcf", version="3.0", group_by="rule")
print(len(data), "bytes")
```
