"""Write the IDS 1.0 examples in ``examples/ids/`` (independently written for BIMORA Open Source).

The requirement sets are examples of how a project could express information requirements. They are not
buildingSMART publications, national standards or recommendations for any particular project.

    python scripts/generate_ids_examples.py            # writes into examples/ids/
"""

from __future__ import annotations

import argparse
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ALL_SCHEMAS = "IFC2X3 IFC4 IFC4X3_ADD2"
HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<ids xmlns="http://standards.buildingsmart.org/IDS" xmlns:xs="http://www.w3.org/2001/XMLSchema" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    'xsi:schemaLocation="http://standards.buildingsmart.org/IDS http://standards.buildingsmart.org/IDS/1.0/ids.xsd">\n'
)


def v(value: str) -> str:
    return f"<simpleValue>{escape(value)}</simpleValue>"


def pattern(regex: str) -> str:
    return f'<xs:restriction base="xs:string"><xs:pattern value={quoteattr(regex)}/></xs:restriction>'


def options(*values: str) -> str:
    inner = "".join(f"<xs:enumeration value={quoteattr(x)}/>" for x in values)
    return f'<xs:restriction base="xs:string">{inner}</xs:restriction>'


def entity(name: str, predefined: str | None = None) -> str:
    pt = f"<predefinedType>{v(predefined)}</predefinedType>" if predefined else ""
    n = name if name.startswith("<xs:") else v(name)  # a restriction (enumeration) or a simple value
    return f"<entity><name>{n}</name>{pt}</entity>"


def attribute(name: str, value: str | None = None, card: str = "required") -> str:
    val = f"<value>{value}</value>" if value else ""
    return f'<attribute cardinality="{card}"><name>{v(name)}</name>{val}</attribute>'


def prop(pset: str, name: str, data_type: str, value: str | None = None, card: str = "required") -> str:
    val = f"<value>{value}</value>" if value else ""
    return (
        f'<property dataType="{data_type}" cardinality="{card}"><propertySet>{v(pset)}</propertySet>'
        f"<baseName>{v(name)}</baseName>{val}</property>"
    )


def material(value: str | None = None) -> str:
    val = f"<value>{value}</value>" if value else ""
    return f'<material cardinality="required">{val}</material>'


def classification(system: str | None = None) -> str:
    """IDS 1.0 requires a system; without one given, any system matches (pattern '.+')."""
    sys_ = v(system) if system else pattern(".+")
    return f'<classification cardinality="required"><system>{sys_}</system></classification>'


def part_of(relation: str, container: str) -> str:
    return f'<partOf relation="{relation}" cardinality="required"><entity><name>{v(container)}</name></entity></partOf>'


def spec(
    name: str,
    applies: list[str],
    requires: list[str],
    *,
    description: str,
    instructions: str,
    occurs: tuple[str, str] = ("0", "unbounded"),
    schemas: str = ALL_SCHEMAS,
) -> str:
    req = f"<requirements>{''.join(requires)}</requirements>" if requires else ""
    return (
        f"<specification name={quoteattr(name)} ifcVersion={quoteattr(schemas)} description={quoteattr(description)} "
        f"instructions={quoteattr(instructions)}>"
        f'<applicability minOccurs="{occurs[0]}" maxOccurs="{occurs[1]}">{"".join(applies)}</applicability>{req}'
        "</specification>"
    )


def ids(title: str, description: str, purpose: str, specs: list[str]) -> str:
    info = (
        f"<info><title>{escape(title)}</title><copyright>BIMORA Open Source contributors (MIT)</copyright>"
        f"<version>0.3.0</version><description>{escape(description)}</description><date>2026-01-01</date>"
        f"<purpose>{escape(purpose)}</purpose></info>"
    )
    return HEADER + info + "<specifications>" + "".join(specs) + "</specifications></ids>\n"


STOREY = part_of("IFCRELCONTAINEDINSPATIALSTRUCTURE", "IFCBUILDINGSTOREY")
LABEL, BOOL, AREA = "IFCLABEL", "IFCBOOLEAN", "IFCAREAMEASURE"

