-- ==========================================================
--  PlaceableFluidChangeStation
--  Keeps the fluid change station as a normal placeable and spawns its
--  vehicles next to it: the ADS sump unit and the four stationary fluid
--  dispensers on the back side.
--
--  FS25's own "placeableVehicle" type deletes the placeable as soon as it is
--  bought and only keeps the spawned vehicle, so it cannot be used for a
--  pan with static grate and ramps.
--
--  * Server only. After the station is placed, each vehicle is loaded at its
--    #linkNode, or at #translation / #rotation (local to the station root),
--    owned by the station's farm.
--  * Each vehicle's unique id is saved with the station (by entry index).
--    After loading a savegame the saved vehicles are found again instead of
--    spawning new ones.
--  * Selling the station removes its vehicles.
--
--  XML: placeable.fluidChangeStationVehicles.vehicle(?)
--    #xmlFilename  vehicle XML, relative to this mod
--    #linkNode     spawn node (optional)
--    #translation  spawn position local to the station root (when no linkNode)
--    #rotation     spawn rotation in degrees, local to the station root
--  XML: placeable.fluidChangeStationVehicles.hideOnPlacement(?)#node
--    node shown only while placing (placement guide), hidden once placed
--  XML: placeable.rampPlacementConfigurations.rampPlacementConfiguration(?)
--    store configuration "Ramp Placement" (Both / Left Only / Right Only).
--    Each option removes ramp nodes with the game's generic objectChange
--    (deleteActive), applied by the configuration system on load.
--    On the Fluid Service Station the same option also removes the platform
--    stairs on that side.
--  XML: placeable.dispenserSetConfigurations.dispenserSetConfiguration(?)
--    store configuration "Dispensers" of the dispenser row.
--    #requiredAdsFile  the option is only offered when the installed ADS has
--                      this file (gear oil came to ADS after 0.13.0.3)
--    .vehicle(?)#index        entry of fluidChangeStationVehicles to spawn
--    .vehicle(?)#translation  its position with this option
--    Entries an option does not list are not spawned. The entry order must stay
--    as it is: savegames refer to the entries by index.
-- ==========================================================

PlaceableFluidChangeStation = {}

local ADS_MOD = "FS25_AdvancedDamageSystem"
local SPEC = "spec_" .. g_currentModName .. ".fluidChangeStationSpawner"
local XML_KEY = "placeable.fluidChangeStationVehicles.vehicle"

local function getVehicleByUniqueId(uniqueId)
    if uniqueId == nil or g_currentMission == nil then
        return nil
    end
    local vehicleSystem = g_currentMission.vehicleSystem
    if vehicleSystem ~= nil then
        if vehicleSystem.getVehicleByUniqueId ~= nil then
            local vehicle = vehicleSystem:getVehicleByUniqueId(uniqueId)
            if vehicle ~= nil then
                return vehicle
            end
        end
        for _, vehicle in ipairs(vehicleSystem.vehicles or {}) do
            if vehicle.getUniqueId ~= nil and vehicle:getUniqueId() == uniqueId then
                return vehicle
            end
        end
    end
    return nil
end

function PlaceableFluidChangeStation.prerequisitesPresent(specializations)
    return true
end

PlaceableFluidChangeStation.RAMP_CONFIG = "rampPlacement"
PlaceableFluidChangeStation.DISPENSER_CONFIG = "dispenserSet"

--- Whether the installed ADS contains this file (path relative to the ADS mod).
--- Asked instead of the version number, because it stays right for test builds.
local function getAdsHasFile(filename)
    local adsMod = g_modManager ~= nil and g_modManager:getModByName(ADS_MOD) or nil
    return adsMod ~= nil and adsMod.modDir ~= nil and fileExists(adsMod.modDir .. filename)
end

