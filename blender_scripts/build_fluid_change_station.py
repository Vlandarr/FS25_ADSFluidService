"""
FS25 Fluid Change Station - procedural Blender model
Run in Blender (Scripting tab > Open > Run Script). Built for Blender 5.3 with
the GIANTS I3D Exporter 10.0.2 add-on.

A drive-over fluid change station: 9 m x 4 m x 0.5 m steel pan with a grating
on top and a drive-on ramp on each short (4 m) side. Vehicles drive over the
grate; spilled fluid falls through into the pan.

Blender axes: X = 9 m length (ramps at +X / -X), Y = 4 m width, Z = up.
The exporter converts to Y-up on export. Units are metres. Pivot = ground centre.

fluidChangeStation                    (root)
  visuals/
     pan                         8 mm tub, rolled lip, grating ledge, stiffener ribs, lifting lugs
     grateSupports               centre I-beam, cross beams and posts under the grating
     grate                       6 panels: 30x4 mm bearing bars at 34 mm, cross rods, banding
     rampLeft / rampRight        checker-plate ramps: side rails, under-ribs, cleats, hinge knuckles
     drain / drainValve          outlet pipe + valve on a long side
  collisions/
     grateCollision              drivable top slab (ROAD preset)
     panCollision                pan body below the slab (PLACEABLE_BUILDING preset)
     rampLeftCollision / rampRightCollision   drivable wedges (ROAD preset)
  linkNode                       where the ADS sump vehicle (build_fluid_change_station_sump.py) spawns
  clearAreas/ levelAreas/ testAreas/ tipOcclusionUpdateArea
"""

import math
import bpy
import bmesh
from mathutils import Matrix, Vector

# --------------------------------------------------------------------------
# Dimensions (metres)
# --------------------------------------------------------------------------
PAN_L = 9.0             # X
PAN_W = 4.0             # Y
PAN_H = 0.5             # Z (top of grate)
WALL = 0.08             # wall / floor thickness
GRATE_T = 0.03          # bearing bar height
BAR_W = 0.004           # bearing bar thickness
BAR_SPACING = 0.034
FRAME_W = 0.08          # rim frame width
SUPPORT_EVERY = 1.0     # cross support spacing along X
RAMP_L = 2.0            # ramp run per side (~14 degrees)
MARGIN = 0.5            # extra space around footprint for clear/level/test areas
SUMP_CLEAR = 2.2        # areas reach 2.2 m past the long sides (sump unit / dispenser platform)
WALKWAY = 1.0           # walking path on the platform between the pan and the dispensers
DISP_DEPTH = 0.9        # dispenser footprint depth (build_fluid_change_station_dispenser.py)
PLAT_BACK = 0.1         # deck behind the dispensers
STEP_RUN = 0.3          # step depth at each platform end (2 steps)
SUMP_POS = (3.7, -2.9, 0.0)   # linkNode for the ADS sump vehicle, beside the drain

# Collision flags (from the exporter's collisionMaskFlags.xml)
BIT = lambda b: 1 << b
ROAD_GROUP = BIT(2) | BIT(3) | BIT(4) | BIT(13) | BIT(14)           # CAMERA_BLOCKING|GROUND_TIP_BLOCKING|PLACEMENT_BLOCKING|ROAD|AI_DRIVABLE
ROAD_MASK = 0xFFFFFBFF
BUILDING_GROUP = BIT(2) | BIT(4) | BIT(5) | BIT(12)                 # PLACEABLE_BUILDING preset
BUILDING_MASK = 0xFFFFFBFF


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)


