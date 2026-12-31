"""Renders one store image as PNG (1024 x 1024, transparent), run with Python that has bpy:
     python render_store_images.py <image name> <out.png>
   then turn the PNGs into DDS with make_store_dds.py.

   Image names: see IMAGES. The models are read from ../blender, nothing is saved there."""
import math
import os
import re
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

BLENDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "blender")
DISPENSER = "dispensers/fluidChangeStationDispenser.blend"
SUMP_PLACE = (3.7, -2.9, 0)
ROW = ["motor_oil", "transmission_oil", "coolant", "hydraulic_oil", "gear_oil"]
PLATFORM = [((-3.15, 3.5, .5), "motor_oil"), ((-1.05, 3.5, .5), "transmission_oil"),
            ((1.05, 3.5, .5), "hydraulic_oil"), ((3.15, 3.5, .5), "coolant")]

# name: (kind, blend, details, view direction)
STATION_VIEW, PALLET_VIEW, DISPENSER_VIEW = (.95, -1, .72), (-.6, -1, .42), (-.5, -1, .3)
IMAGES = {
    "store_fluidServiceStation": ("station", "fluidChangeStation", "fluidChangeStationSump", STATION_VIEW),
    "store_fluidDrainStation": ("station", "fluidDrainStation", "fluidChangeStationSump", STATION_VIEW),
    "store_fluidDrainStationPlatform": ("station", "fluidChangeStation", "fluidChangeStationSump", STATION_VIEW),
    "store_fluidDrainPit": ("station", "fluidDrainPit", "fluidDrainPitSump", STATION_VIEW),
    "store_fluidDispenserRow": ("dispensers", None, ROW[:4], DISPENSER_VIEW),
    "store_dispenserPallet": ("pallet", "dispenserPallet", 0, (.16, -1, .25)),
    "store_dispenserRowPallet": ("pallet", "dispenserRowPallet", 4, (-.3, -1, .12)),
    "store_drainStationPallet": ("pallet", "drainStationPallet", 0, PALLET_VIEW),
    "store_drainPlatformPallet": ("pallet", "drainPlatformPallet", 0, PALLET_VIEW),
    "store_drainPitPallet": ("pallet", "drainPitPallet", 0, PALLET_VIEW),
}
for _name, _fluid in (("motorOil", "motor_oil"), ("uttoOil", "transmission_oil"), ("coolant", "coolant"),
                      ("hydraulicOil", "hydraulic_oil"), ("gearOil", "gear_oil")):
    IMAGES["store_fluidDispenser_" + _name] = ("dispensers", None, [_fluid], DISPENSER_VIEW)


def bring(filename, keep, places):
    """Copies the meshes keep(chain of names, tag) wants to every (location, tag)."""
    with bpy.data.libraries.load(os.path.join(BLENDER, filename)) as (src, dst):
        dst.objects = list(src.objects)
    worlds = {}

    def world(o):
        if o not in worlds:
            local = o.matrix_basis.copy()
            worlds[o] = world(o.parent) @ o.matrix_parent_inverse @ local if o.parent else local
        return worlds[o]
    for o in [o for o in dst.objects if o and o.type == "MESH"]:
        chain, parent = [], o
        while parent:
            chain.append(re.sub(r"\.\d+$", "", parent.name))
            parent = parent.parent
        for location, tag in places:
            if keep(chain, tag):
                copy = bpy.data.objects.new("copy", o.data)
                bpy.context.scene.collection.objects.link(copy)
                copy.matrix_world = Matrix.Translation(location) @ world(o)


def keep_dispenser(chain, fluid):
    name = chain[0]
    if "pumpDisplay" in chain or name in ("dispenserComponent", "playerTrigger"):
        return False
    for prefix in ("sign_", "signText_", "hoseWindings_", "fcs_drum_"):
        if name.startswith(prefix):
            return name == prefix + fluid
    return "visuals" in chain or "barrel" in chain


