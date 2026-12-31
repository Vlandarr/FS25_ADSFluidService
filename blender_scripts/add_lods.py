"""Adds LOD1 and LOD2 meshes to the station and pallet models:

  python add_lods.py <blender folder> <output folder> [name ...]        (needs bpy)

The new objects are called <part>_lod1 and <part>_lod2 and sit next to their part. After the GIANTS
export patch_lods.py (stations, sumps, dispenser) or patch_pallet_i3d.py (pallets) puts them into
LOD groups. Running it again replaces the ones that are there.

Each loose piece is simplified on its own, so thin bars and brackets keep their place:
  * pieces smaller than about a pixel at the distance where the LOD starts are left out
  * boxes lose the faces that hardly show: the one below, the ends of bars, at LOD2 also the sides
    of thin bars (pallets) and small sides of others; the grate becomes a flat sheet
  * everything else is decimated
"""
import math
import os
import sys

import bpy
import bmesh  # noqa: I001 (exists once bpy is loaded)

MIN_PART_TRIANGLES = 100
MIN_SIZE = {1: .03, 2: .10}         # m, seen from 24 and 70 m
RATIO = {1: .35, 2: .10}
SHARP_ANGLE = 40
GRATE_FAR_COLOUR = (.15, .155, .16)

# name: how its parts get LODs. "parts": each mesh below "visuals" on its own. "body": all of them
# together, except those named; plus single meshes. "pallet": the listed prefixes.
MODELS = {
    "fluidChangeStation": ("parts", (), ()),
    "fluidDrainStation": ("parts", (), ()),
    "fluidDrainPit": ("parts", (), ()),
    "fluidChangeStationSump": ("body", (), ()),
    "fluidDrainPitSump": ("body", (), ()),
    "dispensers/fluidChangeStationDispenser": ("body", ("pumpBox",), ("hoseWindings_",)),
    "pallets/dispenserPallet": ("pallet", ("visual", "fluid_"), ()),
    "pallets/drainStationPallet": ("pallet", ("visual",), ()),
    "pallets/drainPlatformPallet": ("pallet", ("visual", "kit", "rack", "dispenser", "fluid_"), ()),
    "pallets/drainPitPallet": ("pallet", ("visual",), ()),
    "pallets/dispenserRowPallet": ("pallet", ("pack3", "pack4", "pack5", "dispenser", "fluid_"), ()),
}


def count(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def select(ob):
    for other in bpy.context.view_layer.objects:
        other.select_set(other == ob)
    bpy.context.view_layer.objects.active = ob


def get_pieces(bm):
    """Loose pieces. Vertices that only differ in normal or UV count as one, without being merged."""
    keys, parents = {}, {}

    def find(k):
        while parents[k] != k:
            parents[k] = parents[parents[k]]
            k = parents[k]
        return k
    for v in bm.verts:
        keys[v] = tuple(round(c * 5000) for c in v.co)
        parents.setdefault(keys[v], keys[v])
    for face in bm.faces:
        first = find(keys[face.verts[0]])
        for v in face.verts[1:]:
            parents[find(keys[v])] = first
    pieces = {}
    for face in bm.faces:
        pieces.setdefault(find(keys[face.verts[0]]), []).append(face)
    return pieces.values()


def simplify(ob, level, top_only=False):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    layer = bm.verts.layers.deform.verify()     # first: a new layer makes earlier references invalid
    bm.normal_update()
    remove, dense = [], []
    for faces in get_pieces(bm):
        points = [v.co for f in faces for v in f.verts]
        size = math.dist(*[[f(p[i] for p in points) for i in range(3)] for f in (min, max)])
        triangles = sum(len(f.verts) - 2 for f in faces)
        if size < MIN_SIZE[level]:
            remove += faces
        elif triangles <= 12 and len(faces) > 2:
            spans = [max(p[i] for p in points) - min(p[i] for p in points) for i in range(3)]
            is_bar = spans[2] < .08 and min(spans[:2]) < .04
            sides = [f for f in faces if abs(f.normal.z) <= .7]
            hidden = [f for f in faces if f.normal.z < -.7]
            if level == 2 and is_bar and top_only:
                hidden += sides
            elif sides and (level == 2 or is_bar):
                largest = max(f.calc_area() for f in sides)
                hidden += [f for f in sides if f.calc_area() < largest * .1]
            remove += hidden
        else:
            dense += faces
    group = ob.vertex_groups.new(name="dense")
    dense_verts = {v for f in dense for v in f.verts}
    for v in dense_verts:
        v[layer][group.index] = 1
    dense_share = sum(len(f.verts) - 2 for f in dense)
    bmesh.ops.delete(bm, geom=remove, context="FACES")
    total = sum(len(f.verts) - 2 for f in bm.faces)
    if dense:
        bmesh.ops.remove_doubles(bm, verts=[v for v in dense_verts if v.is_valid], dist=.0002)
    bm.to_mesh(ob.data)
    bm.free()
    if dense and total:
        select(ob)
        mod = ob.modifiers.new("Decimate", "DECIMATE")
        mod.ratio = (total - dense_share * (1 - RATIO[level])) / total
        mod.vertex_group = "dense"
        mod.vertex_group_factor = 1
        bpy.ops.object.modifier_apply(modifier=mod.name)
    ob.vertex_groups.clear()
    normals = ob.data.attributes.get("custom_normal")
    if normals:
        ob.data.attributes.remove(normals)
    select(ob)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(SHARP_ANGLE))
    mod = ob.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    mod.keep_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)


