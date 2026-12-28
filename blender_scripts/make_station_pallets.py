"""
Game versions of the station pallets, from the ADS_*Pallet*.blend models.

  python make_station_pallets.py <folder with the ADS_*Pallet*.blend files> <output folder> [name ...]
  (Blender's own Python or `pip install bpy`; the source files are only read)

Writes <name>.blend and <name>Wood_diffuse.png for every pallet (in the repository: blender/pallets).
The sump comes from blender/fluidChangeStationSump.blend or fluidDrainPitSump.blend.
Export the .blends with the GIANTS exporter, then run patch_pallet_i3d.py on the i3ds.

  drainStationPallet    pan and sump
  drainPlatformPallet   pan, platform and sump
  drainPitPallet        pan, sump and cement bags
  dispenserRowPallet    3, 4 or 5 dispensers. The mesh of a dispenser is in the file once, and the
                        parts of each fluid once; patch_pallet_i3d.py puts the three pallets together.

The single dispenser has its own script, make_dispenser_pallet.py, whose helpers are used here.
"""

import os
import sys

import bpy
import bmesh  # noqa: I001 (exists once bpy is loaded)
from mathutils import Matrix, Vector

SOURCE_DIR, OUT_DIR = [os.path.abspath(p) for p in sys.argv[1:3]]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_dispenser_pallet as base  # noqa: E402

FLUID_ORDER = ["motor_oil", "transmission_oil", "coolant", "hydraulic_oil", "gear_oil"]
DECIMATE = {"gauge_faceParts": 0.25, "anchors": 0.4, "Ratchet": 0.45, "Webbing": 0.4, "Galvanized": 0.4, "steelParts": 0.7,
            "Ramp 0": 0.7, "drain": 0.4, "Handling marks": 0.6, "Edge protectors": 0.6, "Transit frame  |  Fixings": 0.3,
            "hoseWindings": 0.5, "hoseReel": 0.8}
PALLETS = {
    "drainStationPallet": "ADS_DrainStationPallet.blend",
    "drainPlatformPallet": "ADS_DrainStationPallet_Platform.blend",
    "drainPitPallet": "ADS_DrainStationPallet_Concrete.blend",
}

# The sump on the drain pallets is the one of the station, with its hose reel
SUMP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "blender")
SUMPS = {"drainPitPallet": "fluidDrainPitSump.blend"}
REEL_BOX = ((0.45, -0.24, 0.47), (0.80, 0.20, 0.86))    # from the sump's origin
PIT_SHIFT = -0.2        # the reel needs the room between the cement bags


def get_ratio(name):
    return next((r for part, r in DECIMATE.items() if part in name), 1.0)


def open_source(filename):
    bpy.ops.wm.open_mainfile(filepath=os.path.join(SOURCE_DIR, filename), load_ui=False)
    for mat in list(bpy.data.materials):
        name = mat.name.rsplit(".", 1)
        if len(name) == 2 and name[1].isdigit() and name[0] in bpy.data.materials:
            mat.user_remap(bpy.data.materials[name[0]])
    base.set_materials()


def replace_sump(name):
    """Puts the station's current sump in the place of the one in the source file."""
    objects = bpy.data.objects
    parent = objects["Sump"]
    old = [o for o in parent.children if not o.name.startswith("Cabinet sleeper")]
    place = objects["cabinetParts"].matrix_world.translation.copy()
    low = min((objects["cabinetParts"].matrix_world @ v.co).z for v in objects["cabinetParts"].data.vertices)
    for ob in old:
        objects.remove(ob)
    materials = set(bpy.data.materials)
    with bpy.data.libraries.load(os.path.join(SUMP_DIR, SUMPS.get(name, "fluidChangeStationSump.blend"))) as (source, target):
        target.objects = list(source.objects)
    sump = next(o for o in target.objects if o.name.startswith("visuals"))
    parts = [o for o in target.objects if o.parent == sump and o.type == "MESH"]
    for ob in target.objects:
        if ob is not sump and ob not in parts:
            objects.remove(ob)
    for ob in [sump] + parts:
        bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    cabinet = next(o for o in parts if o.name.startswith("cabinetParts"))
    height = low - min((cabinet.matrix_world @ v.co).z for v in cabinet.data.vertices)
    sump.matrix_world = Matrix.Translation((place.x, place.y, height)) @ sump.matrix_world
    for mat in set(bpy.data.materials) - materials:
        own = bpy.data.materials.get(mat.name.rsplit(".", 1)[0])
        if own in materials:
            mat.user_remap(own)

    reel = objects["col_hanger"]
    corners = [Vector(c) + Vector((place.x, place.y, height)) for c in REEL_BOX]
    box = base.box("col_reel", *corners, reel.data.materials[0] if reel.data.materials else None)
    objects.remove(reel)

    if name == "drainPitPallet":
        moved = [sump, box] + [o for o in objects if o.name.startswith(("Cabinet sleeper", "Strap bearer 03", "Strap bearer 04",
                               "col_bearer", "col_cabinet", "col_downpipe")) or o.name in ("Sump left", "Sump right")]
        for ob in moved:
            ob.matrix_world = Matrix.Translation((PIT_SHIFT, 0, 0)) @ ob.matrix_world
    bpy.context.view_layer.update()


