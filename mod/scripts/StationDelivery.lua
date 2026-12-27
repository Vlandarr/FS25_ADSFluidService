-- ==========================================================
--  StationDelivery
--  A station bought as a pallet: haul it to the spot, choose where it goes,
--  and it is swapped for the placeable. Works like ADS's wall heater pallet
--  (ADS_HeaterDelivery) and uses its marker, prompts and keys.
--
--  XML (pallet):    vehicle.stationDelivery
--    #mountPoint       node of the ADS marker
--    #placeable        placeable XML, relative to this mod
--    #placeableConfig  placeable configuration that gets the pallet's option
--    .option(?)#saveId     saveId of the pallet's design option
--    .option(?)#placeable  placeable XML with this option (optional)
--    .option(?)#config     saveId of the placeable's option (optional)
--  XML (placeable): placeable.stationDelivery.box(?)
--    #min #max         solid parts, local to the root. Only these have to be free,
--                      so a station fits next to a wall.
--
--  * ADS only knows its own pallets. Its functions are wrapped, so that they
--    pass ours on to this file. Without ADS_HeaterDelivery (older ADS) the
--    pallets are not offered in the shop.
--  * On a floor (building, slab) nothing is changed. On open ground the
--    placeable's own leveling is applied, as from the construction menu.
--  * The client only sends pallet and pose. The server checks everything again.
-- ==========================================================

StationDelivery = {}

source(g_currentModDirectory .. "scripts/StationInventory.lua")

local ADS_MOD = "FS25_AdvancedDamageSystem"
local MOD_NAME = g_currentModName
local MOD_DIR = g_currentModDirectory
local SPEC = "spec_" .. MOD_NAME .. ".stationDelivery"
local GHOST_FILE = "pallets/ghostMaterials.i3d"

local START_REACH = 3.5          -- player to the pallet's side, as for ADS packages
local PLACE_REACH = 15           -- player and pallet to the station's middle
local EYE_HEIGHT = 1.55
local MAX_SPEED_KMH = 0.5
local MAX_PALLET_MOVE = 0.15     -- while the station is being loaded
local PREVIEW_INTERVAL = 50      -- ms
local ROTATE_SPEED = math.rad(60)   -- per second
local SAMPLE_STEP = 0.75         -- distance between floor probes
local MAX_FLOOR_STEP = 0.04
local PROBE_ABOVE, PROBE_BELOW = 1, 2
local FLOOR_CLEARANCE = 0.1      -- things lower than this above the floor are not in the way
local WALL_STEP_BACK = 0.3

local active                     -- running preview: pallet, placeable, pose, state
local hooksInstalled = false
local rotateEventId

-- Prompts drawn by ADS, which looks them up among its own texts.
local PROMPTS = {"fcs_pallet_install", "fcs_pallet_confirm", "fcs_pallet_cancel"}

local function getAds(name)
    local env = _G[ADS_MOD]
    return env ~= nil and env[name] or nil
end

local function isLive(object)
    return object ~= nil and not object.isDeleted and not object.isDeleting and not object.markedForDeletion
        and object.rootNode ~= nil and object.rootNode ~= 0
end

-- ----------------------------------------------------------
--  Pallet
-- ----------------------------------------------------------
local function getDistanceToPallet(pallet, x, y, z)
    local lx, ly, lz = worldToLocal(pallet.rootNode, x, y, z)
    local size = pallet.size
    local dx = math.max(math.abs(lx) - size.width * 0.5, 0)
    local dy = math.max(-ly, ly - size.height, 0)
    local dz = math.max(math.abs(lz) - size.length * 0.5, 0)
    return math.sqrt(dx * dx + dy * dy + dz * dz)
end

local function getIsHeldByMachine(pallet)
    return pallet.dynamicMountObject ~= nil or pallet.tensionMountObject ~= nil
        or (pallet.dynamicMountType ~= nil and pallet.dynamicMountType ~= MountableObject.MOUNT_TYPE_NONE)
        or (pallet.getDynamicMountObject ~= nil and pallet:getDynamicMountObject() ~= nil)
end

local function getHasFreeHands(player)
    local outlets, cords = getAds("ADS_PowerOutlet"), getAds("ADS_MainsCord")
    return player:getHeldHandTool() == nil and not player:getAreHandsHoldingObject()
        and (outlets == nil or outlets.getHeldOutlet == nil or outlets.getHeldOutlet(player) == nil)
        and (cords == nil or cords.getHeld == nil or cords.getHeld(player) == nil)
