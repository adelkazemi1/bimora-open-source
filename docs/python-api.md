# Python API

```python
import bimora
```

Functions that take a model accept a file path (`str` / `Path`) **or** a `ModelData` returned by
`bimora.read_model()`, so a file can be parsed once and reused. Keyword arguments `max_bytes` and
`allow_untested_schema` are passed to the loader.

| Function | Returns |
| --- | --- |
| `read_model(path, *, max_bytes=…, allow_untested_schema=False)` | `ModelData` (all extracted records) |
| `load_model(path, …)` | `LoadedModel` (IfcOpenShell file + header + schema) for advanced use |
| `sniff_schema(path)` | declared schema without parsing |
| `inspect_model(source)` | `dict` summary: schema, project, units, counts, storeys, property / quantity sets, materials, classification systems |
| `validate_model(source, config=None)` | `ValidationResult` (`findings`, `counts`, `by_rule()`, `at_least(sev)`, `to_dict()`) |
| `extract_spaces(source)` | `list[dict]` room inventory |
| `extract_properties(source, include_spaces=True)` | `list[dict]` one row per property value |
| `export_model(source, format="json"\|"csv", output=None)` | JSON document (`dict`), or `dict` of written CSV paths |
| `compare_models(before, after)` | `ComparisonResult` (`added`, `removed`, `changed`, `summary`, `warnings`, `to_dict()`) |
| `build_report(source, config=None, area_unit="m2", min_severity="info")` | report `dict` (no timestamps — reproducible) |
| `convert(value, from_unit, to_unit)` | `float` |
| `quality_check(source, profile="general", *, schema_check=False)` | `ValidationResult` with the quality rules of the profile |
| `validate_ids(source, ids_file)` | `IdsResult` (`status`, `specifications`, `findings`, `to_dict()`); needs the `[ids]` extra |
| `information_completeness(source, profile=None)` | `CompletenessResult` (`overall`, `groups`, `missing()`, `to_dict()`) |
| `federate_models(sources, disciplines=None, *, jobs=1)` | `FederationResult` (`models`, `findings`, `storey_matrix`, `counts`) |
| `geometry_diagnostics(source, limits=None)` | `GeometryResult` (`issues`, `counts`, `bounds_m`, `checked`, `not_checked`) |
| `export_issues(findings, output=None, *, version="2.1", **options)` | BCF archive `bytes` (also written to `output`) |
| `render_report(report, format="html"\|"markdown"\|"csv"\|"json")` | `str` |
| `list_profiles()`, `load_profile(name_or_path)` | built-in profiles; effective configuration of a profile |
| `compare_models(before, after, options=CompareOptions(...))` | as above, with tolerances and fallback matching |
| `build_report(source, config, …, completeness=False, compare_with=None)` | report `dict` with optional sections |

Errors derive from `bimora.BimoraError`: `InputError`, `FileTooLargeError`, `UnsupportedFormatError`,
`UnsupportedSchemaError`, `ParseError`, `ConfigError`.

## Examples

```python
from bimora import read_model, validate_model, extract_spaces, build_report

model = read_model("examples/pavilion-ifc4.ifc")

for room in extract_spaces(model):
    area = room["NetFloorArea"]
    print(room["number"], room["name"], area and f'{area["value"]} {area["unit"]}')

result = validate_model(model, config="examples/validation-config.toml")
errors = result.at_least("error")
print(result.counts, len(errors))

report = build_report(model, area_unit="ft2")
```

Records (`bimora.ifc.model`): `ModelData` (`spatial`, `spaces`, `elements`, `units`, `project`, `header`,
`storeys`, `buildings`), `Element` (`global_id`, `ifc_class`, `name`, `storey_name`, `properties`,
`quantities`, `materials`, `classifications`, `quantity(name)`), `SpatialNode`, `Quantity`
(`value`, `unit`, `si_value`, `kind`, `source="declared"`).

### Quality assurance (v0.3.0)

```python
from bimora import (
    federate_models,
    information_completeness,
    quality_check,
    read_model,
    render_report,
    build_report,
)

model = read_model("examples/pavilion-ifc4-incomplete.ifc", schema_check=True)
result = quality_check(model, "general")
print(result.counts, result.by_category())

score = information_completeness(model, "architecture").overall.score
fed = federate_models(
    ["examples/federated/harbour-architecture-ifc4.ifc", "examples/federated/harbour-mep-ifc4.ifc"],
    ["architecture", "mep"],
)
html = render_report(build_report(model, "general", completeness=True), "html")
print(score, fed.counts, len(html))
```

`ModelData` also carries, since v0.3.0, `integrity` (broken relationships and references), `coordinates`
(georeferencing metadata), `entity_count`, `schema_issues` (when read with `schema_check=True`) and a cached
`index`; `Element` adds `type_id`, `aggregate_parent_id`, `host_id`, `documents`, `has_representation`,
`representation_types` and `discipline`; `Finding` adds `category`, `source_file`, `step_id` and `rule_title`.

### Compatibility with v0.1.0 / v0.2.0

All v0.1.0 functions keep their signatures (new parameters are optional keywords). Changes that can affect existing
code: `ValidationResult.counts` and the JSON output gain a `critical` key; findings and their JSON gain four keys;
validation JSON gains `profile` and `by_category`; `rule_catalog()` entries gain `category` and `default_enabled`;
YAML configuration files are accepted (an error message changed accordingly). The default rule set and its findings
are unchanged.

Lower-level modules (`bimora.spatial.analysis`, `bimora.interoperability.*`, `bimora.validation.*`) are usable
directly; they are documented in their docstrings. Until v1.0.0 their signatures may change between minor
versions.
