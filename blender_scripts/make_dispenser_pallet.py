"""
Game version of the single dispenser pallet, from the ADS_DispenserPallet_*.blend models.

  python make_dispenser_pallet.py <folder with ADS_DispenserPallet_1/5.blend> <output folder>
  (Blender's own Python or `pip install bpy`; the source files are only read)

Writes dispenserPallet.blend and palletWood_diffuse.png (in the repository: blender/pallets).
Export that .blend with the GIANTS exporter, then run patch_pallet_i3d.py on the i3d.

  * One pallet for all fluids: the parts that differ (hose, sign, lettering) are the five
    meshes fluid_<fluid>. The shop option shows one of them.
  * No drums: dispensers arrive empty. The model keeps the drum, its strap and the suction
    lance in collection "07"; all of that is left out.
  * The wood is procedural in the source, so its colour is baked to a texture.
"""

import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

SOURCE_DIR, OUT_DIR = [os.path.abspath(p) for p in sys.argv[1:3]]
OUT_BLEND = os.path.join(OUT_DIR, "dispenserPallet.blend")
WOOD_PNG = os.path.join(OUT_DIR, "palletWood_diffuse.png")

FLUIDS = {"motor_oil": "motorOil", "transmission_oil": "uttoOil", "hydraulic_oil": "hydraulicOil",
          "coolant": "coolant", "gear_oil": "gearOil"}
FLUID_PARTS = ("hoseWindings_", "signText_", "sign_")
DECIMATE = {"gun_body": 0.17, "sideLogoLeft": 0.5, "sideLogoRight": 0.5, "Pallet  |  Galvanized bolts": 0.4,
            "Transit frame  |  Fixings": 0.4, "cartPumpAssembly": 0.8, "Stowed hose": 0.5, "Webbing": 0.6,
            "anchors": 0.5, "Ratchet": 0.6}
HOSE_RATIO = 0.6
LOD1_RATIO = 0.18
SHARP_ANGLE = 40        # degrees
WOOD_SIZE = 1024

# Materials that only have Blender settings: detail-library template, smoothness
TEMPLATES = {
    "ADS  |  Vermilion": ("plasticPainted", None), "Anchor plates": ("metalGalvanized", None),
    "Bright zinc": ("metalGalvanized", None), "Yellow zinc  |  ratchet": ("metalPainted", "0.6"),
    "Black polyester webbing": ("plasticPainted", "0.08"), "Woven edge": ("plasticPainted", "0.08"),
    "Carbon stencil": ("plasticPainted", "0.2"), "Charcoal edge protection": ("plasticPainted", "0.3"),
    "Gun  |  Trigger alloy": ("metalPainted", None),
}

# CollisionFlag values as used by ADS's own packages
GROUP_PALLET, MASK_PALLET = "65540", "4265606019"
GROUP_TRIGGER, MASK_FORK = "536870912", "131072"
# The openings for the forks: solid for everything but forks, as on the game's own pallets,
# so that nothing else gets in and the pallet lies flat on edges.
GROUP_FLOOR, MASK_FLOOR = "65536", "4265474947"
FORK_OPENING = (0.10, 0.66)     # x on both sides of the middle


def select(objects):
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def bake_mesh(ob, name, ratio=1.0):
    """World-space copy with modifiers applied, one UV map and at most `ratio` of the triangles."""
    mesh = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    mesh.transform(ob.matrix_world)
    if ob.matrix_world.determinant() < 0:
        mesh.flip_normals()
    while len(mesh.uv_layers) > 1:
        mesh.uv_layers.remove(mesh.uv_layers[-1])
    if mesh.uv_layers:
        mesh.uv_layers[0].name = "UVMap"
    copy = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(copy)
    if ratio < 1.0:
        decimate(copy, ratio)
    if not mesh.uv_layers:
        select([copy])
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.cube_project(cube_size=1.0)
        bpy.ops.object.mode_set(mode="OBJECT")
        copy.data.uv_layers[0].name = "UVMap"
    return copy


def decimate(ob, ratio):
    mod = ob.modifiers.new("Decimate", "DECIMATE")
    mod.ratio = ratio
    select([ob])
    bpy.ops.object.modifier_apply(modifier=mod.name)
    restore_shading(ob)


