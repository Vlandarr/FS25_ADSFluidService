"""Add the gear oil variant to fluidChangeStationDispenser.blend.

Copies the coolant sign, hose windings and fallback drum, gives them the ADS gear
oil paint (mat_drum_gear_oil) and makes a "GEAR OIL" sign text. Run once, inside
the open .blend; does nothing when the variant exists.
"""
import math

import bpy

COLOR = (0.035, 0.36, 0.285)


def tinted(source, name):
    mat = bpy.data.materials[source].copy()
    mat.name = name
    mat["customParameter_colorScale"] = "%.4g %.4g %.4g" % COLOR
    mat.diffuse_color = (*COLOR, 1.0)
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*COLOR, 1.0)
    return mat


def duplicate(source, name, parent, mat):
    src = bpy.data.objects[source]
    ob = src.copy()
    ob.data = src.data.copy()
    ob.name = ob.data.name = name
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    ob.matrix_parent_inverse = src.matrix_parent_inverse.copy()
    ob.data.materials[0] = mat
    return ob


def text_mesh(name, text, size):
    curve = bpy.data.curves.new(name + "_txt", type="FONT")
    curve.body, curve.size, curve.resolution_u = text, size, 4
    curve.align_x = curve.align_y = "CENTER"
    tmp = bpy.data.objects.new(name + "_tmp", curve)
    bpy.context.scene.collection.objects.link(tmp)
    mesh = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.curves.remove(curve)
    mesh.name = name
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv = mesh.uv_layers[0]
    uv.name = "UVMap"
    for loop in mesh.loops:                      # 1 m per UV, like the other signs
        uv.data[loop.index].uv = mesh.vertices[loop.vertex_index].co.xy
    return mesh


def build():
    objects = bpy.data.objects
    if "sign_gear_oil" in objects:
        return
    paint = tinted("disp_label_coolant_mat", "disp_label_gear_mat")
    sign = duplicate("sign_coolant", "sign_gear_oil", objects["signs"], paint)
    drum = duplicate("fcs_drum_coolant", "fcs_drum_gear_oil", objects["labels"], paint)
    hose = duplicate("hoseWindings_coolant", "hoseWindings_gear_oil", sign, tinted("reel_coolant_mat", "reel_gear_oil_mat"))
    text = duplicate("signText_motor_oil", "signText_gear_oil", sign, bpy.data.materials["disp_text_light_mat"])
    text.data = text_mesh("signText_gear_oil", "GEAR OIL", 0.115)
    text.data.materials.append(bpy.data.materials["disp_text_light_mat"])
    for ob in (sign, drum, hose, text):
        ob.hide_set(True)


if __name__ == "__main__":
    build()