def material(name, rgb, metallic=0.0, roughness=0.6, alpha=1.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Emission Color"].default_value = (0, 0, 0, 1)    # keep i3d emissive black
    bsdf.inputs["Alpha"].default_value = alpha
    mat.diffuse_color = (*rgb, alpha)
    return mat


def empty(name, parent=None, loc=(0, 0, 0)):
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "PLAIN_AXES"
    ob.empty_display_size = 0.4
    ob.location = loc
    bpy.context.scene.collection.objects.link(ob)
    if parent:
        ob.parent = parent
    return ob


def mesh_object(name, bm, parent, mat=None, smooth_angle=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    if mat:
        me.materials.append(mat)
    if smooth_angle is not None:
        for p in me.polygons:
            p.use_smooth = True
        me.set_sharp_from_angle(angle=math.radians(smooth_angle))
    return ob


def add_box(bm, size, loc):
    mtx = Matrix.Translation(loc) @ Matrix.Diagonal((*size, 1.0))
    bmesh.ops.create_cube(bm, size=1.0, matrix=mtx)


def add_box_minmax(bm, lo, hi):
    size = [h - l for l, h in zip(lo, hi)]
    loc = [(l + h) / 2 for l, h in zip(lo, hi)]
    add_box(bm, size, loc)


def add_cyl(bm, r, depth, segs, mtx):
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=r, radius2=r, depth=depth, matrix=mtx)


def grate_bar(bm, lo, hi, long_axis):
    """Four faces between banding strips; both ends are concealed by the strips."""
    end_loops = []
    for end in (lo[long_axis], hi[long_axis]):
        ring = []
        for side, height in ((0, 0), (1, 0), (1, 1), (0, 1)):
            point = [0, 0, (lo, hi)[height][2]]
            point[long_axis] = end
            point[1-long_axis] = (lo, hi)[side][1-long_axis]
            ring.append(bm.verts.new(point))
        end_loops.append(ring)
    a, b = end_loops
    for i in range(4):
        j = (i + 1) % 4
        verts = (a[i], a[j], b[j], b[i])
        bm.faces.new(verts if long_axis == 0 else tuple(reversed(verts)))


def lifting_lug(bm, x, wall_y, side, z):
    """Welded lifting tab with a through-hole and a flared base against the wall."""
    sections = []
    for y in (wall_y, wall_y + side*0.016):
        outer, inner = [], []
        for i in range(16):
            a = math.tau*i/16
            c, s = math.cos(a), math.sin(a)
            outer.append(bm.verts.new((x + c*(0.056 if s>0 else 0.074), y, z+s*(0.056 if s>0 else 0.077))))
            inner.append(bm.verts.new((x+0.025*c, y, z+0.025*s)))
        sections.append((outer, inner))
    front, back = sections
    faces = []
    for i in range(16):
        j = (i+1)%16
        for a,b in (front, back, (front[0],back[0]), (front[1],back[1])):
            faces.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)


def add_wedge(bm, x_high, x_low, half_w, h):
    """Ramp wedge: full height h at x_high, zero at x_low, width 2*half_w."""
    vs = [bm.verts.new(v) for v in (
        (x_high, -half_w, 0), (x_low, -half_w, 0), (x_high, -half_w, h),
        (x_high, half_w, 0), (x_low, half_w, 0), (x_high, half_w, h))]
    f = lambda *i: bm.faces.new([vs[k] for k in i])
    f(0, 1, 2); f(3, 5, 4)                 # sides
    f(0, 3, 4, 1)                          # bottom
    f(1, 4, 5, 2)                          # slope
    f(0, 2, 5, 3)                          # back
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def add_wedge_y(bm, x_high, x_low, y0, y1, h):
    """Wedge between y0 and y1: height h at x_high, zero at x_low."""
    vs = [bm.verts.new(v) for v in (
        (x_high, y0, 0), (x_low, y0, 0), (x_high, y0, h),
        (x_high, y1, 0), (x_low, y1, 0), (x_high, y1, h))]
    new_faces = []
    for idx in ((0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (0, 2, 5, 3)):
        new_faces.append(bm.faces.new([vs[k] for k in idx]))
    bmesh.ops.recalc_face_normals(bm, faces=new_faces)


def bevel_mesh(bm, width, segments=1):
    """Chamfer every hard edge so the parts catch highlights in game."""
    bm.edges.ensure_lookup_table()
    sharp = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > math.radians(30)]
    if sharp:
        bmesh.ops.bevel(bm, geom=sharp, offset=width, offset_type="OFFSET", segments=segments,
                        profile=0.5, affect="EDGES", clamp_overlap=True)


