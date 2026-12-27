"""
FS25 Fluid Change Station - stationary ADS fluid dispenser (Blender 5.3 + GIANTS I3D Exporter 10.0.2)

One i3d shared by the four dispensers on the back of the station (motor oil, UTTO,
hydraulic oil, coolant). The vehicle XML picks the fluid; the Lua shows the matching
sign, and ADS shows the matching drum band.

Build it in its own .blend (this script clears the scene). Origin = ground centre.
Blender Z-up, front (gun side, facing the pan) = -Y. The exporter converts to Y-up,
so the front becomes +Z in game.

dispenserComponent             (component: kinematic compound collision, non-renderable; fixed in place)
  barrel                       200 l drum, shown by ADS while it holds fluid
     drumShell                 bungs + suction lance into the bung
     labels                    fcs_drum_<fluid> painted drum bodies, ADS colours (fallback only: in game
                               FluidChangeStationDispenser.lua loads ADS's own oilDispenserDrum.i3d
                               into "barrel", with its labels, and hides these)
  gunNode                      ADS oil gun holder
  hoseStart                    gun hose leaves the pump here
  playerTrigger                hand tool holder trigger
  signs                        sign_<fluid> plates with lettering (Lua shows one)
  visuals/                     drip tray, frame, backboard, pump box, display, holster
     pumpBox/pumpDisplay       ADS litre meter: digit<i>_<v>, unitL, bar1..5, ledPump, ledLow
                               (hidden at start: the export patch sets visibility="false")
"""

import math
import bpy
import bmesh
from mathutils import Matrix, Vector

OUT_DIR = r"C:\Users\James\Documents\ModWork\FS25_FluidChangeStation\dispensers"
THRIXEL_DIR = r"C:\Users\James\Documents\ModWork\FS25_FluidChangeStation\thrixel"
FRAME_GLB = THRIXEL_DIR + r"\dispenser_frame.glb"          # Thrixel b1758313 (976 tris)
TRAY_GLB = THRIXEL_DIR + r"\dispenser_drip_tray.glb"       # Thrixel 486419d7 (1,200 tris)

W, D, H = 1.0, 0.9, 1.9            # overall footprint / height
TRAY_H = 0.12
DRUM_R, DRUM_H = 0.293, 0.88
DRUM_Y = 0.02                      # drum centre (slightly behind middle)
BOARD_Y = 0.38                     # front face of the backboard
PUMP_Z = 1.26                      # pump box centre height
ADS_DRUM_TOP = 0.91                # top of the ADS drum (oilDispenserDrum.i3d) above its bottom
# ADS oilDispenserDrum.i3d as loaded into "barrel" at runtime (measured in Blender 2026-12-08): centred on the
# barrel node, shell radius 0.2827, rolling hoops r 0.2934 at z 0.287-0.304 and 0.595-0.615, quality label on the
# front at z 0.326-0.574. The strap sits on the plain shell above the upper hoop, clear of the label.
ADS_DRUM_R = 0.2827
STRAP_Z = 0.70                     # strap centre height above the barrel node (drum bottom)
# key (ADS label key), sign text, sign material, drum paint material, sign text material.
# Drum paints match the ADS drums (objects/oilBarrel/oilBarrelDrum.i3d, mat_drum_<fluid>):
# motor oil black, UTTO red, hydraulic silver, coolant blue. Signs use the same paint.
FLUIDS = [
    ("motor_oil", "MOTOR OIL", "disp_drum_mat", "disp_drum_mat", "disp_text_light_mat"),
    ("transmission_oil", "UTTO", "disp_label_utto_mat", "disp_label_utto_mat", "disp_text_light_mat"),
    ("hydraulic_oil", "HYDRAULIC", "disp_label_hydraulic_mat", "disp_label_hydraulic_mat", "disp_text_mat"),
    ("coolant", "COOLANT", "disp_label_coolant_mat", "disp_label_coolant_mat", "disp_text_light_mat"),
]

BIT = lambda b: 1 << b
VEHICLE_GROUP = BIT(2) | BIT(16)
VEHICLE_MASK = 0xFE3FFB83
TRIGGER_GROUP = BIT(29)
PLAYER_MASK = BIT(20)