end

local function getCanUsePallet(pallet, player, reach)
    if not isLive(pallet) or pallet[SPEC] == nil or pallet[SPEC].node == nil
        or not pallet.isAddedToPhysics or pallet.propertyState ~= VehiclePropertyState.OWNED
        or not pallet:getIsSynchronized() or getIsHeldByMachine(pallet)
        or math.abs(pallet:getLastSpeed()) > MAX_SPEED_KMH then
        return false
    end
    if not isLive(player) or player.farmId == nil or player.farmId == FarmManager.SPECTATOR_FARM_ID
        or player.farmId ~= pallet:getOwnerFarmId() or player:getIsInVehicle() or not getHasFreeHands(player) then
        return false
    end
    local x, y, z = localToWorld(player.rootNode, 0, 0.75, 0)
    return getDistanceToPallet(pallet, x, y, z) <= reach
end

local function getMayBuild(player, connection)
    return g_currentMission:getHasPlayerPermission(Farm.PERMISSION.BUY_PLACEABLE or "buyPlaceable", connection, player.farmId)
end

--- Placeable this pallet becomes, and its configurations.
local function getProduct(pallet)
    local spec = pallet[SPEC]
    local saveId
    local configId = pallet.configurations ~= nil and pallet.configurations.design or nil
    if configId ~= nil then
        local item = ConfigurationUtil.getConfigItemByConfigId(pallet.configFileName, "design", configId)
        saveId = item ~= nil and item.saveId or nil
    end
    local option = saveId ~= nil and spec.options[saveId] or nil
    local filename = option ~= nil and option.placeable or spec.placeable
    local storeItem = filename ~= nil and g_storeManager:getItemByXMLFilename(filename) or nil
    if storeItem == nil then
        return nil
    end
    local configurations = {}
    if option ~= nil and option.config ~= nil and spec.placeableConfig ~= nil then
        configurations[spec.placeableConfig] =
            ConfigurationUtil.getConfigIdBySaveId(storeItem.xmlFilename, spec.placeableConfig, option.config)
    end
    return storeItem, configurations
end

local function loadProduct(pallet, propertyState, x, y, z, yaw, callback, args)
    local storeItem, configurations = getProduct(pallet)
    if storeItem == nil then
        Logging.error("StationDelivery: no station for pallet '%s'", tostring(pallet.configFileName))
        return false
    end
    local data = PlaceableLoadingData.new()
    data:setStoreItem(storeItem)
    data:setConfigurations(configurations)
    data:setPropertyState(propertyState)
    data:setOwnerFarmId(pallet:getOwnerFarmId())
    data:setPosition(x, y, z)
    data:setRotation(0, yaw, 0)
    -- Not sent to clients and not in the savegame until it is committed.
    data:setIsRegistered(false)
    data:load(callback, StationDelivery, args)
    return true
end

-- ----------------------------------------------------------
--  Does the station fit here?
-- ----------------------------------------------------------
local function toWorld(x, z, yaw, lx, lz)
    local sn, cs = math.sin(yaw), math.cos(yaw)
    return x + cs * lx + sn * lz, z - sn * lx + cs * lz
end

local floorProbe = {}
function floorProbe:onHit(node, x, y, z, distance)
    if node == 0 or getHasTrigger(node) then
        return true
    end
    if self.y == nil or y > self.y then
        self.y, self.isTerrain = y, node == g_terrainNode
    end
    return true
end

--- Height of the ground or floor below this point.
local function getFloor(x, y, z)
    floorProbe.y = nil
    raycastAll(x, y + PROBE_ABOVE, z, 0, -1, 0, PROBE_ABOVE + PROBE_BELOW, "onHit", floorProbe,
        CollisionFlag.TERRAIN + CollisionFlag.STATIC_OBJECT + CollisionFlag.BUILDING + CollisionFlag.ROAD)
    return floorProbe.y, floorProbe.isTerrain
end

--- True for the pallet's own collision shapes, which hang below its component.
local function getIsPartOf(node, object)
    while node ~= nil and node ~= 0 do
        if g_currentMission:getNodeObject(node) == object then
            return true
        end
        node = getParent(node)
    end
    return false
end

local overlapCheck = {}
function overlapCheck:onOverlap(node)
    if node == 0 or node == g_terrainNode or getHasTrigger(node) or getIsPartOf(node, self.pallet) then
        return true
    end
    self.node = node
    return false
