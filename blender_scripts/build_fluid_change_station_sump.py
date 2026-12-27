"""
FS25 Fluid Change Station - ADS sump vehicle (Blender 5.3 + GIANTS I3D Exporter 10.0.2)

The fluid change station placeable (build_fluid_change_station.py) spawns this small vehicle
at its linkNode, beside the drain. It is what Advanced Damage System talks to:

  - FillUnit (ADS_USED_OIL / ADS_USED_COOLANT), filled by ADS drain streams that
    land in oilCatchArea (the 9 x 4 m pan area, offset from the sump).
  - fluidSurface: the waste level seen through the grate. Its child
    wasteCoolantMaterial carries the coolant material ADS swaps in.
  - gunNode + playerTrigger: hand tool holder for the ADS oil gun, which pumps
    the sump into a purchased ADS waste drum (discharge).
  - hoseStart: where the gun hose leaves the pump cabinet.

Build it in its own .blend (this script clears the scene). Origin = linkNode.
Blender Z-up; the exporter converts to Y-up.

sumpComponent                  (component: dynamic compound collision, non-renderable)
  fluidSurface                 waste level plane inside the pan
     wasteCoolantMaterial      hidden, carries coolant material for ADS
  gunNode                      oil gun holder
  hoseStart                    gun hose start (bulkhead fitting on the +X face)
  oilCatchArea                 scaled so local +-1 = pan inner half-size (ADS stream plane)
  playerTrigger                hand tool holder trigger
  visuals/                     cabinet (door, louvres), skid base, pump set (finned motor,
                               coupling guard, volute), suction/discharge piping,
                               control box, warning plate, padded gun holster
"""

import math
import bpy
import bmesh
from mathutils import Matrix, Quaternion, Vector

# Pan geometry relative to the sump origin (must match build_fluid_change_station.py)
SUMP_POS = (3.7, -2.9, 0.0)
PAN_INNER_HALF = (4.42, 1.92)       # inner half-size (X, Y) of the pan
PAN_H = 0.5                         # grate top
FLUID_MIN_Z = 0.10                  # empty level (just above the pan floor)
PAN_CENTER = (-SUMP_POS[0], -SUMP_POS[1])

CAB = (0.8, 0.6, 1.0)               # pump cabinet size
# Motor from Thrixel (foot-mounted TEFC, real size, shaft along -Y in the file).
# If the file is missing, the old procedural motor is built instead.
MOTOR_GLB = r"C:\Users\James\Documents\ModWork\FS25_FluidChangeStation\thrixel\pump_motor_9k.glb"
MOTOR_SHAFT_TIP_X = 0.055           # shaft end, inside the coupling guard
MOTOR_DROP_PARTS = ("impeller", "non-drive shield")   # hidden inside the fan cowl
PUMP_GLB = r"C:\Users\James\Documents\ModWork\FS25_FluidChangeStation\thrixel\pump_head_8k.glb"
PUMP_JAW_TIP_X = 0.045              # pump coupling jaws meet the motor shaft here
PUMP_MATS = {
    "foundry red": "sump_motor_mat", "turned sealing": "sump_motor_mat",
    "waterways": "sump_motor_cowl_mat", "phosphated": "sump_motor_cowl_mat",
    "graphite": "sump_rubber_mat", "ground bare": "sump_steel_mat", "turned steel": "sump_steel_mat",
    "sight reflector": "sump_steel_mat", "impeller": "sump_steel_mat",
    "oil • warm": "sump_sign_mat", "oil window": "sump_gauge_face_mat",
}
# Low-poly cabinet hardware from Thrixel. Each file faces -Y (front) after import.
THRIXEL_DIR = r"C:\Users\James\Documents\ModWork\FS25_FluidChangeStation\thrixel"
CTRL_GLB = THRIXEL_DIR + r"\control_box.glb"
HANDLE_GLB = THRIXEL_DIR + r"\door_handle.glb"
HINGE_GLB = THRIXEL_DIR + r"\door_hinge.glb"
SIGN_GLB = THRIXEL_DIR + r"\ads_sign_plate.glb"          # ADS OD-500 plate (Thrixel f13a2436, 8k tris)
HARDWARE_MATS = {
    "powdergrey": "sump_ctrl_box_mat", "steel": "sump_steel_mat", "chrome": "sump_steel_mat",
    "darkgrey": "sump_rubber_mat", "cableblack": "sump_rubber_mat", "keyway": "sump_rubber_mat",
    "greenbtn": "sump_button_green_mat", "redbtn": "sump_motor_mat", "legendwhite": "sump_gauge_face_mat",
    "amberlens": "sump_sign_mat", "blackzinc": "sump_motor_cowl_mat", "black": "sump_motor_cowl_mat",
    "powdercoatblack": "sump_motor_cowl_mat",
    "deep oxide red": "sump_motor_mat", "cool silver": "sump_gauge_face_mat",
    "slate grey": "sump_ctrl_box_mat", "graphite": "sump_motor_cowl_mat",
}
MOTOR_MATS = {                      # Thrixel material name (start) -> sump material
    "oxide red": "sump_motor_mat", "red oxide": "sump_motor_mat",
    "graphite": "sump_motor_cowl_mat", "phosphated": "sump_motor_cowl_mat",
    "satin nickel": "sump_steel_mat", "ground shaft": "sump_steel_mat",
    "brushed aluminium": "sump_steel_mat", "black nitrile": "sump_rubber_mat",
}

BIT = lambda b: 1 << b
VEHICLE_GROUP = BIT(2) | BIT(16)                 # VEHICLE preset: CAMERA_BLOCKING | VEHICLE
VEHICLE_MASK = 0xFE3FFB83
TRIGGER_GROUP = BIT(29)
PLAYER_MASK = BIT(20)


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials):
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