def set_rigid(ob, group, mask, trigger=False):
    """Store GIANTS exporter attributes the same way its UI 'Apply' button does."""
    ob["i3D_static"] = True
    ob["i3D_kinematic"] = False
    ob["i3D_dynamic"] = False
    ob["i3D_compound"] = False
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


def area_nodes(parent, name, hx, hy, top=None):
    """start node + Width (X) + Height (ground depth) children, or start + End for test areas."""
    start = empty(name, parent, (-hx, hy, 0))
    if top is None:
        empty(name + "Width", start, (2 * hx, 0, 0))
        empty(name + "Height", start, (0, -2 * hy, 0))
    else:
        empty(name.replace("Start", "End"), start, (2 * hx, -2 * hy, top))
    return start


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------
def build():
    clear_scene()
    scn = bpy.context.scene
    scn.unit_settings.system = "METRIC"
    scn.unit_settings.scale_length = 1.0

    m_pan = material("pan_mat", (0.20, 0.30, 0.45), 0.4, 0.5)          # painted steel
    m_grate = material("grate_mat", (0.62, 0.63, 0.64), 1.0, 0.45)    # galvanized
    m_ramp = material("ramp_mat", (0.45, 0.46, 0.47), 0.9, 0.55)       # checker plate
    m_valve = material("valve_mat", (0.75, 0.10, 0.05), 0.2, 0.5)
    m_line = material("platform_line_mat", (0.90, 0.60, 0.02), 0.0, 0.6)

    root = empty("fluidChangeStation")
    visuals = empty("visuals", root)
    collisions = empty("collisions", root)

    hx, hy = PAN_L / 2, PAN_W / 2
    rim_z = PAN_H - GRATE_T            # top of walls, grate sits on top
    meshes = []

    # ---------------------------------------------------------------- pan tub
    # 8 mm plate floor and walls, inner ledge for the grating, outward rolled
    # lip, vertical stiffener ribs and four lifting lugs. All edges bevelled.
    T = 0.008
    bm = bmesh.new()
    add_box_minmax(bm, (-hx, -hy, 0), (hx, hy, 0.012))                                  # floor
    add_box_minmax(bm, (-hx, -hy, 0), (hx, -hy + T, rim_z))                             # long walls
    add_box_minmax(bm, (-hx, hy - T, 0), (hx, hy, rim_z))
    add_box_minmax(bm, (-hx, -hy + T, 0), (-hx + T, hy - T, rim_z))                     # short walls
    add_box_minmax(bm, (hx - T, -hy + T, 0), (hx, hy - T, rim_z))
    LIP = 0.05
    add_box_minmax(bm, (-hx - LIP, -hy - LIP, rim_z - 0.012), (hx + LIP, -hy, rim_z))   # lip
    add_box_minmax(bm, (-hx - LIP, hy, rim_z - 0.012), (hx + LIP, hy + LIP, rim_z))
    add_box_minmax(bm, (-hx - LIP, -hy, rim_z - 0.012), (-hx, hy, rim_z))
    add_box_minmax(bm, (hx, -hy, rim_z - 0.012), (hx + LIP, hy, rim_z))
    add_box_minmax(bm, (-hx - LIP, -hy - LIP, rim_z - 0.06), (hx + LIP, -hy - LIP + 0.01, rim_z))  # lip skirt
    add_box_minmax(bm, (-hx - LIP, hy + LIP - 0.01, rim_z - 0.06), (hx + LIP, hy + LIP, rim_z))
    LEDGE = 0.045                                                                      # grating ledge
    add_box_minmax(bm, (-hx + T, -hy + T, rim_z - 0.01), (hx - T, -hy + T + LEDGE, rim_z))
    add_box_minmax(bm, (-hx + T, hy - T - LEDGE, rim_z - 0.01), (hx - T, hy - T, rim_z))
    add_box_minmax(bm, (-hx + T, -hy + T + LEDGE, rim_z - 0.01), (-hx + T + LEDGE, hy - T - LEDGE, rim_z))
    add_box_minmax(bm, (hx - T - LEDGE, -hy + T + LEDGE, rim_z - 0.01), (hx - T, hy - T - LEDGE, rim_z))
    n_rib = 12                                                                         # stiffener ribs
    for i in range(n_rib + 1):
        x = -hx + 0.15 + i * (PAN_L - 0.3) / n_rib
        for sy in (-1, 1):
            y0 = sy * hy
            add_box_minmax(bm, (x - 0.006, min(y0, y0 + sy * 0.045), 0.0),
                           (x + 0.006, max(y0, y0 + sy * 0.045), rim_z - 0.012))
    for y in (-hy / 2, 0.0, hy / 2):
        for sx in (-1, 1):
            x0 = sx * hx
            add_box_minmax(bm, (min(x0, x0 + sx * 0.045), y - 0.006, 0.0),
                           (max(x0, x0 + sx * 0.045), y + 0.006, rim_z - 0.012))
    bevel_mesh(bm, 0.003)
    for x in (-hx + 0.6, hx - 1.4):                                                    # lifting lugs
        for sy in (-1, 1):
            yy = sy * (hy + LIP)
            lifting_lug(bm, x, yy, sy, rim_z - 0.105)
            add_box(bm, (0.14, LIP+0.012, 0.022), (x, sy*(hy+LIP/2), rim_z-0.165))
    meshes.append(mesh_object("pan", bm, visuals, m_pan, 30))

    # ---------------------------------------------------------------- grate supports
    # Centre spine (I-beam) along X, cross beams under the panel joints, posts.
    bm = bmesh.new()
    beam_top = rim_z - 0.01
    add_box_minmax(bm, (-hx + T, -0.04, beam_top - 0.008), (hx - T, 0.04, beam_top))  # I-beam flanges
    add_box_minmax(bm, (-hx + T, -0.04, beam_top - 0.10), (hx - T, 0.04, beam_top - 0.092))
    add_box_minmax(bm, (-hx + T, -0.003, beam_top - 0.092), (hx - T, 0.003, beam_top - 0.008))
    for x in (-hx / 3, hx / 3):
        add_box_minmax(bm, (x - 0.04, -hy + T, beam_top - 0.008), (x + 0.04, hy - T, beam_top))
        add_box_minmax(bm, (x - 0.003, -hy + T, beam_top - 0.08), (x + 0.003, hy - T, beam_top - 0.008))
    for x in (-hx * 0.8, -hx / 3, hx / 3, hx * 0.8):
        add_box_minmax(bm, (x - 0.03, -0.03, 0.012), (x + 0.03, 0.03, beam_top - 0.10))
        add_box_minmax(bm, (x - 0.06, -0.06, 0.012), (x + 0.06, 0.06, 0.02))           # base plate
    bevel_mesh(bm, 0.002)
    meshes.append(mesh_object("grateSupports", bm, visuals, m_grate, 30))

    # ---------------------------------------------------------------- grating panels
    # 6 removable panels (3 along X, 2 across). Bearing bars 30 x 4 mm at 34 mm
    # pitch span across Y; cross rods every 100 mm; 5 mm banding bar around each panel.
    bm = bmesh.new()
    gap = 0.008
    x_edges = [-hx + T, -hx / 3, hx / 3, hx - T]
    y_edges = [-hy + T, 0.0, hy - T]
    z0, z1 = rim_z, PAN_H
    for xi in range(3):
        for yi in range(2):
            ax0, ax1 = x_edges[xi] + gap, x_edges[xi + 1] - gap
            ay0, ay1 = y_edges[yi] + gap, y_edges[yi + 1] - gap
            # banding
            add_box_minmax(bm, (ax0, ay0, z0), (ax1, ay0 + 0.005, z1))
            add_box_minmax(bm, (ax0, ay1 - 0.005, z0), (ax1, ay1, z1))
            add_box_minmax(bm, (ax0, ay0 + 0.005, z0), (ax0 + 0.005, ay1 - 0.005, z1))
            add_box_minmax(bm, (ax1 - 0.005, ay0 + 0.005, z0), (ax1, ay1 - 0.005, z1))
            # bearing bars across Y
            x = ax0 + 0.005 + BAR_SPACING
            while x < ax1 - 0.005 - 0.01:
                grate_bar(bm, (x - BAR_W / 2, ay0 + 0.005, z0), (x + BAR_W / 2, ay1 - 0.005, z1), 1)
                x += BAR_SPACING
            # Recess the cross rods to avoid coplanar surfaces where bars cross.
            y = ay0 + 0.1
            while y < ay1 - 0.05:
                grate_bar(bm, (ax0 + 0.005, y - 0.003, z1 - 0.010), (ax1 - 0.005, y + 0.003, z1 - 0.002), 0)
                y += 0.1
            # Retainers straddle adjacent bars just above the panel seat.
            for x, y in ((ax0+0.056, ay0+0.025), (ax1-0.056, ay1-0.025)):
                add_box(bm, (0.086, 0.032, 0.004), (x, y, z1+0.002))
                add_cyl(bm, 0.010, 0.005, 6, Matrix.Translation((x,y,z1+0.0065)))
    meshes.append(mesh_object("grate", bm, visuals, m_grate))

    # ---------------------------------------------------------------- ramps
    # 8 mm checker-plate deck, wedge side rails, three under-ribs, round-bar
    # traction cleats, hinge knuckles at the pan end and a ground toe lip.
    slope = math.atan2(PAN_H, RAMP_L)
    deck_len = math.hypot(PAN_H, RAMP_L)
    for name, sign in (("rampRight", 1), ("rampLeft", -1)):
        bm = bmesh.new()
        mid = Vector((sign * (hx + RAMP_L / 2), 0, PAN_H / 2))
        rot = Matrix.Rotation(sign * slope, 4, "Y")
        def on_deck(s, y, up):
            return mid + (rot @ Vector((s, y, up)))
        def deck_box(size, s, y, up):
            m = Matrix.Translation(on_deck(s, y, up)) @ rot @ Matrix.Diagonal((*size, 1.0))
            bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        deck_box((deck_len, PAN_W - 0.02, 0.008), 0, 0, -0.004)
        s = -deck_len / 2 + 0.18
        while s < deck_len / 2 - 0.12:                                                  # cleats
            deck_box((0.022, PAN_W - 0.16, 0.014), s, 0, 0.007)
            s += 0.16
        for y in (-hy + 0.01, hy - 0.02):                                               # side rails
            add_wedge_y(bm, sign * hx, sign * (hx + RAMP_L), y, y + 0.012, PAN_H + 0.04)
        for y in (-hy / 2, 0.0, hy / 2):                                                # under ribs
            add_wedge_y(bm, sign * hx, sign * (hx + RAMP_L * 0.92), y - 0.005, y + 0.005, PAN_H - 0.01)
        add_box_minmax(bm, (min(sign * (hx + RAMP_L), sign * (hx + RAMP_L - 0.06)), -hy + 0.01, 0),
                       (max(sign * (hx + RAMP_L), sign * (hx + RAMP_L - 0.06)), hy - 0.01, 0.012))   # toe
        bevel_mesh(bm, 0.002)
        n_k = 6                                                                          # hinge knuckles
        for k in range(n_k):
            y = -hy + 0.25 + k * (PAN_W - 0.5) / (n_k - 1)
            m = Matrix.Translation((sign * (hx + 0.02), y, PAN_H - 0.03)) @ Matrix.Rotation(math.radians(90), 4, "X")
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=10, radius1=0.022,
                                  radius2=0.022, depth=0.14, matrix=m)
        meshes.append(mesh_object(name, bm, visuals, m_ramp, 30))

    # ---------------------------------------------------------------- drain
    # The sump intake is 54 mm OD with a 110 mm coupling. Its mating face
    # lies 510.5 mm forward of the vehicle link node. Recess the gasket seat.
    dx, dz = hx - .8, .15
    bm = bmesh.new()
    profile = [(0,.049),(.015,.049),(.021,.027),(.135,.027),
               (.139,.036),(.152,.036),(.159,.042),(.174,.046),
               (.222,.046),(.237,.042),(.244,.036),(.257,.036),(.261,.027),
               (.355,.027),(.366,.035),(.370,.052),(.373,.055),
               (.3895,.055),(.3895,.039),(.3855,.039),(.3855,.0235),(0,.0235)]
    rings = []
    for offset,radius in profile:
        rings.append([bm.verts.new((dx+radius*math.cos(math.tau*i/16),-hy-offset,
                                    dz+radius*math.sin(math.tau*i/16))) for i in range(16)])
    for ra,rb in zip(rings,rings[1:]+rings[:1]):
        for i in range(16):
            j=(i+1)%16
            bm.faces.new((ra[i],ra[j],rb[j],rb[i]))
    # Cast valve stem boss, packing nut and hold-down saddle.
    vy = -hy-.198
    for radius,depth,z,sides in [(.021,.027,.201,16),(.019,.011,.220,6),
                                  (.010,.017,.234,16),(.012,.008,.254,6)]:
        add_cyl(bm,radius,depth,sides,Matrix.Translation((dx,vy,z)))
    add_box_minmax(bm,(dx-.018,-hy-.312,.008),(dx+.018,-hy-.286,.130))
    add_box_minmax(bm,(dx-.064,-hy-.325,0),(dx+.064,-hy-.273,.008))
    for x in (dx-.046,dx+.046):
        add_cyl(bm,.008,.007,6,Matrix.Translation((x,-hy-.299,.0115)))
    meshes.append(mesh_object("drain",bm,visuals,m_grate,35))
    bm=bmesh.new()
    add_box_minmax(bm,(dx-.013,vy-.012,.240),(dx+.146,vy+.012,.250))
    add_box_minmax(bm,(dx+.072,vy-.016,.237),(dx+.158,vy+.016,.253))
    bevel_mesh(bm,.002)
    meshes.append(mesh_object("drainValve",bm,visuals,m_valve,35))

    # ---------------------------------------------------------------- dispenser platform
    # Along the whole back (+Y) side, deck flush with the grate top. The front
    # WALKWAY metres are a walking path; the four dispensers stand behind it
    # (spawned by fluidChangeStation.xml at y = PLAT_Y0 + WALKWAY + DISP_DEPTH / 2).
    py0 = hy + LIP
    py1 = py0 + WALKWAY + DISP_DEPTH + PLAT_BACK
    px = hx + LIP
    bm = bmesh.new()
    add_box_minmax(bm, (-px, py0, PAN_H - 0.008), (px, py1, PAN_H))                     # tread plate deck
    for k in range(2):                                                                  # end steps
        sx0 = px + k * STEP_RUN
        top = PAN_H * (2 - k) / 3
        for sgn in (-1, 1):
            add_box_minmax(bm, (min(sgn * sx0, sgn * (sx0 + STEP_RUN)), py0, top - 0.008),
                           (max(sgn * sx0, sgn * (sx0 + STEP_RUN)), py1, top))
    meshes.append(mesh_object("platformDeck", bm, visuals, m_ramp, 30))
    bm = bmesh.new()
    deck_z = PAN_H - 0.008
    for y in (py0, py1 - 0.06):                                                         # long side channels
        add_box_minmax(bm, (-px, y, deck_z - 0.15), (px, y + 0.06, deck_z))
    n_x = 10
    for i in range(n_x + 1):                                                            # joists + legs
        x = -px + 0.03 + i * (2 * px - 0.06) / n_x
        add_box_minmax(bm, (x - 0.03, py0 + 0.06, deck_z - 0.10), (x + 0.03, py1 - 0.06, deck_z))
        for y in (py0 + 0.03, py1 - 0.03):
            add_box_minmax(bm, (x - 0.035, y - 0.035, 0.0), (x + 0.035, y + 0.035, deck_z - 0.15))
            add_box_minmax(bm, (x - 0.07, y - 0.07, 0.0), (x + 0.07, y + 0.07, 0.01))  # base plates
    add_box_minmax(bm, (-px, py0 - 0.004, 0.03), (px, py0, deck_z - 0.15))             # kick plate (front)
    for k in range(2):                                                                  # step stringers
        sx0 = px + k * STEP_RUN
        top = PAN_H * (2 - k) / 3 - 0.008
        for sgn in (-1, 1):
            for y in (py0, py1 - 0.05):
                add_box_minmax(bm, (min(sgn * sx0, sgn * (sx0 + STEP_RUN)), y, 0.0),
                               (max(sgn * sx0, sgn * (sx0 + STEP_RUN)), y + 0.05, top))
    bevel_mesh(bm, 0.002)
    meshes.append(mesh_object("platformFrame", bm, visuals, m_pan, 30))
    bm = bmesh.new()                                                                    # yellow edge line
    add_box_minmax(bm, (-px, py0, PAN_H), (px, py0 + 0.05, PAN_H + 0.001))
    meshes.append(mesh_object("platformEdgeLine", bm, visuals, m_line, None))

    # ---------------------------------------------------------------- collisions
    bm = bmesh.new()
    add_box_minmax(bm, (-hx, -hy, rim_z), (hx, hy, PAN_H))
    set_rigid(mesh_object("grateCollision", bm, collisions), ROAD_GROUP, ROAD_MASK)

    bm = bmesh.new()
    add_box_minmax(bm, (-hx, -hy, 0), (hx, hy, rim_z))
    set_rigid(mesh_object("panCollision", bm, collisions), BUILDING_GROUP, BUILDING_MASK)

    bm = bmesh.new()
    add_box_minmax(bm, (-(hx + LIP), hy + LIP, 0), (hx + LIP, hy + LIP + WALKWAY + DISP_DEPTH + PLAT_BACK, PAN_H))
    for k in range(2):
        sx0 = hx + LIP + k * STEP_RUN
        for sgn in (-1, 1):
            add_box_minmax(bm, (min(sgn * sx0, sgn * (sx0 + STEP_RUN)), hy + LIP, 0),
                           (max(sgn * sx0, sgn * (sx0 + STEP_RUN)), hy + LIP + WALKWAY + DISP_DEPTH + PLAT_BACK,
                            PAN_H * (2 - k) / 3))
    set_rigid(mesh_object("platformCollision", bm, collisions), ROAD_GROUP, ROAD_MASK)

    for name, sign in (("rampRightCollision", 1), ("rampLeftCollision", -1)):
        bm = bmesh.new()
        add_wedge(bm, sign * hx, sign * (hx + RAMP_L), hy, PAN_H)
        set_rigid(mesh_object(name, bm, collisions), ROAD_GROUP, ROAD_MASK)

    # ---------------------------------------------------------------- ADS sump vehicle
    # The placeable spawns fluidChangeStationSump.xml here (placeableVehicle). The sump
    # holds the ADS fill unit, catch area, fluid surface and the ADS oil gun holder.
    empty("linkNode", root, SUMP_POS)

    # ---------------------------------------------------------------- areas
    ax, ay = hx + RAMP_L + MARGIN, hy + SUMP_CLEAR
    area_nodes(empty("clearAreas", root), "clearArea1", ax, ay)
    area_nodes(empty("levelAreas", root), "levelArea1", ax, ay)
    area_nodes(empty("testAreas", root), "testArea1Start", ax, ay, top=2.0)
    tip = empty("tipOcclusionUpdateArea", root, (-ax, ay, 0))
    empty("tipOcclusionUpdateAreaEnd", tip, (2 * ax, -2 * ay, 0))

    uv_unwrap(meshes)

    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = root
    root.select_set(True)
    return root


if __name__ == "__main__":
    build()