end

--- Checks everything but the leveling. Returns whether the station fits, its height, and
--- whether the ground has to be leveled ("must" when it is too uneven to stand on as it is).
local function getFit(placeable, pallet, farmId, x, y, z, yaw)
    local boxes = placeable.fcsDeliveryBoxes
    if boxes == nil or #boxes == 0 then
        return false, y, nil
    end
    local centerY = getFloor(x, y, z)
    if centerY == nil then
        return false, y, nil
    end

    local lowest, highest, numTerrain, numPoints = centerY, centerY, 0, 0
    for _, box in ipairs(boxes) do
        local sizeX, sizeZ = box.max[1] - box.min[1], box.max[3] - box.min[3]
        local stepsX, stepsZ = math.max(math.ceil(sizeX / SAMPLE_STEP), 1), math.max(math.ceil(sizeZ / SAMPLE_STEP), 1)
        for i = 0, stepsX do
            for j = 0, stepsZ do
                local wx, wz = toWorld(x, z, yaw, box.min[1] + sizeX * i / stepsX, box.min[3] + sizeZ * j / stepsZ)
                local floorY, isTerrain = getFloor(wx, centerY, wz)
                if floorY == nil or not g_farmlandManager:getIsOwnedByFarmAtWorldPosition(farmId, wx, wz) then
                    return false, centerY, nil
                end
                lowest, highest = math.min(lowest, floorY), math.max(highest, floorY)
                numPoints = numPoints + 1
                numTerrain = numTerrain + (isTerrain and 1 or 0)
            end
        end
    end

    local isFlat = highest - lowest <= MAX_FLOOR_STEP
    local leveling
    if numTerrain == numPoints then
        leveling = isFlat and "may" or "must"
        y = centerY
    elseif isFlat then
        y = highest
    else
        return false, centerY, nil
    end

    -- Uneven ground is cut or filled up to the station's height, so it is not in the way.
    local mask = placeable:getPlacementOverlapMask()
    for _, box in ipairs(boxes) do
        local bottom, top = math.max(box.min[2], FLOOR_CLEARANCE), box.max[2]
        local wx, wz = toWorld(x, z, yaw, (box.min[1] + box.max[1]) * 0.5, (box.min[3] + box.max[3]) * 0.5)
        overlapCheck.pallet, overlapCheck.node = pallet, nil
        overlapBox(wx, y + (bottom + top) * 0.5, wz, 0, yaw, 0,
            (box.max[1] - box.min[1]) * 0.5, (top - bottom) * 0.5, (box.max[3] - box.min[3]) * 0.5,
            "onOverlap", overlapCheck, mask, true, true, true, true)
        overlapCheck.pallet = nil
        if overlapCheck.node ~= nil then
            return false, y, leveling
        end
    end

    local mission = g_currentMission
    if (mission.restrictedZones ~= nil and placeable:getHasOverlapWithZones(mission.restrictedZones, x, y, z, yaw))
        or (mission.storeSpawnPlaces ~= nil and placeable:getHasOverlapWithPlaces(mission.storeSpawnPlaces, x, y, z, yaw)) then
        return false, y, leveling
    end
    for _, area in ipairs(placeable.spec_placement.testAreas) do
        if placeable:getHasOverlapWithDensityHeight(area, x, z, yaw) then
            return false, y, leveling
        end
    end
    return true, y, leveling
end

local function getIsInReach(pallet, player, x, y, z)
    local px, py, pz = localToWorld(player.rootNode, 0, EYE_HEIGHT, 0)
    return MathUtil.vector3Length(x - px, y - py, z - pz) <= PLACE_REACH
        and getDistanceToPallet(pallet, x, y, z) <= PLACE_REACH
end

-- ----------------------------------------------------------
--  Server: swap the pallet for the station
-- ----------------------------------------------------------
local function isFinite(value)
    return type(value) == "number" and value > -math.huge and value < math.huge
end

local function getCanInstall(order)
    local pallet, player, connection = order.pallet, order.player, order.connection
    if g_currentMission == nil or g_currentMission.isExitingGame or not getCanUsePallet(pallet, player, PLACE_REACH)
        or player.farmId ~= order.farmId or not getMayBuild(player, connection)
        or not getIsInReach(pallet, player, order.x, order.y, order.z) then
        return false
    end
    if connection ~= nil and g_currentMission.playerSystem:getPlayerByConnection(connection) ~= player then
        return false
    end
    local canisters = getAds("ADS_Canisters")
    return canisters == nil or canisters.getHeldByPlayer == nil or canisters.getHeldByPlayer(pallet) == nil
