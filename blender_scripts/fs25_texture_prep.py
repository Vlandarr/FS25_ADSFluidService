"""
Prepare a built FS25 vehicle .blend for the vehicleShader material templates.

1. UV0 ("UVMap"): Smart UV Project, rescaled to 1 UV unit = 1 metre on every
   visible mesh, so the tiled detail maps (metalPainted, metalGalvanized...)
   have the same density everywhere. Runs fs25_uv_unwrap.unwrap_all().
2. UV1 ("UVMap_wear"): a second, non-overlapping 0-1 layout per mesh for the
   shader's per-object maps (dirt, wear, AO). UV0 stays the active/render map.
3. Cleanup: drops leftover colour attributes and unused images.
Collision, trigger and non-renderable meshes are skipped.
"""

import math
import bpy
import fs25_uv_unwrap

UV1_NAME = "UVMap_wear"


def _renderable(ob):
    return ob.type == "MESH" and not (ob.get("i3D_nonRenderable") or ob.get("i3D_collision"))


def add_uv1(ob, shape_method="CONCAVE"):
    me = ob.data
    while len(me.uv_layers) > 1:
        me.uv_layers.remove(me.uv_layers[-1])
    me.uv_layers[0].name = "UVMap"
    me.uv_layers.new(name=UV1_NAME)
    me.uv_layers.active_index = 1
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    with bpy.context.temp_override(**fs25_uv_unwrap._view3d_override(ob)):
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.002,
                                 area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
        bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(rotate=True, shape_method=shape_method, margin_method="FRACTION", margin=0.002)
        bpy.ops.object.mode_set(mode="OBJECT")
    me.uv_layers.active_index = 0
    me.uv_layers[0].active_render = True


def prepare():
    for ob in bpy.context.scene.objects:
        if ob.type == "MESH":
            for a in list(ob.data.color_attributes):
                ob.data.color_attributes.remove(a)
    uv0 = fs25_uv_unwrap.unwrap_all()
    uv1 = []
    for ob in list(bpy.context.scene.objects):
        if _renderable(ob) and ob.data.uv_layers:
            add_uv1(ob)
            uv1.append(ob.name)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
    return {"uv0": uv0, "uv1": uv1}


if __name__ == "__main__":
    print(prepare())
