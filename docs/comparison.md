# Model comparison

Module: `bimora.interoperability.compare` · CLI: `bimora compare` · API: `compare_models()`.

```bash
bimora compare revision-a.ifc revision-b.ifc
bimora compare revision-a.ifc revision-b.ifc --json --output diff.json
bimora compare revision-a.ifc revision-b.ifc --fail-on-changes     # exit 1 when anything changed
```

Elements and spaces are matched by **IFC GlobalId**. The result lists:

| Category | Meaning |
| --- | --- |
| added / removed | GlobalIds present in only one revision |
| `identity:*` | IFC class, Name, LongName, ObjectType, predefined type, type name or Tag changed |
| `spatial:storey` | storey or container changed |
| `classification` | classification references changed (system, code, name) |
| `material` | assigned materials changed |
| `property:Pset.Prop` | property value added, removed or changed |
| `quantity:Qto.Name` | declared quantity changed (compared in SI units, relative tolerance 1e-6 by default) |
| `type:assignment` | the element was assigned to a different type object with the same name |
| `relationship:aggregate` | the element became part of a different assembly (`IfcRelAggregates`) |
| `relationship:host` | a door / window fills an opening in a different element |

Since v0.3.0 each change also has a **change type** (`name`, `identity`, `type`, `classification`, `material`,
`property`, `quantity`, `spatial`, `relationship`), and the result has `changes_by_type`, for example
`{"name": 1, "classification": 2, "property": 1, "quantity": 1, "spatial": 1}` for the pavilion revisions.

## Tolerances and units

```bash
bimora compare revision-a.ifc revision-b.ifc --quantity-tolerance NetFloorArea=0.01 --quantity-tolerance Length=0.005
bimora compare revision-a.ifc revision-b.ifc --rel-tol 1e-4 --abs-tol 1e-6
```

Quantities are normalised to SI units before comparison, so a revision exported in feet compares correctly with one
in millimetres (`pavilion-ifc4.ifc` against `pavilion-ifc2x3-imperial.ifc` gives no quantity changes at a relative
tolerance of 1e-4). `--quantity-tolerance NAME=VALUE` sets an absolute tolerance in SI units (m, m², m³, kg, s) for
one quantity. Property values carry no unit of their own in IFC; they are compared as stored, and a warning is
shown when the two revisions use different measurement systems.

## Confirmed and uncertain matches

* **Confirmed**: same GlobalId and same IFC class (renames between schemas such as `IfcWallStandardCase` → `IfcWall`
  count as the same class). These are reported as added / removed / changed.
* **Uncertain**: same GlobalId but a different class, and — with `--fallback-matching` — elements without a
  GlobalId match that have the same class, name and storey and are unique on both sides. They are listed
  separately (`uncertain`, with `match_reason`) and never counted as confirmed changes.

```bash
bimora compare revision-a.ifc revision-b.ifc --fallback-matching --json
```

```python
from bimora import CompareOptions, compare_models

result = compare_models(
    "examples/pavilion-ifc4.ifc",
    "examples/pavilion-ifc4-revision-b.ifc",
    CompareOptions(quantity_tolerances={"NetFloorArea": 0.01}, fallback_matching=True),
)
print(result.summary, result.changes_by_type, len(result.uncertain))
```

## Limitations

- **Metadata only.** Geometry is not compared; this is not clash detection or geometric change detection.
- **Stable identifiers required.** If an authoring tool regenerates GlobalIds between exports, changed elements
  appear as removed + added unless fallback matching is used (whose matches are uncertain). A warning is shown when
  fewer than half of the elements can be matched.
- Duplicate GlobalIds within one revision: only the first occurrence is compared (with a warning).
- Comparing different schemas (for example IFC2X3 → IFC4) works but class names can differ between schemas.