end

local function finishOrder(order, isInstalled)
    local spec = isLive(order.pallet) and order.pallet[SPEC] or nil
    if spec ~= nil and spec.order == order then
        spec.order = nil
    end
    if isInstalled then
        return
    end
    if order.placeable ~= nil and isLive(order.placeable) then
        order.placeable:delete()
    end
    if g_currentMission == nil or g_currentMission.isExitingGame then
        return
    end
    if order.connection == nil then
        StationDelivery.showDenied()
    elseif g_currentMission.playerSystem:getPlayerByConnection(order.connection) == order.player then
        order.connection:sendEvent(StationDeliveryEvent.emptyNew())
    end
end

local function commit(order)
    local pallet, placeable = order.pallet, order.placeable
    if not isLive(placeable) or not getCanInstall(order) then
        return finishOrder(order, false)
    end
    local px, py, pz = getWorldTranslation(pallet.rootNode)
    if MathUtil.vector3Length(px - order.px, py - order.py, pz - order.pz) > MAX_PALLET_MOVE then
        return finishOrder(order, false)
    end
    placeable:setPose(order.x, order.y, order.z, 0, order.yaw, 0)
    placeable.price = pallet:getPrice()
    -- The pallet may stand where the station goes: out of the physics before the station is in.
    pallet:removeFromPhysics()
    placeable:finalizePlacement()
    placeable:register()
    finishOrder(order, true)
    -- delete() is carried out later. A save until then must not hold both.
    pallet.isVehicleSaved = false
    pallet:delete()
end

function StationDelivery:onStationLoaded(placeable, loadingState, order)
    order.placeable = placeable
    if loadingState ~= PlaceableLoadingState.OK or not isLive(placeable) or not getCanInstall(order) then
        return finishOrder(order, false)
    end
    local fits, y, leveling = getFit(placeable, order.pallet, order.farmId, order.x, order.y, order.z, order.yaw)
    if not fits then
        return finishOrder(order, false)
    end
    order.y = y
    placeable:setPose(order.x, y, order.z, 0, order.yaw, 0)
    if leveling == nil then
        return commit(order)
    end
    placeable:applyDeformation(false, function(errorCode)
        -- Flat ground that may not be changed (under a roof without a floor) will do as it is.
        if errorCode ~= TerrainDeformation.STATE_SUCCESS and leveling == "must" then
            return finishOrder(order, false)
        end
        commit(order)
    end)
end

function StationDelivery.installServer(pallet, player, x, y, z, yaw, connection)
    if g_server == nil or pallet == nil or not isLive(pallet) or pallet[SPEC] == nil or pallet[SPEC].order ~= nil
        or not isFinite(x) or not isFinite(y) or not isFinite(z) or not isFinite(yaw) then
        return false
    end
    local order = {pallet = pallet, player = player, connection = connection, farmId = player.farmId,
        x = x, y = y, z = z, yaw = yaw}
    if not getCanInstall(order) then
        return false
    end
    order.px, order.py, order.pz = getWorldTranslation(pallet.rootNode)
    pallet[SPEC].order = order
    if not loadProduct(pallet, PlaceablePropertyState.OWNED, x, y, z, yaw, StationDelivery.onStationLoaded, order) then
        pallet[SPEC].order = nil
        return false
    end
    return true
end

-- ----------------------------------------------------------
--  Preview
-- ----------------------------------------------------------
function StationDelivery.showDenied()
    if g_currentMission == nil or g_currentMission.isExitingGame or g_localPlayer == nil then
        return
    end
    g_currentMission:showBlinkingWarning(g_i18n:getText("fcs_pallet_blocked"), 2500)
end

local function setGhostMaterial(node, material)
    local num = 0
    if getHasClassId(node, ClassIds.SHAPE) then
        for slot = 0, getNumOfMaterials(node) - 1 do
            setMaterial(node, material, slot)
        end
        num = 1
    end
    for i = 0, getNumOfChildren(node) - 1 do
        num = num + setGhostMaterial(getChildAt(node, i), material)
    end
    return num
end

local function countShapes(node)
    local num = getHasClassId(node, ClassIds.SHAPE) and 1 or 0
    for i = 0, getNumOfChildren(node) - 1 do
        num = num + countShapes(getChildAt(node, i))
    end
    return num
