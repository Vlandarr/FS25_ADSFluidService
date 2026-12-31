-- ==========================================================
--  FluidChangeStationDispenser
--  Stationary ADS oil dispenser on the back of the fluid change station.
--  One per fluid (motor oil, UTTO, hydraulic oil, coolant, gear oil).
--
--  The vehicle type also carries ADS's own adsOilDispenser and
--  adsServiceMaterial specializations, so the drum, labels, litre display and
--  the ADS oil gun behave exactly like on the ADS push trolley. This spec adds:
--
--  * Drum transfer with a mobile ADS oil dispenser (push trolley) parked within
--    3 m: "put drum on station" (trolley -> empty station, matching fluid only)
--    and "put drum on trolley" (station -> empty trolley, an emptied drum too).
--    Press R at the trolley handle while pushing it.
--  * An emptied drum can also be taken off by hand, as from the ADS trolley.
--    That is the only prompt on foot.
--  * ADS barrel pallets never pair with a station (James's choice: drums only
--    come from the trolley). ADS_OilBarrels.getTransferMode is wrapped for that.
--  * The sign above the drum shows the station's fluid (#fluid in the XML).
--  * Guns of the dispensers reach 50 m, the sump's gun 3 m further than on the trolley.
--  * The hose from a dispenser's reel to its gun has the colour of the reel.
--  * The drum is ADS's own trolley drum (oilDispenserDrum.i3d, loaded from the
--    ADS mod), so paint and quality label match the drum on the trolley.
--
--  Written against ADS 0.13.0.0, checked against 0.13.4.0. Re-check after ADS updates.
-- ==========================================================

FluidChangeStationDispenser = {}

local ADS_MOD = "FS25_AdvancedDamageSystem"
local MOD_NAME = g_currentModName
local MOD_DIR = g_currentModDirectory
local SPEC = "spec_" .. MOD_NAME .. ".fluidChangeStationDispenser"

source(MOD_DIR .. "scripts/StationHose.lua")

local ADS_DISPENSER_SPEC = "spec_" .. ADS_MOD .. ".adsOilDispenser"

local LOAD_RANGE = 3.0          -- station root -> trolley root (horizontal), metres
local SERVER_MARGIN = 1.5
local EPSILON = 0.01
local EMPTY_LITERS = 1.0        -- a drum with less counts as empty for the hands
local DRUM_POINT = {0, 0.95, 0.15}  -- ADS's marker at the lid, from the drum's base

FluidChangeStationDispenser.stations = {}

-- ADS's adsOilDispenser / adsServiceMaterial specs are added to the dispenser
-- vehicle type here instead of in modDesc. Mods load in alphabetical order and
-- FS25_ADSFluidService loads before FS25_AdvancedDamageSystem, so at modDesc
-- time the ADS specs don't exist yet. validate/finalizeTypes run after every
-- mod is loaded. They go in just before our own spec (same order the
-- type had in modDesc).
local ADS_TYPE_SPECS = { ADS_MOD .. ".adsOilDispenser", ADS_MOD .. ".adsServiceMaterial" }

local function addAdsSpecsToDispenserType(typeManager)
    if typeManager == nil or typeManager.typeName ~= "vehicle" or typeManager.types == nil then
        return
    end
    local typeName = MOD_NAME .. ".fluidChangeStationDispenser"
    local typeEntry = typeManager.types[typeName]
    if typeEntry == nil then
        return
    end
    local ownSpecName = MOD_NAME .. ".fluidChangeStationDispenser"
    for _, specName in ipairs(ADS_TYPE_SPECS) do
        if typeEntry.specializationsByName[specName] == nil then
            local spec = typeManager.specializationManager:getSpecializationObjectByName(specName)
            if spec == nil then
                Logging.error("FluidChangeStationDispenser: ADS specialization '%s' not found. Is FS25_AdvancedDamageSystem active?", specName)
            else
                local index = #typeEntry.specializations + 1
                for i, name in ipairs(typeEntry.specializationNames) do
                    if name == ownSpecName then
                        index = i
                        break
                    end
                end
                table.insert(typeEntry.specializations, index, spec)
                table.insert(typeEntry.specializationNames, index, specName)
                typeEntry.specializationsByName[specName] = spec
            end
        end
    end
end

