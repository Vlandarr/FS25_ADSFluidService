-- ==========================================================
--          LONG GUN HOSES THAT LIE ON THE GROUND
-- ==========================================================
-- ADS_Cables draws the hose of an oil gun as one hanging curve of six pieces, made for 8 m. The
-- dispensers' hoses reach 50 m, where that curve would float across the yard at hand height. Here
-- the two long middle pieces are replaced once the gun is some way off: the hose drops to the
-- ground near the reel, follows it and rises to the gun. The four short pieces at the reel and
-- the gun stay those of ADS.
--
-- Client side and only for drawing. Without the fields it needs (an ADS version that draws its
-- hoses differently) the hose stays as ADS draws it.

StationHose = {}

local START = 4.0               -- m between reel and gun where the hose begins to go down ...
local FULL = 8.0                -- ... and where it lies on the ground
local DROP = 1.5                -- m from each end for the way down / up
local PIECE = 2.0               -- m per piece on the ground
local STEPS = {0.5, 1.0}        -- shorter pieces on the way down and up
local CLEARANCE = 0.02          -- m between ground and centre line, above the hose radius
local PROBE_INTERVAL = 150      -- ms
local PROBE_UP = 0.15
local PROBE_DOWN = 4.0
local FLOOR_RESPONSE = 120      -- ms

local hoses = {}                -- cable of ADS_Cables -> {nodes, floor, elapsed}

local function smooth(t)
    t = math.max(0, math.min(1, t))
    return t * t * (3 - 2 * t)
end

local function getFloor(x, y, z)
    local floor = -math.huge
    if g_terrainNode ~= nil and g_terrainNode ~= 0 then
        floor = getTerrainHeightAtWorldPos(g_terrainNode, x, 0, z)
    end
    local mask = CollisionFlag.STATIC_OBJECT + CollisionFlag.BUILDING + CollisionFlag.ROAD
    local hit, _, hitY = RaycastUtil.raycastClosest(x, y + PROBE_UP, z, 0, -1, 0, PROBE_UP + PROBE_DOWN, mask)
    if hit ~= nil and hitY ~= nil then
        floor = math.max(floor, hitY)
    end
    return floor ~= -math.huge and floor or nil
end