end

--- The sump and dispensers of a preview are loaded later than the station itself.
local function updateGhost()
    local root = active.placeable.rootNode
    if active.shownAllowed ~= active.isAllowed or active.numShapes ~= countShapes(root) then
        local shape = getChildAt(active.materialRoot, active.isAllowed and 0 or 1)
        active.numShapes = setGhostMaterial(root, getMaterial(shape, 0))
        active.shownAllowed = active.isAllowed
    end
end

--- Point of the ground or floor the player looks at. In front of a wall if they look at one.
local lookRay = {}
function lookRay:onHit(node, x, y, z, distance, nx, ny, nz)
    if node == 0 or getHasTrigger(node) then
        return true
    end
    if self.distance == nil or distance < self.distance then
        self.distance, self.x, self.y, self.z, self.ny = distance, x, y, z, ny
    end
    return true
end

local function getLookPoint(player)
    local x, y, z, dx, dy, dz = player.targeter:getLastLookRay()
    if x == nil then
        return nil
    end
    local px, py, pz = localToWorld(player.rootNode, 0, EYE_HEIGHT, 0)
    local reach = PLACE_REACH + MathUtil.vector3Length(x - px, y - py, z - pz)
    lookRay.distance = nil
    raycastAll(x, y, z, dx, dy, dz, reach, "onHit", lookRay,
        CollisionFlag.TERRAIN + CollisionFlag.STATIC_OBJECT + CollisionFlag.BUILDING + CollisionFlag.ROAD)
    local distance = lookRay.distance or reach
    local hx, hy, hz = x + dx * distance, y + dy * distance, z + dz * distance
    if lookRay.distance ~= nil and math.abs(lookRay.ny or 1) < 0.5 then
        local length = math.max(MathUtil.vector2Length(dx, dz), 0.001)
        hx, hz = hx - dx / length * WALL_STEP_BACK, hz - dz / length * WALL_STEP_BACK
    end
    local floorY = getFloor(hx, hy, hz)
    if floorY == nil then
        floorY = getFloor(hx, py - EYE_HEIGHT, hz) or getTerrainHeightAtWorldPos(g_terrainNode, hx, 0, hz)
    end
    return hx, floorY, hz
end

--- Uneven ground only counts as free once the game says that it can be leveled.
local function updateLeveling(leveling)
    if leveling ~= "must" then
        active.levelPose = nil
        return true
    end
    local pose = active.levelPose
    if pose ~= nil and pose.yaw == active.yaw and MathUtil.vector3Length(pose.x - active.x, pose.y - active.y, pose.z - active.z) < 0.02 then
        return pose.isAllowed == true
    end
    if not active.isLevelTestRunning then
        local preview = active
        pose = {x = active.x, y = active.y, z = active.z, yaw = active.yaw}
        preview.levelPose, preview.isLevelTestRunning = pose, true
        preview.placeable:applyDeformation(true, function(errorCode)
            preview.isLevelTestRunning = false
            pose.isAllowed = errorCode == TerrainDeformation.STATE_SUCCESS
            if preview.isCanceled then
                StationDelivery.deletePreview(preview)
            end
        end)
    end
    return false
end

local function updatePose(player)
    local x, y, z = getLookPoint(player)
    if x == nil then
        return false
    end
    active.x, active.y, active.z = x, y, z
    local fits, fitY, leveling = getFit(active.placeable, active.pallet, player.farmId, x, y, z, active.yaw)
    active.y = fitY
    active.placeable:setPreviewPosition(x, fitY, z, 0, active.yaw, 0)
    fits = fits and getIsInReach(active.pallet, player, x, fitY, z)
    active.isAllowed = fits and updateLeveling(leveling)
    updateGhost()
    return true
end

local function getCanContinue(player)
    return getCanUsePallet(active.pallet, player, PLACE_REACH) and not g_gui:getIsGuiVisible() and player.targeter ~= nil
end

function StationDelivery.isActive()
    return active ~= nil
end

function StationDelivery.getControlKey(pallet, player)
    if active == nil and pallet[SPEC] ~= nil and pallet[SPEC].order == nil and getCanUsePallet(pallet, player, START_REACH)
        and getMayBuild(player) then
        return "fcs_pallet_install"
    end
    return nil
end