-- Both hooks: validateTypes when the game calls it, finalizeTypes as a fallback
-- (ADS itself hooks finalizeTypes to add its specs). The function skips specs
-- that are already on the type, so running twice is harmless.
TypeManager.validateTypes = Utils.prependedFunction(TypeManager.validateTypes, addAdsSpecsToDispenserType)
TypeManager.finalizeTypes = Utils.prependedFunction(TypeManager.finalizeTypes, addAdsSpecsToDispenserType)

local hooksInstalled = false

local function getAds(name)
    local env = _G[ADS_MOD]
    if type(env) == "table" and env[name] ~= nil then
        return env[name]
    end
    return _G[name]
end

local function isValidVehicle(vehicle)
    return vehicle ~= nil and type(vehicle) == "table" and not vehicle.isDeleted and not vehicle.isDeleting
end

function FluidChangeStationDispenser.isStation(vehicle)
    return isValidVehicle(vehicle) and vehicle[SPEC] ~= nil
end
local isStation = FluidChangeStationDispenser.isStation

--- A mobile ADS oil dispenser (has the ADS dispenser spec and is not a station).
local function isTrolley(vehicle)
    return isValidVehicle(vehicle) and vehicle[ADS_DISPENSER_SPEC] ~= nil and vehicle[SPEC] == nil
end

local function getRootPosition(vehicle)
    local node = vehicle.rootNode or (vehicle.components ~= nil and vehicle.components[1] ~= nil and vehicle.components[1].node)
    if node == nil or node == 0 then
        return nil
    end
    return getWorldTranslation(node)
end

local function horizontalDistance(a, b)
    local ax, _, az = getRootPosition(a)
    local bx, _, bz = getRootPosition(b)
    if ax == nil or bx == nil then return math.huge end
    return MathUtil.vector2Length(ax - bx, az - bz)
end

local function getDrumUnit(vehicle)
    local spec = vehicle[ADS_DISPENSER_SPEC]
    return spec ~= nil and spec.fillUnitIndex or 1
end

local function getDrum(vehicle)
    local unit = getDrumUnit(vehicle)
    return vehicle:getFillUnitFillType(unit), vehicle:getFillUnitFillLevel(unit) or 0, unit
end

-- Fill types of the station's #fluid. ADS lets every drum place take used oil and
-- coolant, those of our dispensers too, so its fill unit alone does not decide.
local FLUID_FILL_TYPES = {
    motor_oil = "ADS_MOTOR_OIL_",
    transmission_oil = "ADS_UTTO_OIL_",
    hydraulic_oil = "ADS_HYDRAULIC_OIL_",
    coolant = "ADS_COOLANT_",
    gear_oil = "ADS_GEAR_OIL_"
}

