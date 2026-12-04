# Example datasets

All files in this folder were created for this project. They describe a small **fictional** two-storey
pavilion; they are not based on any client model or proprietary design, and they contain no geometry.

| File | Schema | Units | Purpose |
| --- | --- | --- | --- |
| `pavilion-ifc4.ifc` | IFC4 | mm, m², m³ | complete reference model (no validation findings with default rules) |
| `pavilion-ifc2x3-imperial.ifc` | IFC2X3 | ft, ft², ft³ | same building in IFC2X3 with imperial units |
| `pavilion-ifc4-revision-b.ifc` | IFC4 | mm, m², m³ | revision B: wall and window removed, door added, fire rating, classification, room name / area and window storey changed |
| `pavilion-ifc4-incomplete.ifc` | IFC4 | mixed (mm + ft²) | intentionally incomplete: missing names, duplicate GlobalId, uncontained windows, missing materials / classification / properties, an empty property value, a negative quantity, a space without area |
| `pavilion-ifc4x3.ifc` | IFC4X3 ADD2 | mm, m², m³ | the pavilion in IFC4X3 (same GlobalIds as the IFC4 file) |
| `footbridge-ifc4x3.ifc` | IFC4X3 ADD2 | m, m², m³ | fictional footbridge: `IfcBridge` with deck and substructure parts, girders, deck slab, piers, footings |
| `pavilion-ifc4.ifczip` | IFC4 (IFC-ZIP) | mm, m², m³ | `pavilion-ifc4.ifc` packed as IFC-ZIP |
| `pavilion-issues-bcf21.bcf` | BCF 2.1 | — | two fictional issues referencing elements of `pavilion-ifc4.ifc` (`bimora bcf`) |
| `validation-config.toml` | — | — | example validation configuration |
| `mapping.json` | — | — | example CSV field mapping |

Contents of the pavilion: 1 project, 1 site, 1 building, 2 storeys, 4 spaces (with `Pset_SpaceCommon` and
`Qto_SpaceBaseQuantities`), 8 walls (layered material, `Pset_WallCommon`, `Qto_WallBaseQuantities`), 2 doors
(one hosted in a wall opening), 4 windows, 2 slabs, classification references to a fictional
"BIMORA OS Example Classification".

## How they are generated

```bash
python scripts/generate_examples.py            # rewrites the IFC / IFC-ZIP files in this folder
python scripts/generate_bcf_example.py         # rewrites the BCF example
```

Example scripts in `scripts/` show complete workflows: `room_schedule.py`, `check_requirements.py`,
`revision_report.py`.

The generator uses IfcOpenShell's authoring API with fixed GlobalIds, timestamps and header values, so the
output is byte-for-byte reproducible; `tests/test_examples.py` fails if a committed file differs from the
generator output. For the IFC-ZIP file the *contents* are compared, because compressed bytes can differ between
zlib builds. License: MIT, like the rest of the repository.