function StationDelivery.deletePreview(preview)
    if preview.placeable ~= nil and not preview.isLevelTestRunning then
        if isLive(preview.placeable) then
            preview.placeable:delete()
        end
        preview.placeable = nil
    end
    if preview.materialRoot ~= nil and preview.placeable == nil then
        delete(preview.materialRoot)
        g_i3DManager:releaseSharedI3DFile(preview.materialRequest)
        preview.materialRoot = nil
    end
end

local function setPromptKeys(isOurs)
    local delivery = getAds("ADS_HeaterDelivery")
    if delivery == nil then
        return
    end
    if isOurs then
        StationDelivery.adsAction, StationDelivery.adsCancel = delivery.ACTION, delivery.CANCEL
        delivery.ACTION, delivery.CANCEL = "fcs_pallet_confirm", "fcs_pallet_cancel"
    else
        delivery.ACTION, delivery.CANCEL = StationDelivery.adsAction, StationDelivery.adsCancel
    end
end

function StationDelivery.cancel()
    if active == nil then
        return
    end
    local preview = active
    active = nil
    preview.isCanceled = true
    setPromptKeys(false)
    if rotateEventId ~= nil then
        g_inputBinding:setActionEventActive(rotateEventId, false)
    end
    if preview.placeable ~= nil and isLive(preview.placeable) then
        setVisibility(preview.placeable.rootNode, false)
    end
    StationDelivery.deletePreview(preview)
end

function StationDelivery:onPreviewLoaded(placeable, loadingState, preview)
    preview.placeable = placeable
    if preview.isCanceled then
        return StationDelivery.deletePreview(preview)
    end
    if loadingState ~= PlaceableLoadingState.OK or not isLive(placeable) then
        StationDelivery.cancel()
        StationDelivery.showDenied()
    end
end

function StationDelivery.start(pallet)
    local player = g_localPlayer
    if player == nil or StationDelivery.getControlKey(pallet, player) == nil then
        return false
    end
    local root, request = g_i3DManager:loadSharedI3DFile(MOD_DIR .. GHOST_FILE, false, false)
    if root == nil or root == 0 then
        return false
    end
    -- Starts out with its front to the player.
    local _, _, _, lookX, _, lookZ = player.targeter:getLastLookRay()
    local x, y, z = getWorldTranslation(pallet.rootNode)
    active = {pallet = pallet, materialRoot = root, materialRequest = request, isAllowed = false, numShapes = 0,
        yaw = MathUtil.getYRotationFromDirection(-(lookX or 0), -(lookZ or 1)), x = x, y = y, z = z, nextProbe = 0, turn = 0}
    setPromptKeys(true)
    if rotateEventId ~= nil then
        g_inputBinding:setActionEventActive(rotateEventId, true)
    end
    if not loadProduct(pallet, PlaceablePropertyState.CONSTRUCTION_PREVIEW, x, y - 100, z, active.yaw,
        StationDelivery.onPreviewLoaded, active) then
        StationDelivery.cancel()
        return false
    end
    return true
end

function StationDelivery.update()
    if active == nil then
        return
    end
    local player = g_localPlayer
    if not getCanContinue(player) then
        StationDelivery.cancel()
        return
    end
    if active.placeable == nil then
        return
    end
    if g_time >= active.nextProbe then
        active.nextProbe = g_time + PREVIEW_INTERVAL
        if not updatePose(player) then
            StationDelivery.cancel()
            return
        end
    end
    local hud, delivery = getAds("ADS_Hud"), getAds("ADS_HeaterDelivery")
    if hud ~= nil and hud.showHandActionContext ~= nil then
        local text = active.isAllowed and active.pallet:getFullName() or g_i18n:getText("fcs_pallet_noRoom")
        hud.showHandActionContext(text, delivery ~= nil and delivery.ICON or nil, InputAction.ACTIVATE_HANDTOOL,
            g_i18n:getText("fcs_pallet_confirm"))
    end
end

function StationDelivery.confirm()
    if active == nil or active.placeable == nil then
        return false
    end
    local player = g_localPlayer
    if not getCanContinue(player) then
        StationDelivery.cancel()
        return false
    end
    if not updatePose(player) or not active.isAllowed then
        StationDelivery.showDenied()
        return false
    end
    local pallet, x, y, z, yaw = active.pallet, active.x, active.y, active.z, active.yaw
    StationDelivery.cancel()
    if g_server == nil then
        g_client:getServerConnection():sendEvent(StationDeliveryEvent.new(pallet, x, y, z, yaw))
    elseif not StationDelivery.installServer(pallet, player, x, y, z, yaw, nil) then
        StationDelivery.showDenied()
        return false
    end
    return true