-- ----------------------------------------------------------
--  Option of the "Dispensers" configuration. An option whose fluid the
--  installed ADS does not know is left out, so the shop never offers it.
-- ----------------------------------------------------------
FluidChangeStationDispenserSetItem = {}
local FluidChangeStationDispenserSetItem_mt = Class(FluidChangeStationDispenserSetItem, PlaceableConfigurationItem)

function FluidChangeStationDispenserSetItem.new(configName, customMt)
    return PlaceableConfigurationItem.new(configName, customMt or FluidChangeStationDispenserSetItem_mt)
end

function FluidChangeStationDispenserSetItem:loadFromXML(xmlFile, baseKey, configKey, baseDirectory, customEnvironment)
    if not PlaceableConfigurationItem.loadFromXML(self, xmlFile, baseKey, configKey, baseDirectory, customEnvironment) then
        return false
    end
    local requiredAdsFile = xmlFile:getValue(configKey .. "#requiredAdsFile")
    return requiredAdsFile == nil or getAdsHasFile(requiredAdsFile)
end

function FluidChangeStationDispenserSetItem.registerXMLPaths(schema, rootPath, configPath)
    PlaceableConfigurationItem.registerXMLPaths(schema, rootPath, configPath)
    schema:register(XMLValueType.STRING, configPath .. "#requiredAdsFile", "Only offered when the installed ADS has this file")
    schema:register(XMLValueType.INT, configPath .. ".vehicle(?)#index", "Entry of fluidChangeStationVehicles to spawn")
    schema:register(XMLValueType.VECTOR_TRANS, configPath .. ".vehicle(?)#translation", "Spawn position with this option")
end

local function addConfigType(name, l10nKey, fallbackTitle, itemClass)
    local manager = g_placeableConfigurationManager
    if manager == nil or manager:getConfigurationDescByName(name) ~= nil then
        return
    end
    local title = fallbackTitle
    if g_i18n ~= nil and g_i18n:hasText(l10nKey) then
        title = g_i18n:getText(l10nKey)
    end
    -- xmlKey nil: placeable.<name>Configurations.<name>Configuration(?)
    manager:addConfigurationType(name, title, nil, itemClass or PlaceableConfigurationItem)
end

function PlaceableFluidChangeStation.initSpecialization()
    addConfigType(PlaceableFluidChangeStation.RAMP_CONFIG, "fcs_config_rampPlacement", "Ramp Placement")
    addConfigType(PlaceableFluidChangeStation.DISPENSER_CONFIG, "fcs_config_dispenserSet", "Dispensers", FluidChangeStationDispenserSetItem)
end

function PlaceableFluidChangeStation.registerOverwrittenFunctions(placeableType)
    SpecializationUtil.registerOverwrittenFunction(placeableType, "canBeSold", PlaceableFluidChangeStation.canBeSold)
end

function PlaceableFluidChangeStation.registerEventListeners(placeableType)
    SpecializationUtil.registerEventListener(placeableType, "onLoad", PlaceableFluidChangeStation)
    SpecializationUtil.registerEventListener(placeableType, "onPostLoad", PlaceableFluidChangeStation)
    SpecializationUtil.registerEventListener(placeableType, "onFinalizePlacement", PlaceableFluidChangeStation)
    SpecializationUtil.registerEventListener(placeableType, "onSell", PlaceableFluidChangeStation)
    SpecializationUtil.registerEventListener(placeableType, "onDelete", PlaceableFluidChangeStation)
end

