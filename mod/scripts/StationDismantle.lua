-- ==========================================================
--  StationDismantle
--  Takes a station down with the impact wrench, as ADS does with its wall
--  heaters: same marker, prompt, progress bar and wrench work. The station
--  comes back packed on its pallet, next to where it stood.
--
--  XML (placeable): placeable.stationDelivery
--    #wrenchPoint    where the marker is, local to the root. Only then it is offered.
--    .extraPallet(?)#wrenchPoint
--                    marker for only this part (the dispensers of the Fluid Service Station).
--                    ADS has one marker per station: it is the one nearest to the player.
--
--  * ADS keeps everything the wrench can take down in ADS_WallMount.instances.
--    Stations are added to that list, so the marker is ADS's own. The request
--    is wrapped, because ADS would look for one of its own cartons.
--    Its events carry the request to the server and the result back.
--  * ADS versions without this wrench work have no such marker. There the
--    ADS Inventory is the only way to pack a station.
--  * A pallet needs room: flat floor and nothing in the way, in sight of the
--    player. The nearest such place is taken. Without one the station stays.
--  * What keeps a station from being reset in the Inventory (waste in the pan,
--    a gun that is out, dispensers on the platform) also applies here.
-- ==========================================================

StationDismantle = {}

local ADS_MOD = "FS25_AdvancedDamageSystem"

local CHECK_INTERVAL = 100       -- ms
local SEARCH_RADIUS = 12         -- player to the pallet's middle
local SEARCH_STEP = 0.5
local MARGIN = 0.15              -- around the pallet
local PLAYER_ROOM = 0.6
local MAX_STEP = 0.5             -- floor above the player's feet
local MAX_DROP = 1               -- floor below them, for a player on a platform or a ramp
local MAX_UNEVENNESS = 0.1
local EYE_HEIGHT = 1.55
local FLOOR_SAMPLES = {{0, 0}, {-1, -1}, {-1, 1}, {1, -1}, {1, 1}, {0, -1}, {0, 1}, {-1, 0}, {1, 0}}

local jobs = {}                  -- server: player -> job
local hooksInstalled = false

local function getAds(name)
    local env = _G[ADS_MOD]
    return env ~= nil and env[name] or nil
end

local function isLive(object)
    return object ~= nil and not object.isDeleted and not object.isDeleting and not object.markedForDeletion
end

-- ----------------------------------------------------------
--  Room for the pallets
-- ----------------------------------------------------------
local function getHasAncestor(node, ancestor)
    while node ~= nil and node ~= 0 do
        if node == ancestor then
            return true
        end
        node = getParent(node)
    end
    return false
end

local probe = {}

--- True for shapes of any of our stations. A pallet in a pan or on a platform would only be in the way.
local function getIsOnStation(node)
    while node ~= nil and node ~= 0 do
        local object = g_currentMission:getNodeObject(node)
        if object ~= nil and object.fcsPallet ~= nil then
            return true
        end
        node = getParent(node)
    end
    return false
end

--- The highest thing counts. A station is no floor, whether it goes away or stays.
function probe:onFloor(node, _, y, _, _, _, ny)
    if node ~= 0 and not getHasTrigger(node) and y > self.y then
        self.y = y
        self.isFloor = ny ~= nil and ny > 0.9 and not getHasAncestor(node, self.root) and not getIsOnStation(node)
    end
    return true
end

function probe:onObstacle(node)
    if node ~= 0 and not getHasTrigger(node) and node ~= g_terrainNode then
        self.isBlocked = true
        return false
    end
    return true
end

function probe:onSight(node)
    if node ~= 0 and not getHasTrigger(node) and not getHasAncestor(node, self.root) then
        self.isBlocked = true
        return false
    end
    return true
end