def build(name):
    kind, blend, details, _ = IMAGES[name]
    if kind == "dispensers":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        middle = (len(details) - 1) / 2
        bring(DISPENSER, keep_dispenser, [(((i - middle) * 1.082, 0, 0), f) for i, f in enumerate(details)])
        return
    folder = "pallets/" if kind == "pallet" else ""
    bpy.ops.wm.open_mainfile(filepath=os.path.join(BLENDER, folder + blend + ".blend"), load_ui=False)
    scene = bpy.context.scene
    if kind == "station":
        for o in bpy.data.objects:
            parent, visible = o, False
            while parent:
                visible |= parent.name == "visuals"
                parent = parent.parent
            o.hide_render = not (visible and o.type == "MESH")
        bring(details + ".blend", lambda chain, _: "visuals" in chain and chain[0] != "visuals", [(SUMP_PLACE, None)])
        if name == "store_fluidServiceStation":
            bring(DISPENSER, keep_dispenser, PLATFORM)
        return
    for o in list(bpy.data.objects):
        o.hide_render = not (o.name in ("visual_lod0", "kitPlain_lod0", "fluid_motorOil") if details == 0 else o.name == "pack%d_lod0" % details)
    for i, fluid in enumerate(["motorOil", "uttoOil", "coolant", "hydraulicOil", "gearOil"][:details]):
        for source in ("dispenser_lod0", "fluid_" + fluid):
            copy = bpy.data.objects[source].copy()
            copy.parent = None
            scene.collection.objects.link(copy)
            copy.location = ((i - (details - 1) / 2) * 1.082, 0, 0)
            copy.hide_render = False


def render(name, out, size=1024):
    build(name)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 40
    scene.cycles.use_denoising = True
    scene.render.film_transparent = True
    scene.render.threads_mode, scene.render.threads = "FIXED", 1
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format, scene.render.image_settings.color_mode = "PNG", "RGBA"
    scene.view_settings.view_transform, scene.view_settings.look = "Standard", "None"

    data = bpy.data.cameras.new("storeCamera")
    data.lens, data.clip_end = 70, 200
    camera = bpy.data.objects.new("storeCamera", data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    bpy.context.view_layer.update()
    corners = [o.matrix_world @ Vector(c) for o in scene.objects if o.type == "MESH" and not o.hide_render for c in o.bound_box]
    low, high = (Vector(f(c[i] for c in corners) for i in range(3)) for f in (min, max))
    direction = Vector(IMAGES[name][3]).normalized()
    camera.location = (low + high) / 2 + direction * (high - low).length * 2.6
    camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    # fills 94 % of the image, in the middle; measured on the vertices, a box is larger than its content
    points = []
    for o in scene.objects:
        if o.type == "MESH" and not o.hide_render:
            step = max(1, len(o.data.vertices) // 3000)
            points += [world_to_camera_view(scene, camera, o.matrix_world @ v.co) for v in list(o.data.vertices)[::step]]
    xs, ys = [p.x for p in points], [p.y for p in points]
    scale = max(max(xs) - min(xs), max(ys) - min(ys)) / .94
    data.lens /= scale
    data.shift_x, data.shift_y = ((min(v) + max(v)) / 2 - .5 for v in (xs, ys))
    data.shift_x, data.shift_y = data.shift_x / scale, data.shift_y / scale

    for m in bpy.data.materials:      # the concrete's textures are only assigned in the i3d
        if "oncrete" in m.name and m.node_tree and IMAGES[name][0] == "station":
            shader = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            for link in [k for k in m.node_tree.links if k.to_node == shader]:
                m.node_tree.links.remove(link)
            shader.inputs["Base Color"].default_value = (.2, .195, .185, 1)
            shader.inputs["Roughness"].default_value = .9
    for o in scene.objects:
        if o.type == "LIGHT":
            o.hide_render = True
    world = bpy.data.worlds.new("storeWorld")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background") or world.node_tree.nodes.new("ShaderNodeBackground")
    background.inputs[0].default_value, background.inputs[1].default_value = (.8, .85, .92, 1), .42
    heading = math.atan2(direction.x, -direction.y)
    for energy, tilt, turn in ((2.8, 48, heading - math.radians(40)), (.9, 65, heading + math.radians(70))):
        light = bpy.data.lights.new("storeSun", "SUN")
        light.energy, light.angle = energy, .15
        sun = bpy.data.objects.new("storeSun", light)
        sun.rotation_euler = (math.radians(tilt), 0, turn)
        scene.collection.objects.link(sun)
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    render(sys.argv[1], os.path.abspath(sys.argv[2]))