def copy_of(sources, name, parent):
    """One object with the meshes of all sources, in the space of parent."""
    copies = []
    for source in sources:
        copy = source.copy()
        copy.data = source.data.copy()
        bpy.context.scene.collection.objects.link(copy)
        copy.hide_viewport = False
        copy.hide_set(False)
        copies.append(copy)
    bpy.context.view_layer.update()
    for copy, source in zip(copies, sources):
        copy.parent = None
        copy.data.transform(parent.matrix_world.inverted() @ source.matrix_world)
        copy.matrix_world = parent.matrix_world
    select(copies[0])
    for copy in copies:
        copy.select_set(True)
    if len(copies) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    while len(ob.data.uv_layers) > 2:       # joined from meshes whose UV sets have other names
        ob.data.uv_layers.remove(ob.data.uv_layers[-1])
    ob.parent = parent
    ob.matrix_parent_inverse.identity()
    ob.matrix_basis.identity()
    ob.name = ob.data.name = name
    return ob


def make_flat(ob):
    """One quad at the height of the top: from afar the grate's bars look like a closed surface."""
    points = [v.co for v in ob.data.vertices]
    x0, y0, _ = (min(p[i] for p in points) for i in range(3))
    x1, y1, z = (max(p[i] for p in points) for i in range(3))
    material = bpy.data.materials.get("grate_far_mat")
    if material is None:        # bars and the dark gaps between them, seen as one colour
        material = ob.data.materials[0].copy()
        material.name = "grate_far_mat"
        material["customParameter_colorScale"] = "%g %g %g" % GRATE_FAR_COLOUR
        material.diffuse_color = GRATE_FAR_COLOUR + (1,)
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                node.inputs["Base Color"].default_value = GRATE_FAR_COLOUR + (1,)
    ob.data.materials.clear()
    ob.data.materials.append(material)
    uv_names = [layer.name for layer in ob.data.uv_layers]
    bm = bmesh.new()
    face = bm.faces.new([bm.verts.new(p) for p in ((x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z))])
    for name in uv_names:
        layer = bm.loops.layers.uv.new(name)
        for loop in face.loops:
            loop[layer].uv = loop.vert.co.xy
    bm.to_mesh(ob.data)
    bm.free()


def add(name, sources, parent, levels=(1, 2)):
    print("  %-28s %6d" % (name, sum(count(s) for s in sources)), end="")
    for level in levels:
        ob = copy_of(sources, "%s_lod%d" % (name, level), parent)
        if name == "grate" and level == 2:
            make_flat(ob)
        else:
            simplify(ob, level, name == "visual")
        print(" %6d" % count(ob), end="")
    print()


def process(source, target, model):
    kind, first, second = MODELS[model]
    bpy.ops.wm.open_mainfile(filepath=os.path.join(source, model + ".blend"), load_ui=False)
    print(model)
    objects = bpy.data.objects
    meshes = [o for o in objects if o.type == "MESH"]
    if kind == "pallet":
        for ob in [o for o in meshes if o.name.endswith("_lod2") or o.name.startswith("fluid_") and "_lod" in o.name]:
            objects.remove(ob)
        for ob in [o for o in objects if o.type == "MESH" and o.name.startswith(first)]:
            if ob.name.endswith("_lod0"):
                add(ob.name[:-5], [ob], ob.parent, (2,))
            elif ob.name.startswith("fluid_"):
                add(ob.name, [ob], ob.parent)
    else:       # zBody: sorts last in the export, so the numbers of the other shapes stay
        for ob in [o for o in meshes if o.name.endswith(("_lod1", "_lod2"))]:
            objects.remove(ob)
        visuals = objects["visuals"]
        children = sorted((o for o in visuals.children if o.type == "MESH"), key=lambda o: o.name)
        if kind == "parts":
            for ob in children:
                if count(ob) >= MIN_PART_TRIANGLES:
                    add(ob.name, [ob], visuals)
        else:
            add("zBody", children, visuals)
            for ob in [o for o in objects if second and o.type == "MESH" and o.name.startswith(second)]:
                add(ob.name, [ob], ob.parent)
    path = os.path.join(target, model + ".blend")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True, relative_remap=False)


if __name__ == "__main__":
    for item in sys.argv[3:] or MODELS:
        process(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), item)
