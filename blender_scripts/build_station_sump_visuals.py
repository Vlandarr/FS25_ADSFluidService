"""Rebuild the placeable-mounted sump visuals in an open sump .blend.
The vehicle component, ADS attachment nodes, catch surface and shader materials
are supplied by the scene. Only geometry below the visuals node is replaced.
"""
import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(bpy.data.filepath).resolve().parent / "blender_scripts"))
import build_fluid_change_station_sump as sump
import fs25_texture_prep as texture_prep


def build():
    visuals = bpy.data.objects["visuals"]
    hose = bpy.data.objects["hoseStart"].location.copy()
    for obj in list(visuals.children_recursive):
        if obj.name == "gunHanger":
            continue
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if isinstance(mesh, bpy.types.Mesh) and mesh.users == 0:
            bpy.data.meshes.remove(mesh)

    # Batch stationary parts by shader so bolts, fins and vents add no scene nodes.
    batches = {}
    def batch(mat):
        if mat not in batches:
            batches[mat] = bmesh.new()
        return batches[mat]

    paint = "sump_cabinet_mat"
    steel = "sump_steel_mat"
    rubber = "sump_rubber_mat"
    graphite = "sump_motor_cowl_mat"
    red = "sump_motor_mat"
    ivory = "sump_gauge_face_mat"
    green = "sump_button_green_mat"

    def box(mat, pos, size, bevel=0, rotation=None):
        transform = Matrix.Translation(pos)
        if rotation is not None:
            transform = transform @ rotation
        bm = batch(mat)
        verts = bmesh.ops.create_cube(bm, size=1, matrix=transform @ Matrix.Diagonal((*size, 1)))["verts"]
        if bevel:
            edges = {e for v in verts for e in v.link_edges}
            bmesh.ops.bevel(bm, geom=list(edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)

    def cyl(mat, pos, axis, radius, length, sides=16, other=None):
        bmesh.ops.create_cone(batch(mat), cap_ends=True, segments=sides, radius1=radius,
                              radius2=radius if other is None else other, depth=length,
                              matrix=Matrix.Translation(pos) @ sump._orient(axis))

    def plate_text(body, left, bottom, width, height, font_file, tracking=1.0):
        curve = bpy.data.curves.new("marking", "FONT")
        curve.body, curve.resolution_u, curve.space_character = body, 4, tracking
        font_path = Path("C:/Windows/Fonts") / font_file
        if font_path.is_file():
            curve.font = bpy.data.fonts.load(str(font_path), check_existing=True)
        obj = bpy.data.objects.new("marking", curve)
        bpy.context.scene.collection.objects.link(obj)
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = bpy.data.meshes.new_from_object(evaluated)
        # Size the ink bounds, so font bearings cannot offset the plate layout.
        xs = [v.co.x for v in mesh.vertices]
        ys = [v.co.y for v in mesh.vertices]
        scale = Matrix.Diagonal((width/(max(xs)-min(xs)), height/(max(ys)-min(ys)), 1, 1))
        mesh.transform(Matrix.Translation((left, -0.3324, bottom)) @ Matrix.Rotation(math.pi/2, 4, "X")
                       @ scale @ Matrix.Translation((-min(xs), -min(ys), 0)))
        batch(ivory).from_mesh(mesh)
        bpy.data.meshes.remove(mesh)
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.curves.remove(curve)

    # Folded plinth, recessed service door and overhanging pump deck.
    for y in (-0.225, 0.225):
        box(graphite, (0,y,0.031), (0.91,0.075,0.062), 0.009)
        for x in (-0.422,0.422):
            cyl(steel,(x,y,0.065),(0,0,1),0.012,0.008,6)
    box(graphite,(0,0,0.092),(0.819,0.619,0.062),0.011)
    box(paint,(0,0,0.519),(0.800,0.600,0.810),0.014)
    box(graphite,(0,0,0.924),(0.817,0.616,0.014),0.005)
    box(paint,(0,0,0.944),(0.851,0.650,0.034),0.008)
    box(rubber,(-0.018,-0.303,0.518),(0.694,0.012,0.705),0.005)
    box(paint,(-0.018,-0.314,0.518),(0.685,0.019,0.695),0.008)
    for z in (0.29,0.74):
        cyl(graphite,(-0.354,-0.324,z),(0,0,1),0.010,0.087,10)
    box(graphite,(0.258,-0.331,0.49),(0.034,0.017,0.130),0.006)
    box(steel,(0.258,-0.348,0.49),(0.017,0.028,0.082),0.004)
    box(graphite,(-0.123,-0.328,0.733),(0.405,0.008,0.107),0.002)
    box(red,(-0.281,-0.3323,0.772),(0.044,0.0005,0.0042),0.0002)
    box(ivory,(-0.163,-0.3323,0.743),(0.0018,0.0005,0.044),0.0002)
    plate_text("ADS", -0.304, 0.727, 0.095, 0.032, "ariblk.ttf")
    plate_text("POWER", -0.145, 0.747, 0.065, 0.010, "arialbd.ttf", 1.25)
    plate_text("TOOLS", -0.145, 0.726, 0.060, 0.010, "arialbd.ttf", 1.25)
    plate_text("OD-500 / STATIONARY FLUID DRAIN SYSTEM", -0.304, 0.695, 0.284, 0.0085, "consola.ttf")
    box(graphite,(-0.106,-0.326,0.344),(0.366,0.009,0.177),0.004)
    for i in range(5):
        box(paint,(-0.106,-0.337,0.275+0.032*i),(0.346,0.029,0.009),
            0.002,Matrix.Rotation(math.radians(24),4,"X"))
    box(graphite,(0.250,-0.347,0.733),(0.093,0.048,0.156),0.006)
    for z,mat in ((0.769,green),(0.701,red)):
        cyl(steel,(0.25,-0.375,z),(0,-1,0),0.020,0.008)
        cyl(mat,(0.25,-0.382,z),(0,-1,0),0.015,0.010)

    # Straight 54 mm OD intake. The terminal face meets the pan at the
    # vehicle link position and its raised seal seats in the pan recess.
    profile = [(0.294,.034),(.305,.034),(.310,.027),(.4655,.027),
               (.4655,.055),(.5105,.055),(.5105,.037),(.5135,.037),
               (.5135,.0235),(.294,.0235)]
    socket = batch(steel)
    rings = [[socket.verts.new((r*math.cos(math.tau*i/16),y,.15+r*math.sin(math.tau*i/16)))
              for i in range(16)] for y,r in profile]
    for a,b in zip(rings,rings[1:]+rings[:1]):
        for i in range(16):
            j=(i+1)%16
            socket.faces.new((a[j],a[i],b[i],b[j]))

    # Independent gun hose connection on the cabinet side.
    cyl(steel,(0.405,hose.y,hose.z),(1,0,0),0.041,0.012,16)
    cyl(steel,((0.406+hose.x)/2,hose.y,hose.z),(1,0,0),0.014,hose.x-0.406,14)
    cyl(steel,(hose.x-0.032,hose.y,hose.z),(1,0,0),0.023,0.022,6)

    parts = [sump.mesh_object(mat.replace("sump_","").replace("_mat","")+"Parts",
                              bm, visuals, bpy.data.materials[mat], 36)
             for mat,bm in batches.items()]
    sump.uv_unwrap(parts)
    for part in parts:
        texture_prep.fs25_uv_unwrap._rescale(part)
        texture_prep.add_uv1(part, shape_method="AABB")
    bpy.ops.object.select_all(action="DESELECT")


if __name__=="__main__":
    build()




