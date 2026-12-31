"""
Finishes a pallet i3d after the GIANTS export:
  python patch_pallet_i3d.py <mod folder> <folder with <name>Wood_diffuse.png> <name> [name ...]

  * visual_lod0/1/2 and the fluid parts go into one group with lodDistance (the exporter has no setting for it)
  * the baked wood texture is written as .dds with mipmaps and referenced as such
  * no glow: the exporter takes Blender's white emission colour although its strength is 0
  * friction and continuous collision as on ADS's own packages, which the fork handling expects
  * only the default option is visible (the shop option switches it)
  * drainPitPallet: the cement bags use the game's own textures
  * dispenserRowPallet: puts the pallets with 3, 4 and 5 dispensers together from the parts in the file
  * drainPlatformPallet: one group for each number of dispensers (platform_stack.py says where they lie)
  * prints the i3dMappings for pallets/<name>.xml
"""

import os
import sys
import xml.etree.ElementTree as ET

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import platform_stack as stack  # noqa: E402

MOD_DIR, SOURCE_DIR = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
LOD_DISTANCE = "0 24 70"          # twice the distances of the ADS service cart
CLIP_DISTANCE = "200"
DEFAULT_VISIBLE = {"dispenserPallet": "fluid_motorOil", "dispenserRowPallet": "set4", "drainPlatformPallet": "set0"}
MAPPED = ("fluid_", "set", "dynamicMountTrigger", "beltPackage", "mountPoint")
OPTION_COLLISIONS = ("_3", "_4", "_5", "_plain", "_stacked")
ROW_PITCH = 1.082
CEMENT = "$data/objects/pallets/cementBagsPallet/cementBagsPallet_%s.png"


def write_dds(png, dds):
    """DXT1 with a full mipmap chain. Pillow writes single levels, so they are put together here."""
    import io
    import struct
    image = Image.open(png).convert("RGB")
    size, levels, header = image.width, [], None
    while True:
        buffer = io.BytesIO()
        level = image.resize((max(size, 4), max(size, 4)), Image.LANCZOS)
        level.save(buffer, format="DDS", pixel_format="DXT1")
        data = buffer.getvalue()
        header = header or bytearray(data[:128])
        levels.append(data[128:])
        if size == 1:
            break
        size //= 2
    flags, caps = struct.unpack_from("<I", header, 8)[0], struct.unpack_from("<I", header, 108)[0]
    struct.pack_into("<I", header, 8, flags | 0x20000)
    struct.pack_into("<I", header, 28, len(levels))
    struct.pack_into("<I", header, 108, caps | 0x400008)
    with open(dds, "wb") as file:
        file.write(bytes(header) + b"".join(levels))


class NodeIds:
    def __init__(self, component):
        self.last = max(int(n.get("nodeId")) for n in component.iter() if n.get("nodeId"))

    def __call__(self):
        self.last += 1
        return str(self.last)


def make_lod_group(name, shapes, node_id):
    group = ET.Element("TransformGroup", name=name, lodDistance=LOD_DISTANCE, lodBlending="false", nodeId=node_id())
    for shape in shapes:
        copy = ET.SubElement(group, "Shape", shape.attrib)
        copy.set("nodeId", node_id())
    return group


def build_rows(component, node_id):
    """set3, set4 and set5: a pallet and its dispensers, all from the same few meshes."""
    parts = {n.get("name"): n for n in component if n.get("name").startswith(("pack", "dispenser_lod", "fluid_"))}
    for part in parts.values():
        component.remove(part)
    for size in (3, 4, 5):
        row = ET.SubElement(component, "TransformGroup", name="set%d" % size, nodeId=node_id())
        row.append(make_lod_group("pack", [parts["pack%d_lod%d" % (size, i)] for i in range(3)], node_id))
        for i in range(size):
            x = (i - (size - 1) / 2) * ROW_PITCH
            place = ET.SubElement(row, "TransformGroup", name="dispenser%d" % (i + 1), translation="%g 0 0" % x, nodeId=node_id())
            place.append(make_lod_group("body", [parts["dispenser_lod%d" % k] for k in range(3)], node_id))
            fluid = "fluid_" + stack.FLUIDS[i]
            place.append(make_lod_group(fluid, [parts[fluid + k] for k in ("", "_lod1", "_lod2")], node_id))


