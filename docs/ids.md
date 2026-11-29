# IDS validation

The toolkit checks models against buildingSMART **Information Delivery Specification (IDS) 1.0** files.

## Engine: IfcOpenShell ifctester

BIMORA Open Source does not implement its own IDS engine. Before v0.3.0 the open-source options were evaluated; the
toolkit uses **ifctester**, IfcOpenShell's IDS implementation (LGPL-3.0-or-later), because it implements every IDS
1.0 facet and validates IDS files against the IDS 1.0 XML schema it ships with. ifctester is an *optional*
dependency and is not bundled:

```text
pip install "bimora-open-source[ids]"
```

Tested with ifctester 0.9.0. ifctester pulls in further dependencies (xmlschema, elementpath, odfpy, pystache,
bcf-client, flask, numpy); they are only installed with the `ids` extra.

| IDS 1.0 feature | Status |
| --- | --- |
| IDS file loading and XML-schema validation | supported (via ifctester) |
| Specifications, applicability, requirements | supported |
| Entity, attribute, classification, property (incl. quantity sets), material, partOf facets | supported |
| Cardinality: required / optional / prohibited specifications and requirement facets | supported |
| Restrictions: enumeration, pattern, bounds, length | supported (via ifctester) |
| `ifcVersion` filter (specifications for other schemas are reported as not applicable) | supported |
| IDS versions other than 1.0 (0.9.x drafts, later versions) | not supported |

## Safety

Before the IDS file reaches the XML parser the toolkit checks that it is at most 10 MB, UTF-8 encoded XML, and
contains no `DOCTYPE` or `ENTITY` declaration (no DTD processing, no external entities, no entity expansion). Files
that fail these checks, malformed XML and files that are not valid IDS 1.0 are refused with exit code 3.

## Usage

```bash
bimora validate examples/pavilion-ifc4.ifc --ids examples/ids/architectural-model.ids
bimora validate examples/federated/harbour-mep-ifc4.ifc --ids examples/ids/mep-model.ids --json
bimora report examples/pavilion-ifc4.ifc --ids examples/ids/architectural-model.ids --format html -o ids-report.html
bimora issues examples/federated/harbour-mep-ifc4.ifc --ids examples/ids/asset-information-delivery.ids -o ids-issues.bcf
```

Verified output (the pavilion's first-floor door has no fire rating):

```text
IDS architectural-model.ids (ifctester 0.9.0): fail
  [pass] Walls: external flag, fire rating, material, classification, storey: 8/8 applicable entities pass
  [FAIL] Doors: fire rating: 1/2 applicable entities pass
  [pass] Spaces: number, name and storey: 4/4 applicable entities pass
  [pass] No building element proxies: 0/0 applicable entities pass
[ERROR   ] IDS-02 IfcDoor 3aPGplNqjPwuONBgKCh4v$: Doors: fire rating: FireRating data shall be provided in the dataset Pset_DoorCommon - The property set does not contain the required property
```

Each failed requirement of an entity becomes a finding with rule id `IDS-nn` (the specification's position in the
file), category `ids`, the specification name and the reason given by ifctester. A *required* specification with no
applicable element and every element matched by a *prohibited* specification are findings too.

```python
from bimora import validate_ids

result = validate_ids("examples/pavilion-ifc4.ifc", "examples/ids/architectural-model.ids")
print(result.status, len(result.findings))
for spec in result.specifications:
    print(spec.name, spec.cardinality, spec.passed, "/", spec.applicable)
```

## Example IDS files

Written independently for this project (`scripts/generate_ids_examples.py`). They show how requirements can be
expressed; they are not buildingSMART publications or recommendations for real projects.

| File | Checks |
| --- | --- |
| `architectural-model.ids` | walls, doors, spaces, no proxies (prohibited) |
| `structural-model.ids` | load-bearing columns / beams, concrete or steel materials (pattern), footings |
| `mep-model.ids` | duct segments, air terminals (IFC4 / IFC4X3 only) |
| `residential-development.ids` | building and storey names, space references, declared net floor areas, classification |
| `asset-information-delivery.ids` | equipment asset tags (pattern) and serial numbers, terminal and fixture tags |

Results on the example models (ifctester 0.9.0):

| IDS \ model | pavilion-ifc4 | harbour-architecture | harbour-structure | harbour-mep |
| --- | --- | --- | --- | --- |
| architectural-model | fail (door without fire rating) | pass | fail (required walls / spaces absent) | fail (required walls / spaces absent) |
| structural-model | pass (nothing applicable) | pass (nothing applicable) | pass | pass (nothing applicable) |
| mep-model | pass (nothing applicable) | pass (nothing applicable) | pass (nothing applicable) | fail (2 terminals without tag) |
| residential-development | pass | pass | fail (no spaces) | fail (no spaces) |
| asset-information-delivery | pass (nothing applicable) | pass (nothing applicable) | pass (nothing applicable) | fail (2 terminals without tag) |

!!! note
    IDS results show whether a model meets the requirements written in the IDS file. They are not buildingSMART
    certification, code compliance or professional verification. BIMORA Open Source is not certified by
    buildingSMART.
