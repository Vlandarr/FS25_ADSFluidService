"""
Game versions of the station pallets, from the ADS_*Pallet*.blend models.

  python make_station_pallets.py <folder with the ADS_*Pallet*.blend files> <output folder> [name ...]
  (Blender's own Python or `pip install bpy`; the source files are only read)

Writes <name>.blend and <name>Wood_diffuse.png for every pallet (in the repository: blender/pallets).
The sump comes from blender/fluidChangeStationSump.blend or fluidDrainPitSump.blend.
Export the .blends with the GIANTS exporter, then run patch_pallet_i3d.py on the i3ds.

  drainStationPallet    pan and sump
  drainPlatformPallet   pan, platform and sump, alone or with 3, 4 or 5 dispensers stacked on top (platform_stack.py).
                        The dispensers are taken from dispenserRowPallet.blend, so that one has to be up to date.
  drainPitPallet        pan, sump and cement bags
  dispenserRowPallet    3, 4 or 5 dispensers. The mesh of a dispenser is in the file once, and the
                        parts of each fluid once; patch_pallet_i3d.py puts the three pallets together.

The single dispenser has its own script, make_dispenser_pallet.py, whose helpers are used here.
"""

import math
import os
import sys

import bpy
import bmesh  # noqa: I001 (exists once bpy is loaded)
from mathutils import Matrix, Vector

SOURCE_DIR, OUT_DIR = [os.path.abspath(p) for p in sys.argv[1:3]]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_dispenser_pallet as base  # noqa: E402
import platform_stack as stack  # noqa: E402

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
    parts = [o for o in target.objects if o.parent == sump and o.type == "MESH" and "_lod" not in o.name]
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


# Platform pallet with dispensers: the sump turned to the left end, both stairs on each other at the right end
SUMP_TURNED = Matrix.Translation((-1.60, 0, 0)) @ Matrix.Rotation(-math.pi / 2, 4, "Z")
STAIRS_RIGHT = Matrix.Translation((0.20, 0, 0))
STAIRS_LEFT = Matrix.Translation((3.32, 0, 4.54)) @ Matrix.Rotation(math.pi, 4, "X")
STRAPS = {"Stair left": (-1.405, -1.60), "Sump left": (-0.365, -0.62), "Sump right": (0.365, 0.66), "Stair right": (1.405, 1.76)}
RATCHETS = {"Ratchet 01": "Stair left", "Ratchet 02": "Sump left", "Ratchet 03": "Sump right", "Ratchet 04": "Stair right"}
DECK_TOP = 1.982
STRAP_FRONT = [(-1.078, .29), (-1.075, 1.0), (-1.055, 1.93)]        # y, z up the side of the pallet


def get_place_when_stacked(ob, sump):
    """None: the same in both layouts. Otherwise the matrix that moves the part, or False if the stack does without it."""
    if ob in sump or ob.name.startswith("Cabinet sleeper"):
        return SUMP_TURNED
    if ob.name.startswith(("Right steps", "Right stair", "Right tread")):
        return STAIRS_RIGHT
    if ob.name.startswith("Left"):
        return STAIRS_LEFT if ob.name == "Left steps" else False
    strap = next((s for s in STRAPS if ob.name.startswith(s + "  |")), RATCHETS.get(ob.name[:10]))
    if strap:
        return False if "Webbing" in ob.name or "Edge" in ob.name else Matrix.Translation((STRAPS[strap][1] - STRAPS[strap][0], 0, 0))
    return None


def make_timber(low, high, material, bevel=0.006):
    ob = base.box("tmp_timber", low, high, material)
    if bevel:
        mod = ob.modifiers.new("Bevel", "BEVEL")
        mod.width, mod.segments = bevel, 1
    return ob


