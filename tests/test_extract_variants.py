"""Extraction of IFC constructs that the pavilion examples do not use, built in memory with IfcOpenShell."""

from __future__ import annotations

from pathlib import Path

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.material
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.type
import ifcopenshell.api.unit
import pytest

from bimora import read_model
from bimora.validation.engine import validate


def _base(schema: str = "IFC4") -> tuple[ifcopenshell.file, object]:
    f = ifcopenshell.api.project.create_file(version=schema)
    if schema == "IFC2X3":
        import ifcopenshell.api.owner.settings as owner

        person = f.createIfcPerson(None, "T", "T", None, None, None, None, None)
        org = f.createIfcOrganization(None, "T", None, None, None)
        pao = f.createIfcPersonAndOrganization(person, org, None)
        app = f.createIfcApplication(org, "1", "t", "t")
        owner.get_user = lambda _f: pao
        owner.get_application = lambda _f: app
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="Variants")
    ifcopenshell.api.unit.assign_unit(f)
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="S")
    building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name="B")
    storey = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="L0")
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)
    ifcopenshell.api.aggregate.assign_object(f, products=[storey], relating_object=building)
    return f, storey


@pytest.fixture(autouse=True)
def _reset_owner_settings():
    import ifcopenshell.api.owner.settings as owner

    owner.factory_reset()
    yield
    owner.factory_reset()


def test_type_inheritance_and_property_kinds(tmp_path: Path) -> None:
    f, storey = _base()
    wall_type = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcWallType", name="WT-01", predefined_type="SOLIDWALL"
    )
    tp = ifcopenshell.api.pset.add_pset(f, product=wall_type, name="Pset_WallCommon")
    ifcopenshell.api.pset.edit_pset(
        f, pset=tp, properties={"FireRating": "REI 30", "AcousticRating": "Rw 45"}
    )
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W1")
    ifcopenshell.api.type.assign_type(f, related_objects=[wall], relating_type=wall_type)
    op = ifcopenshell.api.pset.add_pset(f, product=wall, name="Pset_WallCommon")
    ifcopenshell.api.pset.edit_pset(f, pset=op, properties={"FireRating": "REI 60"})
    custom = f.createIfcPropertySet(
        ifcopenshell.guid.new(),
        None,
        "Custom",
        None,
        [
            f.createIfcPropertyEnumeratedValue(
                "Finish", None, [f.createIfcLabel("Matt"), f.createIfcLabel("Gloss")], None
            ),
            f.createIfcPropertyListValue("Codes", None, [f.createIfcLabel("A"), f.createIfcLabel("B")], None),
            f.createIfcPropertyBoundedValue(
                "Range", None, f.createIfcReal(2.0), f.createIfcReal(1.0), None, None
            ),
            f.createIfcComplexProperty(
                "Group",
                None,
                "G",
                [f.createIfcPropertySingleValue("Inner", None, f.createIfcInteger(3), None)],
            ),
        ],
    )
    f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None, None, [wall], custom)
    ifcopenshell.api.spatial.assign_container(f, products=[wall], relating_structure=storey)
    p = tmp_path / "v.ifc"
    f.write(str(p))
    m = read_model(p)
    w = m.elements[0]
    assert w.type_name == "WT-01"
    assert w.predefined_type == "SOLIDWALL"  # inherited from the type when the occurrence is NOTDEFINED
    assert w.properties["Pset_WallCommon"] == {
        "FireRating": "REI 60",
        "AcousticRating": "Rw 45",
    }  # occurrence wins
    assert w.properties["Custom"] == {
        "Finish": ["Matt", "Gloss"],
        "Codes": ["A", "B"],
        "Range": {"lower": 1.0, "upper": 2.0},
        "Group": {"Inner": 3},
    }


