# Geometry diagnostics

`bimora geometry-check` triangulates the body geometry of each element with the IfcOpenShell geometry engine (part
of the `ifcopenshell` package; no extra install) and reports problems in the **geometry data**. It is optional and
separate from metadata validation, which stays fast and never touches geometry.

```bash
bimora geometry-check examples/geometry/geometry-diagnostics-ifc4.ifc
bimora geometry-check examples/federated/harbour-architecture-ifc4.ifc --json
bimora geometry-check examples/geometry/geometry-diagnostics-ifc4.ifc --max-elements 1000 --time-budget 60 --max-coordinate 10000 --fail-on warning
```

| Issue | Severity | Meaning |
| --- | --- | --- |
| `no-representation` | info | no shape representation at all |
| `no-body-representation` | info | representations exist but none is a 3D body (only Axis, FootPrint …) |
| `empty-representation` | warning | a body representation with no items |
| `unsupported-representation` | warning | a body representation type the engine does not process (for example `Annotation2D`) |
| `extraction-failed` | error | the geometry engine raised an error |
| `empty-geometry` | warning | processing produced no vertices or faces |
| `invalid-bounding-box` | error | non-finite coordinates or min > max |
| `large-coordinates` | warning | a vertex further from the origin than `--max-coordinate` metres (default 100 km) |
| `degenerate-geometry` | warning | bounding box with zero extent in at least one axis |

## Resource limits

| Option | Default | Effect |
| --- | --- | --- |
| `--max-elements` | 20 000 | stop after this many elements |
| `--time-budget` | 300 s | stop when the budget is used up (checked between elements: one slow element is not interrupted) |
| `--include-spaces` | off | also check `IfcSpace` geometry |

Elements left unchecked because of a limit are reported (`not_checked`, `stopped_by`); a stopped run never looks
like a clean one.

## Verified example

```text
geometry-diagnostics-ifc4.ifc: geometry diagnostics (7 checked, 3 with body geometry)
Model bounds (m): min 0 x 0 x 0  max 5e+06 x 2 x 3
Issues: no-representation 1, no-body-representation 1, empty-representation 1, unsupported-representation 1, large-coordinates 1, degenerate-geometry 1
```

!!! warning "Scope"
    These are diagnostics of the geometry data. They are not clash detection, not geometric alignment verification
    between models and not engineering verification.

```python
from bimora import geometry_diagnostics
from bimora.geometry.diagnostics import GeometryLimits

result = geometry_diagnostics("examples/geometry/geometry-diagnostics-ifc4.ifc", GeometryLimits(max_elements=500))
print(result.counts, result.bounds_m)
```
