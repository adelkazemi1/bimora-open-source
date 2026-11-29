# Federated model analysis

`bimora federate` reads several models of one project — architecture, structure, MEP, several buildings or
several revisions — and reports on them **together**. The files are only read: nothing is merged, rewritten or
modified.

```bash
bimora federate examples/federated/harbour-architecture-ifc4.ifc examples/federated/harbour-structure-ifc4.ifc examples/federated/harbour-mep-ifc4.ifc --disciplines architecture,structure,mep
bimora federate examples/federated/harbour-architecture-ifc4.ifc examples/federated/harbour-mep-ifc4.ifc --validate --json
bimora federate examples/pavilion-ifc4.ifc examples/pavilion-ifc4-revision-b.ifc --jobs 2
```

| Check | Reports |
| --- | --- |
| model inventory | schema, project, units, hierarchy and element counts, elements by class and discipline, coordinate metadata |
| `duplicate-id` | GlobalIds used in more than one model (for example an element copied between files) |
| `project` | different project names, or a shared name with different project GlobalIds |
| `schema` | models in different IFC schemas |
| `units` | different length, area or volume units |
| `buildings` | different building / facility names |
| `storeys` | storey matrix with elevations converted to metres; storeys missing from a model; elevations that differ by more than 10 mm |
| `coordinates` | map conversion, projected CRS, site reference, true north and world origin declared in some models only, or with different values |

Every finding lists the source models it concerns. `--validate` also runs the quality rules on each model
(profile `general` unless `--profile` is given); those findings carry their `source_file`.

`--disciplines` sets the discipline of each model (one value per file, in order); without it, each model's
discipline is the most common discipline of its elements. `--jobs N` reads models in parallel worker processes;
see the [benchmarks](benchmarks.md) for when that helps.

## Verified example

The fictional *Harbour Studio* set is built with deliberate differences:

```text
Findings: 0 critical, 1 error, 4 warning, 1 info
[ERROR   ] duplicate-id: GlobalId 1fAzGnbmPTIxQKEq6gjDna is used in 2 models (harbour-architecture-ifc4.ifc: IfcWindow 'Window L00-W1'; harbour-mep-ifc4.ifc: IfcSensor 'Window contact sensor').
[WARNING ] coordinates: Map conversion (IfcMapConversion) is declared in harbour-architecture-ifc4.ifc, harbour-structure-ifc4.ifc but not in harbour-mep-ifc4.ifc.
[WARNING ] coordinates: Projected CRS is declared in harbour-architecture-ifc4.ifc, harbour-structure-ifc4.ifc but not in harbour-mep-ifc4.ifc.
[WARNING ] storeys: Storey 'Level 1' has different elevations: harbour-architecture-ifc4.ifc 3.6 m, harbour-structure-ifc4.ifc 3.55 m, harbour-mep-ifc4.ifc 3.6 m (tolerance 0.01 m).
[WARNING ] units: Length units differ between models: harbour-architecture-ifc4.ifc mm, harbour-structure-ifc4.ifc mm, harbour-mep-ifc4.ifc m. Values are converted by SI scale; check that the difference is intended.
[INFO    ] project: The models share a project name but use different project GlobalIds (usual for separate discipline files).
```

!!! warning "Not geometric alignment"
    Coordinate checks compare the georeferencing **metadata as declared** in each file. They do not transform or
    compare geometry and do not verify that the models line up; that needs a geometric check in a viewer or a
    dedicated tool. Federated analysis is not clash detection.

```python
from bimora import federate_models

result = federate_models(
    [
        "examples/federated/harbour-architecture-ifc4.ifc",
        "examples/federated/harbour-structure-ifc4.ifc",
        "examples/federated/harbour-mep-ifc4.ifc",
    ],
    ["architecture", "structure", "mep"],
)
for finding in result.findings:
    print(finding.severity, finding.check, finding.models)
```
