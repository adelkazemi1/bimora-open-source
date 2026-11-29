# BIM quality assurance

`bimora quality` checks a model against a **validation profile**: a configurable set of information requirements.
It reports every finding with a rule identifier, severity, category, the affected element (GlobalId, STEP id, class
and name), the source model and property, an explanation and a suggested corrective action.

!!! warning "What the results are — and are not"
    Quality findings are automated data-quality checks against requirements that *you* configure. They are not
    building-code compliance checking, engineering approval, professional design verification or buildingSMART
    certification. A model without findings is not thereby approved for any purpose.

```bash
bimora quality examples/pavilion-ifc4-incomplete.ifc --min-severity error --fail-on never
bimora quality examples/federated/harbour-mep-ifc4.ifc --profile facility-management --json
bimora validate examples/pavilion-ifc4.ifc --profile architecture --schema-check
```

`bimora quality FILE` is `bimora validate FILE --profile general`. `bimora validate` without a profile runs only the
original rules BIM001–BIM012, so its output is the same as in v0.1.0 and v0.2.0.

## Severities

| Severity | Typical meaning |
| --- | --- |
| `critical` | the data is structurally broken (relationships without objects, references to missing or wrongly typed entities) |
| `error` | identifiers, hierarchy, containment or units that make the model unreliable for most uses |
| `warning` | missing or inconsistent information required by the profile |
| `info` | conventions and hints (naming, quantity units, documents) |

Every rule's severity can be changed, and every rule can be switched on or off, in a profile.

## Rules

| Rule | Category | Default | Checks | Enabled |
| --- | --- | --- | --- | --- |
| BIM001 | identifiers | error | missing or malformed GlobalIds | always |
| BIM002 | identifiers | error | duplicate GlobalIds within the model | always |
| BIM003 | naming | warning | building / facility missing or unnamed | always |
| BIM004 | naming | warning | unnamed storeys | always |
| BIM005 | spaces | warning | spaces without number (Name) or LongName | always |
| BIM006 | properties | warning | properties present without a value | always |
| BIM007 | spatial | error | hierarchy (site → building → storey → space), elements in no or several containers | always |
| BIM008 | units | error | missing or mixed metric / imperial project units | always |
| BIM009 | classification | warning | missing classification for configured classes | always |
| BIM010 | material | warning | missing material for configured classes | always |
| BIM011 | properties | warning | missing required property sets / properties | always |
| BIM012 | quantities | warning | missing, empty or negative required quantities | always |
| BIM013 | spatial | error | **orphaned elements**: not contained, not hosted and not part of a contained assembly | profiles |
| BIM014 | spatial | warning | **missing storey assignment**: building elements contained in the site or building instead of a storey | profiles |
| BIM015 | spatial | error | **invalid containment**: container not connected to the project through the hierarchy | profiles |
| BIM016 | properties | warning | **invalid property types** (`property_types`, for example `IsExternal` must be boolean) | profiles |
| BIM017 | quantities | warning | **invalid quantity values**: zero, fractional counts, outside `quantity_ranges` (SI units) | profiles |
| BIM018 | units | info | **inconsistent measurement units**: quantity units of the other measurement system | profiles |
| BIM019 | spaces | warning | **incomplete space information** (`space_requirements`: storey, area, category, …) | profiles |
| BIM020 | naming | info | **inconsistent naming**: whitespace, placeholder names, `naming_conventions` regular expressions | profiles |
| BIM021 | relationships | critical | **broken relationships**: relating object missing or related set empty | profiles |
| BIM022 | relationships | critical | **invalid references**: wrong entity type for the schema, or `#id` not defined in the file | profiles |
| BIM023 | assets | warning | missing asset identifiers (`asset_identifier_required_for`) | profiles |
| BIM024 | documents | info | missing document references (`document_required_for`) | profiles |
| BIM025 | schema | error | schema conformance reported by IfcOpenShell's validator (only with `--schema-check`) | profiles |

List them with `bimora rules` (or `bimora rules --json`).

## Relationship and reference integrity

IfcOpenShell opens files that contain broken references: a `#id` that no instance defines is silently dropped while
parsing, and a reference to an entity of the wrong type is accepted. The toolkit therefore

* scans the STEP text for `#id` references that are not defined (string literals are skipped) — on by default,
  switch it off with `read_model(..., check_references=False)`;
* checks every `IfcRelationship` attribute against the entity type the schema declares for it, and reports mandatory
  relating objects or related sets that are missing or empty.

These issues are available as `ModelData.integrity` and reported by BIM021 / BIM022.

## Schema conformance (optional)

`--schema-check` (CLI) or `read_model(path, schema_check=True)` runs `ifcopenshell.validate` without EXPRESS rules:
attribute types, mandatory attributes, aggregate sizes and inverse cardinalities. EXPRESS `WHERE` rules are not
evaluated, so an empty result does not mean the file is fully schema-valid. It visits every instance and roughly
doubles the loading time (see [benchmarks](benchmarks.md)).

## Failure thresholds for pipelines

| Option | Effect |
| --- | --- |
| `--fail-on SEVERITY` | exit 1 when findings of this severity or worse exist (`never` to always exit 0) |
| `--fail-count N` | … and only when there are at least N of them |
| `--min-severity SEVERITY` | hide less severe findings in the output (the exit decision uses all findings) |

```bash
bimora quality examples/pavilion-ifc4.ifc --fail-on warning --fail-count 5
```