function PlaceableFluidChangeStation.registerXMLPaths(schema, basePath)
    schema:setXMLSpecializationType("FluidChangeStationSpawner")
    local key = basePath .. ".fluidChangeStationVehicles.vehicle(?)"
    schema:register(XMLValueType.STRING, key .. "#xmlFilename", "Vehicle XML")
    schema:register(XMLValueType.NODE_INDEX, key .. "#linkNode", "Spawn node")
    schema:register(XMLValueType.VECTOR_TRANS, key .. "#translation", "Spawn position local to the root", "0 0 0")
    schema:register(XMLValueType.VECTOR_ROT, key .. "#rotation", "Spawn rotation local to the root", "0 0 0")
    schema:register(XMLValueType.NODE_INDEX, basePath .. ".fluidChangeStationVehicles.hideOnPlacement(?)#node", "Placement guide node, hidden once placed")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery#pallet", "Pallet XML the station can be packed in")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery#palletOption", "Design option (saveId) of that pallet")
    schema:register(XMLValueType.VECTOR_TRANS, basePath .. ".stationDelivery#wrenchPoint", "Marker for taking the station down with the impact wrench")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery#config", "Placeable configuration whose chosen saveId is the pallet's option, and that .box#options refers to")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery.box(?)#options", "Only there with these options (saveIds of #config)")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery.dispensers#pallet", "Pallet XML the station's dispensers come on when they are taken off alone")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery.dispensers#palletOption", "Option (saveId) of the dispensers, on that pallet and on the one of the whole station")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery.dispensers#remainder", "Placeable XML the station becomes without them")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery.dispensers#placeable", "Placeable XML with their name, image and price")
    schema:register(XMLValueType.VECTOR_TRANS, basePath .. ".stationDelivery.dispensers#wrenchPoint", "Marker for taking only them off with the impact wrench")
    schema:register(XMLValueType.STRING, basePath .. ".stationDelivery.platform#dispensers", "Placeable XML of the row that is packed with the station when it stands on the platform")
    schema:register(XMLValueType.VECTOR_TRANS, basePath .. ".stationDelivery.platform#translation", "Where a dispenser row snaps to")
    schema:register(XMLValueType.VECTOR_TRANS, basePath .. ".stationDelivery.platform#min", "Deck, lowest corner")
    schema:register(XMLValueType.VECTOR_TRANS, basePath .. ".stationDelivery.platform#max", "Deck, highest corner")
    schema:register(XMLValueType.VECTOR_TRANS, basePath .. ".stationDelivery.box(?)#min", "Solid part when installed from a pallet, lowest corner")
    schema:register(XMLValueType.VECTOR_TRANS, basePath .. ".stationDelivery.box(?)#max", "Solid part when installed from a pallet, highest corner")
    schema:setXMLSpecializationType()
end

function PlaceableFluidChangeStation.registerSavegameXMLPaths(schema, basePath)
    schema:setXMLSpecializationType("FluidChangeStationSpawner")
    schema:register(XMLValueType.INT, basePath .. ".vehicle(?)#index", "Entry index in the station XML")
    schema:register(XMLValueType.STRING, basePath .. ".vehicle(?)#uniqueId", "Unique id of the spawned vehicle")
    schema:setXMLSpecializationType()
end

--- Applies the chosen "Dispensers" option: which entries spawn, and where.
--- Placeables without that configuration spawn every entry.
local function applyDispenserSet(self, spec)
    local configName = PlaceableFluidChangeStation.DISPENSER_CONFIG
    local configId = self.configurations ~= nil and self.configurations[configName] or nil
    local configItem = ConfigurationUtil.getConfigItemByConfigId(self.configFileName, configName, configId)
    if configItem == nil then
        return
    end
    for _, entry in ipairs(spec.entries) do
        entry.isUsed = false
    end
    self.xmlFile:iterate(configItem.configKey .. ".vehicle", function(_, key)
        local entry = spec.entries[self.xmlFile:getValue(key .. "#index", 0)]
        if entry == nil then
            Logging.xmlError(self.xmlFile, "%s needs the #index of a fluidChangeStationVehicles entry", key)
            return
        end
        entry.isUsed = true
        local x, y, z = self.xmlFile:getValue(key .. "#translation")
        if x ~= nil then
            entry.translation = {x, y, z}
        end
    end)
end