EXAMPLES = {
    "architectural-model.ids": ids(
        "Example: architectural model delivery",
        "Walls, doors, windows and spaces of an architectural IFC model.",
        "Example information requirements for BIMORA Open Source",
        [
            spec(
                "Walls: external flag, fire rating, material, classification, storey",
                [entity("IFCWALL")],
                [
                    prop("Pset_WallCommon", "IsExternal", BOOL),
                    prop("Pset_WallCommon", "FireRating", LABEL),
                    material(),
                    classification(),
                    STOREY,
                ],
                description="Every wall states whether it is external and its fire rating.",
                instructions="Fill Pset_WallCommon, assign a material and a classification, contain the wall in its storey.",
                occurs=("1", "unbounded"),
            ),
            spec(
                "Doors: fire rating",
                [entity("IFCDOOR")],
                [prop("Pset_DoorCommon", "FireRating", LABEL), material()],
                description="Doors carry a fire rating.",
                instructions="Enter Pset_DoorCommon.FireRating (use 'None' when no rating applies).",
            ),
            spec(
                "Spaces: number, name and storey",
                [entity("IFCSPACE")],
                [attribute("Name"), attribute("LongName"), part_of("IFCRELAGGREGATES", "IFCBUILDINGSTOREY")],
                description="Every space has a number (Name), a room name (LongName) and belongs to a storey.",
                instructions="Name rooms in the authoring tool and place them on their level.",
                occurs=("1", "unbounded"),
            ),
            spec(
                "No building element proxies",
                [entity("IFCBUILDINGELEMENTPROXY")],
                [],
                description="Elements are exported with a specific class.",
                instructions="Map proxies to specific IFC classes in the export settings.",
                occurs=("0", "0"),
            ),
        ],
    ),
    "structural-model.ids": ids(
        "Example: structural model delivery",
        "Load-bearing members of a structural IFC model.",
        "Example information requirements for BIMORA Open Source",
        [
            spec(
                f"{label}: load bearing, concrete or steel material",
                [entity(cls)],
                [prop(pset, "LoadBearing", BOOL, v("TRUE")), material(pattern("(Concrete|Steel).*")), STOREY],
                description=f"{label} are marked as load bearing and have a concrete or steel material.",
                instructions=f"Set {pset}.LoadBearing and assign the structural material.",
            )
            for cls, pset, label in (
                ("IFCCOLUMN", "Pset_ColumnCommon", "Columns"),
                ("IFCBEAM", "Pset_BeamCommon", "Beams"),
            )
        ]
        + [
            spec(
                "Footings: concrete material",
                [entity("IFCFOOTING")],
                [material(pattern("Concrete.*")), classification()],
                description="Footings have a concrete material and a classification.",
                instructions="Assign the concrete grade as material name.",
            ),
        ],
    ),
    "mep-model.ids": ids(
        "Example: MEP model delivery",
        "Distribution elements of an MEP IFC model.",
        "Example information requirements for BIMORA Open Source",
        [
            spec(
                "Duct segments: material and storey",
                [entity("IFCDUCTSEGMENT")],
                [material(), classification(), STOREY],
                description="Duct segments have a material, a classification and a storey.",
                instructions="Assign the duct material and contain each segment in its storey.",
                schemas="IFC4 IFC4X3_ADD2",
            ),
            spec(
                "Air terminals: classification and tag",
                [entity("IFCAIRTERMINAL")],
                [classification(), attribute("Tag")],
                description="Air terminals are classified and tagged.",
                instructions="Enter the terminal tag (for example AT-L00-01).",
                schemas="IFC4 IFC4X3_ADD2",
            ),
        ],
    ),
    "residential-development.ids": ids(
        "Example: residential development - unit and room information",
        "Spaces of a residential development with numbers, names, categories and declared areas.",
        "Example information requirements for BIMORA Open Source",
        [
            spec(
                "Building name",
                [entity("IFCBUILDING")],
                [attribute("Name")],
                description="Every building is named.",
                instructions="Name the building in the project information.",
                occurs=("1", "unbounded"),
            ),
            spec(
                "Storeys are named",
                [entity("IFCBUILDINGSTOREY")],
                [attribute("Name", pattern(".+"))],
                description="Every storey has a name.",
                instructions="Name each level.",
                occurs=("1", "unbounded"),
            ),
            spec(
                "Spaces: reference, declared net floor area, classification",
                [entity("IFCSPACE")],
                [
                    prop("Pset_SpaceCommon", "Reference", "IFCIDENTIFIER"),
                    prop("Qto_SpaceBaseQuantities", "NetFloorArea", AREA),
                    classification(),
                ],
                description="Spaces carry a reference, a declared net floor area and a classification for unit schedules.",
                instructions="Export base quantities and classify each space (living, sleeping, wet room ...).",
                occurs=("1", "unbounded"),
                schemas="IFC4 IFC4X3_ADD2",
            ),
        ],
    ),
    "asset-information-delivery.ids": ids(
        "Example: asset information delivery",
        "Asset identifiers and serial numbers of maintainable equipment for facility management hand-over.",
        "Example information requirements for BIMORA Open Source",
        [
            spec(
                "Equipment: asset tag and serial number",
                [entity("IFCUNITARYEQUIPMENT")],
                [
                    attribute("Tag", pattern("[A-Z]{2,4}-[0-9]{2}")),
                    prop("Pset_ManufacturerOccurrence", "SerialNumber", "IFCIDENTIFIER"),
                    classification(),
                ],
                description="Maintainable equipment carries an asset tag (for example AHU-01) and a serial number.",
                instructions="Enter the asset tag and the manufacturer's serial number.",
                schemas="IFC4 IFC4X3_ADD2",
            ),
            spec(
                "Air terminals and light fixtures: asset tag",
                [entity(options("IFCAIRTERMINAL", "IFCLIGHTFIXTURE"))],
                [attribute("Tag")],
                description="Terminals and light fixtures are tagged for the asset register.",
                instructions="Enter the tag from the asset numbering scheme.",
                schemas="IFC4 IFC4X3_ADD2",
            ),
        ],
    ),
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "examples" / "ids")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in EXAMPLES.items():
        (args.out / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