def make_strap(x, over, material, width=0.07, thickness=0.006):
    """A band up the front, along the points (y, z) and down the back."""
    path = [Vector((0, *p)) for p in STRAP_FRONT + over + [(-y, z) for y, z in reversed(STRAP_FRONT)]]
    corners, faces = [], []
    for i, point in enumerate(path):
        steps = [(path[k + 1] - path[k]).normalized() for k in (i - 1, i) if 0 <= k < len(path) - 1]
        along = sum(steps, Vector()).normalized()
        out = Vector((0, -along.z, along.y)) * thickness
        corners += [point + Vector((x + side * width / 2, 0, 0)) + out * k for side in (-1, 1) for k in (0, 1)]
    for a in range(0, len(corners) - 4, 4):
        b = a + 4
        faces += [(a, a + 2, b + 2, b), (a + 1, b + 1, b + 3, a + 3), (a, b, b + 1, a + 1), (a + 2, a + 3, b + 3, b + 2)]
    mesh = bpy.data.meshes.new("tmp_strap")
    mesh.from_pydata(corners, [], faces)
    mesh.materials.append(material)
    ob = bpy.data.objects.new("tmp_strap", mesh)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def make_rack(size, wood, webbing):
    """Timbers and straps around the dispensers"""
    _, left, right = stack.get_stack(size)
    top = stack.BED + stack.HEIGHT
    boxes = [((left - .03, y - .045, DECK_TOP), (right + .03, y + .045, stack.BED - .003)) for y in (-.78, 0, .78)]
    for y in (-.62, .62):
        boxes.append(((left - .05, y - .045, top + .005), (right + .05, y + .045, top + .05)))
        boxes.append(((left - .055, y - .045, DECK_TOP), (left - .02, y + .045, top + .005)))
        boxes.append(((right + .02, y - .045, DECK_TOP), (right + .055, y + .045, top + .005)))
        if size < 5:    # blocking between the dispensers and their neighbours
            boxes.append(((-1.18, y - .04, DECK_TOP), (left - .056, y + .04, 2.05)))
            boxes.append(((right + .056, y - .04, DECK_TOP), (1.45, y + .04, 2.05)))
    if size < 5:
        boxes.append(((-1.18, -.66, 2.05), (-1.14, .66, 2.12)))
    timbers = [make_timber(low, high, wood) for low, high in boxes]
    over = [(-1.02, top), (-.7, top + .058), (.7, top + .058), (1.02, top)]
    straps = [make_strap(STRAPS[s][1], over, webbing) for s in ("Sump left", "Sump right")]
    return timbers, straps


