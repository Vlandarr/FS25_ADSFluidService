"""Finishes the station, sump and dispenser i3ds after the GIANTS export:

  python patch_lods.py <exported folder> <mod folder>

  * <part>, <part>_lod1 and <part>_lod2 (add_lods.py) go into one group <part> with lodDistance, at
    the same place in the tree, so the i3dMappings and the ramp options keep working
  * the parts of zBody go into a group "body" that replaces them; the pump display stays outside
  * the settings the exporter does not write (paint slot, hidden meter digits, pit concrete)
The distances are twice those of the ADS service cart (0 12 35, clip 100).
"""
import importlib.util
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET

LOD = {"lodDistance": "0 24 70", "lodBlending": "false"}
CLIP_DISTANCE = "200"
FILES = ("fluidChangeStation", "fluidDrainStation", "fluidDrainPit", "fluidChangeStationSump", "fluidDrainPitSump",
         "dispensers/fluidChangeStationDispenser")
HIDDEN = re.compile(r"digit\d_\d|decimalPoint|unitL|bar\d|ledPump|ledLow")


def patch(source, target, name):
    tree = ET.parse(os.path.join(source, name + ".i3d"))
    root = tree.getroot()
    component = root.find("Scene")[0]
    last = [max(int(n.get("nodeId")) for n in component.iter() if n.get("nodeId"))]

    def new_group(group_name, **attributes):
        last[0] += 1
        return ET.Element("TransformGroup", name=group_name, nodeId=str(last[0]), **attributes)

    for parent in list(component.iter()):
        children = {n.get("name"): n for n in parent}
        for key in [k[:-5] for k in children if k.endswith("_lod1")]:
            lods = [children["%s_lod%d" % (key, i)] for i in (1, 2)]
            for node in lods:
                parent.remove(node)
            if key == "zBody":
                key, parts = "body", [n for n in parent if n.tag == "Shape"]
                index, first = 0, new_group("body_lod0")
                first.extend(parts)
            else:
                first = children[key]
                assert len(first) == 0, key     # its own position stays: the LOD meshes hold theirs
                parts, index = [first], list(parent).index(first)
            group = new_group(key, **LOD)
            for node in parts:
                parent.remove(node)
            if first.tag == "Shape":
                first.set("name", key + "_lod0")
            group.extend([first] + lods)
            parent.insert(index, group)

    if component.tag == "Shape":
        component.set("clipDistance", CLIP_DISTANCE)
    for material in root.iter("Material"):
        if material.get("name") == "sump_cabinet_mat":
            material.set("materialSlotName", "fluidChangeStationSumpPaint")
    for node in component.iter("Shape"):
        node.attrib.pop("visibility", None)     # what is hidden in Blender's viewport is exported hidden
        if "Dispenser" in name and HIDDEN.fullmatch(node.get("name")):
            node.set("visibility", "false")

    path = os.path.join(target, name + ".i3d")
    ET.indent(tree, "  ")
    tree.write(path, encoding="iso-8859-1", xml_declaration=True)
    shutil.copyfile(os.path.join(source, name + ".i3d.shapes"), path + ".shapes")
    if name == "fluidDrainPit":
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "patch_concrete_mat.py")
        spec = importlib.util.spec_from_file_location("patch_concrete_mat", script)
        concrete = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(concrete)
        concrete.patch(path, "concrete02")
    print("%-45s %d LOD groups" % (name, len(root.findall(".//*[@lodDistance]"))))


for file in FILES:
    patch(sys.argv[1], sys.argv[2], file)