local function getFloor(x, z, yaw, halfX, halfZ, feet)
    local sinYaw, cosYaw = math.sin(yaw), math.cos(yaw)
    local low, high = math.huge, -math.huge
    for _, sample in ipairs(FLOOR_SAMPLES) do
        local dx, dz = sample[1] * halfX, sample[2] * halfZ
        local px, pz = x + cosYaw * dx + sinYaw * dz, z - sinYaw * dx + cosYaw * dz
        probe.y, probe.isFloor = getTerrainHeightAtWorldPos(g_terrainNode, px, 0, pz), true
        raycastAll(px, feet + MAX_STEP + 0.1, pz, 0, -1, 0, MAX_STEP + MAX_DROP + 0.2, "onFloor", probe,
            CollisionFlag.STATIC_OBJECT + CollisionFlag.BUILDING + (CollisionFlag.ROAD or 0))
        low, high = math.min(low, probe.y), math.max(high, probe.y)
        if not probe.isFloor or probe.y > feet + MAX_STEP or probe.y < feet - MAX_DROP or high - low > MAX_UNEVENNESS then
            return nil
        end
    end
    return high
end

local function getIsFree(x, y, z, yaw, halfX, halfZ, height)
    probe.isBlocked = false
    overlapBox(x, y + 0.05 + height * 0.5, z, 0, yaw, 0, halfX, height * 0.5, halfZ, "onObstacle", probe,
        CollisionFlag.STATIC_OBJECT + CollisionFlag.BUILDING + CollisionFlag.VEHICLE + CollisionFlag.DYNAMIC_OBJECT
        + CollisionFlag.TREE + (CollisionFlag.PLAYER or 0), true, true, true, true)
    return not probe.isBlocked
end

--- Not behind a wall of the room the player is in.
local function getIsInSight(x, y, z, px, feet, pz)
    local dx, dy, dz = x - px, y + 1 - (feet + EYE_HEIGHT), z - pz
    local distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    probe.isBlocked = false
    raycastAll(px, feet + EYE_HEIGHT, pz, dx / distance, dy / distance, dz / distance, distance, "onSight", probe,
        CollisionFlag.STATIC_OBJECT + CollisionFlag.BUILDING)
    return not probe.isBlocked
end

--- Nearest free places for pallets of these sizes ({width, length, height}), or nil if one has none.
function StationDismantle.findPlaces(station, player, sizes)
    local px, feet, pz = getWorldTranslation(player.rootNode)
    local dirX, _, dirZ = localDirectionToWorld(station.rootNode, 0, 0, 1)
    local stationYaw = MathUtil.getYRotationFromDirection(dirX, dirZ)
    local sinYaw, cosYaw = math.sin(stationYaw), math.cos(stationYaw)
    local spots = {}
    local numSteps = math.floor(SEARCH_RADIUS / SEARCH_STEP)
    for i = -numSteps, numSteps do
        for j = -numSteps, numSteps do
            local dx, dz = i * SEARCH_STEP, j * SEARCH_STEP
            local distance = math.sqrt(dx * dx + dz * dz)
            if distance <= SEARCH_RADIUS then
                table.insert(spots, {x = px + cosYaw * dx + sinYaw * dz, z = pz - sinYaw * dx + cosYaw * dz, distance = distance})
            end
        end
    end
    table.sort(spots, function(a, b)
        return a.distance < b.distance
    end)

    probe.root = station.rootNode
    local places = {}
    for _, size in ipairs(sizes) do
        local halfX, halfZ = size.width * 0.5 + MARGIN, size.length * 0.5 + MARGIN
        local radius = math.sqrt(halfX * halfX + halfZ * halfZ)
        local place
        for _, spot in ipairs(spots) do
            local isApart = spot.distance >= math.min(halfX, halfZ) + PLAYER_ROOM
            for _, other in ipairs(places) do
                isApart = isApart and MathUtil.vector2Length(spot.x - other.x, spot.z - other.z) >= radius + other.radius
            end
            for turn = 0, isApart and 1 or -1 do
                local yaw = stationYaw + turn * math.pi * 0.5
                local y = getFloor(spot.x, spot.z, yaw, halfX, halfZ, feet)
                if y ~= nil and getIsFree(spot.x, y, spot.z, yaw, halfX, halfZ, size.height)
                    and getIsInSight(spot.x, y, spot.z, px, feet, pz) then
                    place = {x = spot.x, y = y + 0.03, z = spot.z, yaw = yaw, radius = radius}
                    break
                end
            end
            if place ~= nil then
                break
            end
        end
        if place == nil then
            return nil
        end
        table.insert(places, place)
    end
    return places