def restore_shading(ob):
    """Decimating smears the corner normals over sharp edges, which shows as dark patches on flat
    sheets. New ones: hard edges by angle, and flat faces stay flat."""
    normals = ob.data.attributes.get("custom_normal")
    if normals:
        ob.data.attributes.remove(normals)
    select([ob])
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(SHARP_ANGLE))
    mod = ob.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    mod.keep_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)


def join(objects, name):
    select(objects)
    if len(objects) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = ob.data.name = name
    return ob


def get_ratio(name):
    for part, ratio in DECIMATE.items():
        if part in name:
            return ratio
    return 1.0


def is_wood(ob):
    return ob.type == "MESH" and any(m and m.name.startswith("Ash") for m in ob.data.materials)


def set_materials():
    for mat in bpy.data.materials:
        spec = TEMPLATES.get(mat.name)
        if spec is None:
            continue
        template, smoothness = spec
        color = mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value
        mat["customShader"] = "$data/shaders/vehicleShader.xml"
        mat["customParameterTemplate_brandColor_material"] = template
        if template != "metalGalvanized":
            mat["customParameter_colorScale"] = "%.4f %.4f %.4f" % tuple(color[:3])
        if smoothness:
            mat["customParameter_smoothnessScale"] = smoothness


def bake_wood(wood):
    """Bakes the colour of all wooden parts (joined into one mesh) into one texture."""
    select([wood])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.002)
    bpy.ops.object.mode_set(mode="OBJECT")
    image = bpy.data.images.new("palletWood", WOOD_SIZE, WOOD_SIZE)
    for mat in wood.data.materials:
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        mat.node_tree.nodes.active = node
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, margin=6)
    os.makedirs(OUT_DIR, exist_ok=True)
    image.filepath_raw = WOOD_PNG
    image.file_format = "PNG"
    image.save()

    mat = bpy.data.materials.new("palletWood")
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.85
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = bpy.data.images.load(WOOD_PNG)
    mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    wood.data.materials.clear()
    wood.data.materials.append(mat)
    for polygon in wood.data.polygons:
        polygon.material_index = 0