end

-- ----------------------------------------------------------
--  Turning
-- ----------------------------------------------------------
function StationDelivery:onRotate(_, inputValue)
    if active ~= nil and inputValue ~= 0 then
        active.yaw = MathUtil.normalizeRotationForShortestPath(active.yaw + inputValue * ROTATE_SPEED * g_currentDt * 0.001, 0)
        active.nextProbe = 0
    end
end

local function registerRotateAction(inputComponent)
    if not inputComponent.player.isOwner or InputAction.FCS_ROTATE_STATION == nil then
        return
    end
    g_inputBinding:beginActionEventsModification(PlayerInputComponent.INPUT_CONTEXT_NAME)
    local _, eventId = g_inputBinding:registerActionEvent(InputAction.FCS_ROTATE_STATION, StationDelivery,
        StationDelivery.onRotate, false, false, true, active ~= nil, nil, true)
    rotateEventId = eventId
    if eventId ~= nil then
        g_inputBinding:setActionEventText(eventId, g_i18n:getText("input_FCS_ROTATE_STATION"))
        g_inputBinding:setActionEventTextPriority(eventId, GS_PRIO_HIGH)
    end
    g_inputBinding:endActionEventsModification()
end
PlayerInputComponent.registerActionEvents = Utils.appendedFunction(PlayerInputComponent.registerActionEvents, registerRotateAction)

-- ----------------------------------------------------------
--  ADS
-- ----------------------------------------------------------
local function installHooks()
    local delivery = getAds("ADS_HeaterDelivery")
    if hooksInstalled or delivery == nil then
        return hooksInstalled
    end
    hooksInstalled = true

    local texts = getAds("g_i18n")
    if texts ~= nil and texts.texts ~= nil then
        for _, key in ipairs(PROMPTS) do
            texts.texts[key] = g_i18n:getText(key)
        end
    end

    local orig = {}
    for _, name in ipairs({"getControlKey", "start", "isActive", "cancel", "update", "confirm"}) do
        orig[name] = delivery[name]
    end
    delivery.getControlKey = function(package, player)
        if package ~= nil and package[SPEC] ~= nil then
            return not orig.isActive() and StationDelivery.getControlKey(package, player) or nil
        end
        return active == nil and orig.getControlKey(package, player) or nil
    end
    delivery.start = function(package)
        if package ~= nil and package[SPEC] ~= nil then
            return not orig.isActive() and StationDelivery.start(package)
        end
        return active == nil and orig.start(package)
    end
    delivery.isActive = function()
        return active ~= nil or orig.isActive()
    end
    delivery.cancel = function()
        if active ~= nil then
            StationDelivery.cancel()
        else
            orig.cancel()
        end
    end
    delivery.update = function()
        orig.update()
        StationDelivery.update()
    end
    delivery.confirm = function()
        if active ~= nil then
            return StationDelivery.confirm()
        end
        return orig.confirm()
    end
    return true
end

--- Pallets are no use without the ADS version that can install them.
local function hidePalletsWithoutAds(storeManager)
    if getAds("ADS_HeaterDelivery") ~= nil then
        return
    end
    for _, item in ipairs(storeManager.items) do
        if item.customEnvironment == MOD_NAME and item.xmlFilename:lower():find("/pallets/", 1, true) then
            item.showInStore = false
        end
    end
    Logging.info("StationDelivery: this ADS version has no pallet installation, station pallets are not offered")
end
StoreManager.loadMapData = Utils.overwrittenFunction(StoreManager.loadMapData, function(self, superFunc, ...)
    local result = superFunc(self, ...)
    -- Mod items are loaded in subtasks, so this has to be one as well.
    g_asyncTaskManager:addSubtask(function()
        hidePalletsWithoutAds(self)
    end)
    return result
end)

-- ----------------------------------------------------------
--  Vehicle specialization
-- ----------------------------------------------------------
function StationDelivery.prerequisitesPresent(specializations)
    return true
end