def get_sources():
    left_out = {o for c in bpy.data.collections if c.name.startswith("Studio") or "Optional" in c.name for o in c.all_objects}
    return [o for o in bpy.data.objects if o.type == "MESH" and o not in left_out]


def get_boxes(objects):
    boxes = {}
    for ob in objects:
        points = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        boxes[ob.name.replace(".", "_")] = ([min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)])
    return boxes


def make_lods(parts, name, ratio):
    lod0 = base.join(parts, name + "_lod0")
    lod1 = lod0.copy()
    lod1.data = lod0.data.copy()
    bpy.context.scene.collection.objects.link(lod1)
    lod1.name = lod1.data.name = name + "_lod1"
    base.decimate(lod1, ratio)
    return [lod0, lod1]


def bake_parts(objects):
    """Baked copies: (wood, everything else)"""
    wood, visuals = [], []
    for ob in objects:
        if base.is_wood(ob):
            wood.append(base.bake_mesh(ob, "tmp_wood"))
        else:
            visuals.append(base.bake_mesh(ob, "tmp_visual", get_ratio(ob.name)))
    return wood, visuals


def bake_wood(objects, name):
    base.WOOD_PNG = os.path.join(OUT_DIR, name + "Wood_diffuse.png")
    wood = base.join(objects, "wood")
    base.bake_wood(wood)
    wood.data.materials[0].name = name + "Wood"
    return wood


def finish(name, boxes, visuals, belts):
    """Collisions, fork trigger and marker around the finished meshes; saves the file."""
    keep = set(visuals)
    for ob in list(bpy.data.objects):
        if ob not in keep:
            bpy.data.objects.remove(ob)
    helper = bpy.data.materials.new("palletHelper")
    root = base.box(name + "Component", *boxes.pop("col_sole"), helper)
    base.set_i3d(root, base.GROUP_PALLET, base.MASK_PALLET, dynamic=True, compound=True)
    children = list(visuals)
    for ob in visuals:
        base.set_i3d(ob, visible=True)
    for key, (low, high) in sorted(boxes.items()):
        ob = base.box(key, low, high, helper)
        base.set_i3d(ob, base.GROUP_PALLET, base.MASK_PALLET, compoundChild=True)
        children.append(ob)
    low, high = boxes[next(k for k in sorted(boxes) if k.startswith("col_deck"))]
    children += base.make_floor_collisions(low, low[2], helper)
    trigger = base.box("dynamicMountTrigger", (low[0], low[1], 0.0), high, helper)
    base.set_i3d(trigger, base.GROUP_TRIGGER, base.MASK_FORK, kinematic=True, trigger=True)
    children.append(trigger)
    for belt_name, keys in belts.items():
        belt = base.join([base.box("tmp_" + k, *boxes[k], helper) for k in keys], belt_name)
        base.set_i3d(belt)
        belt["i3D_cpuMesh"] = True      # tension belts read this mesh
        children.append(belt)
    mount = bpy.data.objects.new("mountPoint", None)
    mount.location = (0.0, low[1] - 0.02, 1.25)
    bpy.context.scene.collection.objects.link(mount)
    children.append(mount)
    for ob in children:
        ob.parent = root

    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    for image in bpy.data.images:
        if image.filepath.endswith("Wood_diffuse.png"):
            image.filepath = "//" + os.path.basename(image.filepath)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT_DIR, name + ".blend"), compress=True, relative_remap=False)
    for ob in sorted(visuals, key=lambda o: o.name):
        ob.data.calc_loop_triangles()
        print("%-28s %-28s %6d triangles, %d materials" % (name, ob.name, len(ob.data.loop_triangles), len(ob.data.materials)))


def make_drain_pallet(name):
    open_source(PALLETS[name])
    replace_sump(name)
    objects = get_sources()
    boxes = get_boxes([o for o in objects if o.name.startswith("col_")])
    wood, visuals = bake_parts([o for o in objects if not o.name.startswith("col_")])
    lods = make_lods([bake_wood(wood, name)] + visuals, "visual", 0.2)
    load = [k for k in boxes if k not in ("col_sole", "col_bridge", "col_leftBlock", "col_rightBlock")]
    finish(name, boxes, lods, {"beltPackage": load})


