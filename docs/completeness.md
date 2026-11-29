# Information completeness

`bimora completeness` measures how much of the information *required by a profile* a model contains. It answers
"is the requested information present?" — not "is it correct?" and not "is the design good?".

```bash
bimora completeness examples/pavilion-ifc4.ifc --profile architecture
bimora completeness examples/federated/harbour-mep-ifc4.ifc --profile facility-management --json
bimora completeness examples/pavilion-ifc4.ifc --profile architecture --min-score 90
```

## Formula

Each requirement that applies to an element is one **check**, satisfied or not:

| Dimension | One check per … | Satisfied when |
| --- | --- | --- |
| `properties` | element × required property (`required_properties`) | the property exists with a non-empty value |
| `classification` | element of a class in `classification_required_for` | at least one classification reference |
| `material` | element of a class in `material_required_for` | at least one material |
| `spatial` | element and space | on a building storey (models without buildings: in any spatial container) |
| `quantities` | element × required quantity group (`required_quantities`) | one quantity of the group declared with a positive value |
| `asset_identifier` | element of a class in `asset_identifier_required_for` | a value from `asset_identifier_sources` |
| `documents` | element of a class in `document_required_for` | at least one document reference |

**score = satisfied checks ÷ applicable checks × 100**, rounded to one decimal. The overall score is the same ratio
over all checks, so every check has the same weight. A group with no applicable checks has **no score** (`n/a`),
never 100 %. There are no hidden weights or penalties.

Scores are reported by dimension, project, building, storey, space (elements contained in a space and the space
itself), IFC class and discipline. Every unsatisfied check is listed, so each score can be traced to the missing
information; `--json --checks` also lists the satisfied ones.

## Verified example

```text
pavilion-ifc4.ifc: information completeness against profile 'architecture'
Overall: 95.8% (113 of 118 required items present)

Dimension             present  required    score
properties                 35        40    87.5%
classification             20        20   100.0%
material                   16        16   100.0%
spatial                    20        20   100.0%
quantities                 22        22   100.0%
asset_identifier            0         0      n/a
documents                   0         0      n/a
```

The five missing items are one door fire rating and four slab properties (`Pset_SlabCommon.IsExternal` /
`LoadBearing`) that the `architecture` profile requires and the example model does not contain.

## Disciplines

Elements get a discipline from their class: distribution elements → `mep`; beams, columns, footings, piles,
members, plates, reinforcement → `structure`; civil and geographic elements, courses, pavements, earthworks →
`civil`; other building elements, furnishings and spaces → `architecture`; anything else → `other`. Override per
class with the profile key `disciplines`, or per model in [federated analysis](federation.md).

```python
from bimora import information_completeness

result = information_completeness("examples/pavilion-ifc4.ifc", "architecture")
print(result.overall.score)
for check in result.missing():
    print(check.ifc_class, check.global_id, check.dimension, check.requirement)
```