HIDDEN_AT_START = []               # node names the export patch hides


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.curves):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)


def material(name, rgb, metallic=0.0, roughness=0.6):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Emission Color"].default_value = (0, 0, 0, 1)
    mat.diffuse_color = (*rgb, 1.0)
    return mat


def empty(name, parent=None, loc=(0, 0, 0)):
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "PLAIN_AXES"
    ob.empty_display_size = 0.15
    ob.location = loc
    bpy.context.scene.collection.objects.link(ob)
    if parent:
        ob.parent = parent
    return ob


def mesh_object(name, bm, parent, mat=None, smooth_angle=None, loc=(0, 0, 0)):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    ob.location = loc
    if mat:
        me.materials.append(mat)
    if smooth_angle is not None:
        for p in me.polygons:
            p.use_smooth = True
        me.set_sharp_from_angle(angle=math.radians(smooth_angle))
    return ob


def add_box(bm, size, loc):
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(loc) @ Matrix.Diagonal((*size, 1.0)))


def add_box_mm(bm, lo, hi):
    add_box(bm, [h - l for l, h in zip(lo, hi)], [(l + h) / 2 for l, h in zip(lo, hi)])


def add_cyl(bm, r, depth, segs, mtx, r2=None):
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=r, radius2=r if r2 is None else r2, depth=depth, matrix=mtx)


def bevel_mesh(bm, width, segments=1):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    sharp = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > math.radians(30)]
    if sharp:
        bmesh.ops.bevel(bm, geom=sharp, offset=width, segments=segments, affect="EDGES", profile=0.5)


def rigid(ob, group, mask, dynamic=False, kinematic=False, compound=False, trigger=False):
    ob["i3D_static"] = not (dynamic or kinematic)
    ob["i3D_dynamic"] = dynamic
    ob["i3D_kinematic"] = kinematic
    ob["i3D_compound"] = compound
    ob["i3D_compoundChild"] = False
    ob["i3D_collision"] = True
    ob["i3D_trigger"] = trigger
    ob["i3D_collisionFilterGroup"] = str(group)
    ob["i3D_collisionFilterMask"] = str(mask)
    ob["i3D_nonRenderable"] = True
    ob["i3D_castsShadows"] = False
    ob["i3D_receiveShadows"] = False
    ob.display_type = "WIRE"


def text_object(name, text, size, parent, mat, loc):
    """Flat lettering as a mesh. Default rotation stands it up facing -Y."""
    cu = bpy.data.curves.new(name + "_txt", type="FONT")
    cu.body = text
    cu.size = size
    cu.resolution_u = 4
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    tmp = bpy.data.objects.new(name + "_tmp", cu)
    bpy.context.scene.collection.objects.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.curves.remove(cu)
    me.name = name
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    ob.location = loc
    ob.rotation_euler.x = math.radians(90)
    if mat:
        me.materials.clear()
        me.materials.append(mat)
    return ob