def make_row_pallet(name):
    """The three pallets from their own files, the dispenser and the parts of the fluids from the largest."""
    packs, all_boxes, temp = {}, {}, []
    for size in (3, 4, 5):
        open_source("ADS_DispenserPallet_%d.blend" % size)
        objects = get_sources()
        for key, box in get_boxes([o for o in objects if o.name.startswith("col_")]).items():
            all_boxes["%s_%d" % (key, size)] = box
        dispensers = {o for c in bpy.data.collections if c.name.startswith("Dispenser") for o in c.all_objects}
        wood, visuals = bake_parts([o for o in objects if o not in dispensers and not o.name.startswith("col_")])
        made = [base.join(wood, "wood%d" % size), base.join(visuals, "metal%d" % size)]
        if size == 5:
            common = []
            for ob in [o for o in objects if o in dispensers]:
                index, part = ob.name.split("  |  ", 1)
                fluid = part.startswith(base.FLUID_PARTS)
                if not fluid and index != "01":
                    continue
                ratio = base.HOSE_RATIO if part.startswith("hoseWindings_") else 1.0 if fluid else base.get_ratio(ob.name)
                copy = base.bake_mesh(ob, "tmp_" + part, ratio)
                own = next(o for o in bpy.data.objects if o.name.startswith("Dispenser " + index)).matrix_world.translation.x
                copy.data.transform(Matrix.Translation((-own, 0, 0)))
                if fluid:
                    key = next(f for f in FLUID_ORDER if part.split("_", 1)[1].startswith(f))
                    copy["fluid"] = key
                else:
                    common.append(copy)
                made.append(copy)
            made = [o for o in made if o not in common]
            made.append(base.join(common, "dispenserCommon"))
        path = os.path.join(OUT_DIR, "tmp_row%d.blend" % size)
        for ob in made:
            ob.use_fake_user = True
        bpy.data.libraries.write(path, set(made), fake_user=True)
        temp.append(path)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    objects = []
    for path in temp:
        with bpy.data.libraries.load(path) as (source, target):
            target.objects = list(source.objects)
        objects += target.objects
        for ob in target.objects:
            scene.collection.objects.link(ob)
            ob.parent = None
        os.remove(path)
    for mat in list(bpy.data.materials):
        part = mat.name.rsplit(".", 1)
        if len(part) == 2 and part[1].isdigit() and part[0] in bpy.data.materials:
            mat.user_remap(bpy.data.materials[part[0]])

    # One texture for the wood of all three: baked as one mesh, then taken apart again
    woods = [o for o in objects if o.name.startswith("wood")]
    for ob in woods:
        layer = ob.data.attributes.new("size", "INT", "FACE")
        layer.data.foreach_set("value", [int(ob.name[4])] * len(ob.data.polygons))
    joined = bake_wood(woods, name)

    def find(prefix):
        return next(o for o in bpy.data.objects if o.name.startswith(prefix))

    visuals = []
    for size in (3, 4, 5):
        part = joined.copy()
        part.data = joined.data.copy()
        scene.collection.objects.link(part)
        bm = bmesh.new()
        bm.from_mesh(part.data)
        layer = bm.faces.layers.int["size"]
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f[layer] != size], context="FACES")
        bm.to_mesh(part.data)
        bm.free()
        part.data.attributes.remove(part.data.attributes["size"])
        visuals += make_lods([part, find("metal%d" % size)], "pack%d" % size, 0.25)
    bpy.data.objects.remove(joined)
    visuals += make_lods([find("dispenserCommon")], "dispenser", 0.18)
    for fluid in FLUID_ORDER:
        visuals.append(base.join([o for o in bpy.data.objects if o.get("fluid") == fluid], "fluid_" + base.FLUIDS[fluid]))

    boxes = {k: v for k, v in all_boxes.items() if not k.startswith("col_sole")}
    boxes["col_sole"] = all_boxes["col_sole_3"]
    # the fork pockets are the same on all three, so the centre bearer is needed once
    del boxes["col_bridge_4"], boxes["col_bridge_5"]
    finish(name, boxes, visuals, {"beltPackage%d" % s: ["col_load_%d" % s, "col_cap_%d" % s, "col_deck_%d" % s] for s in (3, 4, 5)})


if __name__ == "__main__":
    base.OUT_DIR = OUT_DIR
    os.makedirs(OUT_DIR, exist_ok=True)
    for pallet in sys.argv[3:] or list(PALLETS) + ["dispenserRowPallet"]:
        make_row_pallet(pallet) if pallet == "dispenserRowPallet" else make_drain_pallet(pallet)