def build_platform_loads(component, node_id):
    """set0: sump and stairs as they are packed without dispensers. set3, set4 and set5: the stack."""
    def lods(key):
        first = component.find("Shape[@name='%s']" % key)
        found = [first if first is not None else component.find("Shape[@name='%s_lod0']" % key)]
        return found + [component.find("Shape[@name='%s_lod%d']" % (key, i)) for i in (1, 2)]

    keys = ["kitPlain", "kitStacked", "dispenser"] + ["rack%d" % size for size in stack.SIZES] + ["fluid_" + f for f in stack.FLUIDS]
    parts = {key: lods(key) for key in keys}
    for shapes in parts.values():
        for shape in shapes:
            component.remove(shape)
    row = ET.SubElement(component, "TransformGroup", name="set0", nodeId=node_id())
    row.append(make_lod_group("kit", parts["kitPlain"], node_id))
    for size in stack.SIZES:
        row = ET.SubElement(component, "TransformGroup", name="set%d" % size, nodeId=node_id())
        row.append(make_lod_group("kit", parts["kitStacked"], node_id))
        row.append(make_lod_group("rack", parts["rack%d" % size], node_id))
        for i, (fluid, x, y, z, facing) in enumerate(stack.get_stack(size)[0]):
            # turned towards the end of the pallet, then laid on the right side: one axis for each node
            place = ET.SubElement(row, "TransformGroup", name="dispenser%d" % (i + 1), translation="%g %g %g" % (x, z, -y),
                                  rotation="0 %d 0" % (90 * facing), nodeId=node_id())
            place = ET.SubElement(place, "TransformGroup", name="lying", rotation="0 0 -90", nodeId=node_id())
            place.append(make_lod_group("body", parts["dispenser"], node_id))
            place.append(make_lod_group("fluid_" + fluid, parts["fluid_" + fluid], node_id))


def fix_cement(root):
    files, material = root.find("Files"), root.find("Materials/Material[@name='FS25 | Cement bags']")
    if material is None:
        # exported without the texture files at hand: the bags then use the helper material (id 1)
        shapes = [n for n in root.iter("Shape") if n.get("name").startswith("visual_lod") and "1" in n.get("materialIds").split(",")]
        if not shapes:
            return
        new_id = str(max(int(m.get("materialId")) for m in root.iter("Material")) + 1)
        material = ET.SubElement(root.find("Materials"), "Material", materialId=new_id)
        for shape in shapes:
            shape.set("materialIds", ",".join(new_id if i == "1" else i for i in shape.get("materialIds").split(",")))
    for file in list(files):
        if "cementBagsPallet" in file.get("filename"):
            files.remove(file)
    material_id = material.get("materialId")
    material.clear()
    material.attrib.update(name="cementBags", materialId=material_id)
    for i, (tag, texture) in enumerate((("Texture", "diffuse"), ("Normalmap", "normal"), ("Glossmap", "specular"))):
        ET.SubElement(files, "File", fileId=str(901 + i), filename=CEMENT % texture)
        ET.SubElement(material, tag, fileId=str(901 + i))


def patch(name):
    i3d = os.path.join(MOD_DIR, "pallets", name + ".i3d")
    wood = "palletWood_diffuse" if name == "dispenserPallet" else name + "Wood_diffuse"
    tree = ET.parse(i3d)
    root = tree.getroot()
    component = root.find("Scene")[0]
    assert component.get("name") == name + "Component", component.get("name")
    assert component.find("TransformGroup[@lodDistance]") is None and component.find("TransformGroup[@name='set3']") is None, "patched already"
    node_id = NodeIds(component)

    for file in root.find("Files"):
        if os.path.basename(file.get("filename").replace("\\", "/")).startswith(wood):
            file.set("filename", wood + ".dds")
    write_dds(os.path.join(SOURCE_DIR, wood + ".png"), os.path.join(MOD_DIR, "pallets", wood + ".dds"))

    if component.find("Shape[@name='pack3_lod0']") is not None:
        build_rows(component, node_id)
    else:
        if component.find("Shape[@name='kitStacked_lod0']") is not None:
            build_platform_loads(component, node_id)
        parts = [component.find("Shape[@name='visual_lod%d']" % i) for i in range(3)]
        index = list(component).index(parts[0])
        group = make_lod_group("visual", parts, node_id)
        for part in parts:
            component.remove(part)
        component.insert(index, group)
        for first in [n for n in component if n.get("name").startswith("fluid_") and "_lod" not in n.get("name")]:
            key, index = first.get("name"), list(component).index(first)
            parts = [first] + [component.find("Shape[@name='%s_lod%d']" % (key, i)) for i in (1, 2)]
            group = make_lod_group(key, parts, node_id)
            for part in parts:
                component.remove(part)
            component.insert(index, group)

    fix_cement(root)
    for material in root.find("Materials"):
        material.attrib.pop("emissiveColor", None)

    component.attrib.update(ccd="true", staticFriction="1", dynamicFriction="1", solverIterationCount="10",
                            clipDistance=CLIP_DISTANCE)
    for node in component.findall("Shape[@compoundChild='true']"):
        node.set("density", "0.001")
        if node.get("name").startswith("floorCollision"):
            node.attrib.update(staticFriction="1", dynamicFriction="1")
    for node in component:
        if node.get("name").startswith(("fluid_", "set")):
            node.attrib.pop("visibility", None)
            if node.get("name") != DEFAULT_VISIBLE[name]:
                node.set("visibility", "false")
    ET.indent(tree, "  ")
    tree.write(i3d, encoding="iso-8859-1", xml_declaration=True)

    print("%s\n    <i3dMappings>" % name)
    for i, node in enumerate(component):
        key = node.get("name")
        if key.startswith(MAPPED) or key.startswith("col_") and key.endswith(OPTION_COLLISIONS):
            print('        <i3dMapping id="%s" node="0&gt;%d"/>' % (key, i))
    print("    </i3dMappings>")


for pallet in sys.argv[3:]:
    patch(pallet)