def drum_body():
    """Spin a single exterior profile for the chimes and rolled hoops."""
    bm = bmesh.new()
    profile = [(DRUM_R + 0.001, 0), (DRUM_R + 0.004, 0.006),
               (DRUM_R + 0.004, 0.016), (DRUM_R, 0.023)]
    for z in (DRUM_H * 0.33, DRUM_H * 0.66):
        profile.extend(((DRUM_R, z - 0.012), (DRUM_R + 0.008, z - 0.005),
                        (DRUM_R + 0.008, z + 0.005), (DRUM_R, z + 0.012)))
    profile.extend((r, DRUM_H - z) for r, z in reversed(profile[:4]))
    sides = 24
    rings = [
        [bm.verts.new((r * math.cos(a), r * math.sin(a), z))
         for a in (math.tau * i / sides for i in range(sides))]
        for r, z in profile
    ]
    for lower, upper in zip(rings, rings[1:]):
        for i in range(sides):
            j = (i + 1) % sides
            bm.faces.new((lower[i], lower[j], upper[j], upper[i]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    return bm


def meter_digit(value):
    """A flat seven-segment glyph facing the front of the display."""
    layouts = ("abcdef", "bc", "abdeg", "abcdg", "bcfg",
               "acdfg", "acdefg", "abc", "abcdefg", "abcdfg")
    segments = (
        (0, 0.018, False), (0.011, 0.009, True), (0.011, -0.009, True),
        (0, -0.018, False), (-0.011, -0.009, True), (-0.011, 0.009, True),
        (0, 0, False),
    )
    outline = ((-0.008, 0), (-0.006, -0.0018), (0.006, -0.0018),
               (0.008, 0), (0.006, 0.0018), (-0.006, 0.0018))
    bm = bmesh.new()
    for name, (x, z, vertical) in zip("abcdefg", segments):
        if name in layouts[value]:
            points = [(-v, u) if vertical else (u, v) for u, v in outline]
            bm.faces.new([bm.verts.new((x + u, 0, z + v)) for u, v in points])
    return bm


def uv_unwrap(objects):
    """Box projection at 1 m per UV unit, without operators (works with no viewport)."""
    for ob in objects:
        if ob.type != "MESH" or len(ob.data.polygons) == 0:
            continue
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            for loop in f.loops:
                co = loop.vert.co
                if ax == 0:
                    loop[uv].uv = (co.y, co.z)
                elif ax == 1:
                    loop[uv].uv = (co.x, co.z)
                else:
                    loop[uv].uv = (co.x, co.y)
        bm.to_mesh(me)
        bm.free()


# ---- Thrixel low-poly parts (frame, drip tray); procedural fallback when a GLB is missing
THRIXEL_MATS = {                    # Thrixel material name token -> dispenser material
    "polyethylene": "disp_rubber_mat", "blue": "disp_frame_mat", "enamel": "disp_frame_mat",
    "zinc": "disp_steel_mat", "gunmetal": "disp_steel_mat", "steel": "disp_steel_mat",
}


def import_glb_fit(path, lo_t, hi_t, groups, parent, omit_parts=()):
    """Import a Thrixel GLB, scale/move its whole bounding box onto lo_t..hi_t
    (per axis) and join its parts into one object per group (groups: object
    name -> predicate on the part's lower-case material name). None if missing."""
    import os
    if not os.path.exists(path):
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    keep = [o for o in new if o.type == "MESH"]
    for o in keep:
        o.data = o.data.copy()
        o.data.transform(o.matrix_world)
    for o in new:
        if o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    co = [v.co for o in keep for v in o.data.vertices]
    lo = Vector([min(c[i] for c in co) for i in range(3)])
    hi = Vector([max(c[i] for c in co) for i in range(3)])
    s = [(hi_t[i] - lo_t[i]) / (hi[i] - lo[i]) for i in range(3)]
    mtx = Matrix.Translation(lo_t) @ Matrix.Diagonal((s[0], s[1], s[2], 1.0)) @ Matrix.Translation(-lo)
    out = []
    for name, pred in groups.items():
        part = [o for o in keep if not any(token in o.name.lower() for token in omit_parts)
                and pred((o.data.materials[0].name if o.data.materials and o.data.materials[0] else "").lower())]
        keep = [o for o in keep if o not in part]
        if not part:
            continue
        for o in part:
            o.parent = None
            o.matrix_world = Matrix.Identity(4)
            o.data.transform(mtx)
            for i, m in enumerate(o.data.materials):
                mname = (m.name if m else "").lower()
                target = next((v for k, v in THRIXEL_MATS.items() if k in mname), "disp_frame_mat")
                o.data.materials[i] = bpy.data.materials[target]
        obj = part[0]
        with bpy.context.temp_override(active_object=obj, selected_editable_objects=part, object=obj):
            bpy.ops.object.join()
        obj.name = obj.data.name = name
        while len(obj.data.uv_layers) > 1:
            obj.data.uv_layers.remove(obj.data.uv_layers[-1])
        for p in obj.data.polygons:
            p.use_smooth = True
        obj.data.set_sharp_from_angle(angle=math.radians(30))
        obj.parent = parent
        out.append(obj)
    for o in keep:
        bpy.data.objects.remove(o, do_unlink=True)
    for me in list(bpy.data.meshes):
        if me.users == 0:
            bpy.data.meshes.remove(me)
    for m in list(bpy.data.materials):
        if m.users == 0 and not m.name.startswith("disp_"):
            bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
    return out


def build_tray_procedural(hx, hy, visuals, m_frame, m_steel):
    meshes = []
    bm = bmesh.new()
    add_box_mm(bm, (-hx, -hy, 0.0), (hx, hy, 0.02))                                   # floor
    for s in (-1, 1):
        add_box_mm(bm, (s * hx - 0.015, -hy, 0.0), (s * hx + 0.015, hy, TRAY_H))       # side walls
        add_box_mm(bm, (-hx, s * hy - 0.015, 0.0), (hx, s * hy + 0.015, TRAY_H))
    bevel_mesh(bm, 0.003)
    meshes.append(mesh_object("dripTray", bm, visuals, m_frame, 30))
    bm = bmesh.new()
    n = 18
    for i in range(n + 1):                                                            # grate bars
        x = -hx + 0.02 + i * (2 * hx - 0.04) / n
        add_box_mm(bm, (x - 0.003, -hy + 0.02, TRAY_H - 0.03), (x + 0.003, hy - 0.02, TRAY_H - 0.002))
    for y in (-hy + 0.05, 0.0, hy - 0.05):
        add_box_mm(bm, (-hx + 0.02, y - 0.004, TRAY_H - 0.03), (hx - 0.02, y + 0.004, TRAY_H - 0.01))
    meshes.append(mesh_object("trayGrate", bm, visuals, m_steel))
    return meshes


def build_frame_procedural(px, py, visuals, m_frame):
    meshes = []
    bm = bmesh.new()
    for s in (-1, 1):
        add_box_mm(bm, (s * px - 0.03, py - 0.03, TRAY_H), (s * px + 0.03, py + 0.03, H - 0.02))   # posts
        add_box_mm(bm, (s * px - 0.03, py - 0.30, TRAY_H), (s * px + 0.03, py + 0.03, TRAY_H + 0.05))  # feet
    add_box_mm(bm, (-px - 0.03, py - 0.03, H - 0.06), (px + 0.03, py + 0.03, H))    # top rail
    add_box_mm(bm, (-px, BOARD_Y, 0.55), (px, BOARD_Y + 0.015, H - 0.06))            # backboard
    bevel_mesh(bm, 0.004)
    meshes.append(mesh_object("frame", bm, visuals, m_frame, 30))
    return meshes


def build_drum_strap(barrel, visuals, steel):
    """Taut webbing runs tangentially to the drum. Fixed anchors stay with the frame."""
    webbing = material("disp_webbing_mat", (0.069, 0.069, 0.069), roughness=0.92)
    anchor_x, anchor_y = 0.458, BOARD_Y - DRUM_Y - 0.018
    z = STRAP_Z
    radius = ADS_DRUM_R + 0.002
    angle = math.atan2(anchor_y, anchor_x) - math.acos(radius / math.hypot(anchor_x, anchor_y))
    start = -math.pi - angle
    path = [Vector((-anchor_x, anchor_y))]
    for i in range(17):
        a = start + (angle - start) * i / 16
        path.append(Vector((radius * math.cos(a), radius * math.sin(a))))
    path.append(Vector((anchor_x, anchor_y)))
    bm = bmesh.new()
    rings = []
    for i, p in enumerate(path):
        tangent = (path[min(i+1, len(path)-1)] - path[max(i-1, 0)]).normalized()
        outward = Vector((tangent.y, -tangent.x))
        ring = []
        for thickness, height in ((0, -0.025), (0.003, -0.025), (0.003, 0.025), (0, 0.025)):
            edge = p + thickness * outward
            ring.append(bm.verts.new((edge.x, edge.y, z + height)))
        rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(rings[0])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    strap = mesh_object("retainingStrap", bm, barrel, webbing, 35)
    bm = bmesh.new()
    for height in (-0.029, 0.029):
        add_box(bm, (0.067, 0.009, 0.007), (0, 0, height))
    for x in (-0.030, 0, 0.030):
        add_box(bm, (0.007, 0.010, 0.052), (x, 0, 0))
    buckle_angle = math.radians(-65)
    buckle = mesh_object("strapBuckle", bm, strap, steel,
                         loc=((radius+0.006)*math.cos(buckle_angle),
                              (radius+0.006)*math.sin(buckle_angle), z))
    buckle.rotation_euler.z = buckle_angle + math.pi/2
    bm = bmesh.new()
    for side in (-1, 1):
        add_box(bm, (0.035, 0.042, 0.066),
                (side*anchor_x, DRUM_Y+anchor_y+0.016, TRAY_H+z))
    bevel_mesh(bm, 0.003)
    anchors = mesh_object("strapAnchors", bm, visuals, steel)
    return [strap, buckle, anchors]


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------
def add_hose_union(bm, end):
    """Pump-side hex union with a recessed bore at the ADS hose origin."""
    rings = []
    # Axial offsets are measured back from the hose connection, in metres.
    for offset, radius, hexagonal in (
        (-0.028, 0.014, False), (-0.019, 0.014, False),
        (-0.018, 0.017, True), (-0.010, 0.017, True),
        (-0.0085, 0.014, True), (-0.0085, 0.0105, False),
        (-0.002, 0.0105, False), (-0.001, 0.0115, False),
        (0.0, 0.0115, False), (0.0, 0.0075, False), (-0.005, 0.0075, False),
    ):
        ring = []
        for i in range(12):
            angle = math.tau * i / 12
            r = radius * math.cos(math.pi/6) if hexagonal and i % 2 else radius
            ring.append(bm.verts.new(end + Vector((offset, r*math.cos(angle), r*math.sin(angle)))))
        rings.append(ring)
    bm.faces.new(list(reversed(rings[0])))
    for first, second in zip(rings, rings[1:]):
        for i in range(12):
            j = (i + 1) % 12
            bm.faces.new((first[i], first[j], second[j], second[i]))
    bm.faces.new(rings[-1])


def pump_enclosure():
    """Cast rear shell, recessed gasket and removable front cover in one mesh."""
    bm = bmesh.new()
    for z in (-0.052, -0.069, -0.086):
        add_box(bm, (0.188, 0.008, 0.006), (0, -0.132, z))
    bevel_mesh(bm, 0.002)
    previous = None
    for y, width, height, corner, gasket in (
        (0.000, 0.148, 0.107, 0.018, False),
        (-0.011, 0.157, 0.116, 0.020, False),
        (-0.089, 0.160, 0.120, 0.021, False),
        (-0.094, 0.156, 0.116, 0.018, False),
        (-0.099, 0.156, 0.116, 0.018, True),
        (-0.103, 0.161, 0.121, 0.021, False),
        (-0.122, 0.161, 0.121, 0.021, False),
        (-0.130, 0.153, 0.113, 0.018, False),
    ):
        w, h, c = width, height, corner
        outline = ((-w+c, -h), (w-c, -h), (w, -h+c), (w, h-c),
                   (w-c, h), (-w+c, h), (-w, h-c), (-w, -h+c))
        ring = [bm.verts.new((x, y, z)) for x, z in outline]
        if previous is None:
            bm.faces.new(list(reversed(ring)))
        else:
            for i in range(len(ring)):
                j = (i + 1) % len(ring)
                face = bm.faces.new((previous[i], previous[j], ring[j], ring[i]))
                face.material_index = int(gasket)
        previous = ring
    bm.faces.new(previous)
    return bm


def build():
    clear_scene()
    HIDDEN_AT_START.clear()
    m_frame = material("disp_frame_mat", (0.035, 0.085, 0.17), 0.3, 0.45)
    m_steel = material("disp_steel_mat", (0.55, 0.56, 0.58), 0.9, 0.35)
    m_drum = material("disp_drum_mat", (0.06, 0.065, 0.07), 0.3, 0.5)
    m_rubber = material("disp_rubber_mat", (0.025, 0.025, 0.025), 0.0, 0.85)
    m_pump = material("disp_pump_mat", (0.45, 0.03, 0.01), 0.3, 0.5)
    m_screen = material("disp_screen_mat", (0.01, 0.012, 0.012), 0.0, 0.1)
    m_seg = material("disp_segment_mat", (0.10, 0.85, 0.20), 0.0, 0.3)
    m_low = material("disp_led_low_mat", (0.90, 0.10, 0.05), 0.0, 0.3)
    m_labels = {
        "disp_text_mat": material("disp_text_mat", (0.02, 0.02, 0.02), 0.0, 0.5),
        "disp_text_light_mat": material("disp_text_light_mat", (0.80, 0.80, 0.80), 0.0, 0.5),
        "disp_drum_mat": m_drum,
        "disp_label_utto_mat": material("disp_label_utto_mat", (0.20, 0.0314, 0.0235), 0.3, 0.5),
        "disp_label_hydraulic_mat": material("disp_label_hydraulic_mat", (0.42, 0.44, 0.47), 0.6, 0.4),
        "disp_label_coolant_mat": material("disp_label_coolant_mat", (0.0157, 0.0863, 0.2588), 0.3, 0.5),
    }
    m_text = m_labels["disp_text_mat"]

    # ---- component (collision root)
    bm = bmesh.new()
    add_box_mm(bm, (-W / 2, -D / 2, 0), (W / 2, D / 2, H))
    comp = mesh_object("dispenserComponent", bm, None)
    rigid(comp, VEHICLE_GROUP, VEHICLE_MASK, kinematic=True, compound=True)   # fixture: never moves
    meshes = []

    # ---- barrel (drum), visible while filled
    barrel = empty("barrel", comp, (0, DRUM_Y, TRAY_H))
    bm = bmesh.new()                                                       # bungs (drum body is per fluid, below)
    add_cyl(bm, 0.03, 0.015, 12, Matrix.Translation((0.17, 0, DRUM_H)))
    add_cyl(bm, 0.022, 0.015, 12, Matrix.Translation((-0.17, 0, DRUM_H)))
    meshes.append(mesh_object("drumShell", bm, barrel, m_drum, 35))
    # suction lance from the bung up to the pump (part of the drum: it goes with it)
    bm = bmesh.new()
    inlet_y = BOARD_Y - 0.065 - DRUM_Y            # pump inlet, in drum space
    lance_z = max(DRUM_H, ADS_DRUM_TOP)           # the lance sits on the ADS drum loaded in game
    run_z = lance_z + 0.06
    top_z = PUMP_Z - 0.12 - TRAY_H                # pump housing bottom, in drum space
    add_cyl(bm, 0.035, 0.03, 12, Matrix.Translation((0.17, 0, lance_z + 0.015)))          # bung adapter
    add_cyl(bm, 0.014, run_z - lance_z, 12, Matrix.Translation((0.17, 0, (lance_z + run_z) / 2)))
    add_cyl(bm, 0.014, inlet_y, 12,
            Matrix.Translation((0.17, inlet_y / 2, run_z)) @ Matrix.Rotation(math.radians(90), 4, "X"))
    add_cyl(bm, 0.014, top_z - run_z + 0.01, 12, Matrix.Translation((0.17, inlet_y, (run_z + top_z) / 2)))
    for p in ((0.17, 0, run_z), (0.17, inlet_y, run_z)):
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6, radius=0.017, matrix=Matrix.Translation(p))
    meshes.append(mesh_object("suctionLance", bm, meshes[-1], m_steel, 40))
    labels = empty("labels", barrel)
    for key, _, _, drum_mat, _ in FLUIDS:
        meshes.append(mesh_object("fcs_drum_" + key, drum_body(), labels, m_labels[drum_mat], 35))

    # ---- gun holder, hose start, trigger
    gun = empty("gunNode", comp, (0.40, BOARD_Y - 0.26, 1.05))   # gun tail (holder +0.23 m) clears the board
    hose_start = empty("hoseStart", comp, (0.24, BOARD_Y - 0.09, PUMP_Z))
    bm = bmesh.new()
    add_box(bm, (2.0, 2.0, 2.0), (0, -0.6, 1.0))
    trig = mesh_object("playerTrigger", bm, comp)
    rigid(trig, TRIGGER_GROUP, PLAYER_MASK, kinematic=True, trigger=True)

    # ---- signs (Lua shows the one of the station's fluid)
    signs = empty("signs", comp)
    for key, text, mat_name, _, text_mat in FLUIDS:
        bm = bmesh.new()
        add_box_mm(bm, (-0.40, BOARD_Y - 0.012, 1.58), (0.40, BOARD_Y - 0.002, 1.82))
        bevel_mesh(bm, 0.003)
        sign = mesh_object("sign_" + key, bm, signs, m_labels[mat_name], 30)
        meshes.append(sign)
        meshes.append(text_object("signText_" + key, text, 0.15 if len(text) < 8 else 0.115, sign, m_labels[text_mat],
                                  (0, BOARD_Y - 0.0125, 1.70)))
        bm = bmesh.new()
        for x in (-0.371, 0.371):
            for z in (1.61, 1.79):
                add_cyl(bm, 0.006, 0.003, 6, Matrix.Translation((x, BOARD_Y - 0.013, z))
                        @ Matrix.Rotation(math.pi / 2, 4, "X"))
        meshes.append(mesh_object("signFasteners_" + key, bm, sign, m_steel))

    visuals = empty("visuals", comp)
    # ---- drip tray with grate (Thrixel low poly, procedural fallback)
    hx, hy = W / 2 - 0.02, D / 2 - 0.02
    tray = import_glb_fit(TRAY_GLB, Vector((-hx, -hy, 0.0)), Vector((hx, hy, TRAY_H)),
                          {"dripTray": lambda m: "zinc" not in m, "trayGrate": lambda m: "zinc" in m}, visuals)
    if tray:
        meshes += tray
    else:
        meshes += build_tray_procedural(hx, hy, visuals, m_frame, m_steel)

    # ---- frame: posts, rails, backboard, drum restraint (Thrixel low poly, procedural fallback)
    px, py = W / 2 - 0.05, BOARD_Y + 0.04
    frame = import_glb_fit(FRAME_GLB, Vector((-W / 2 + 0.01, DRUM_Y - DRUM_R - 0.035, TRAY_H)),
                           Vector((W / 2 - 0.01, BOARD_Y + 0.04, H)),
                           {"frame": lambda m: not any(k in m for k in ("zinc", "gunmetal"))},
                           visuals, omit_parts=("restraint outrigger", "flush nose plug", "welded arm socket"))
    if frame:
        meshes += frame
    else:
        meshes += build_frame_procedural(px, py, visuals, m_frame)
    meshes += build_drum_strap(barrel, visuals, m_steel)

    # ---- pump box on the backboard
    pump = empty("pumpBox", visuals, (0.06, BOARD_Y, PUMP_Z))
    housing = mesh_object("pumpHousing", pump_enclosure(), pump, m_pump)
    housing.data.materials.append(m_rubber)
    meshes.append(housing)
    bm = bmesh.new()
    add_cyl(bm, 0.03, 0.02, 12, Matrix.Translation((0.11, -0.065, -0.13)))                                        # inlet
    add_hose_union(bm, hose_start.location - pump.location)
    for x in (-0.143, 0.143):
        for z in (-0.088, 0.089):
            add_cyl(bm, 0.004, 0.003, 6, Matrix.Translation((x, -0.131, z))
                    @ Matrix.Rotation(math.pi / 2, 4, "X"))
    meshes.append(mesh_object("pumpFittings", bm, pump, m_steel, 40))
    bm = bmesh.new()
    add_box_mm(bm, (-0.14, -0.137, -0.023), (0.139, -0.128, 0.10))
    bevel_mesh(bm, 0.003)
    meshes.append(mesh_object("displayScreen", bm, pump, m_screen))
    bm = bmesh.new()
    add_box_mm(bm, (0.064, -0.138, -0.01), (0.067, -0.136, 0.086))
    meshes.append(mesh_object("displayDivider", bm, pump, m_steel))

    # ADS litre meter (names read by ADS_OilBarrels.collectMeter)
    disp = empty("pumpDisplay", pump, (0, -0.139, 0))
    for i in range(1, 4):
        holder = empty("digit%d" % i, disp, (-0.115 + (i - 1) * 0.045, 0, 0.055))
        for v in range(10):
            ob = mesh_object("digit%d_%d" % (i, v), meter_digit(v), holder, m_seg)
            HIDDEN_AT_START.append(ob.name)
            meshes.append(ob)
    ob = text_object("decimalPoint", ".", 0.055, disp, m_seg, (-0.048, 0, 0.038))
    HIDDEN_AT_START.append(ob.name)
    ob = text_object("unitL", "L", 0.04, disp, m_seg, (0.035, 0, 0.05))
    HIDDEN_AT_START.append(ob.name)
    for i in range(1, 6):
        bm = bmesh.new()
        add_box(bm, (0.03, 0.002, 0.012), (-0.115 + (i - 1) * 0.036, 0, 0.0))
        ob = mesh_object("bar%d" % i, bm, disp, m_seg)
        HIDDEN_AT_START.append(ob.name)
    for name, x, mat in (("ledPump", 0.09, m_seg), ("ledLow", 0.12, m_low)):
        bm = bmesh.new()
        add_cyl(bm, 0.008, 0.004, 10, Matrix.Rotation(math.radians(90), 4, "X"))
        ob = mesh_object(name, bm, disp, mat, loc=(x, 0, 0.07))
        HIDDEN_AT_START.append(ob.name)

    # ---- gun holster on the right post + hose hook
    bm = bmesh.new()
    # Folded side cheeks rise at the back and flare out at the open mouth.
    # Two bottom straps support the gun and leave a drain opening between them.
    for side in (-1, 1):
        profile = ((-0.142, 0.983), (-0.018, 0.983), (-0.018, 1.093),
                   (-0.041, 1.093), (-0.116, 1.049), (-0.142, 1.042))
        face = bm.faces.new([bm.verts.new((0.40 + side * (0.060 - 0.12*y), BOARD_Y + y, z))
                             for y, z in profile])
        extruded = bmesh.ops.extrude_face_region(bm, geom=[face])
        for vertex in extruded["geom"]:
            if isinstance(vertex, bmesh.types.BMVert):
                vertex.co.x += side * 0.004
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    for y, width in ((-0.117, 0.150), (-0.045, 0.134)):
        add_box(bm, (width, 0.025, 0.005), (0.40, BOARD_Y + y, 0.986))
    add_box_mm(bm, (0.328, BOARD_Y - 0.022, 0.977), (0.472, BOARD_Y + 0.001, 1.119))
    bevel_mesh(bm, 0.0015)
    for x in (0.348, 0.452):
        add_cyl(bm, 0.005, 0.0035, 6, Matrix.Translation((x, BOARD_Y - 0.023, 1.105))
                @ Matrix.Rotation(math.pi / 2, 4, "X"))
    meshes.append(mesh_object("holsterBracket", bm, visuals, m_steel))
    bm = bmesh.new()
    for y, width in ((-0.117, 0.141), (-0.045, 0.125)):
        add_box(bm, (width, 0.027, 0.009), (0.40, BOARD_Y + y, 0.992))
    bevel_mesh(bm, 0.003)
    add_cyl(bm, 0.012, 0.10, 10, Matrix.Translation((-0.30, BOARD_Y - 0.05, 1.30)) @ Matrix.Rotation(math.radians(90), 4, "X"))
    meshes.append(mesh_object("holster", bm, visuals, m_rubber, 40))

    uv_unwrap(meshes)
    bpy.ops.object.select_all(action="DESELECT")
    return comp


def patch_i3d(path=None):
    """After export: hide the meter segments (ADS switches them on)."""
    import re
    path = path or OUT_DIR + r"\fluidChangeStationDispenser.i3d"
    names = set(HIDDEN_AT_START) or {("digit%d_%d" % (i, v)) for i in range(1, 4) for v in range(10)} | \
        {"decimalPoint", "unitL", "bar1", "bar2", "bar3", "bar4", "bar5", "ledPump", "ledLow"}
    txt = open(path, encoding="iso-8859-1").read()
    count = 0

    def repl(m):
        nonlocal count
        tag = m.group(0)
        if m.group(1) in names and "visibility=" not in tag:
            count += 1
            return tag.replace(' name="%s"' % m.group(1), ' name="%s" visibility="false"' % m.group(1), 1)
        return tag
    txt = re.sub(r'<Shape name="([^"]+)"[^>]*>', repl, txt)
    open(path, "w", encoding="iso-8859-1").write(txt)
    return count


if __name__ == "__main__":
    build()