--- Distances from the reel end where the pieces meet. They stay put while the gun moves away; only
--- the last ones follow it.
function StationHose.getSteps(length)
    local steps = {0}
    for _, s in ipairs(STEPS) do table.insert(steps, s) end
    local s = STEPS[#STEPS] + PIECE / 2
    while s < length - STEPS[#STEPS] - 0.5 do
        table.insert(steps, s)
        s = s + PIECE
    end
    for i = #STEPS, 1, -1 do table.insert(steps, length - STEPS[i]) end
    table.insert(steps, length)
    return steps
end

local function setPoint(node, name, x, y, z)
    local lx, ly, lz = worldToLocal(node, x, y, z)
    setShaderParameter(node, name, lx, ly, lz, 0, false)
end

--- One piece from a to b with the directions ta and tb, in the shader's single span form (the same
--- conversion as in ADS_Cables: +Z of the shape must not meet the direction of the hose).
local function drawPiece(node, a, b)
    local dx, dy, dz = b.x - a.x, b.y - a.y, b.z - a.z
    local length = math.max(MathUtil.vector3Length(dx, dy, dz), 0.001)
    local nx, ny, nz = dy * a.tz - dz * a.ty, dz * a.tx - dx * a.tz, dx * a.ty - dy * a.tx
    if MathUtil.vector3Length(nx, ny, nz) < 0.001 * length then
        nx, ny, nz = -dz, 0, dx
    end
    if MathUtil.vector3Length(nx, ny, nz) < 0.0001 then
        nx, ny, nz = 1, 0, 0
    end
    local upX, upY = 0, 1
    if math.abs(ny) > 0.98 * MathUtil.vector3Length(nx, ny, nz) then upX, upY = 1, 0 end
    setTranslation(node, a.x, a.y, a.z)
    setDirection(node, nx, ny, nz, upX, upY, 0)
    setPoint(node, "cv0", b.x - 2 * a.tx * length, b.y - 2 * a.ty * length, b.z - 2 * a.tz * length)
    setPoint(node, "cv3", b.x, b.y, b.z)
    setPoint(node, "cv4", a.x + 2 * b.tx * length, a.y + 2 * b.ty * length, a.z + 2 * b.tz * length)
end

local function hide(hose, first)
    for i = first, #hose.nodes do
        setVisibility(hose.nodes[i], false)
    end
end

local function getNode(cable, hose, i)
    if hose.nodes[i] == nil then
        local node = clone(cable.nodes[3], false, false, false)
        link(getRootNode(), node)
        setShaderParameter(node, "colorScale", hose.color[1], hose.color[2], hose.color[3], 0, false)
        setShaderParameter(node, "lengthAndDiameter", 1, cable.diameterScale or 1, 0, 0, false)
        setShaderParameter(node, "cv1", 0, 0, 0, 0, false)
        setShaderParameter(node, "cv2", 0, 0, 0, 0, false)
        hose.nodes[i] = node
    end
    return hose.nodes[i]
end

local function draw(cable, hose, dt)
    local first, last = cable.spans[3], cable.spans[4]
    local dx, dz = last.bx - first.ax, last.bz - first.az
    local length = math.sqrt(dx * dx + dz * dz)
    if length <= START then
        hide(hose, 1)       -- ADS has just shown and drawn its own pieces
        hose.floor = {}
        return
    end
    setVisibility(cable.nodes[3], false)
    setVisibility(cable.nodes[4], false)

    hose.elapsed = hose.elapsed + dt
    local probe = hose.elapsed >= PROBE_INTERVAL
    if probe then hose.elapsed = 0 end
    local blend = 1 - math.exp(-math.max(dt, 0) / FLOOR_RESPONSE)
    local down = smooth((length - START) / (FULL - START))
    local sag = cable.sag or 0

    local steps = StationHose.getSteps(length)
    local points = {}
    for i, s in ipairs(steps) do
        local t = s / length
        local point = {x = first.ax + dx * t, z = first.az + dz * t}
        local lineY = first.ay + (last.by - first.ay) * t
        local floor = hose.floor[i]
        if floor == nil or probe then
            floor = floor or {}
            floor.target = getFloor(point.x, lineY, point.z)
            floor.y = floor.y or floor.target
            hose.floor[i] = floor
        end
        local y = lineY - sag * smooth(1 - math.abs(2 * t - 1))
        if floor.target ~= nil then
            floor.y = floor.y + (floor.target - floor.y) * blend
            local weight = down * smooth(s / DROP) * smooth((length - s) / DROP)
            y = y + (floor.y + CLEARANCE + (cable.radius or 0) - y) * weight
        end
        point.y = y
        points[i] = point
    end
    for i = #steps + 1, #hose.floor do hose.floor[i] = nil end

    local n = #points
    for i, point in ipairs(points) do
        local a, b = points[math.max(i - 1, 1)], points[math.min(i + 1, n)]
        local tx, ty, tz = b.x - a.x, b.y - a.y, b.z - a.z
        if i == 1 or i == n then
            -- the direction of the ADS piece that meets this end
            if i == 1 then tx, ty, tz = first.tx, first.ty, first.tz else tx, ty, tz = last.ux, last.uy, last.uz end
        end
        local size = math.max(MathUtil.vector3Length(tx, ty, tz), 0.0001)
        point.tx, point.ty, point.tz = tx / size, ty / size, tz / size
    end
    for i = 1, n - 1 do
        local node = getNode(cable, hose, i)
        setVisibility(node, true)
        drawPiece(node, points[i], points[i + 1])
    end
    hide(hose, n)
end

function StationHose.add(cable, color)
    if type(cable.spans) ~= "table" or cable.spans[4] == nil or cable.spans[4].ux == nil or #cable.nodes < 6
        or RaycastUtil == nil or RaycastUtil.raycastClosest == nil then
        return
    end
    hoses[cable] = {nodes = {}, floor = {}, elapsed = 0, color = color}
end

function StationHose.remove(cable)
    local hose = hoses[cable]
    if hose == nil then return end
    hoses[cable] = nil
    for _, node in ipairs(hose.nodes) do
        if entityExists(node) then delete(node) end
    end
end

--- After ADS_Cables.update, which places the ends and its own pieces every frame.
function StationHose.update(dt)
    for cable, hose in pairs(hoses) do
        if cable.nodes ~= nil then
            draw(cable, hose, dt)
        end
    end
end