end

-- ----------------------------------------------------------
--  Work
-- ----------------------------------------------------------
--- Marker the player is nearest to, and the part of the station it stands for (nil: all of it).
local function getNearestPoint(station, player)
    local entry = getAds("ADS_WallMount").instances[station]
    if entry.partNode == nil then
        return entry.wholeNode, nil
    end
    local x, y, z = getWorldTranslation(player.rootNode)
    local function getDistance(node)
        local nx, ny, nz = getWorldTranslation(node)
        return MathUtil.vector3Length(nx - x, ny - y, nz - z)
    end
    if getDistance(entry.partNode) < getDistance(entry.wholeNode) then
        return entry.partNode, station.fcsPart
    end
    return entry.wholeNode, nil
end

--- Text why the station can't be taken down now, or nil.
local function getRefusal(station, part)
    local vehicle = PlaceableFluidChangeStation.getVehicles(station, part)[1]
    if station.fcsIsBeingPacked or not isLive(vehicle) then
        return g_i18n:getText("fcs_dismantle_notNow")
    end
    return StationInventory.getPackingObstacle(station, vehicle, part)
end

local function showRefusal(player, connection, text)
    if connection == nil and player == g_localPlayer then
        g_currentMission:showBlinkingWarning(text, 2500)
        getAds("ADS_ServicePointHud").playDenied()
    end
end

local function notify(job, status)
    getAds("ADS_DismantleEvent").notify(job.player, job.connection, status, job.station)
end

--- The player still stands there with the same wrench, and may do this.
local function getCanWork(job)
    local player, connection = job.player, job.connection
    local playerSystem = g_currentMission.playerSystem
    return isLive(job.station) and player ~= nil and not player.isDeleted
        and (connection == nil or playerSystem:getPlayerByConnection(connection) == player)
        and player:getHeldHandTool() == job.tool
        and g_currentMission:getHasPlayerPermission(Farm.PERMISSION.SELL_PLACEABLE or "sellPlaceable", connection, player.farmId)
        and getAds("ADS_WallMount").getDismantleNode(job.station, player) ~= nil
        and select(2, getNearestPoint(job.station, player)) == job.part
end

local function startServer(station, player, connection)
    if jobs[player] ~= nil then
        return false
    end
    local status = getAds("ADS_DismantleEvent")
    local job = {station = station, player = player, connection = connection, tool = player:getHeldHandTool(), elapsed = 0, check = 0}
    for _, other in pairs(jobs) do
        if other.station == station then
            notify(job, status.BLOCKED)
            return false
        end
    end
    _, job.part = getNearestPoint(station, player)
    local text = getRefusal(station, job.part)
    if text ~= nil and connection == nil then
        showRefusal(player, connection, text)
        return false
    end
    if text ~= nil or not getCanWork(job) then
        notify(job, status.BLOCKED)
        return false
    end
    jobs[player] = job
    notify(job, status.STARTED)
    return true
end

local function finishServer(job)
    local status = getAds("ADS_DismantleEvent")
    local function fail(text)
        notify(job, text ~= nil and job.connection == nil and status.CANCELLED or status.BLOCKED)
        if text ~= nil then
            showRefusal(job.player, job.connection, text)
        end
    end
    local text = getRefusal(job.station, job.part)
    if text ~= nil then
        return fail(text)
    end
    local hasPlaces = true
    local isStarted = StationInventory.packStationServer(job.station, function(sizes)
        local places = StationDismantle.findPlaces(job.station, job.player, sizes)
        hasPlaces = places ~= nil
        return places
    end, function(isPacked)
        if isPacked then
            notify(job, status.DONE)
        else
            fail()
        end
    end, job.part)
    if not isStarted then
        fail(not hasPlaces and g_i18n:getText("fcs_dismantle_noRoom") or nil)
    end
end

