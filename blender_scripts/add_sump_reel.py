"""
Adds the dispenser's hose reel and a fixed power supply to a sump unit. Run once per sump .blend (bpy or Blender --background --python):
  python add_sump_reel.py <sump.blend> <fluidChangeStationDispenser.blend> <out.blend>

  * reel, hose guide and gun hanger come from the dispenser and go on the cabinet's right side (+X), placed to each other
    as on the dispenser. The reel plate takes the cabinet's paint slot, so the shop colour covers it too.
  * the cabinet's outlet moves behind the reel, and a short hose joins it to the reel's swivel
  * left side (-X): junction box with a conduit into the plinth, because the sump is wired into the building
  * zReelCollision keeps players out of the reel, and the player trigger reaches around it
"""

import math
import sys

import bpy  # first: outside Blender it brings bmesh and mathutils
import bmesh
from mathutils import Matrix, Vector

SUMP, DISPENSER, OUT = sys.argv[-3:]
WALL = 0.400                                 # cabinet side walls at x = +-WALL
SHIFT_Y, SHIFT_Z = 0.25, -0.578              # dispenser x -> sump y, dispenser z -> sump z
PLATE_Y = 0.363                              # back of the reel plate on the dispenser
OUTLET_MOVE = Vector((0, 0.17, -0.17))       # cabinet outlet, was at y 0, z 0.55
HOSE_RADIUS = 0.0105
PLINTH, SADDLES = 0.12, (0.33, 0.20)       # conduit on the left side, down into the plinth

# dispenser (x, y, z) -> sump (WALL + PLATE_Y - y, x + SHIFT_Y, z + SHIFT_Z)
TO_SUMP = Matrix.Translation((WALL + PLATE_Y, SHIFT_Y, SHIFT_Z)) @ Matrix.Rotation(math.pi / 2, 4, "Z")

bpy.ops.wm.open_mainfile(filepath=SUMP, load_ui=False)
objects = bpy.data.objects
assert "hoseReel" not in objects, "reel already added"
visuals = objects["visuals"]
collection = visuals.users_collection[0]

with bpy.data.libraries.load(DISPENSER) as (_, target):
    target.objects = ["reelCarrier", "hoseWindings_motor_oil", "gunHanger", "gunNode", "hoseStart"]
reel, windings, hanger, gun_node, hose_start = target.objects
world = {}
for ob in target.objects:                    # parents were not linked: walk them up by hand
    matrix, node = Matrix.Identity(4), ob
    while node is not None:
        matrix, node = node.matrix_parent_inverse @ node.matrix_basis @ matrix, node.parent
    world[ob] = matrix


def material(name):
    """The sump's own material where it has one, so nothing is doubled as name.001."""
    return bpy.data.materials[name]


def islands(bm):
    seen = set()
    for start in bm.verts:
        if start in seen:
            continue
        stack, island = [start], []
        seen.add(start)
        while stack:
            vert = stack.pop()
            island.append(vert)
            for edge in vert.link_edges:
                other = edge.other_vert(vert)
                if other not in seen:
                    seen.add(other)
                    stack.append(other)
        yield island


def add(name, mesh, parent=visuals):
    ob = objects.new(name, mesh)
    collection.objects.link(ob)
    ob.parent = parent
    return ob


def from_dispenser(name, source, swap, drop=lambda low, high: False):
    mesh = source.data.copy()
    mesh.name = name
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.transform(world[source])
    for island in list(islands(bm)):
        low = Vector([min(v.co[i] for v in island) for i in range(3)])
        high = Vector([max(v.co[i] for v in island) for i in range(3)])
        if drop(low, high):
            bmesh.ops.delete(bm, geom=island, context="VERTS")
    bm.transform(TO_SUMP)
    bm.to_mesh(mesh)
    bm.free()
    for i, slot in enumerate(mesh.materials):
        base = slot.name.split(".0")[0]
        mesh.materials[i] = material(swap.get(base, base))
    return add(name, mesh)


