"""Rebuild the stationary dispenser around its saved FS25 and ADS nodes.
Run inside the dispenser .blend. The padded holster, fitted strap, fluid names
and moving/display states follow the reference scene. No GLB imports required.
"""
import math
import sys
from pathlib import Path
import bpy
import bmesh
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(bpy.data.filepath).resolve().parents[1] / "blender_scripts"))
import build_fluid_change_station_dispenser as guide
import build_fluid_change_station_sump as machinery
import fs25_texture_prep as texture


def restore_frame_and_plate():
    """Restore the approved GPT1 frame and mount one fixed plate for all fluids."""
    source = Path(__file__).resolve().parents[1] / "dispensers" / "fluidChangeStationDispenser_GPT1.blend"
    frame = bpy.data.objects["frame"]
    with bpy.data.libraries.load(str(source), link=False) as (available, imported):
        imported.objects = ["frame"]
    reference = imported.objects[0]
    mesh = reference.data.copy()
    for i, material in enumerate(mesh.materials):
        mesh.materials[i] = bpy.data.materials[material.name.split(".")[0]]
    old = frame.data
    frame.data = mesh
    frame.matrix_local = reference.matrix_local.copy()
    bpy.data.objects.remove(reference, do_unlink=True)
    if old.users == 0:
        bpy.data.meshes.remove(old)
    mesh.name = "dispenserFrame"

    # Match the proportions of the OD-500 plate and leave clearance above the pump.
    existing = bpy.data.objects.get("dispenserNameplate")
    if existing:
        old = existing.data
        bpy.data.objects.remove(existing, do_unlink=True)
        if not old.users:
            bpy.data.meshes.remove(old)
    bm = bmesh.new()
    guide.add_box(bm, (0.570, 0.006, 0.151), (0, 0.374, 1.502))
    guide.bevel_mesh(bm, 0.002)
    ink = bmesh.new()
    guide.add_box(ink, (0.0025, 0.0005, 0.062), (-0.056, 0.3706, 1.516))
    for body, left, bottom, width, height, font, spacing in (
        ("ADS", -0.255, 1.494, 0.134, 0.045, "ariblk.ttf", 1),
        ("POWER", -0.031, 1.522, 0.092, 0.014, "arialbd.ttf", 1.25),
        ("TOOLS", -0.031, 1.492, 0.085, 0.014, "arialbd.ttf", 1.25),
        ("FD-200 / STATIONARY FLUID DISPENSER", -0.255, 1.449, 0.394, 0.012, "consola.ttf", 1),
    ):
        curve = bpy.data.curves.new("plateMarking", "FONT")
        curve.body, curve.resolution_u, curve.space_character = body, 2, spacing
        font_path = Path("C:/Windows/Fonts") / font
        if font_path.is_file():
            curve.font = bpy.data.fonts.load(str(font_path), check_existing=True)
        tmp = bpy.data.objects.new("plateMarking", curve)
        bpy.context.scene.collection.objects.link(tmp)
        glyphs = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        xs, ys = ([v.co[k] for v in glyphs.vertices] for k in (0, 1))
        scale = Matrix.Diagonal((width/(max(xs)-min(xs)), height/(max(ys)-min(ys)), 1, 1))
        glyphs.transform(Matrix.Translation((left, 0.3704, bottom)) @ Matrix.Rotation(math.pi/2, 4, "X")
                         @ scale @ Matrix.Translation((-min(xs), -min(ys), 0)))
        ink.from_mesh(glyphs)
        bpy.data.meshes.remove(glyphs)
        bpy.data.objects.remove(tmp, do_unlink=True)
        bpy.data.curves.remove(curve)
    accent = bmesh.new()
    guide.add_box(accent, (0.062, 0.0005, 0.006), (-0.223, 0.3706, 1.557))
    for part, index in ((ink, 1), (accent, 2)):
        temp = bpy.data.meshes.new("plateDetails")
        part.to_mesh(temp)
        part.free()
        for face in temp.polygons:
            face.material_index = index
        bm.from_mesh(temp)
        bpy.data.meshes.remove(temp)
    plate = guide.mesh_object("dispenserNameplate", bm, bpy.data.objects["visuals"], bpy.data.materials["disp_text_mat"])
    for name in ("disp_text_light_mat", "disp_pump_mat"):
        plate.data.materials.append(bpy.data.materials[name])
    guide.uv_unwrap([plate])
    texture.add_uv1(plate, shape_method="AABB")