def empty(name, parent=None, loc=(0, 0, 0), scale=(1, 1, 1)):
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "PLAIN_AXES"
    ob.empty_display_size = 0.3
    ob.location = loc
    ob.scale = scale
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


def add_cyl(bm, r, depth, segs, mtx):
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=r, radius2=r, depth=depth, matrix=mtx)


def add_box_mm(bm, lo, hi):
    add_box(bm, [h - l for l, h in zip(lo, hi)], [(l + h) / 2 for l, h in zip(lo, hi)])


def add_torus(bm, R, r, segs, rsegs, mtx):
    rings = []
    for i in range(segs):
        a = 2 * math.pi * i / segs
        ring = []
        for j in range(rsegs):
            b = 2 * math.pi * j / rsegs
            v = ((R + r * math.cos(b)) * math.cos(a), (R + r * math.cos(b)) * math.sin(a), r * math.sin(b))
            ring.append(bm.verts.new(mtx @ Vector(v)))
        rings.append(ring)
    for i in range(segs):
        for j in range(rsegs):
            a, b = rings[i], rings[(i + 1) % segs]
            bm.faces.new((a[j], b[j], b[(j + 1) % rsegs], a[(j + 1) % rsegs]))


def _orient(d):
    """Matrix that turns local +Z onto direction d."""
    return Vector(d).normalized().to_track_quat("Z", "Y").to_matrix().to_4x4()


def add_pipe_run(bm, pts, r, bend=None, segs=18, arc_steps=7, fittings=True, cap_start=True, cap_end=True):
    """One continuous pipe through the points: straight runs joined by bent elbows
    (bend radius `bend`, default 2 x r), swept as a single mesh. With fittings, every
    elbow gets a weld collar at both ends, like a butt-welded fitting.
    Returns the list of (point, direction) at the elbow ends."""
    pts = [Vector(p) for p in pts]
    bend = bend or 2.0 * r
    path = [pts[0]]
    ends = []
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        d1, d2 = (b - a).normalized(), (c - b).normalized()
        ang = d1.angle(d2)
        if ang < 1e-3:
            path.append(b)
            continue
        t = bend * math.tan(ang / 2)
        t = min(t, (b - a).length * 0.49, (c - b).length * 0.49)
        R = t / math.tan(ang / 2)
        p1, p2 = b - d1 * t, b + d2 * t
        center = b + (d2 - d1).normalized() * (R / math.cos(ang / 2))
        v1, v2 = p1 - center, p2 - center
        axis = v1.cross(v2).normalized()
        sweep = v1.angle(v2)
        for k in range(arc_steps + 1):
            path.append(center + Quaternion(axis, sweep * k / arc_steps) @ v1)
        ends += [(p1, d1), (p2, d2)]
    path.append(pts[-1])
    # drop duplicate points
    clean = [path[0]]
    for p in path[1:]:
        if (p - clean[-1]).length > 1e-5:
            clean.append(p)
    path = clean
    tangents = []
    for i, p in enumerate(path):
        if i == 0:
            tangents.append((path[1] - p).normalized())
        elif i == len(path) - 1:
            tangents.append((p - path[i - 1]).normalized())
        else:
            tangents.append(((path[i + 1] - p).normalized() + (p - path[i - 1]).normalized()).normalized())
    normal = tangents[0].orthogonal().normalized()
    rings = []
    prev_t = tangents[0]
    for p, tng in zip(path, tangents):
        normal = (prev_t.rotation_difference(tng) @ normal).normalized()
        prev_t = tng
        binormal = tng.cross(normal)
        ring = []
        for k in range(segs):
            a = 2 * math.pi * k / segs
            ring.append(bm.verts.new(p + (normal * math.cos(a) + binormal * math.sin(a)) * r))
        rings.append(ring)
    for ra, rb in zip(rings, rings[1:]):
        for k in range(segs):
            bm.faces.new((ra[k], ra[(k + 1) % segs], rb[(k + 1) % segs], rb[k]))
    if cap_start:
        bm.faces.new(list(reversed(rings[0])))
    if cap_end:
        bm.faces.new(rings[-1])
    if fittings:
        for p, d in ends:
            # Low crowned weld bead at the tangent of each fabricated elbow.
            add_torus(bm, r - 0.0004, 0.0022, segs, 4, Matrix.Translation(p) @ _orient(d))
    return ends


def add_flange(bm, p, d, r_pipe, segs=24, bolts=6):
    """Bolted flange on a pipe end: ring, raised face and hex bolts."""
    d = Vector(d).normalized()
    rf = r_pipe * 2.0
    add_cyl(bm, rf, r_pipe * 0.5, segs, Matrix.Translation(p) @ _orient(d))
    add_cyl(bm, r_pipe * 1.35, r_pipe * 0.8, segs, Matrix.Translation(p - d * r_pipe * 0.6) @ _orient(d))   # weld neck
    side = d.orthogonal().normalized()
    for k in range(bolts):
        q = Quaternion(d, 2 * math.pi * (k + 0.5) / bolts) @ side
        add_cyl(bm, r_pipe * 0.17, r_pipe * 0.9, 6, Matrix.Translation(p + q * rf * 0.78) @ _orient(d))


def add_pipe_clamp(bm, center, d, r_pipe, mount_dir, standoff):
    """U-bolt style clamp: band round the pipe plus a bracket to the wall."""
    d = Vector(d).normalized()
    add_torus(bm, r_pipe + 0.006, 0.006, 20, 6, Matrix.Translation(center) @ _orient(d))
    m = Vector(mount_dir).normalized()
    foot = Vector(center) + m * (r_pipe + standoff / 2)
    size = [0.03, 0.03, 0.03]
    for i in range(3):
        if abs(m[i]) > 0.5:
            size[i] = standoff
    add_box(bm, size, foot)