class Parts:
    """Collects simple solids in one mesh, UVs in metres like the rest of the mod."""

    def __init__(self, *materials):
        self.bm, self.materials = bmesh.new(), materials
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.wear = self.bm.loops.layers.uv.new("UVMap_wear")

    def tube(self, path, radii, mat, sides=12, caps=True, smooth=True):
        """path: points; radii: one radius or one per point"""
        path = [Vector(p) for p in path]
        radii = [radii] * len(path) if isinstance(radii, (int, float)) else radii
        directions = [(path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized() for i in range(len(path))]
        side = directions[0].orthogonal().normalized()
        rings, along = [], [0.0]
        for i, (point, direction) in enumerate(zip(path, directions)):
            side = (side - direction * side.dot(direction)).normalized()
            up = direction.cross(side)
            rings.append([self.bm.verts.new(point + (side * math.cos(a) + up * math.sin(a)) * radii[i])
                          for a in (2 * math.pi * k / sides for k in range(sides))])
            if i:
                along.append(along[-1] + max((point - path[i - 1]).length, abs(radii[i] - radii[i - 1])))
        around = 2 * math.pi * max(radii) / sides
        for i in range(len(rings) - 1):
            for k in range(sides):
                n = (k + 1) % sides
                face = self.bm.faces.new((rings[i][k], rings[i][n], rings[i + 1][n], rings[i + 1][k]))
                face.material_index, face.smooth = mat, smooth
                for loop, uv in zip(face.loops, ((k, i), (k + 1, i), (k + 1, i + 1), (k, i + 1))):
                    loop[self.uv].uv = (uv[0] * around, along[uv[1]])
        if caps:
            for ring, flip in ((rings[0], True), (rings[-1], False)):
                face = self.bm.faces.new(reversed(ring) if flip else ring)
                face.material_index = mat
                for k, loop in enumerate(face.loops):
                    loop[self.uv].uv = (max(radii) * math.cos(2 * math.pi * k / sides), max(radii) * math.sin(2 * math.pi * k / sides))

    def box(self, low, high, mat):
        verts = bmesh.ops.create_cube(self.bm, size=1)["verts"]
        low, high = Vector(low), Vector(high)
        for v in verts:
            v.co = Vector([(low[i] + high[i]) / 2 + v.co[i] * (high[i] - low[i]) for i in range(3)])
        for face in {f for v in verts for f in v.link_faces}:
            face.material_index = mat
            axis = max(range(3), key=lambda i: abs((face.verts[0].co - face.verts[1].co).cross(face.verts[1].co - face.verts[2].co)[i]))
            u, w = [i for i in range(3) if i != axis]
            for loop in face.loops:
                loop[self.uv].uv = (loop.vert.co[u], loop.vert.co[w])

    def finish(self, name):
        self.bm.normal_update()
        mesh = bpy.data.meshes.new(name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        for name_ in self.materials:
            mesh.materials.append(material(name_))
        ob = add(name, mesh)
        mesh.uv_layers.active = mesh.uv_layers["UVMap_wear"]
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=0.01)
        bpy.ops.object.mode_set(mode="OBJECT")
        mesh.uv_layers.active = mesh.uv_layers["UVMap"]
        ob.select_set(False)
        return ob


def bezier(p0, p1, p2, p3, count):
    p0, p1, p2, p3 = map(Vector, (p0, p1, p2, p3))
    return [(1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3
            for t in (i / count for i in range(count + 1))]


# ---------------------------------------------------------------- reel, guide, hanger
for name in ("cart_Satin graphite polymer", "cart_Drawn stainless steel", "cart_Overmolded rubber"):
    if name not in bpy.data.materials:
        raise KeyError(name)


def is_pump_hose(low, high):
    """The dispenser's own hose from the reel's swivel to its pump, with the coupling there."""
    return high.x > -0.16 and low.z < 1.06 or (low.x > -0.15)


hanger_old = objects["gunHanger"]
bpy.data.objects.remove(hanger_old)
cabinet_paint = {"disp_frame_mat": "sump_cabinet_mat"}
hose_reel = from_dispenser("hoseReel", reel, cabinet_paint, is_pump_hose)
from_dispenser("hoseWindings", windings, {"reel_motor_oil_mat": "cart_Overmolded rubber"})
from_dispenser("gunHanger", hanger, {})

for name, source in (("gunNode", gun_node), ("hoseStart", hose_start)):
    node = objects[name]
    scale = node.scale.copy()
    location, rotation, _ = (TO_SUMP @ world[source]).decompose()
    node.matrix_world = Matrix.LocRotScale(location, rotation, scale)

# ---------------------------------------------------------------- outlet behind the reel, hose to the swivel
steel = objects["steelParts"]
bm = bmesh.new()
bm.from_mesh(steel.data)
moved = 0
for island in islands(bm):
    if min(v.co.x for v in island) > 0.39 and min(v.co.z for v in island) > 0.4:
        moved += 1
        for v in island:
            v.co += OUTLET_MOVE
assert moved in (1, 3), moved      # one mesh in the pit sump, three in the other
bm.to_mesh(steel.data)
bm.free()

swivel = TO_SUMP @ Vector((-0.179, 0.163, 1.172))
outlet = Vector((0.470, 0, 0.55)) + OUTLET_MOVE
hose = Parts("cart_Overmolded rubber", "sump_steel_mat")
path = bezier(swivel + Vector((0, 0, 0.006)), swivel - Vector((0, 0, 0.13)), outlet + Vector((0.13, 0, 0)), outlet - Vector((0.004, 0, 0)), 20)
hose.tube(path, HOSE_RADIUS, 0, caps=False)
for a, b in ((path[0], path[2]), (path[-1], path[-3])):      # crimped ferrules on both ends
    direction = (b - a).normalized()
    hose.tube([a + direction * d for d in (0, 0.002, 0.026, 0.028)], [0.0125, 0.0145, 0.0145, 0.0125], 1, 16)
hose.finish("reelFeedHose")

# ---------------------------------------------------------------- fixed power supply
SUPPLY_Y, BOX_Z = 0.17, 0.44
PIPE_X = -WALL - 0.026

supply = Parts("sump_motor_cowl_mat", "sump_steel_mat", "sump_rubber_mat")
# junction box: body, lid, four lid screws
supply.box((-WALL - 0.046, SUPPLY_Y - 0.050, BOX_Z - 0.050), (-WALL + 0.002, SUPPLY_Y + 0.050, BOX_Z + 0.050), 0)
supply.box((-WALL - 0.052, SUPPLY_Y - 0.053, BOX_Z - 0.053), (-WALL - 0.046, SUPPLY_Y + 0.053, BOX_Z + 0.053), 0)
for y in (-0.043, 0.043):
    for z in (-0.043, 0.043):
        supply.tube([(-WALL - d, SUPPLY_Y + y, BOX_Z + z) for d in (0.051, 0.0545)], 0.005, 1, 10)
# conduit from the box into the plinth: lock nut, pipe, two saddles, collar
supply.tube([(PIPE_X, SUPPLY_Y, z) for z in (BOX_Z - 0.049, BOX_Z - 0.064)], 0.018, 1, 6, smooth=False)
supply.tube([(PIPE_X, SUPPLY_Y, z) for z in (BOX_Z - 0.060, PLINTH - 0.010)], 0.0125, 1, 14, caps=False)
for z in SADDLES:
    supply.tube([(PIPE_X, SUPPLY_Y, z + d) for d in (-0.009, 0.009)], 0.0150, 1, 14)
    supply.box((-WALL - 0.004, SUPPLY_Y - 0.034, z - 0.009), (-WALL + 0.002, SUPPLY_Y + 0.034, z + 0.009), 1)
    supply.box((PIPE_X, SUPPLY_Y - 0.0148, z - 0.009), (-WALL - 0.002, SUPPLY_Y + 0.0148, z + 0.009), 1)
supply.tube([(PIPE_X, SUPPLY_Y, PLINTH + d) for d in (-0.002, 0.010, 0.016)], [0.030, 0.030, 0.016], 2, 18)
supply.finish("powerSupply")

# ---------------------------------------------------------------- collision and trigger
component = objects["sumpComponent"]
mesh = bpy.data.meshes.new("zReelCollision")
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
low, high = Vector((WALL, -0.24, 0.35)), Vector((0.80, 0.20, 0.85))
for v in bm.verts:
    v.co = Vector([(low[i] + high[i]) / 2 + v.co[i] * (high[i] - low[i]) for i in range(3)])
bm.to_mesh(mesh)
bm.free()
collision = add("zReelCollision", mesh, component)
for key in component.keys():
    if key.startswith("i3D_"):
        collision[key] = component[key]
collision["i3D_kinematic"], collision["i3D_compound"], collision["i3D_compoundChild"] = False, False, True
for slot in component.data.materials:
    mesh.materials.append(slot)
trigger = objects["playerTrigger"]
for v in trigger.data.vertices:
    if v.co.x > 0:
        v.co.x += 0.5

for ob in target.objects:
    objects.remove(ob)
bpy.ops.outliner.orphans_purge(do_recursive=True)
doubled = [m.name for m in bpy.data.materials if m.name[-4:-3] == "."]
print("@@ doubled materials", doubled, "| hose start", tuple(round(c, 3) for c in objects["hoseStart"].matrix_world.translation),
      "| gun", tuple(round(c, 3) for c in objects["gunNode"].matrix_world.translation))
print("@@ triangles", {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in visuals.children if o.type == "MESH"})
bpy.ops.wm.save_as_mainfile(filepath=OUT, compress=True)