--- The fluid belongs on this station, in any quality.
local function acceptsFluid(station, fillType)
    local prefix = FLUID_FILL_TYPES[station[SPEC].fluid]
    local name = g_fillTypeManager:getFillTypeNameByIndex(fillType)
    return prefix ~= nil and name ~= nil and string.sub(name, 1, #prefix) == prefix
        and station:getFillUnitSupportsFillType(getDrumUnit(station), fillType)
end

--- True while a drum stands there, an emptied one included. Before ADS 0.13.4.0
--- a drum was gone once it was empty.
local function hasDrum(vehicle)
    local spec = vehicle[ADS_DISPENSER_SPEC]
    if spec.drum == nil then
        local _, liters = getDrum(vehicle)
        return liters >= EPSILON
    end
    return spec.drum.present
end

-- ==========================================================
--                     TRANSFER RULES
-- ==========================================================

FluidChangeStationDispenser.MODE_TO_STATION = 1
FluidChangeStationDispenser.MODE_TO_TROLLEY = 2
local MODE_TO_STATION = FluidChangeStationDispenser.MODE_TO_STATION
local MODE_TO_TROLLEY = FluidChangeStationDispenser.MODE_TO_TROLLEY

--- A full drum is swapped with an emptied one on the other side. An emptied drum
--- alone only leaves the station, and so does another fluid put there earlier.
function FluidChangeStationDispenser.getTransferMode(station, trolley)
    if not isStation(station) or not isTrolley(trolley) then
        return nil
    end
    -- the drum is on its way into the hands or onto the ground
    if station[ADS_DISPENSER_SPEC].isUnloading or trolley[ADS_DISPENSER_SPEC].isUnloading then
        return nil
    end
    local sType, sLiters = getDrum(station)
    local tType, tLiters, tUnit = getDrum(trolley)
    if sLiters < EPSILON and tLiters >= EPSILON then
        if acceptsFluid(station, tType) then
            return MODE_TO_STATION
        end
    elseif sLiters >= EPSILON and tLiters < EPSILON then
        if trolley:getFillUnitSupportsFillType(tUnit, sType) then
            return MODE_TO_TROLLEY
        end
    elseif sLiters < EPSILON and hasDrum(station) and not hasDrum(trolley) then
        return MODE_TO_TROLLEY
    end
    return nil
end

local function isConnectionOwner(connection, vehicle)
    if connection == nil or g_currentMission.userManager == nil or g_farmManager == nil then
        return true
    end
    local user = g_currentMission.userManager:getUserByConnection(connection)
    local farm = user ~= nil and g_farmManager:getFarmByUserId(user:getId()) or nil
    return farm == nil or farm.farmId == vehicle:getOwnerFarmId()
end

--- From ADS 0.13.4.0 a trolley keeps the drum itself (label, paint, tape) apart
--- from its litres, and an emptied drum stays on it. Puts the source's drum on the
--- target before the fluid arrives. The returned function finishes the move: the
--- source gets the target's empty drum, if there was one, or the target gets its
--- own back when the fluid did not move. Older ADS versions have no drum state.
local function swapDrums(source, target)
    local pallets, dispenser = getAds("ADS_BarrelPallet"), getAds("ADS_OilDispenser")
    local sourceSpec, targetSpec = source[ADS_DISPENSER_SPEC], target[ADS_DISPENSER_SPEC]
    if sourceSpec.drum == nil or targetSpec.drum == nil or pallets == nil or pallets.assignDrum == nil then
        return function() end
    end
    local function setDrum(vehicle, spec, drum)
        pallets.assignDrum(spec.drum, drum)
        vehicle:raiseDirtyFlags(spec.dirtyFlag)
        dispenser.updateBarrel(vehicle)
    end
    local moved, returned = pallets.copyDrum(sourceSpec.drum), pallets.copyDrum(targetSpec.drum)
    setDrum(target, targetSpec, moved)
    return function(isMoved)
        if isMoved then
            setDrum(source, sourceSpec, returned)
        else
            setDrum(target, targetSpec, returned)
        end
    end
end

--- Server: moves the whole drum between station and trolley.
function FluidChangeStationDispenser.transferServer(station, trolley, connection)
    if not isStation(station) or not isTrolley(trolley) then return false end
    if station:getOwnerFarmId() ~= trolley:getOwnerFarmId() or not isConnectionOwner(connection, station) then
        return false
    end
    if horizontalDistance(station, trolley) > LOAD_RANGE + SERVER_MARGIN then return false end

    local mode = FluidChangeStationDispenser.getTransferMode(station, trolley)
    if mode == nil then return false end
    local source, target = trolley, station
    if mode == MODE_TO_TROLLEY then
        source, target = station, trolley
    end
    local fillType, liters, sourceUnit = getDrum(source)
    local targetUnit = getDrumUnit(target)
    local finishDrumSwap = swapDrums(source, target)
    if liters < EPSILON then
        -- an emptied drum: a trace in it must not mix with the next fluid
        if liters > 0 then
            source:addFillUnitFillLevel(source:getOwnerFarmId(), sourceUnit, -liters, fillType, ToolType.UNDEFINED, nil)
        end
        finishDrumSwap(true)
        return true
    end
    local added = target:addFillUnitFillLevel(target:getOwnerFarmId(), targetUnit, liters, fillType, ToolType.UNDEFINED, nil)
    if added ~= nil and added > 0 then
        local serviceMaterial = getAds("ADS_ServiceMaterial")
        if serviceMaterial ~= nil and serviceMaterial.transferCost ~= nil then
            serviceMaterial.transferCost(source, target, added, liters)
        end
        source:addFillUnitFillLevel(source:getOwnerFarmId(), sourceUnit, -added, fillType, ToolType.UNDEFINED, nil)
        finishDrumSwap(true)
        return true
    end
    finishDrumSwap(false)
    return false
end

-- ==========================================================
--                 CLIENT HELPERS + STATION REGISTRY
-- ==========================================================
-- Full drums move only at the trolley handle (ADS driver mode, see the hooks
-- below), without a prompt on foot (James's choice). An emptied drum can also be
-- taken off by hand.

local function canAccess(vehicle)
    local workshop = getAds("ADS_Workshop")
    if workshop ~= nil and workshop.canUseServiceTools ~= nil and g_currentMission.accessHandler ~= nil then
        return workshop.canUseServiceTools(vehicle, g_localPlayer)
    end
    return true
end

local function getText(key, fallback)
    if g_i18n ~= nil and g_i18n:hasText(key) then
        return g_i18n:getText(key)
    end
    return fallback
end

local function registerStation(vehicle)
    FluidChangeStationDispenser.stations[vehicle] = true
end

local function unregisterStation(vehicle)
    FluidChangeStationDispenser.stations[vehicle] = nil
end

-- ==========================================================
--                       ADS HOOKS
-- ==========================================================

local function installHooks()
    if hooksInstalled then return true end
    local barrels = getAds("ADS_OilBarrels")
    if barrels == nil or barrels.getTransferMode == nil then return false end
    hooksInstalled = true

    -- Barrel pallets never load or unload a station (drums come from the trolley only).
    local origMode = barrels.getTransferMode
    barrels.getTransferMode = function(pallet, trolley, ...)
        if isStation(trolley) then return nil end
        return origMode(pallet, trolley, ...)
    end
    local origLoad = barrels.canLoadFromPallet
    if origLoad ~= nil then
        barrels.canLoadFromPallet = function(pallet, trolley, ...)
            if isStation(trolley) then return false end
            return origLoad(pallet, trolley, ...)
        end
    end
    local origUnload = barrels.canUnloadToPallet
    if origUnload ~= nil then
        barrels.canUnloadToPallet = function(pallet, trolley, ...)
            if isStation(trolley) then return false end
            return origUnload(pallet, trolley, ...)
        end
    end

    -- ADS 0.13.4.0 also moves drums by hand and onto the ground. At a station only
    -- an emptied drum can be taken off by hand.
    local origTake = barrels.canTakeTrolleyDrum
    if origTake ~= nil then
        barrels.canTakeTrolleyDrum = function(trolley, ...)
            if isStation(trolley) then
                local _, liters = getDrum(trolley)
                if liters >= EMPTY_LITERS then return false end
            end
            return origTake(trolley, ...)
        end
    end
    for _, name in ipairs({"canPlaceOnTrolley", "canChooseGround"}) do
        local orig = barrels[name]
        if orig ~= nil then
            barrels[name] = function(trolley, ...)
                if isStation(trolley) then return nil end
                return orig(trolley, ...)
            end
        end
    end

    -- While the player pushes the trolley, ADS pairs it with the nearest
    -- barrel pallet and offers R at the handle. Stations join that pairing
    -- (with their own mode numbers) when no pallet is in range.
    local DRIVER_MODE_BASE = 100
    local function isStationMode(mode)
        return mode ~= nil and mode > DRIVER_MODE_BASE
    end

    local origFindDriver = barrels.findDriverCandidate
    if origFindDriver ~= nil then
        barrels.findDriverCandidate = function(trolley, ...)
            local pallet, mode, place = origFindDriver(trolley, ...)    -- place: from ADS 0.13.4.0
            if pallet ~= nil or not isTrolley(trolley) then
                return pallet, mode, place
            end
            local best, bestMode, bestDist = nil, nil, math.huge
            for station in pairs(FluidChangeStationDispenser.stations) do
                if isStation(station) and canAccess(station) then
                    local d = horizontalDistance(station, trolley)
                    if d <= LOAD_RANGE and d < bestDist then
                        local m = FluidChangeStationDispenser.getTransferMode(station, trolley)
                        if m ~= nil then
                            best, bestMode, bestDist = station, DRIVER_MODE_BASE + m, d
                        end
                    end
                end
            end
            return best, bestMode
        end
    end

    local origText = barrels.getDriverActionText
    if origText ~= nil then
        barrels.getDriverActionText = function(mode, ...)
            if mode == DRIVER_MODE_BASE + MODE_TO_STATION then
                return getText("fcs_drum_to_station", "Put drum on dispenser")
            elseif mode == DRIVER_MODE_BASE + MODE_TO_TROLLEY then
                return getText("fcs_drum_to_trolley", "Put drum on trolley")
            end
            return origText(mode, ...)
        end
    end

    local origLiters = barrels.getDriverTransferLiters
    if origLiters ~= nil then
        barrels.getDriverTransferLiters = function(pallet, trolley, mode, ...)
            if isStationMode(mode) then
                local source = mode == DRIVER_MODE_BASE + MODE_TO_STATION and trolley or pallet
                local _, liters = getDrum(source)
                return liters
            end
            return origLiters(pallet, trolley, mode, ...)
        end
    end

    -- ADS 0.13.4.0 asks for the fluid as well (replaces getDriverTransferLiters)
    local origContents = barrels.getTransferContents
    if origContents ~= nil then
        barrels.getTransferContents = function(pallet, trolley, mode, ...)
            if isStationMode(mode) then
                local fillType, liters = getDrum(mode == DRIVER_MODE_BASE + MODE_TO_STATION and trolley or pallet)
                return liters >= EPSILON and fillType or nil, liters
            end
            return origContents(pallet, trolley, mode, ...)
        end
    end

    local origRequest = barrels.requestDriverTransfer
    if origRequest ~= nil then
        barrels.requestDriverTransfer = function(trolley, pallet, mode, ...)
            if not isStationMode(mode) then
                return origRequest(trolley, pallet, mode, ...)
            end
            local station = pallet
            if FluidChangeStationDispenser.getTransferMode(station, trolley) ~= mode - DRIVER_MODE_BASE then
                return false
            end
            if g_server ~= nil then
                local ok = FluidChangeStationDispenser.transferServer(station, trolley, nil)
                print(string.format("FluidChangeStation: drum transfer from the trolley handle: %s", ok and "done" or "rejected"))
            else
                g_client:getServerConnection():sendEvent(FluidChangeStationDispenserEvent.new(station, trolley))
            end
            return true
        end
    end
    return true
end

-- ==========================================================
--              LONGER GUN HOSES ON THE STATION
-- ==========================================================
-- The ADS oil gun XML sets <tethered actionRange="6" range="8"/>: the warning
-- starts at the first, the gun goes back to its holder at the second. Guns of
-- the dispensers reach DISPENSER_RANGE metres, the sump's gun gets
-- SUMP_HOSE_EXTRA metres more. FS25's HandToolTethered keeps both as
-- spec.actionRange / spec.maximumRange. StationHose.lua draws the long hose.
local DISPENSER_RANGE = 50.0
local DISPENSER_WARNING = 3.0       -- m before the end
local SUMP_HOSE_EXTRA = 3.0
local SUMP_SPEC = "spec_" .. MOD_NAME .. ".fluidChangeStationSump"

--- "dispenser", "sump" or nil for guns of other vehicles
local function getStationKind(handTool)
    local tethered = handTool ~= nil and handTool.spec_tethered or nil
    local holder = tethered ~= nil and tethered.attachedHolder or nil
    local parent = holder ~= nil and holder.parent or nil
    if type(parent) ~= "table" then return nil end
    return parent[SPEC] ~= nil and "dispenser" or parent[SUMP_SPEC] ~= nil and "sump" or nil
end

local function extendHose(handTool)
    local spec = handTool.spec_tethered
    if spec == nil or spec.fcsHoseExtended or spec.actionRange == nil or spec.maximumRange == nil then
        return
    end
    local kind = getStationKind(handTool)
    if kind == nil then return end
    spec.fcsHoseExtended = true
    if kind == "dispenser" then
        spec.actionRange = math.max(spec.actionRange, DISPENSER_RANGE - DISPENSER_WARNING)
        spec.maximumRange = math.max(spec.maximumRange, DISPENSER_RANGE)
    else
        spec.actionRange = spec.actionRange + SUMP_HOSE_EXTRA
        spec.maximumRange = spec.maximumRange + SUMP_HOSE_EXTRA
    end
end

if HandToolTethered ~= nil and HandToolTethered.onPreUpdate ~= nil then
    local origPreUpdate = HandToolTethered.onPreUpdate
    HandToolTethered.onPreUpdate = function(self, ...)
        extendHose(self)
        return origPreUpdate(self, ...)
    end
else
    Logging.warning("FluidChangeStationDispenser: HandToolTethered.onPreUpdate not found, gun hoses keep the ADS length")
end

-- ==========================================================
--                   GUN HOSE IN THE REEL COLOUR
-- ==========================================================
-- ADS draws the hose from the dispenser to the gun with the black base game
-- hose. For a hose that starts at a station's reel, the six curve pieces get a
-- plain material (hoseMaterial.i3d) tinted like the hose on the reel. The
-- colours are those of the reel_<fluid>_mat materials in the dispenser .blend.
local HOSE_MATERIAL_FILE = "dispensers/hoseMaterial.i3d"
local HOSE_COLORS = {
    motor_oil = {0.02122, 0.02624, 0.02519},
    transmission_oil = {0.3467, 0.02416, 0.01681},
    hydraulic_oil = {0.43966, 0.46778, 0.50289},
    coolant = {0.0319, 0.19462, 0.43966},
    gear_oil = {0.035, 0.36, 0.285}
}
-- Set per hose piece by ADS_Cables, so they have to survive the material change.
local HOSE_SHADER_PARAMETERS = {"lengthAndDiameter", "uvScale", "offsetUV", "cv0", "cv1", "cv2", "cv3", "cv4"}
local HOSE_START_TOLERANCE = 0.01

local hoseHookInstalled = false
local hoseReels = {}            -- dispenser vehicle -> {node = hose outlet, color = {r, g, b}}

local function getReelColor(x, y, z)
    for vehicle, reel in pairs(hoseReels) do
        if isValidVehicle(vehicle) and entityExists(reel.node) then
            local rx, ry, rz = getWorldTranslation(reel.node)
            if MathUtil.vector3Length(x - rx, y - ry, z - rz) < HOSE_START_TOLERANCE then
                return reel.color
            end
        end
    end
    return nil
end

local function tintHose(cable, color)
    local root, requestId = g_i3DManager:loadSharedI3DFile(MOD_DIR .. HOSE_MATERIAL_FILE, false, false)
    if root == nil or root == 0 then
        Logging.warning("FluidChangeStationDispenser: could not load '%s', the gun hose stays black", HOSE_MATERIAL_FILE)
        return
    end
    local material = getMaterial(getChildAt(root, 0), 0)
    for _, node in ipairs(cable.nodes) do
        local values = {}
        for _, name in ipairs(HOSE_SHADER_PARAMETERS) do
            values[name] = {getShaderParameter(node, name)}
        end
        setMaterial(node, material, 0)
        for name, v in pairs(values) do
            if v[1] ~= nil then
                setShaderParameter(node, name, v[1], v[2], v[3], v[4], false)
            end
        end
        setShaderParameter(node, "colorScale", color[1], color[2], color[3], 0, false)
    end
    -- Kept until the hose is deleted, so the material stays loaded.
    cable.fcsMaterialRoot, cable.fcsMaterialRequestId = root, requestId
end

local function releaseHoseMaterial(cable)
    if cable == nil or cable.fcsMaterialRoot == nil then return end
    if entityExists(cable.fcsMaterialRoot) then
        delete(cable.fcsMaterialRoot)
    end
    g_i3DManager:releaseSharedI3DFile(cable.fcsMaterialRequestId)
    cable.fcsMaterialRoot, cable.fcsMaterialRequestId = nil, nil
end

local function installHoseHook()
    if hoseHookInstalled then return end
    local cables = getAds("ADS_Cables")
    if cables == nil or cables.createCable == nil or cables.deleteCable == nil then return end
    hoseHookInstalled = true

    local origCreate = cables.createCable
    cables.createCable = function(params, ...)
        local cable = origCreate(params, ...)
        if cable ~= nil and cable.nodes ~= nil and params.retractable == true and params.getStart ~= nil then
            local x, y, z = params.getStart()
            local color = x ~= nil and getReelColor(x, y, z) or nil
            if color ~= nil then
                tintHose(cable, color)
                StationHose.add(cable, color)
            end
        end
        return cable
    end

    local origDelete = cables.deleteCable
    cables.deleteCable = function(cable, ...)
        origDelete(cable, ...)
        StationHose.remove(cable)
        releaseHoseMaterial(cable)
    end

    if cables.update ~= nil then
        local origUpdate = cables.update
        cables.update = function(dt, ...)
            origUpdate(dt, ...)
            StationHose.update(dt)
        end
    end
end

-- ==========================================================
--                     SPECIALIZATION
-- ==========================================================

function FluidChangeStationDispenser.prerequisitesPresent(specializations)
    return SpecializationUtil.hasSpecialization(FillUnit, specializations)
end

function FluidChangeStationDispenser.initSpecialization()
    local schema = Vehicle.xmlSchema
    schema:setXMLSpecializationType("FluidChangeStationDispenser")
    schema:register(XMLValueType.STRING, "vehicle.fluidChangeStationDispenser#fluid", "motor_oil | transmission_oil | hydraulic_oil | coolant | gear_oil")
    schema:register(XMLValueType.NODE_INDEX, "vehicle.fluidChangeStationDispenser#signs", "Parent of sign_<fluid> shapes")
    schema:setXMLSpecializationType()
end

function FluidChangeStationDispenser.registerEventListeners(vehicleType)
    SpecializationUtil.registerEventListener(vehicleType, "onLoad", FluidChangeStationDispenser)
    SpecializationUtil.registerEventListener(vehicleType, "onLoadFinished", FluidChangeStationDispenser)
    SpecializationUtil.registerEventListener(vehicleType, "onDelete", FluidChangeStationDispenser)
end

-- ADS's own trolley drum (body paint + quality labels), placed on the dispenser.
-- In oilDispenserDrum.i3d the drum stands in trolley space: bottom at y 0.15,
-- centre at z 0.1015. The offset puts it on the dispenser's drip tray.
local ADS_DRUM_FILE = "objects/oilDispenser/oilDispenserDrum.i3d"
local ADS_DRUM_OFFSET = {0, -0.15, -0.1015}

local function findChildByName(node, name)
    for i = 0, getNumOfChildren(node) - 1 do
        local child = getChildAt(node, i)
        if getName(child) == name then
            return child
        end
    end
    return nil
end

--- Swaps the dispenser's fallback drum for the ADS trolley drum. ADS then
--- shows the matching paint and label (fluid + quality) on it.
local function attachAdsDrum(self, spec)
    local adsSpec = self[ADS_DISPENSER_SPEC]
    local adsMod = g_modManager ~= nil and g_modManager:getModByName(ADS_MOD) or nil
    if adsSpec == nil or adsSpec.barrelNode == nil or adsMod == nil or g_i3DManager == nil then
        return
    end
    local node, requestId = g_i3DManager:loadSharedI3DFile(adsMod.modDir .. ADS_DRUM_FILE, false, false)
    if node == nil or node == 0 then
        Logging.xmlWarning(self.xmlFile, "FluidChangeStationDispenser: could not load the ADS drum, using the built-in drum")
        return
    end
    spec.adsDrumRequestId = requestId
    local drum = getChildAt(node, 0)
    link(adsSpec.barrelNode, drum)
    delete(node)
    setTranslation(drum, ADS_DRUM_OFFSET[1], ADS_DRUM_OFFSET[2], ADS_DRUM_OFFSET[3])
    setRotation(drum, 0, 0, 0)
    local hose = findChildByName(drum, "hose")       -- trolley hose, does not fit the dispenser
    if hose ~= nil then
        setVisibility(hose, false)
    end
    local labels = findChildByName(drum, "labels")
    if labels ~= nil then
        if adsSpec.labelsNode ~= nil and adsSpec.labelsNode ~= 0 then
            setVisibility(adsSpec.labelsNode, false)  -- built-in painted drums
        end
        adsSpec.labelsNode = labels
    end
    spec.adsDrum = drum
    local dispenser = getAds("ADS_OilDispenser")
    if dispenser ~= nil and dispenser.updateBarrel ~= nil then
        dispenser.updateBarrel(self)
    end
end

--- ADS puts its marker for the hands at the lid of its trolley's drum. The drum
--- of a dispenser stands elsewhere.
local function addDrumPoint(self)
    local adsSpec = self[ADS_DISPENSER_SPEC]
    if adsSpec == nil or adsSpec.barrelNode == nil or adsSpec.drumPointNode ~= nil then return end
    local node = createTransformGroup("fcsDrumPoint")
    link(adsSpec.barrelNode, node)
    setTranslation(node, DRUM_POINT[1], DRUM_POINT[2], DRUM_POINT[3])
    adsSpec.drumPointNode = node
end

function FluidChangeStationDispenser:onLoad(savegame)
    local spec = self[SPEC]
    FluidChangeStationSump.hideFromAutoload(self)
    -- ADS checks call getIsControlled(), which only drivable vehicles have.
    if self.getIsControlled == nil then
        self.getIsControlled = function() return false end
    end
    spec.fluid = self.xmlFile:getValue("vehicle.fluidChangeStationDispenser#fluid")
    spec.signs = self.xmlFile:getValue("vehicle.fluidChangeStationDispenser#signs", nil, self.components, self.i3dMappings)
    if spec.signs ~= nil then
        for i = 0, getNumOfChildren(spec.signs) - 1 do
            local child = getChildAt(spec.signs, i)
            setVisibility(child, spec.fluid ~= nil and getName(child) == "sign_" .. spec.fluid)
        end
    end
    if not installHooks() then
        Logging.xmlWarning(self.xmlFile, "FluidChangeStationDispenser: Advanced Damage System not found")
    end
    attachAdsDrum(self, spec)
    addDrumPoint(self)
    StationInventory.installHooks()

    installHoseHook()
    local adsSpec = self[ADS_DISPENSER_SPEC]
    local color = HOSE_COLORS[spec.fluid]
    if color ~= nil and adsSpec ~= nil and adsSpec.hoseNode ~= nil then
        hoseReels[self] = {node = adsSpec.hoseNode, color = color}
    end
end

--- The dispensers are fixtures of the station: their bodies are kinematic
--- (also set in the i3d), so vehicles, players and forklifts cannot move them.
local function lockInPlace(self)
    if self.components == nil or RigidBodyType == nil then return end
    for _, component in ipairs(self.components) do
        if component.node ~= nil and component.node ~= 0 then
            if getRigidBodyType(component.node) == RigidBodyType.DYNAMIC then
                setRigidBodyType(component.node, RigidBodyType.KINEMATIC)
            end
            component.isDynamic = false
        end
    end
end

function FluidChangeStationDispenser:onLoadFinished(savegame)
    lockInPlace(self)
    if self.propertyState ~= VehiclePropertyState.SHOP_CONFIG then
        registerStation(self)
    end
end

function FluidChangeStationDispenser:onDelete()
    unregisterStation(self)
    hoseReels[self] = nil
    local spec = self[SPEC]
    if spec ~= nil and spec.adsDrumRequestId ~= nil and g_i3DManager ~= nil then
        g_i3DManager:releaseSharedI3DFile(spec.adsDrumRequestId)
        spec.adsDrumRequestId = nil
    end
end

-- ==========================================================
--               NETWORK EVENT (client -> server)
-- ==========================================================

FluidChangeStationDispenserEvent = {}
local FluidChangeStationDispenserEvent_mt = Class(FluidChangeStationDispenserEvent, Event)
InitEventClass(FluidChangeStationDispenserEvent, "FluidChangeStationDispenserEvent")

function FluidChangeStationDispenserEvent.emptyNew()
    return Event.new(FluidChangeStationDispenserEvent_mt)
end

function FluidChangeStationDispenserEvent.new(station, trolley)
    local self = FluidChangeStationDispenserEvent.emptyNew()
    self.station = station
    self.trolley = trolley
    return self
end

function FluidChangeStationDispenserEvent:writeStream(streamId, connection)
    NetworkUtil.writeNodeObject(streamId, self.station)
    NetworkUtil.writeNodeObject(streamId, self.trolley)
end

function FluidChangeStationDispenserEvent:readStream(streamId, connection)
    self.station = NetworkUtil.readNodeObject(streamId)
    self.trolley = NetworkUtil.readNodeObject(streamId)
    self:run(connection)
end

function FluidChangeStationDispenserEvent:run(connection)
    if not connection:getIsServer() then
        FluidChangeStationDispenser.transferServer(self.station, self.trolley, connection)
    end
end