function PlaceableFluidChangeStation:onLoad(savegame)
    local spec = self[SPEC]
    local xmlFile = self.xmlFile
    spec.entries = {}
    spec.loadedFromSave = false
    spec.hideNodes = {}
    xmlFile:iterate("placeable.fluidChangeStationVehicles.hideOnPlacement", function(_, key)
        local node = xmlFile:getValue(key .. "#node", nil, self.components, self.i3dMappings)
        if node ~= nil then
            table.insert(spec.hideNodes, node)
        end
    end)
    xmlFile:iterate(XML_KEY, function(_, key)
        local filename = xmlFile:getValue(key .. "#xmlFilename")
        if filename == nil then
            Logging.xmlError(xmlFile, "%s needs #xmlFilename", key)
            return
        end
        table.insert(spec.entries, {
            filename = Utils.getFilename(filename, self.baseDirectory),
            linkNode = xmlFile:getValue(key .. "#linkNode", nil, self.components, self.i3dMappings),
            translation = {xmlFile:getValue(key .. "#translation", "0 0 0")},
            rotation = {xmlFile:getValue(key .. "#rotation", "0 0 0")},
            isUsed = true
        })
    end)
    applyDispenserSet(self, spec)
    spec.previews = {}
    -- Read by StationInventory.lua and StationDelivery.lua
    local pallet = xmlFile:getValue("placeable.stationDelivery#pallet")
    self.fcsPallet = pallet ~= nil and Utils.getFilename(pallet, self.baseDirectory) or nil
    local configName = xmlFile:getValue("placeable.stationDelivery#config")
    local configItem = configName ~= nil and self.configurations ~= nil
        and ConfigurationUtil.getConfigItemByConfigId(self.configFileName, configName, self.configurations[configName]) or nil
    local option = configItem ~= nil and configItem.saveId or nil
    self.fcsPalletOption = option or xmlFile:getValue("placeable.stationDelivery#palletOption")
    if xmlFile:hasProperty("placeable.stationDelivery.dispensers") then
        local key = "placeable.stationDelivery.dispensers"
        self.fcsPart = {
            pallet = Utils.getFilename(xmlFile:getValue(key .. "#pallet"), self.baseDirectory),
            option = xmlFile:getValue(key .. "#palletOption"),
            remainder = Utils.getFilename(xmlFile:getValue(key .. "#remainder"), self.baseDirectory),
            placeable = Utils.getFilename(xmlFile:getValue(key .. "#placeable"), self.baseDirectory),
            wrenchPoint = {xmlFile:getValue(key .. "#wrenchPoint")}
        }
    end
    self.fcsDeliveryBoxes = {}
    xmlFile:iterate("placeable.stationDelivery.box", function(_, key)
        local options = xmlFile:getValue(key .. "#options")
        if options == nil or option == nil or (" " .. options .. " "):find(" " .. option .. " ", 1, true) ~= nil then
            table.insert(self.fcsDeliveryBoxes, {
                min = {xmlFile:getValue(key .. "#min", "0 0 0")},
                max = {xmlFile:getValue(key .. "#max", "0 0 0")}
            })
        end
    end)
    if xmlFile:hasProperty("placeable.stationDelivery.platform") then
        local dispensers = xmlFile:getValue("placeable.stationDelivery.platform#dispensers")
        self.fcsPlatform = {
            dispensers = dispensers ~= nil and Utils.getFilename(dispensers, self.baseDirectory) or nil,
            translation = {xmlFile:getValue("placeable.stationDelivery.platform#translation", "0 0 0")},
            min = {xmlFile:getValue("placeable.stationDelivery.platform#min", "0 0 0")},
            max = {xmlFile:getValue("placeable.stationDelivery.platform#max", "0 0 0")}
        }
    end
end

function PlaceableFluidChangeStation:onPostLoad(savegame)
    if self.propertyState == PlaceablePropertyState.CONSTRUCTION_PREVIEW then
        PlaceableFluidChangeStation.loadPreviews(self)
    end
end

