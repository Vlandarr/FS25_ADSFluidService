"""
UV unwrap for FS25 detail-library materials.

The FS25 vehicleShader templates (metalPainted, metalGalvanized, steelTreadPlate...)
tile their detail maps over UV0, so every mesh needs the same texel density.
This unwraps each visible mesh with Smart UV Project and then rescales its UVs so
1 UV unit = 1 metre (UVs may run past 0-1; the detail maps tile).
Collision and trigger meshes (non-renderable) are skipped, and so are meshes
marked keepUV (their UVs carry baked textures).
"""

import math
import bpy
import bmesh

METRES_PER_UV = 1.0


def _view3d_override(ob):
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                region = next(r for r in area.regions if r.type == "WINDOW")
                return dict(window=win, area=area, region=region, active_object=ob,
                            object=ob, selected_objects=[ob], edit_object=ob)
    return dict(active_object=ob, object=ob, selected_objects=[ob])


def _rescale(ob):
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    uv = bm.loops.layers.uv.active
    area3d = area_uv = 0.0
    for f in bm.faces:
        area3d += f.calc_area()
        pts = [l[uv].uv for l in f.loops]
        a = 0.0
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            a += x1 * y2 - x2 * y1
        area_uv += abs(a) / 2
    if area_uv > 0 and area3d > 0:
        k = math.sqrt(area3d / area_uv) / METRES_PER_UV
        for f in bm.faces:
            for l in f.loops:
                l[uv].uv *= k
    bm.to_mesh(me)
    bm.free()


def unwrap_all():
    done = []
    for ob in list(bpy.context.scene.objects):
        if ob.type != "MESH" or ob.get("i3D_nonRenderable") or ob.get("i3D_collision") or ob.get("keepUV"):
            continue
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        while len(ob.data.uv_layers) > 1:
            ob.data.uv_layers.remove(ob.data.uv_layers[-1])
        if not ob.data.uv_layers:
            ob.data.uv_layers.new(name="UVMap")
        with bpy.context.temp_override(**_view3d_override(ob)):
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003,
                                     area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
            bpy.ops.uv.average_islands_scale()
            bpy.ops.object.mode_set(mode="OBJECT")
        _rescale(ob)
        done.append(ob.name)
    return done


if __name__ == "__main__":
    print(unwrap_all())
