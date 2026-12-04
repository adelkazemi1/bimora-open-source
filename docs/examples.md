# Example datasets

The `examples/` folder contains four IFC files describing a small **fictional** two-storey pavilion, written for
this project with `scripts/generate_examples.py`. No client model, proprietary design or third-party file is
included. See [examples/README.md](https://github.com/adelkazemi1/bimora-open-source/blob/main/examples/README.md) for the full description.

| File | What it is for |
| --- | --- |
| `pavilion-ifc4.ifc` | complete IFC4 reference (metric) — no findings with the default rules |
| `pavilion-ifc2x3-imperial.ifc` | the same building in IFC2X3 with feet / ft² / ft³ |
| `pavilion-ifc4-revision-b.ifc` | a second revision for `bimora compare` |
| `pavilion-ifc4-incomplete.ifc` | intentionally incomplete — triggers every validation rule family except BIM001 |
| `pavilion-ifc4x3.ifc` | the pavilion in IFC4X3 (ADD2) |
| `footbridge-ifc4x3.ifc` | fictional IFC4X3 footbridge — an infrastructure facility without a building |
| `pavilion-ifc4.ifczip` | the IFC4 pavilion packed as IFC-ZIP |
| `pavilion-issues-bcf21.bcf` | two fictional BCF 2.1 issues referencing pavilion elements (`bimora bcf`) |

## Example scripts

```bash
python examples/scripts/room_schedule.py examples/pavilion-ifc4.ifc rooms.csv --unit ft2
python examples/scripts/check_requirements.py examples/pavilion-ifc4-incomplete.ifc --config examples/validation-config.toml
python examples/scripts/revision_report.py examples/pavilion-ifc4.ifc examples/pavilion-ifc4-revision-b.ifc changes.md
```

Regenerate them with `python scripts/generate_examples.py`. GlobalIds, timestamps, header fields and the order
of unordered (SET) attributes are fixed, so the output is byte-identical on every run; the test suite enforces it.

The files contain no geometry. They are suitable for metadata, validation and comparison tests only; they do
not represent real-world export quality from authoring tools.