def test_material_set_variants_and_direct_classification(tmp_path: Path) -> None:
    f, storey = _base()
    a = ifcopenshell.api.material.add_material(f, name="Steel")
    b = ifcopenshell.api.material.add_material(f, name="Paint")
    constituents = ifcopenshell.api.material.add_material_set(
        f, name="C", set_type="IfcMaterialConstituentSet"
    )
    ifcopenshell.api.material.add_constituent(f, constituent_set=constituents, material=a)
    ifcopenshell.api.material.add_constituent(f, constituent_set=constituents, material=b)
    profiles = ifcopenshell.api.material.add_material_set(f, name="P", set_type="IfcMaterialProfileSet")
    profile = f.createIfcRectangleProfileDef("AREA", "R", None, 0.1, 0.2)
    ifcopenshell.api.material.add_profile(f, profile_set=profiles, material=a, profile=profile)
    column = ifcopenshell.api.root.create_entity(f, ifc_class="IfcColumn", name="C1")
    beam = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBeam", name="B1")
    proxy = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcBuildingElementProxy", name="P1", predefined_type="USERDEFINED"
    )
    proxy.ObjectType = "Kiosk"
    ifcopenshell.api.material.assign_material(
        f, products=[column], type="IfcMaterialConstituentSet", material=constituents
    )
    ifcopenshell.api.material.assign_material(
        f, products=[beam], type="IfcMaterialProfileSet", material=profiles
    )
    system = f.createIfcClassification(None, None, None, "Direct System", None, None, None)
    f.createIfcRelAssociatesClassification(ifcopenshell.guid.new(), None, None, None, [proxy], system)
    ifcopenshell.api.spatial.assign_container(f, products=[column, beam, proxy], relating_structure=storey)
    p = tmp_path / "m.ifc"
    f.write(str(p))
    els = {e.name: e for e in read_model(p).elements}
    assert els["C1"].materials == ["Steel", "Paint"]
    assert els["B1"].materials == ["Steel"]
    assert els["P1"].predefined_type == "Kiosk"
    assert [(c.system, c.identification) for c in els["P1"].classifications] == [("Direct System", None)]


def test_ifc2x3_material_list(tmp_path: Path) -> None:
    f, storey = _base("IFC2X3")
    a = ifcopenshell.api.material.add_material(f, name="Brick")
    b = ifcopenshell.api.material.add_material(f, name="Mortar")
    lst = f.createIfcMaterialList([a, b])
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W")
    f.createIfcRelAssociatesMaterial(ifcopenshell.guid.new(), wall.OwnerHistory, None, None, [wall], lst)
    ifcopenshell.api.spatial.assign_container(f, products=[wall], relating_structure=storey)
    p = tmp_path / "l.ifc"
    f.write(str(p))
    m = read_model(p)
    assert m.schema == "IFC2X3"
    assert m.elements[0].materials == ["Brick", "Mortar"]


def test_quantity_kinds_and_own_units(tmp_path: Path) -> None:
    f, storey = _base()
    door = ifcopenshell.api.root.create_entity(f, ifc_class="IfcDoor", name="D")
    kg = f.createIfcSIUnit(None, "MASSUNIT", "KILO", "GRAM")
    inch = f.createIfcConversionBasedUnit(
        f.createIfcDimensionalExponents(1, 0, 0, 0, 0, 0, 0),
        "LENGTHUNIT",
        "inch",
        f.createIfcMeasureWithUnit(
            f.createIfcLengthMeasure(0.0254), f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")
        ),
    )
    qset = f.createIfcElementQuantity(
        ifcopenshell.guid.new(),
        None,
        "Qto_Custom",
        None,
        None,
        [
            f.createIfcQuantityCount("Leaves", None, None, 2, None),
            f.createIfcQuantityWeight("Mass", None, kg, 40.0, None),
            f.createIfcQuantityTime("InstallTime", None, None, 3600.0, None),
            f.createIfcQuantityLength("Thickness", None, inch, 2.0, None),
        ],
    )
    f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None, None, [door], qset)
    ifcopenshell.api.spatial.assign_container(f, products=[door], relating_structure=storey)
    p = tmp_path / "q.ifc"
    f.write(str(p))
    d = read_model(p).elements[0]
    q = {x.name: x for x in d.quantities}
    assert (q["Leaves"].kind, q["Leaves"].si_value, q["Leaves"].unit) == ("count", 2.0, None)
    assert q["Mass"].kind == "weight" and q["Mass"].si_value == pytest.approx(40.0)
    assert q["InstallTime"].kind == "time"
    assert (q["Thickness"].unit, q["Thickness"].si_value) == ("in", pytest.approx(0.0508))


def test_element_in_two_containers_is_reported(tmp_path: Path) -> None:
    f, storey = _base()
    other = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="L1")
    ifcopenshell.api.aggregate.assign_object(
        f, products=[other], relating_object=storey.Decomposes[0].RelatingObject
    )
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="Shared")
    f.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), None, None, None, [wall], storey)
    f.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), None, None, None, [wall], other)
    p = tmp_path / "c.ifc"
    f.write(str(p))
    m = read_model(p)
    assert len(m.elements[0].containers) == 2
    findings = [x for x in validate(m).findings if x.rule_id == "BIM007"]
    assert any("contained in 2 spatial structures" in x.description for x in findings)