def make_platform_pallet(name):
    """visual: what never moves. kitPlain or kitStacked: sump, stairs and straps without and with dispensers.
    rack3 to rack5 and the meshes of the dispensers: patch_pallet_i3d.py puts them together."""
    open_source(PALLETS[name])
    replace_sump(name)
    objects = get_sources()
    boxes = get_boxes([o for o in objects if o.name.startswith("col_")])
    objects = [o for o in objects if not o.name.startswith("col_")]
    cabinet = next(o for o in objects if o.name.startswith("cabinetParts"))
    sump = [o for o in objects if o.parent == cabinet.parent]
    wood_material = next(o for o in objects if o.name.startswith("Cabinet sleeper")).data.materials[0]
    webbing = bpy.data.materials["Black polyester webbing"]

    fixed, plain, stacked = [], [], []
    for ob in objects:
        place = get_place_when_stacked(ob, sump)
        (fixed if place is None else plain).append(ob)
        if place:
            copy = ob.copy()
            bpy.context.scene.collection.objects.link(copy)
            copy.parent = None
            copy.matrix_world = place @ ob.matrix_world
            stacked.append(copy)
    # packing between the two stairs, and the straps over the sump and over the stairs
    stacked += [make_timber((1.46, y - .04, 2.525), (2.06, y + .04, 2.545), wood_material) for y in (-.91, .91)]
    stacked += [make_timber((1.78, y - .04, 2.18), (2.04, y + .04, 2.2), wood_material, .002) for y in (-.9, .9)]
    stacked.append(make_strap(STRAPS["Stair left"][1], [(-.47, 3.02), (.47, 3.02)], webbing))
    stacked.append(make_strap(STRAPS["Stair right"][1], [(-1.015, 2.53), (-.98, 2.552), (.98, 2.552), (1.015, 2.53)], webbing))
    racks = {size: make_rack(size, wood_material, webbing) for size in stack.SIZES}
    bpy.context.view_layer.update()

    groups = {"visual": fixed, "kitPlain": plain, "kitStacked": stacked}
    groups.update({"rack%d" % size: timbers + straps for size, (timbers, straps) in racks.items()})
    woods, others = [], {}
    for i, (key, members) in enumerate(groups.items()):
        wood, others[key] = bake_parts(members)
        for ob in wood:
            layer = ob.data.attributes.new("group", "INT", "FACE")
            layer.data.foreach_set("value", [i] * len(ob.data.polygons))
        woods += wood
    visuals = []
    joined = bake_wood(woods, name)
    for i, (key, others_of_group) in enumerate(others.items()):
        visuals += make_lods([take_apart(joined, "group", i)] + others_of_group, key, 0.45 if key.startswith("rack") else 0.2)
    bpy.data.objects.remove(joined)

    # the dispensers, as they are on the row pallet
    materials = set(bpy.data.materials)
    with bpy.data.libraries.load(os.path.join(SUMP_DIR, "pallets", "dispenserRowPallet.blend")) as (source, target):
        target.objects = [n for n in source.objects if n in ("dispenser_lod0", "dispenser_lod1") or n.startswith("fluid_") and "_lod" not in n]
    for ob in target.objects:
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = None
        ob.matrix_world = Matrix()
        visuals.append(ob)
    for mat in set(bpy.data.materials) - materials:
        own = bpy.data.materials.get(mat.name.rsplit(".", 1)[0])
        if own in materials:
            mat.user_remap(own)

    # collisions: *_plain and *_stacked for the two layouts, col_load_<n> around the dispensers
    for key in [k for k in boxes if k.startswith(("col_cabinet", "col_pipe", "col_reel", "col_step"))]:
        low, high = boxes.pop(key)
        boxes[key + "_plain"] = low, high
        place = SUMP_TURNED if not key.startswith("col_step") else STAIRS_LEFT if "Left" in key else STAIRS_RIGHT
        corners = [place @ Vector((x, y, z)) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]
        boxes[key + "_stacked"] = [min(c[i] for c in corners) for i in range(3)], [max(c[i] for c in corners) for i in range(3)]
    for size in stack.SIZES:
        _, left, right = stack.get_stack(size)
        boxes["col_load_%d" % size] = [left - .055, -.99, DECK_TOP], [right + .055, .99, stack.BED + stack.HEIGHT + .05]
    common = [k for k in boxes if k.startswith("col_") and "_" not in k[4:]
              and k not in ("col_sole", "col_bridge", "col_leftBlock", "col_rightBlock")]
    belts = {"beltPackage": common + [k for k in boxes if k.endswith("_plain")]}
    for size in stack.SIZES:
        belts["beltPackage%d" % size] = common + [k for k in boxes if k.endswith("_stacked")] + ["col_load_%d" % size]
    finish(name, boxes, visuals, belts)


def take_apart(joined, layer_name, value):
    """A copy with only the faces that have the value."""
    part = joined.copy()
    part.data = joined.data.copy()
    bpy.context.scene.collection.objects.link(part)
    bm = bmesh.new()
    bm.from_mesh(part.data)
    layer = bm.faces.layers.int[layer_name]
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f[layer] != value], context="FACES")
    bm.to_mesh(part.data)
    bm.free()
    part.data.attributes.remove(part.data.attributes[layer_name])
    return part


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
        part = take_apart(joined, "size", size)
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
        {"dispenserRowPallet": make_row_pallet, "drainPlatformPallet": make_platform_pallet}.get(pallet, make_drain_pallet)(pallet)