def build():
    objects = bpy.data.objects
    changed = []
    def box(bm, center, dims, bevel=0):
        verts = bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation(center)
                                      @ Matrix.Diagonal((*dims,1)))["verts"]
        if bevel:
            edges = list({e for v in verts for e in v.link_edges})
            bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)

    def replace(name, bm, material, angle=None):
        obj = objects[name]
        old = obj.data
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        obj.data = mesh
        mesh.materials.append(bpy.data.materials[material])
        if angle is not None:
            for poly in mesh.polygons:
                poly.use_smooth = True
            mesh.set_sharp_from_angle(angle=math.radians(angle))
        if old.users==0:
            bpy.data.meshes.remove(old)
        changed.append(obj)
        return obj

    paint, steel = "disp_frame_mat", "disp_steel_mat"
    restore_frame_and_plate()

    # Shallow containment pan with an inset removable slatted deck.
    bm = bmesh.new()
    box(bm,(0,0,0.018),(0.96,0.86,0.036),0.006)
    for x in (-0.470,0.470):
        box(bm,(x,0,0.069),(0.020,0.860,0.102),0.003)
    for y in (-0.420,0.420):
        box(bm,(0,y,0.069),(0.920,0.020,0.102),0.003)
    replace("dripTray",bm,paint)
    bm = bmesh.new()
    for i in range(22):
        box(bm,(-0.438+i*0.0417,0,0.109),(0.018,0.810,0.022))
    for y in (-0.363,0,0.363):
        box(bm,(0,y,0.091),(0.916,0.022,0.015))
    replace("trayGrate",bm,steel)

    # One spun exterior per selectable fallback drum. Chamfered shoulders and
    # shallow rolling hoops supply the silhouette without intersecting rings.
    for key,_,_,mat,_ in guide.FLUIDS:
        bm = bmesh.new()
        rings=[]
        for radius,z in ((0.281,0),(0.295,0.009),(0.293,0.019),(0.291,0.269),
                         (0.300,0.282),(0.291,0.295),(0.291,0.573),(0.300,0.586),
                         (0.282,0.599),(0.282,0.861),(0.294,0.878),(0.282,0.873)):
            rings.append([bm.verts.new((radius*math.cos(math.tau*i/20),radius*math.sin(math.tau*i/20),z))
                          for i in range(20)])
        for a,b in zip(rings,rings[1:]):
            for i in range(20):
                j=(i+1)%20
                bm.faces.new((a[i],a[j],b[j],b[i]))
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
        replace("fcs_drum_"+key,bm,mat,34)

    # Pump-local coordinates keep the meter face and hose connections aligned.
    bm=bmesh.new()
    box(bm,(0,-0.043,0),(0.304,0.090,0.216),0.013)
    box(bm,(0,-0.108,0),(0.320,0.044,0.235),0.011)
    for x in (-0.104,-0.069,-0.034,0.001,0.036,0.071,0.106):
        box(bm,(x,-0.131,-0.069),(0.013,0.008,0.042),0.003)
    replace("pumpHousing",bm,"disp_pump_mat")
    bm=bmesh.new()
    box(bm,(0,-0.133,0.037),(0.28,0.008,0.139),0.003)
    replace("displayScreen",bm,"disp_screen_mat")
    bm=bmesh.new()
    end=objects["pumpBox"].matrix_world.inverted() @ objects["hoseStart"].matrix_world.translation
    for start,stop,radius,sides in ((-0.034,-0.019,0.014,12),(-0.020,-0.009,0.017,6),(-0.010,-0.002,0.011,12)):
        guide.add_cyl(bm,radius,stop-start,sides,Matrix.Translation(end+Vector(((start+stop)/2,0,0)))
                      @ Matrix.Rotation(math.pi/2,4,"Y"))
    # Open mouth at the ADS hose origin.
    inner,outer=[],[]
    for i in range(12):
        a=math.tau*i/12
        for ring,r in ((inner,0.0075),(outer,0.011)):
            ring.append(bm.verts.new(end+Vector((0,r*math.cos(a),r*math.sin(a)))))
    for i in range(12):
        j=(i+1)%12
        bm.faces.new((outer[i],outer[j],inner[j],inner[i]))
    # Bridge the projecting lip to the sleeve.
    collar=[bm.verts.new(v.co-Vector((0.002,0,0))) for v in outer]
    for i in range(12):
        j=(i+1)%12
        bm.faces.new((collar[i],collar[j],outer[j],outer[i]))
    guide.add_cyl(bm,0.026,0.022,8,Matrix.Translation((0.11,-0.065,-0.124)))
    replace("pumpFittings",bm,steel,36)

    bm=bmesh.new()
    machinery.add_pipe_run(bm,[(0.17,0,0.885),(0.17,0,0.976),(0.17,0.295,0.976),
                              (0.17,0.295,1.027)],0.013,bend=0.024,segs=10,arc_steps=4,fittings=False)
    guide.add_cyl(bm,0.029,0.037,8,Matrix.Translation((0.17,0,0.905)))
    replace("suctionLance",bm,steel,40)

    # The mounting hardware is fixed; all four signs occupy this same position.
    for key,_,mat,_,_ in guide.FLUIDS:
        bm=bmesh.new()
        box(bm,(0,0.373,1.70),(0.800,0.010,0.211),0.003)
        replace("sign_"+key,bm,mat)
        bolt=objects.get("signFasteners_"+key)
        if bolt:
            bpy.data.objects.remove(bolt,do_unlink=True)
    hardware=objects.get("headerFasteners")
    if hardware is None:
        hardware=guide.mesh_object("headerFasteners",bmesh.new(),objects["visuals"])
    bm=bmesh.new()
    for x in (-0.381,0.381):
        for z in (1.62,1.78):
            guide.add_cyl(bm,0.005,0.003,6,Matrix.Translation((x,0.3675,z)) @ Matrix.Rotation(math.pi/2,4,"X"))
    replace("headerFasteners",bm,steel)
    # ADS switches whole glyphs independently. Reuse the same local mesh for
    # each of the three columns so the exporter can instance identical shapes.
    for v in range(10):
        glyph=replace("digit1_%d"%v,guide.meter_digit(v),"disp_segment_mat")
        for col in (2,3):
            obj=objects["digit%d_%d"%(col,v)]
            old=obj.data
            obj.data=glyph.data
            if old.users==0:
                bpy.data.meshes.remove(old)

    guide.uv_unwrap(changed)
    for obj in changed:
        if obj.data.users==1:
            texture.add_uv1(obj,shape_method="AABB")
    bpy.ops.object.select_all(action="DESELECT")


if __name__=="__main__":
    build()
