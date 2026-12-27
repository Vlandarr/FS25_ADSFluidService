"""
Finishes a pallet i3d after the GIANTS export:  python patch_pallet_i3d.py <mod folder> <folder with palletWood_diffuse.png>

  * visual_lod0/1 go into one group with lodDistance (the exporter has no setting for it)
  * the baked wood texture is written as .dds with mipmaps and referenced as such
  * no glow: the exporter takes Blender's white emission colour although its strength is 0
  * friction and continuous collision as on ADS's own packages, which the fork handling expects
  * only the first fluid is visible (the shop option switches it)
  * prints the i3dMappings for pallets/dispenserPallet.xml
"""

import os
import sys
import xml.etree.ElementTree as ET

from PIL import Image

MOD_DIR, SOURCE_DIR = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
I3D = os.path.join(MOD_DIR, "pallets", "dispenserPallet.i3d")
LOD_DISTANCE = "0 25"
CLIP_DISTANCE = "150"
DEFAULT_FLUID = "fluid_motorOil"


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


def main():
    tree = ET.parse(I3D)
    root = tree.getroot()
    component = root.find("Scene")[0]
    assert component.get("name") == "dispenserPalletComponent", component.get("name")

    for file in root.find("Files"):
        if os.path.basename(file.get("filename").replace("\\", "/")).startswith("palletWood_diffuse"):
            file.set("filename", "palletWood_diffuse.dds")
    write_dds(os.path.join(SOURCE_DIR, "palletWood_diffuse.png"), os.path.join(MOD_DIR, "pallets", "palletWood_diffuse.dds"))

    if component.find("TransformGroup[@name='visual']") is None:
        parts = [component.find("Shape[@name='visual_lod%d']" % i) for i in range(2)]
        next_id = max(int(n.get("nodeId")) for n in component.iter() if n.get("nodeId")) + 1
        group = ET.Element("TransformGroup", name="visual", lodDistance=LOD_DISTANCE, nodeId=str(next_id))
        index = list(component).index(parts[0])
        for part in parts:
            component.remove(part)
            group.append(part)
        component.insert(index, group)

    for material in root.find("Materials"):
        material.attrib.pop("emissiveColor", None)

    component.attrib.update(ccd="true", staticFriction="1", dynamicFriction="1", solverIterationCount="10",
                            clipDistance=CLIP_DISTANCE)
    for node in component.findall("Shape[@compoundChild='true']"):
        node.set("density", "0.001")
    for node in component:
        if node.get("name").startswith("fluid_"):
            node.attrib.pop("visibility", None)
            if node.get("name") != DEFAULT_FLUID:
                node.set("visibility", "false")
    ET.indent(tree, "  ")
    tree.write(I3D, encoding="iso-8859-1", xml_declaration=True)

    print("    <i3dMappings>")
    for i, node in enumerate(component):
        name = node.get("name")
        if name.startswith("fluid_") or name in ("dynamicMountTrigger", "beltPackage", "mountPoint"):
            print('        <i3dMapping id="%s" node="0&gt;%d"/>' % (name, i))
    print("    </i3dMappings>")


main()