-- ----------------------------------------------------------
--  Placement preview: the sump and dispensers are vehicles that only spawn
--  once the station is placed, so while placing, their i3ds are shown as
--  plain visuals (no physics) at the spawn positions.
-- ----------------------------------------------------------
local PREVIEW_HIDDEN = {
    fluidSurface = true, wasteCoolantMaterial = true, playerTrigger = true, decimalPoint = true, unitL = true
}

local function preparePreviewNode(node, fluid)
    local name = getName(node)
    if PREVIEW_HIDDEN[name] or name:find("^digit%d") ~= nil or name:find("^bar%d") ~= nil then
        setVisibility(node, false)
    end
    -- one dispenser i3d holds the sign, text and fallback drum for every fluid
    for _, prefix in ipairs({"sign_", "signText_", "fcs_drum_"}) do
        if name:sub(1, #prefix) == prefix then
            setVisibility(node, fluid ~= nil and name == prefix .. fluid)
        end
    end
    if getHasClassId(node, ClassIds.SHAPE) and RigidBodyType ~= nil and RigidBodyType.NONE ~= nil then
        if getRigidBodyType(node) ~= RigidBodyType.NONE then
            setRigidBodyType(node, RigidBodyType.NONE)
        end
    end
    for i = 0, getNumOfChildren(node) - 1 do
        preparePreviewNode(getChildAt(node, i), fluid)
    end
end

function PlaceableFluidChangeStation.loadPreviews(self)
    local spec = self[SPEC]
    for _, entry in ipairs(spec.entries) do
        local vehicleXml = entry.isUsed and fileExists(entry.filename) and loadXMLFile("fcsPreviewVehicle", entry.filename) or nil
        if vehicleXml ~= nil and vehicleXml ~= 0 then
            local i3dName = getXMLString(vehicleXml, "vehicle.base.filename")
            local fluid = getXMLString(vehicleXml, "vehicle.fluidChangeStationDispenser#fluid")
            delete(vehicleXml)
            if i3dName ~= nil then
                local parent = entry.linkNode
                if parent == nil then
                    parent = createTransformGroup("fcsVehiclePreview")
                    link(self.rootNode, parent)
                    local t, r = entry.translation, entry.rotation
                    setTranslation(parent, t[1] or 0, t[2] or 0, t[3] or 0)
                    setRotation(parent, r[1] or 0, r[2] or 0, r[3] or 0)
                end
                local preview = {parent = parent, ownParent = entry.linkNode == nil, fluid = fluid}
                table.insert(spec.previews, preview)
                local filename = Utils.getFilename(i3dName, self.baseDirectory)
                preview.requestId = g_i3DManager:loadSharedI3DFileAsync(filename, false, false,
                    PlaceableFluidChangeStation.onPreviewLoaded, self, preview)
            end
        end
    end
end

function PlaceableFluidChangeStation:onPreviewLoaded(i3dNode, failedReason, preview)
    if i3dNode == nil or i3dNode == 0 then
        return
    end
    if self.isDeleted or self.isDeleting or preview.removed then
        delete(i3dNode)
        return
    end
    preparePreviewNode(i3dNode, preview.fluid)
    link(preview.parent, i3dNode)
    preview.node = i3dNode
end

function PlaceableFluidChangeStation.removePreviews(self)
    local spec = self[SPEC]
    if spec == nil or spec.previews == nil then
        return
    end
    for _, preview in ipairs(spec.previews) do
        preview.removed = true
        if preview.node ~= nil and entityExists(preview.node) then
            delete(preview.node)
        end
        if preview.ownParent and preview.parent ~= nil and entityExists(preview.parent) then
            delete(preview.parent)
        end
        if preview.requestId ~= nil then
            g_i3DManager:releaseSharedI3DFile(preview.requestId)
        end
    end
    spec.previews = {}
end

function PlaceableFluidChangeStation:loadFromXMLFile(xmlFile, key)
    local spec = self[SPEC]
    spec.loadedFromSave = true
    xmlFile:iterate(key .. ".vehicle", function(_, vKey)
        local index = xmlFile:getValue(vKey .. "#index")
        local entry = index ~= nil and spec.entries[index] or nil
        if entry ~= nil then
            entry.uniqueId = xmlFile:getValue(vKey .. "#uniqueId")
        end
    end)
end

function PlaceableFluidChangeStation:saveToXMLFile(xmlFile, key, usedModNames)
    local spec = self[SPEC]
    local i = 0
    for index, entry in ipairs(spec.entries) do
        local vehicle = PlaceableFluidChangeStation.getEntryVehicle(entry)
        local uniqueId = entry.uniqueId
        if vehicle ~= nil and vehicle.getUniqueId ~= nil then
            uniqueId = vehicle:getUniqueId()
        end
        if uniqueId ~= nil then
            local vKey = string.format("%s.vehicle(%d)", key, i)
            xmlFile:setValue(vKey .. "#index", index)
            xmlFile:setValue(vKey .. "#uniqueId", uniqueId)
            i = i + 1
        end
    end
end

function PlaceableFluidChangeStation.getEntryVehicle(entry)
    if entry.vehicle ~= nil and entry.vehicle.isDeleted ~= true then
        return entry.vehicle
    end
    entry.vehicle = getVehicleByUniqueId(entry.uniqueId)
    return entry.vehicle
end

local function getSpawnTransform(self, entry)
    if entry.linkNode ~= nil then
        local x, y, z = getWorldTranslation(entry.linkNode)
        local rx, ry, rz = getWorldRotation(entry.linkNode)
        return x, y, z, rx, ry, rz
    end
    local t, r = entry.translation, entry.rotation
    local x, y, z = localToWorld(self.rootNode, t[1] or 0, t[2] or 0, t[3] or 0)
    -- Heading from the forward direction, not from getWorldRotation: past 90 degrees
    -- that returns the turn split over all three angles (180 degrees = 180 0 180),
    -- so its Y angle alone would turn the vehicle the wrong way round.
    local dx, _, dz = localDirectionToWorld(self.rootNode, 0, 0, 1)
    local rootRy = MathUtil.getYRotationFromDirection(dx, dz)
    return x, y, z, r[1] or 0, rootRy + (r[2] or 0), r[3] or 0
end

-- ----------------------------------------------------------
--  Platform without dispensers (placeable.stationDelivery.platform)
-- ----------------------------------------------------------
--- Whether this point is on (or, with a margin, near) the platform's deck.
function PlaceableFluidChangeStation.getIsOnPlatform(station, x, y, z, margin)
    local platform = station.fcsPlatform
    if platform == nil then
        return false
    end
    local lx, ly, lz = worldToLocal(station.rootNode, x, y, z)
    margin = margin or 0
    return lx >= platform.min[1] - margin and lx <= platform.max[1] + margin
        and lz >= platform.min[3] - margin and lz <= platform.max[3] + margin
        and ly >= platform.max[2] - 0.2 - margin and ly <= platform.max[2] + 0.3 + margin
end

--- Position and heading of a dispenser row on the platform.
function PlaceableFluidChangeStation.getPlatformPose(station)
    local t = station.fcsPlatform.translation
    local x, y, z = localToWorld(station.rootNode, t[1], t[2], t[3])
    local dx, _, dz = localDirectionToWorld(station.rootNode, 0, 0, 1)
    return x, y, z, MathUtil.getYRotationFromDirection(dx, dz)
end

--- Dispensers standing on the platform, or nil. And whether they are the row that is packed with the station.
function PlaceableFluidChangeStation.getStationOnPlatform(station)
    if station.fcsPlatform == nil then
        return nil
    end
    local found
    for _, other in ipairs(g_currentMission.placeableSystem.placeables) do
        if other ~= station and other[SPEC] ~= nil and not other.isDeleted and not other.isDeleting and not other.markedForDeletion then
            local x, y, z = getWorldTranslation(other.rootNode)
            if PlaceableFluidChangeStation.getIsOnPlatform(station, x, y, z) then
                if found ~= nil then
                    return found, false     -- more than the one row
                end
                found = other
            end
        end
    end
    local row = station.fcsPlatform.dispensers
    return found, found ~= nil and row ~= nil and found.configFileName:lower() == row:lower()
        and found:getOwnerFarmId() == station:getOwnerFarmId()
end

--- The row that goes on the same pallet when this station is packed, or nil.
function PlaceableFluidChangeStation.getDispensersToPack(station)
    local dispensers, isRow = PlaceableFluidChangeStation.getStationOnPlatform(station)
    return isRow and dispensers or nil
end

--- canBeSold for a station that takes the dispensers on its platform along.
function PlaceableFluidChangeStation.getCanBePacked(station)
    station.fcsTakesDispensers = PlaceableFluidChangeStation.getDispensersToPack(station) ~= nil
    local canBeSold, text = station:canBeSold()
    station.fcsTakesDispensers = nil
    return canBeSold, text
end

--- Selling a platform would leave the dispensers on it in the air.
function PlaceableFluidChangeStation:canBeSold(superFunc)
    if not self.fcsTakesDispensers and PlaceableFluidChangeStation.getStationOnPlatform(self) ~= nil then
        return false, g_i18n:getText("fcs_platform_inUse")
    end
    return superFunc(self)
end

--- Station a vehicle was spawned by, if it is the station's first one. Clients are not told which
--- vehicle belongs to which station, so it is found by its fixed place.
--- The second one stands for the part that comes off alone (station.fcsPart): then that is returned too.
function PlaceableFluidChangeStation.getStationOfVehicle(vehicle)
    local filename = vehicle.configFileName:lower()
    local x, y, z = getWorldTranslation(vehicle.rootNode)
    for _, placeable in ipairs(g_currentMission.placeableSystem.placeables) do
        local spec = placeable[SPEC]
        if spec ~= nil and not placeable.isDeleted and not placeable.isDeleting then
            local part
            for _, entry in ipairs(spec.entries) do
                if entry.isUsed then
                    if entry.filename:lower() == filename then
                        local ex, ey, ez = getSpawnTransform(placeable, entry)
                        if MathUtil.vector3Length(x - ex, y - ey, z - ez) < 0.25 then
                            return placeable, part
                        end
                    end
                    if part ~= nil or placeable.fcsPart == nil then
                        break
                    end
                    part = placeable.fcsPart
                end
            end
        end
    end
    return nil
end

--- The station's vehicles. Clients don't have their ids, so there they are found by their fixed places.
--- With part (station.fcsPart) only those that come off with it: all but the first.
function PlaceableFluidChangeStation.getVehicles(station, part)
    local vehicles = {}
    local isFirst = true
    for _, entry in ipairs(station[SPEC].entries) do
        if entry.isUsed then
            local vehicle = PlaceableFluidChangeStation.getEntryVehicle(entry)
            if vehicle == nil and not station.isServer then
                local ex, ey, ez = getSpawnTransform(station, entry)
                for _, other in ipairs(g_currentMission.vehicleSystem.vehicles) do
                    if not other.isDeleted and not other.isDeleting and other.rootNode ~= nil
                        and other.configFileName:lower() == entry.filename:lower() then
                        local x, y, z = getWorldTranslation(other.rootNode)
                        if MathUtil.vector3Length(x - ex, y - ey, z - ez) < 0.25 then
                            vehicle = other
                            break
                        end
                    end
                end
            end
            if vehicle ~= nil and not (isFirst and part ~= nil) then
                table.insert(vehicles, vehicle)
            end
            isFirst = false
        end
    end
    return vehicles
end

--- Server: the station's first vehicle (the sump unit, with what is in it) goes on with another station.
function PlaceableFluidChangeStation.moveFirstVehicle(station, other)
    local from, to = station[SPEC].entries[1], other[SPEC].entries[1]
    to.vehicle, to.uniqueId = PlaceableFluidChangeStation.getEntryVehicle(from), from.uniqueId
    from.vehicle, from.uniqueId = nil, nil
end

--- Server: offers every spawned vehicle to takeOver. Those it takes are no longer the station's,
--- so they are not deleted with it.
function PlaceableFluidChangeStation.releaseVehicles(station, takeOver)
    for _, entry in ipairs(station[SPEC].entries) do
        local vehicle = PlaceableFluidChangeStation.getEntryVehicle(entry)
        if vehicle ~= nil and takeOver(vehicle) then
            entry.vehicle = nil
            entry.uniqueId = nil
        end
    end
end

function PlaceableFluidChangeStation:onFinalizePlacement()
    local spec = self[SPEC]
    if self.propertyState == PlaceablePropertyState.CONSTRUCTION_PREVIEW then
        return
    end
    PlaceableFluidChangeStation.removePreviews(self)
    -- Placement guides (e.g. the dispenser pad) are only shown while placing. Server and clients.
    for _, node in ipairs(spec.hideNodes or {}) do
        setVisibility(node, false)
    end
    StationDismantle.register(self)
    if not self.isServer then
        return
    end
    for _, entry in ipairs(spec.entries) do
        -- Loaded from a savegame: the vehicle is saved on its own.
        if entry.isUsed and entry.uniqueId == nil then
            PlaceableFluidChangeStation.spawnEntry(self, entry)
        end
    end
end

function PlaceableFluidChangeStation.spawnEntry(self, entry)
    local x, y, z, rx, ry, rz = getSpawnTransform(self, entry)
    local data = VehicleLoadingData.new()
    data:setFilename(entry.filename)
    data:setPosition(x, y, z)
    data:setRotation(rx, ry, rz)
    data:setPropertyState(VehiclePropertyState.OWNED)
    if data.setOwnerFarmId ~= nil then
        data:setOwnerFarmId(self:getOwnerFarmId())
    end
    data:load(PlaceableFluidChangeStation.onVehicleLoaded, self, entry)
end

function PlaceableFluidChangeStation:onVehicleLoaded(vehicles, vehicleLoadState, entry)
    if vehicleLoadState ~= VehicleLoadingState.OK or vehicles == nil or vehicles[1] == nil then
        Logging.error("FluidChangeStation: could not load vehicle '%s'", tostring(entry ~= nil and entry.filename))
        return
    end
    local vehicle = vehicles[1]
    if self.isDeleted or self.isDeleting then
        vehicle:delete()
        return
    end
    if vehicle.setOwnerFarmId ~= nil then
        vehicle:setOwnerFarmId(self:getOwnerFarmId(), true)
    end
    entry.vehicle = vehicle
    if vehicle.getUniqueId ~= nil then
        entry.uniqueId = vehicle:getUniqueId()
    end
end

function PlaceableFluidChangeStation:onSell()
    if not self.isServer then
        return
    end
    local spec = self[SPEC]
    for _, entry in ipairs(spec.entries) do
        local vehicle = PlaceableFluidChangeStation.getEntryVehicle(entry)
        if vehicle ~= nil and vehicle.isDeleted ~= true then
            vehicle:delete()
        end
        entry.vehicle = nil
        entry.uniqueId = nil
    end
end

function PlaceableFluidChangeStation:onDelete()
    PlaceableFluidChangeStation.removePreviews(self)
    StationDismantle.unregister(self)
    -- The vehicles are saved on their own, so they are not removed here
    -- (that would also happen when the game exits). Selling removes them.
    local spec = self[SPEC]
    if spec ~= nil and spec.entries ~= nil then
        for _, entry in ipairs(spec.entries) do
            entry.vehicle = nil
        end
    end
end