function StationDelivery.initSpecialization()
    local schema = Vehicle.xmlSchema
    schema:setXMLSpecializationType("StationDelivery")
    schema:register(XMLValueType.NODE_INDEX, "vehicle.stationDelivery#mountPoint", "Node of the install marker")
    schema:register(XMLValueType.STRING, "vehicle.stationDelivery#placeable", "Placeable XML the pallet becomes")
    schema:register(XMLValueType.STRING, "vehicle.stationDelivery#placeableConfig", "Placeable configuration set by the pallet's option")
    schema:register(XMLValueType.STRING, "vehicle.stationDelivery.option(?)#saveId", "Design option of the pallet")
    schema:register(XMLValueType.STRING, "vehicle.stationDelivery.option(?)#placeable", "Placeable XML with this option")
    schema:register(XMLValueType.STRING, "vehicle.stationDelivery.option(?)#config", "Option of the placeable configuration")
    schema:setXMLSpecializationType()
end

function StationDelivery.registerOverwrittenFunctions(vehicleType)
    SpecializationUtil.registerOverwrittenFunction(vehicleType, "getIsInUse", StationDelivery.getIsInUse)
end

function StationDelivery.registerEventListeners(vehicleType)
    SpecializationUtil.registerEventListener(vehicleType, "onLoad", StationDelivery)
    SpecializationUtil.registerEventListener(vehicleType, "onDelete", StationDelivery)
end

function StationDelivery:getIsInUse(superFunc, connection)
    return self[SPEC].order ~= nil or superFunc(self, connection)
end

function StationDelivery:onLoad(savegame)
    local spec = self[SPEC]
    local xmlFile = self.xmlFile
    local function getPath(key)
        local filename = xmlFile:getValue(key)
        return filename ~= nil and Utils.getFilename(filename, self.baseDirectory) or nil
    end
    spec.node = xmlFile:getValue("vehicle.stationDelivery#mountPoint", nil, self.components, self.i3dMappings)
    spec.placeable = getPath("vehicle.stationDelivery#placeable")
    spec.placeableConfig = xmlFile:getValue("vehicle.stationDelivery#placeableConfig")
    spec.options = {}
    xmlFile:iterate("vehicle.stationDelivery.option", function(_, key)
        local saveId = xmlFile:getValue(key .. "#saveId")
        if saveId ~= nil then
            spec.options[saveId] = {placeable = getPath(key .. "#placeable"), config = xmlFile:getValue(key .. "#config")}
        end
    end)
    StationInventory.installHooks()
    if spec.node == nil then
        Logging.xmlWarning(xmlFile, "vehicle.stationDelivery needs a #mountPoint")
    elseif installHooks() then
        -- Name and layout ADS looks for when it draws the marker.
        self.adsHeaterDelivery = {node = spec.node, model = "fluidStation"}
    end
end

function StationDelivery:onDelete()
    if active ~= nil and active.pallet == self then
        StationDelivery.cancel()
    end
    self.adsHeaterDelivery = nil
end

-- ----------------------------------------------------------
--  Network event: pallet and pose to the server, a refusal back
-- ----------------------------------------------------------
StationDeliveryEvent = {}
local StationDeliveryEvent_mt = Class(StationDeliveryEvent, Event)
InitEventClass(StationDeliveryEvent, "StationDeliveryEvent")

function StationDeliveryEvent.emptyNew()
    return Event.new(StationDeliveryEvent_mt)
end

function StationDeliveryEvent.new(pallet, x, y, z, yaw)
    local self = StationDeliveryEvent.emptyNew()
    self.pallet, self.x, self.y, self.z, self.yaw = pallet, x, y, z, yaw
    return self
end

function StationDeliveryEvent:writeStream(streamId, connection)
    if not connection:getIsServer() then
        return
    end
    NetworkUtil.writeNodeObject(streamId, self.pallet)
    streamWriteFloat32(streamId, self.x)
    streamWriteFloat32(streamId, self.y)
    streamWriteFloat32(streamId, self.z)
    streamWriteFloat32(streamId, self.yaw)
end

function StationDeliveryEvent:readStream(streamId, connection)
    if connection:getIsServer() then
        StationDelivery.showDenied()
        return
    end
    local pallet = NetworkUtil.readNodeObject(streamId)
    local x, y, z = streamReadFloat32(streamId), streamReadFloat32(streamId), streamReadFloat32(streamId)
    local yaw = streamReadFloat32(streamId)
    local mission = g_currentMission
    if mission == nil or mission.isExitingGame then
        return
    end
    local player = mission.playerSystem:getPlayerByConnection(connection)
    if player ~= nil and not StationDelivery.installServer(pallet, player, x, y, z, yaw, connection) then
        connection:sendEvent(StationDeliveryEvent.emptyNew())
    end
end