function StationDismantle.update(dt)
    if next(jobs) == nil then
        return
    end
    if g_currentMission == nil or g_currentMission.isExitingGame then
        jobs = {}
        return
    end
    local duration = getAds("ADS_Config").INSTALLATION_BOX.DISMANTLE_MS
    local finished = {}
    for player, job in pairs(jobs) do
        job.elapsed, job.check = job.elapsed + dt, job.check + dt
        local isDone = job.elapsed >= duration
        if isDone or job.check >= CHECK_INTERVAL then
            job.check = 0
            job.isCanceled = not getCanWork(job)
            if isDone or job.isCanceled then
                table.insert(finished, player)
            end
        end
    end
    for _, player in ipairs(finished) do
        local job = jobs[player]
        jobs[player] = nil
        if job.isCanceled then
            notify(job, getAds("ADS_DismantleEvent").CANCELLED)
        else
            finishServer(job)
        end
    end
end

-- ----------------------------------------------------------
--  ADS
-- ----------------------------------------------------------
local function installHooks()
    local mount, event = getAds("ADS_WallMount"), getAds("ADS_DismantleEvent")
    if mount == nil or mount.instances == nil or mount.getDismantleNode == nil or mount.requestDismantle == nil
        or mount.update == nil or event == nil or event.notify == nil or event.sendRequest == nil then
        return false
    end
    if hooksInstalled then
        return true
    end
    hooksInstalled = true

    local origRequest = mount.requestDismantle
    mount.requestDismantle = function(item, player, connection)
        local entry = mount.instances[item]
        if entry == nil or not entry.isFluidStation then
            return origRequest(item, player, connection)
        end
        if g_currentMission == nil or g_currentMission.isExitingGame then
            return false
        end
        if g_server ~= nil then
            return startServer(item, player, connection)
        end
        if mount.getActiveDismantle() ~= nil or mount.getDismantleNode(item, player) == nil then
            return false
        end
        -- The server's refusal has no reason with it.
        local _, part = getNearestPoint(item, player)
        local text = getRefusal(item, part)
        if text ~= nil then
            showRefusal(player, nil, text)
            return false
        end
        event.sendRequest(item)
        return true
    end

    -- ADS draws the marker at entry.node, so that stays the one of the player at this computer.
    local origNode = mount.getDismantleNode
    mount.getDismantleNode = function(item, player)
        local entry = mount.instances[item]
        if entry == nil or not entry.isFluidStation or player == nil or player.rootNode == nil or not isLive(item) then
            return origNode(item, player)
        end
        local shownNode = entry.node
        entry.node = getNearestPoint(item, player)
        local node = origNode(item, player)
        if player ~= g_localPlayer then
            entry.node = shownNode
        end
        return node
    end

    local origUpdate = mount.update
    mount.update = function(dt)
        origUpdate(dt)
        StationDismantle.update(dt)
    end
    return true
end

local function addPoint(station, x, y, z)
    local node = createTransformGroup("fcsWrenchPoint")
    link(station.rootNode, node)
    setTranslation(node, x, y, z)
    return node
end

--- Server and clients, once the station stands.
function StationDismantle.register(station)
    local x, y, z = station.xmlFile:getValue("placeable.stationDelivery#wrenchPoint")
    if x == nil or station.fcsPallet == nil or not installHooks() then
        return
    end
    local node = addPoint(station, x, y, z)
    local point = station.fcsPart ~= nil and station.fcsPart.wrenchPoint or {}
    local partNode = point[1] ~= nil and addPoint(station, point[1], point[2], point[3]) or nil
    getAds("ADS_WallMount").instances[station] = {node = node, wholeNode = node, partNode = partNode, isFluidStation = true}
end

function StationDismantle.unregister(station)
    local mount = getAds("ADS_WallMount")
    if mount == nil or mount.instances == nil or mount.instances[station] == nil then
        return
    end
    mount.instances[station] = nil
    for player, job in pairs(jobs) do
        if job.station == station then
            jobs[player] = nil
            notify(job, getAds("ADS_DismantleEvent").CANCELLED)
            break
        end
    end
end