def bevel_mesh(bm, width, segments=1):
    bm.edges.ensure_lookup_table()
    sharp = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > math.radians(30)]
    if sharp:
        bmesh.ops.bevel(bm, geom=sharp, offset=width, offset_type="OFFSET", segments=segments,
                        profile=0.5, affect="EDGES", clamp_overlap=True)


def plane(bm, hx, hy):
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0,
                          matrix=Matrix.Diagonal((hx, hy, 1, 1)))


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


def _view3d_override(ob):
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                region = next(r for r in area.regions if r.type == "WINDOW")
                return dict(window=win, area=area, region=region, active_object=ob,
                            object=ob, selected_objects=[ob], edit_object=ob)
    return dict(active_object=ob, object=ob, selected_objects=[ob])


def uv_unwrap(objects):
    for ob in objects:
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        with bpy.context.temp_override(**_view3d_override(ob)):
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02,
                                     scale_to_bounds=False)
            bpy.ops.object.mode_set(mode="OBJECT")


def _import_glb_parts(path, drop=()):
    """Import a Thrixel GLB, bake transforms, drop parts whose name holds a drop
    token. Returns the kept mesh objects (unparented, identity matrices)."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    keep = [o for o in new if o.type == "MESH" and not any(t in o.name.lower() for t in drop)]
    for o in keep:
        o.data = o.data.copy()
        o.data.transform(o.matrix_world)
    for o in new:
        if o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    for o in keep:
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
    return keep


def _finish_glb_parts(keep, mats, name):
    """Swap GLB materials for FS25 ones (by name prefix) and join into one mesh."""
    for o in keep:
        for i, m in enumerate(o.data.materials):
            mname = (m.name if m else "").lower()
            target = next((v for k, v in mats.items() if mname.startswith(k)), "sump_motor_mat")
            o.data.materials[i] = bpy.data.materials.get(target) or material(target, (0.04, 0.045, 0.05), 0.5, 0.5)
    obj = keep[0]
    with bpy.context.temp_override(active_object=obj, selected_editable_objects=keep, object=obj):
        bpy.ops.object.join()
    obj.name = obj.data.name = name
    while len(obj.data.uv_layers) > 1:
        obj.data.uv_layers.remove(obj.data.uv_layers[-1])
    for m in list(bpy.data.materials):          # the GLB's own materials only
        if m.users == 0 and not m.name.startswith(("sump_", "waste_")):
            bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
    bpy.ops.object.select_all(action="DESELECT")
    return obj


def _bounds(objs):
    co = [v.co for o in objs for v in o.data.vertices]
    return (Vector([min(c[i] for c in co) for i in range(3)]), Vector([max(c[i] for c in co) for i in range(3)]))


def import_hardware(path, name, back_y, x, z_bottom, ref_part=None, width=None):
    """Import a Thrixel cabinet part, put the back of ref_part (or of the whole
    part) on the plane y = back_y, centre it on x and stand it on z_bottom.
    Returns the joined object, or None when the file is missing."""
    import os
    if not os.path.exists(path):
        return None
    keep = _import_glb_parts(path)
    ref = [o for o in keep if ref_part and ref_part in o.name.lower()] or keep
    lo, hi = _bounds(keep)
    if width:                                   # uniform scale to the wanted width (x)
        s = width / (hi.x - lo.x)
        for o in keep:
            o.data.transform(Matrix.Scale(s, 4))
        lo, hi = _bounds(keep)
    rlo, rhi = _bounds(ref)
    for o in keep:
        o.data.transform(Matrix.Translation((x - (lo.x + hi.x) / 2, back_y - rhi.y, z_bottom - lo.z)))
    obj = _finish_glb_parts(keep, HARDWARE_MATS, name)
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.data.set_sharp_from_angle(angle=math.radians(38))
    return obj


def import_pump_head(axis_z):
    """Append the Thrixel pump head (in the file: shaft along +Y with the coupling
    at +Y, suction flange facing -Y, delivery flange facing up). Turned so the
    coupling faces the motor (-X) with the jaw tip at PUMP_JAW_TIP_X and the shaft
    axis at axis_z. Returns (object, info) with the suction flange face, the
    delivery flange top and the foot boxes, or (None, None) if PUMP_GLB is missing."""
    import os
    if not os.path.exists(PUMP_GLB):
        return None, None
    keep = _import_glb_parts(PUMP_GLB)
    spindle = [o for o in keep if "drive spindle" in o.name.lower()]
    jaws = [o for o in keep if "drive jaw" in o.name.lower()]
    suction = [o for o in keep if "suction flange" in o.name.lower()]
    delivery = [o for o in keep if "delivery flange" in o.name.lower()]
    footed = [o for o in keep if "volute casing" in o.name.lower() or "bearing frame" in o.name.lower()]
    s_lo, s_hi = _bounds(spindle)
    axis = Vector(((s_lo.x + s_hi.x) / 2, 0.0, (s_lo.z + s_hi.z) / 2))
    jaw_tip_y = _bounds(jaws)[1].y
    mtx = Matrix.Translation((PUMP_JAW_TIP_X, 0.0, axis_z)) @ Matrix.Rotation(math.radians(90), 4, "Z") \
        @ Matrix.Translation((-axis.x, -jaw_tip_y, -axis.z))
    for o in keep:
        o.data.transform(mtx)
    su_lo, su_hi = _bounds(suction)
    de_lo, de_hi = _bounds(delivery)
    feet = []
    for o in footed:
        low = [v.co for v in o.data.vertices if v.co.z < min(w.co.z for w in o.data.vertices) + 0.004]
        feet.append((min(c.x for c in low), max(c.x for c in low), min(c.y for c in low), max(c.y for c in low),
                     min(c.z for c in low)))
    info = {"suction_face": Vector((su_hi.x, (su_lo.y + su_hi.y) / 2, axis_z)),
            "suction_r": (su_hi.y - su_lo.y) / 2,
            "delivery_top": Vector(((de_lo.x + de_hi.x) / 2, (de_lo.y + de_hi.y) / 2, de_hi.z)),
            "delivery_r": (de_hi.x - de_lo.x) / 2,
            "feet": feet}
    return _finish_glb_parts(keep, PUMP_MATS, "pumpHead"), info


def import_motor(axis_z, base_z):
    """Append the Thrixel motor: drop the hidden fan parts, turn the shaft to +X,
    put the shaft axis at axis_z with the tip at MOTOR_SHAFT_TIP_X, swap its
    materials for FS25 ones and join it into one mesh. Returns (object, feet) where
    feet are the (xmin, xmax, ymin, ymax, zmin) boxes of the two mounting soles,
    or (None, None) when MOTOR_GLB is missing."""
    import os
    if not os.path.exists(MOTOR_GLB):
        return None, None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=MOTOR_GLB)
    new = [o for o in bpy.data.objects if o not in before]
    keep = []
    for o in new:
        if o.type == "MESH" and not any(t in o.name.lower() for t in MOTOR_DROP_PARTS):
            keep.append(o)
    for o in keep:
        o.data = o.data.copy()
        o.data.transform(o.matrix_world)
    for o in new:
        if o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    for o in keep:
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
    shaft = next(o for o in keep if o.name.lower().startswith("output shaft"))
    soles = [o for o in keep if "mounting sole" in o.name.lower()]
    sv = [v.co for v in shaft.data.vertices]
    tip_y = min(v.y for v in sv)
    axis = Vector((sum(v.x for v in sv) / len(sv), 0.0,
                   (min(v.z for v in sv) + max(v.z for v in sv)) / 2))
    # turn -Y (shaft) to +X, then move the tip and axis into place
    mtx = Matrix.Translation((MOTOR_SHAFT_TIP_X, 0.0, axis_z)) @ Matrix.Rotation(math.radians(90), 4, "Z") \
        @ Matrix.Translation((-axis.x, -tip_y, -axis.z))
    for o in keep:
        o.data.transform(mtx)
    feet = []
    for o in soles:
        co = [v.co for v in o.data.vertices]
        feet.append((min(c.x for c in co), max(c.x for c in co), min(c.y for c in co), max(c.y for c in co),
                     min(c.z for c in co)))
    # FS25 materials
    for o in keep:
        for i, m in enumerate(o.data.materials):
            name = (m.name if m else "").lower()
            target = next((v for k, v in MOTOR_MATS.items() if name.startswith(k)), "sump_motor_mat")
            o.data.materials[i] = bpy.data.materials.get(target) or material(target, (0.04, 0.045, 0.05), 0.5, 0.5)
    motor = keep[0]
    with bpy.context.temp_override(active_object=motor, selected_editable_objects=keep, object=motor):
        bpy.ops.object.join()
    motor.name = motor.data.name = "pumpMotor"
    while len(motor.data.uv_layers) > 1:
        motor.data.uv_layers.remove(motor.data.uv_layers[-1])
    for m in list(bpy.data.materials):          # the GLB's own materials only
        if m.users == 0 and not m.name.startswith(("sump_", "waste_")):
            bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
    bpy.ops.object.select_all(action="DESELECT")
    return motor, feet


def build_gun_holster(visuals, steel, rubber, wall_x, gun_z):
    """Folded steel cradle with two replaceable pads, mounted to the +X cabinet face."""
    bm = bmesh.new()
    # The sides flare toward the mouth and slope down for access to the gun grip.
    outline = ((0.016, -0.068), (0.110, -0.068), (0.110, -0.012),
               (0.091, -0.004), (0.042, 0.041), (0.016, 0.041))
    for side in (-1, 1):
        rings = []
        for thickness in (0, 0.004):
            rings.append([bm.verts.new((wall_x + depth, side*(0.058 + 0.13*depth + thickness), gun_z + height))
                          for depth, height in outline])
        a, b = rings
        bm.faces.new(a)
        bm.faces.new(b)
        for i in range(len(a)):
            j = (i + 1) % len(a)
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    add_box(bm, (0.018, 0.147, 0.141), (wall_x + 0.008, 0, gun_z - 0.001))
    pads = bmesh.new()
    for depth in (0.038, 0.090):
        width = 2 * (0.060 + 0.13*depth)
        add_box(bm, (0.020, width, 0.005), (wall_x + depth, 0, gun_z - 0.065))
        add_box(pads, (0.022, width - 0.007, 0.008), (wall_x + depth, 0, gun_z - 0.059))
    bevel_mesh(bm, 0.0014)
    bevel_mesh(pads, 0.002)
    for y in (-0.052, 0.052):
        add_cyl(bm, 0.005, 0.004, 6, Matrix.Translation((wall_x + 0.018, y, gun_z + 0.055))
                @ Matrix.Rotation(math.pi/2, 4, "Y"))
    return [mesh_object("gunHolster", bm, visuals, steel),
            mesh_object("holsterPads", pads, visuals, rubber, 40)]


def simplify_hardware(objects):
    """Reduce the small imported castings before the final UV layouts are made."""
    ratios = {"pumpMotor": 0.72, "pumpHead": 0.78, "signPlate": 0.52,
              "doorHandle": 0.55, "doorHinge1": 0.42, "doorHinge2": 0.42,
              "controlBox": 0.76}
    for ob in objects:
        if ob.name not in ratios or len(ob.data.polygons) < 700:
            continue
        modifier = ob.modifiers.new("Simplify casting", "DECIMATE")
        modifier.ratio = ratios[ob.name]
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.modifier_apply(modifier=modifier.name)


def build():
    clear_scene()
    m_cab = material("sump_cabinet_mat", (0.20, 0.30, 0.45), 0.4, 0.5)
    m_motor = material("sump_motor_mat", (0.75, 0.10, 0.05), 0.3, 0.5)
    material("sump_motor_cowl_mat", (0.04, 0.045, 0.05), 0.5, 0.5)
    material("sump_ctrl_box_mat", (0.45, 0.46, 0.47), 0.4, 0.5)
    m_steel = material("sump_steel_mat", (0.62, 0.63, 0.64), 1.0, 0.45)
    m_hose = material("sump_hose_mat", (0.03, 0.03, 0.03), 0.0, 0.8)
    m_oil = material("waste_oil_mat", (0.05, 0.035, 0.015), 0.0, 0.05)
    m_coolant = material("waste_coolant_mat", (0.10, 0.45, 0.15), 0.0, 0.1)

    m_black = material("sump_rubber_mat", (0.025, 0.025, 0.025), 0.0, 0.85)
    m_sign = material("sump_sign_mat", (0.85, 0.70, 0.05), 0.0, 0.5)
    m_gauge = material("sump_gauge_face_mat", (0.92, 0.92, 0.90), 0.0, 0.3)
    m_green = material("sump_button_green_mat", (0.05, 0.55, 0.12), 0.0, 0.4)

    # Component (collision root): cabinet + pump on top
    bm = bmesh.new()
    add_box(bm, (CAB[0] + 0.04, CAB[1] + 0.04, 1.30), (0, 0, 0.65))
    comp = mesh_object("sumpComponent", bm, None)
    rigid(comp, VEHICLE_GROUP, VEHICLE_MASK, dynamic=True, compound=True)

    meshes = []
    visuals = empty("visuals", comp)
    hx, hy = CAB[0] / 2, CAB[1] / 2
    base_z, top_z = 0.07, 0.07 + 0.88
    rot_x = Matrix.Rotation(math.radians(90), 4, "X")
    rot_y = Matrix.Rotation(math.radians(90), 4, "Y")

    # ---------------------------------------------------------------- cabinet
    bm = bmesh.new()
    add_box_mm(bm, (-hx, -hy, base_z), (hx, hy, top_z))                               # body
    add_box_mm(bm, (-hx - 0.03, -hy - 0.03, top_z), (hx + 0.03, hy + 0.03, top_z + 0.025))   # roof
    add_box_mm(bm, (-hx - 0.03, -hy - 0.035, top_z - 0.02), (hx + 0.03, -hy - 0.03, top_z))  # drip edges
    add_box_mm(bm, (-hx - 0.03, hy + 0.03, top_z - 0.02), (hx + 0.03, hy + 0.035, top_z))
    # door on the -Y face (away from the pan): raised panel + frame
    add_box_mm(bm, (-hx + 0.05, -hy - 0.012, base_z + 0.06), (hx - 0.05, -hy, top_z - 0.06))
    add_box_mm(bm, (-hx + 0.09, -hy - 0.02, base_z + 0.10), (hx - 0.09, -hy - 0.012, top_z - 0.10))
    # louvre vents on the -X side
    for i in range(6):
        z = base_z + 0.45 + i * 0.05
        # Folded weather louvre: projecting lip slopes down over the dark throat.
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((-hx-0.014, 0, z))
                                       @ Matrix.Rotation(math.radians(-32), 4, "Y")
                                       @ Matrix.Diagonal((0.041, 0.36, 0.008, 1)))
    add_box_mm(bm, (-hx - 0.022, -0.20, base_z + 0.43), (-hx, -0.18, base_z + 0.75))    # vent frame
    add_box_mm(bm, (-hx - 0.022, 0.18, base_z + 0.43), (-hx, 0.20, base_z + 0.75))
    bevel_mesh(bm, 0.004)
    meshes.append(mesh_object("pumpCabinet", bm, visuals, m_cab, 30))
    bm = bmesh.new()
    # Compressible seal just visible in the door reveal. The centre is hidden by the door.
    add_box_mm(bm, (-hx+0.047, -hy-0.008, base_z+0.057),
               (hx-0.047, -hy-0.003, top_z-0.057))
    add_box_mm(bm, (-hx-0.003, -0.185, base_z+0.425), (-hx+0.001, 0.185, base_z+0.744))
    meshes.append(mesh_object("cabinetSeals", bm, visuals, m_black))
    bm = bmesh.new()
    # Two pressed stiffening beads on the lower service panel, clear of the handle.
    for z in (base_z+0.20, base_z+0.26):
        add_box(bm, (0.44, 0.012, 0.018), (0, -hy-0.020, z))
    bevel_mesh(bm, 0.005)
    meshes.append(mesh_object("doorPressings", bm, visuals, m_cab, 35))

    # ---------------------------------------------------------------- skid base
    bm = bmesh.new()
    for y in (-hy + 0.06, hy - 0.06):                                                  # channel skids
        add_box_mm(bm, (-hx - 0.08, y - 0.04, 0.0), (hx + 0.08, y + 0.04, 0.008))
        add_box_mm(bm, (-hx - 0.08, y - 0.04, 0.054), (hx + 0.08, y + 0.04, 0.062))
        add_box_mm(bm, (-hx - 0.08, y - 0.004, 0.008), (hx + 0.08, y + 0.004, 0.054))
    add_box_mm(bm, (-hx - 0.02, -hy - 0.02, 0.062), (hx + 0.02, hy + 0.02, base_z))    # base plate
    for x in (-hx - 0.05, hx + 0.05):                                                  # forklift / anchor lugs
        for y in (-hy + 0.06, hy - 0.06):
            add_box_mm(bm, (x - 0.03, y - 0.05, 0.0), (x + 0.03, y + 0.05, 0.012))
    bevel_mesh(bm, 0.002)
    for x in (-hx - 0.05, hx + 0.05):                                                  # anchor bolts
        for y in (-hy + 0.06, hy - 0.06):
            add_cyl(bm, 0.011, 0.03, 6, Matrix.Translation((x, y, 0.025)))
    meshes.append(mesh_object("skidBase", bm, visuals, m_steel, 30))

    # ---------------------------------------------------------------- pump set on the roof
    pz = top_z + 0.025
    mz = pz + 0.20                                                                     # shaft centre line
    motor, feet = import_motor(mz, pz + 0.02)
    bm = bmesh.new()
    plate_x0 = -0.30 if motor is None else min(f[0] for f in feet) - 0.04
    add_box_mm(bm, (plate_x0, -0.15, pz), (0.42, 0.15, pz + 0.02))                      # pump base plate
    if motor is None:
        add_box_mm(bm, (-0.24, -0.09, pz + 0.02), (-0.20, 0.09, pz + 0.10))             # motor feet
        add_box_mm(bm, (0.02, -0.09, pz + 0.02), (0.06, 0.09, pz + 0.10))
    else:
        for x0, x1, y0, y1, z0 in feet:                                                # machined pads + shims
            add_box_mm(bm, (x0 - 0.01, y0 - 0.01, pz + 0.02), (x1 + 0.01, y1 + 0.01, z0 - 0.003))
            add_box_mm(bm, (x0, y0, z0 - 0.003), (x1, y1, z0))
    bevel_mesh(bm, 0.002)
    for x in (plate_x0 + 0.03, 0.39):                                                  # base plate bolts
        for y in (-0.12, 0.12):
            add_cyl(bm, 0.010, 0.012, 6, Matrix.Translation((x, y, pz + 0.026)))
    if motor is None:
        for x in (-0.22, 0.04):                                                        # motor foot bolts
            for y in (-0.075, 0.075):
                add_cyl(bm, 0.008, 0.010, 6, Matrix.Translation((x, y, pz + 0.105)))
    for x in (-hx + 0.04, hx - 0.04):                                                  # lifting eyes
        for y in (-hy + 0.04, hy - 0.04):
            add_torus(bm, 0.025, 0.007, 16, 6, Matrix.Translation((x, y, top_z + 0.055)) @ rot_x)
            add_box_mm(bm, (x - 0.02, y - 0.006, top_z + 0.025), (x + 0.02, y + 0.006, top_z + 0.035))
    meshes.append(mesh_object("pumpBase", bm, visuals, m_steel, 30))

    if motor is None:
        bm = bmesh.new()
        add_cyl(bm, 0.115, 0.30, 32, Matrix.Translation((-0.11, 0, mz)) @ rot_y)        # motor body
        for i in range(9):                                                             # cooling fins
            add_cyl(bm, 0.125, 0.008, 32, Matrix.Translation((-0.24 + i * 0.032, 0, mz)) @ rot_y)
        add_cyl(bm, 0.12, 0.06, 32, Matrix.Translation((-0.29, 0, mz)) @ rot_y)        # fan cowl
        add_box_mm(bm, (-0.15, -0.06, mz + 0.11), (-0.06, 0.06, mz + 0.17))            # terminal box
        meshes.append(mesh_object("pumpMotor", bm, visuals, m_motor, 35))
    else:
        motor.parent = visuals
        for p in motor.data.polygons:
            p.use_smooth = True
        motor.data.set_sharp_from_angle(angle=math.radians(38))
        meshes.append(motor)

    pump, pinfo = import_pump_head(mz)
    if pump is None:
        bm = bmesh.new()
        add_cyl(bm, 0.06, 0.07, 16, Matrix.Translation((0.075, 0, mz)) @ rot_y)        # coupling guard
        add_cyl(bm, 0.10, 0.10, 32, Matrix.Translation((0.16, 0, mz)) @ rot_y)         # pump volute
        add_cyl(bm, 0.035, 0.08, 16, Matrix.Translation((0.25, 0, mz)) @ rot_y)        # suction eye
        add_cyl(bm, 0.03, 0.12, 16, Matrix.Translation((0.16, 0, mz + 0.14)))          # discharge riser
        add_cyl(bm, 0.05, 0.015, 16, Matrix.Translation((0.25, 0, mz)) @ rot_y)        # flange
        meshes.append(mesh_object("pumpHead", bm, visuals, m_steel, 35))
        suction_end = Vector((0.29, 0, mz))
        delivery_top = Vector((0.16, 0, mz + 0.17))
    else:
        pump.parent = visuals
        for p in pump.data.polygons:
            p.use_smooth = True
        pump.data.set_sharp_from_angle(angle=math.radians(38))
        meshes.append(pump)
        suction_end = pinfo["suction_face"]
        delivery_top = pinfo["delivery_top"]
        bm = bmesh.new()                                                               # pads under the pump feet
        for x0, x1, y0, y1, z0 in pinfo["feet"]:
            add_box_mm(bm, (x0 - 0.01, y0 - 0.01, pz + 0.02), (x1 + 0.01, y1 + 0.01, z0 - 0.003))
            add_box_mm(bm, (x0, y0, z0 - 0.003), (x1, y1, z0))
        bevel_mesh(bm, 0.002)
        meshes.append(mesh_object("pumpPads", bm, visuals, m_steel, 30))

    # ---------------------------------------------------------------- piping
    # Suction: pan drain coupling (+Y, z 0.15) -> along +X -> riser up the +Y face
    # -> over the roof edge -> into the pump eye. One swept run with bent elbows.
    rs = 0.035
    bm = bmesh.new()
    sx = max(0.38, suction_end.x + 0.14)                                               # riser clear of the pump
    suction = [(0, hy + 0.21, 0.15), (0, hy + 0.06, 0.15), (sx, hy + 0.06, 0.15),
               (sx, hy + 0.06, mz), (sx, suction_end.y, mz), (suction_end.x + rs * 0.5, suction_end.y, mz)]
    add_pipe_run(bm, suction, rs, bend=0.07)
    if pump is not None:   # mating flange flush on the pump's suction face; d points into the pump so the
        add_flange(bm, Vector((suction_end.x + rs * 0.25, suction_end.y, mz)), (-1, 0, 0), rs)  # weld neck sits on the pipe side
    add_cyl(bm, 0.062, 0.045, 24, Matrix.Translation((0, hy + 0.19, 0.15)) @ rot_x)      # camlock coupling
    add_cyl(bm, 0.050, 0.012, 24, Matrix.Translation((0, hy + 0.16, 0.15)) @ rot_x)
    for k in range(2):                                                                 # camlock ears
        side = -1 if k == 0 else 1
        add_box_mm(bm, (side * 0.062 - 0.008, hy + 0.17, 0.13), (side * 0.062 + 0.008, hy + 0.21, 0.17))
    add_flange(bm, Vector((0.24, hy + 0.06, 0.15)), (1, 0, 0), rs)                    # strainer flanges
    add_cyl(bm, 0.058, 0.10, 24, Matrix.Translation((0.17, hy + 0.06, 0.15)) @ rot_y)   # Y-strainer body
    add_cyl(bm, 0.030, 0.09, 16, Matrix.Translation((0.17, hy + 0.10, 0.11))
            @ Matrix.Rotation(math.radians(-45), 4, "X") @ rot_x)                       # strainer leg
    add_flange(bm, Vector((0.10, hy + 0.06, 0.15)), (-1, 0, 0), rs)
    for z in (0.45, 0.80):                                                             # riser clamps
        if sx <= hx:
            add_pipe_clamp(bm, (sx, hy + 0.06, z), (0, 0, 1), rs, (0, -1, 0), 0.025)
        else:
            add_pipe_clamp(bm, (sx, hy + 0.06, z), (0, 0, 1), rs, (-1, 0, 0), sx - rs - hx)
    meshes.append(mesh_object("piping", bm, visuals, m_steel, 35))

    # Discharge: pump outlet riser -> elbow -> along -Y -> along +X past the roof
    # edge -> down the +X face -> elbow back into the cabinet through a bulkhead
    # flange; it ends inside. The gun hose leaves through its own bulkhead fitting.
    rd = 0.025
    rz = max(mz + 0.25, delivery_top.z + 0.12)
    out_x, out_y, out_z = hx + 0.07, -0.18, 0.60
    bm = bmesh.new()
    dx_, dy_ = delivery_top.x, delivery_top.y
    discharge = [(dx_, dy_, delivery_top.z + rd * 0.7), (dx_, dy_, rz), (dx_, out_y, rz), (out_x, out_y, rz),
                 (out_x, out_y, out_z), (hx - 0.12, out_y, out_z)]
    add_pipe_run(bm, discharge, rd, bend=0.055, cap_end=False)
    if pump is not None:
        add_flange(bm, Vector((dx_, dy_, delivery_top.z + rd * 0.35)), (0, 0, -1), rd * 1.4)  # mating flange, flush
    add_cyl(bm, 0.050, 0.012, 24, Matrix.Translation((hx + 0.006, out_y, out_z)) @ rot_y)  # bulkhead flange
    for k in range(4):
        a = 2 * math.pi * (k + 0.5) / 4
        add_cyl(bm, 0.006, 0.02, 6, Matrix.Translation((hx + 0.01, out_y + 0.038 * math.cos(a),
                                                       out_z + 0.038 * math.sin(a))) @ rot_y)
    # gun hose bulkhead fitting (hose to the oil gun starts at its tip)
    hose_x, hose_y, hose_z = hx + 0.07, 0.0, 0.55
    add_cyl(bm, 0.040, 0.012, 24, Matrix.Translation((hx + 0.006, hose_y, hose_z)) @ rot_y)
    add_cyl(bm, 0.022, 0.05, 16, Matrix.Translation((hx + 0.035, hose_y, hose_z)) @ rot_y)
    add_cyl(bm, 0.030, 0.025, 6, Matrix.Translation((hx + 0.045, hose_y, hose_z)) @ rot_y)   # hex nut
    add_cyl(bm, 0.016, 0.03, 12, Matrix.Translation((hose_x - 0.01, hose_y, hose_z)) @ rot_y)
    cvz = (rz + 0.80) / 2 + 0.10                                                       # check valve on the down-run
    # Tapered check-valve body with hex union nuts for removal.
    add_cyl(bm, 0.042, 0.076, 18, Matrix.Translation((out_x, out_y, cvz)))
    for side in (-1, 1):
        mtx = Matrix.Translation((out_x, out_y, cvz+side*0.047))
        bmesh.ops.create_cone(bm, cap_ends=False, segments=18, radius1=0.042, radius2=0.032,
                              depth=0.018, matrix=mtx @ Matrix.Rotation(0 if side==1 else math.pi, 4, "X"))
        add_cyl(bm, 0.038, 0.020, 6, Matrix.Translation((out_x, out_y, cvz+side*0.065)))
    for z in (0.80, 1.0):
        add_pipe_clamp(bm, (out_x, out_y, z), (0, 0, 1), rd, (-1, 0, 0), 0.045)
    meshes.append(mesh_object("dischargePiping", bm, visuals, m_steel, 35))

    # ---------------------------------------------------------------- control box, handle, hinges (door side)
    door_y = -hy - 0.02                                                                # front of the door panel
    ctrl = import_hardware(CTRL_GLB, "controlBox", door_y, hx - 0.16, top_z - 0.30, "back_plate")
    handle = import_hardware(HANDLE_GLB, "doorHandle", door_y, hx - 0.15, base_z + 0.36, "plate_flange")  # latch side, right
    hinges = []
    for i, hz in enumerate((base_z + 0.14, top_z - 0.26)):
        h = import_hardware(HINGE_GLB, "doorHinge%d" % (i + 1), -hy - 0.012, -hx + 0.05, hz)
        if h is not None:
            hinges.append(h)
    for obj in [ctrl, handle] + hinges:
        if obj is not None:
            obj.parent = visuals
            meshes.append(obj)
    bm = bmesh.new()
    if ctrl is None:
        add_box_mm(bm, (hx - 0.26, -hy - 0.11, top_z - 0.28), (hx - 0.06, -hy - 0.02, top_z - 0.06))
        bevel_mesh(bm, 0.004)
    if not hinges:
        add_cyl(bm, 0.012, 0.12, 12, Matrix.Translation((-hx + 0.06, -hy - 0.025, base_z + 0.20)))   # door hinges
        add_cyl(bm, 0.012, 0.12, 12, Matrix.Translation((-hx + 0.06, -hy - 0.025, top_z - 0.20)))
    if handle is None:
        add_box_mm(bm, (hx - 0.20, -hy - 0.06, base_z + 0.42), (hx - 0.10, -hy - 0.02, base_z + 0.46))  # door handle
        add_box_mm(bm, (hx - 0.13, -hy - 0.035, base_z + 0.38), (hx - 0.11, -hy - 0.02, base_z + 0.50))
    if bm.verts:
        meshes.append(mesh_object("cabinetHardware", bm, visuals, m_steel, 30))
    else:
        bm.free()
    if ctrl is None:
        bm = bmesh.new()
        add_cyl(bm, 0.022, 0.02, 16, Matrix.Translation((hx - 0.20, -hy - 0.12, top_z - 0.17)) @ rot_x)
        meshes.append(mesh_object("startButton", bm, visuals, m_green, 35))
        bm = bmesh.new()
        add_cyl(bm, 0.03, 0.025, 16, Matrix.Translation((hx - 0.12, -hy - 0.12, top_z - 0.17)) @ rot_x)
        meshes.append(mesh_object("stopButton", bm, visuals, m_motor, 35))
    sign = import_hardware(SIGN_GLB, "signPlate", door_y, -0.085, top_z - 0.24, "plate", width=0.40)  # ADS OD-500 plate
    if sign is not None:
        sign.parent = visuals
        meshes.append(sign)
    else:
        bm = bmesh.new()
        add_box_mm(bm, (-0.20, -hy - 0.023, top_z - 0.30), (0.02, -hy - 0.02, top_z - 0.14))  # warning plate
        meshes.append(mesh_object("signPlate", bm, visuals, m_sign))

    # ---------------------------------------------------------------- gun holster (+X face)
    gx, gz = hx + 0.05, 0.80
    meshes.extend(build_gun_holster(visuals, m_steel, m_black, hx, gz))

    # Oil gun holder, hose start, player trigger
    empty("gunNode", comp, (gx, 0, gz))
    empty("hoseStart", comp, (hose_x, hose_y, hose_z))
    bm = bmesh.new()
    add_box(bm, (2.0, 2.0, 2.0), (0, 0, 1.0))
    trig = mesh_object("playerTrigger", bm, comp)
    rigid(trig, TRIGGER_GROUP, PLAYER_MASK, kinematic=True, trigger=True)

    # ADS catch plane over the pan: local +-1 covers the pan inner area.
    # ADS drops the catch when the plane is at or below the first floor hit
    # (the grate's ROAD collision), so it sits 10 cm above the grate top.
    empty("oilCatchArea", comp, (PAN_CENTER[0], PAN_CENTER[1], PAN_H + 0.10),
          scale=(PAN_INNER_HALF[0], PAN_INNER_HALF[1], 1.0))

    # Waste surface inside the pan, animated by the fill level
    bm = bmesh.new()
    plane(bm, PAN_INNER_HALF[0], PAN_INNER_HALF[1])
    surface = mesh_object("fluidSurface", bm, comp, m_oil, loc=(PAN_CENTER[0], PAN_CENTER[1], FLUID_MIN_Z))
    meshes.append(surface)
    bm = bmesh.new()
    plane(bm, 0.05, 0.05)
    ref = mesh_object("wasteCoolantMaterial", bm, surface, m_coolant, loc=(0, 0, -0.02))
    ref.hide_render = True
    ref["i3D_nonRenderable"] = True
    meshes.append(ref)

    simplify_hardware(meshes)
    uv_unwrap(meshes)
    bpy.ops.object.select_all(action="DESELECT")
    return comp


if __name__ == "__main__":
    build()
