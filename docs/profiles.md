# Validation profiles

A profile is a configuration file that enables rules, sets severities and states the information a model must
contain. Profiles are **configurable information requirements**. The built-in profiles are starting points written
for this project; they are not certified standards, building codes or regulatory requirements. Adapt them to the
information requirements of your own project or organisation.

```bash
bimora profiles
bimora validate examples/pavilion-ifc4.ifc --profile architecture
bimora completeness examples/pavilion-ifc4.ifc --profile real-estate
```

## Built-in profiles

| Profile | Extends | Focus |
| --- | --- | --- |
| `general` | — | every quality rule (BIM001–BIM025) with the default requirements |
| `architecture` | general | wall / door / window / slab / space property sets and types, full space information |
| `structure` | general | load-bearing flags, materials, classifications and volumes of structural members |
| `mep` | general | classification, material and storey assignment of distribution elements |
| `spaces` | general | room numbers, names, storeys, declared areas and categories |
| `real-estate` | spaces | net and gross areas per space and plausible area ranges (declared values only) |
| `visualization` | general | identifiers, names, materials and storeys needed to build a visual scene |
| `facility-management` | general | asset identifiers, classifications, documents and space information |
| `interoperability` | general | identifiers, relationships, references, units (use with `--schema-check`) |

## Configuration keys

Profiles are JSON, TOML or YAML (YAML needs `pip install 'bimora-open-source[yaml]'`; it is read with
`yaml.safe_load`). Unknown keys are rejected, so a typo cannot silently disable a check.

| Key | Meaning |
| --- | --- |
| `name`, `title`, `description`, `version`, `note` | metadata (optional) |
| `extends` | a built-in profile name or a profile file (relative to this file) to start from |
| `rules` | `{"BIM014": {"enabled": true, "severity": "error"}}` |
| `required_properties` | `{"IfcDoor": ["Pset_DoorCommon.FireRating"]}` |
| `required_quantities` | `{"IfcSpace": [["NetFloorArea", "GrossFloorArea"]]}` (each inner list: any one of) |
| `property_types` | `{"Pset_WallCommon.IsExternal": "boolean"}` — `string`, `boolean`, `integer`, `number`, `logical`, `list` |
| `quantity_ranges` | `{"IfcSpace.NetFloorArea": [0.5, 100000]}` in SI units; `null` for an open bound |
| `naming_conventions` | `{"IfcBuildingStorey": "Level \\d{2}", "IfcSpace.LongName": "[A-Z].*"}` (full match) |
| `classification_required_for`, `material_required_for`, `storey_required_for` | IFC class lists |
| `space_requirements` | any of `name`, `long_name`, `storey`, `area`, `category`, `height` |
| `asset_identifier_required_for`, `asset_identifier_sources` | classes that need an asset id; where it may come from (`Tag`, `Name` or `Pset.Property`) |
| `document_required_for` | classes that need an `IfcRelAssociatesDocument` |
| `disciplines` | override the discipline of a class, for example `{"IfcSlab": "structure"}` |

Each key replaces the inherited value, except `rules`, which is merged per rule.

## An organisation profile

`examples/profiles/studio-architecture.yaml`:

```yaml
name: studio-architecture
title: Example studio - architectural delivery
description: Fictional organisation profile showing how to extend a built-in profile.
extends: architecture
naming_conventions:
  IfcBuildingStorey: '(Ground Floor|Level \d+|First Floor)'
required_properties:
  IfcDoor: [Pset_DoorCommon.FireRating, Pset_DoorCommon.IsExternal]
rules:
  BIM020: {severity: warning}
```

```bash
bimora validate examples/pavilion-ifc4.ifc --profile examples/profiles/studio-architecture.yaml
bimora validate examples/pavilion-ifc4.ifc --profile examples/profiles/studio-spaces.toml
```

In Python:

```python
from bimora import list_profiles, load_profile, quality_check

print([p["name"] for p in list_profiles()])
profile = load_profile("examples/profiles/studio-architecture.yaml")
print(profile["profile"]["chain"])  # ['general', 'architecture', 'studio-architecture']
result = quality_check("examples/pavilion-ifc4.ifc", profile)
print(result.counts)
```