def box(name, low, high, mat):
    corners = [Vector((x, y, z)) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(corners, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    mesh.uv_layers.new(name="UVMap")
    mesh.materials.append(mat)
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def set_i3d(ob, group=None, mask=None, **flags):
    for key in ("static", "dynamic", "kinematic", "compound", "compoundChild", "collision", "trigger"):
        ob["i3D_" + key] = flags.get(key, False)
    if group:
        ob["i3D_collision"] = True
        ob["i3D_collisionFilterGroup"], ob["i3D_collisionFilterMask"] = group, mask
    ob["i3D_nonRenderable"] = not flags.get("visible", False)
    ob["i3D_castsShadows"] = ob["i3D_receiveShadows"] = flags.get("visible", False)


def make_floor_collisions(low, deck_bottom, helper):
    """Closes the fork openings below the deck. low: lowest corner of the pallet."""
    inner, outer = FORK_OPENING
    shapes = []
    for i, (x0, x1) in enumerate(((-outer, -inner), (inner, outer))):
        ob = box("floorCollision%02d" % (i + 1), (x0, low[1], 0.0), (x1, -low[1], deck_bottom), helper)
        set_i3d(ob, GROUP_FLOOR, MASK_FLOOR, compoundChild=True)
        shapes.append(ob)
    return shapes


def main():
    bpy.ops.wm.open_mainfile(filepath=os.path.join(SOURCE_DIR, "ADS_DispenserPallet_1.blend"), load_ui=False)
    scene = bpy.context.scene

    # The other fluids' parts from the five-dispenser pallet
    with bpy.data.libraries.load(os.path.join(SOURCE_DIR, "ADS_DispenserPallet_5.blend")) as (source, target):
        target.objects = [n for n in source.objects if n.split("  |  ")[-1].startswith(FLUID_PARTS)
                          and not n.endswith("motor_oil")]
    dispenser = next(o for o in bpy.data.objects if o.name.startswith("Dispenser 01"))
    for ob in target.objects:
        scene.collection.objects.link(ob)
        ob.parent = dispenser
        # Every dispenser in the source has its parts at the same local position
        ob.matrix_parent_inverse = Matrix()
    bpy.context.view_layer.update()

    # Same material under a new name (".001") from the second file
    for mat in list(bpy.data.materials):
        base = mat.name.rsplit(".", 1)
        if len(base) == 2 and base[1].isdigit() and base[0] in bpy.data.materials:
            mat.user_remap(bpy.data.materials[base[0]])
    set_materials()

    collisions, visuals, wood, fluids = [], [], [], {f: [] for f in FLUIDS}
    left_out = {o for c in bpy.data.collections if c.name.startswith(("Studio", "07 ")) for o in c.all_objects}
    print("Left out:", sorted(o.name for o in left_out))
    for ob in [o for o in bpy.data.objects if o.type == "MESH" and o not in left_out]:
        part = ob.name.split("  |  ")[-1]
        if ob.name.startswith("col_"):
            collisions.append(ob)
        elif part.startswith(FLUID_PARTS):
            fluid = next(f for f in FLUIDS if part.split("_", 1)[1].startswith(f))
            ratio = HOSE_RATIO if part.startswith("hoseWindings_") else 1.0
            fluids[fluid].append(bake_mesh(ob, "tmp_" + part, ratio))
        elif is_wood(ob):
            wood.append(bake_mesh(ob, "tmp_wood"))
        else:
            visuals.append(bake_mesh(ob, "tmp_visual", get_ratio(ob.name)))

    wood = join(wood, "wood")
    bake_wood(wood)
    lod0 = join([wood] + visuals, "visual_lod0")
    lod1 = lod0.copy()
    lod1.data = lod0.data.copy()
    scene.collection.objects.link(lod1)
    lod1.name = lod1.data.name = "visual_lod1"
    decimate(lod1, LOD1_RATIO)
    fluid_meshes = [join(parts, "fluid_" + FLUIDS[f]) for f, parts in fluids.items()]

    helper = bpy.data.materials.new("palletHelper")
    boxes = {}
    for ob in collisions:
        points = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        boxes[ob.name] = ([min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)])

    # Only what is made below stays in the file
    keep = {lod0, lod1, *fluid_meshes}
    for ob in list(bpy.data.objects):
        if ob not in keep:
            bpy.data.objects.remove(ob)

    root = box("dispenserPalletComponent", *boxes.pop("col_sole"), helper)
    set_i3d(root, GROUP_PALLET, MASK_PALLET, dynamic=True, compound=True)
    children = [lod0, lod1, *fluid_meshes]
    for name, (low, high) in sorted(boxes.items()):
        ob = box(name.replace(".", "_"), low, high, helper)
        set_i3d(ob, GROUP_PALLET, MASK_PALLET, compoundChild=True)
        children.append(ob)

    low, high = boxes["col_deck"]
    children += make_floor_collisions(low, low[2], helper)
    trigger = box("dynamicMountTrigger", (low[0], low[1], 0.0), high, helper)
    set_i3d(trigger, GROUP_TRIGGER, MASK_FORK, kinematic=True, trigger=True)
    belt = join([box("tmp_load", *boxes["col_load"], helper), box("tmp_cap", *boxes["col_cap"], helper),
                 box("tmp_deck", low, high, helper)], "beltPackage")
    set_i3d(belt)
    belt["i3D_cpuMesh"] = True      # tension belts read this mesh
    # ADS's install marker: front of the pallet, chest height (Blender -Y is the game's +Z)
    mount = bpy.data.objects.new("mountPoint", None)
    mount.location = (0.0, low[1] - 0.02, 1.25)
    scene.collection.objects.link(mount)
    children += [trigger, belt, mount]
    for ob in children:
        ob.parent = root
        if ob.name.startswith(("visual", "fluid")):
            set_i3d(ob, visible=True)

    bpy.ops.outliner.orphans_purge(do_recursive=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    bpy.data.images["palletWood_diffuse.png"].filepath = "//palletWood_diffuse.png"
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND, compress=True, relative_remap=False)
    for ob in sorted(bpy.data.objects, key=lambda o: o.name):
        if ob.type == "MESH":
            ob.data.calc_loop_triangles()
            print("%-28s %6d triangles, %d materials" % (ob.name, len(ob.data.loop_triangles), len(ob.data.materials)))


if __name__ == "__main__":
    main()
