-- ==========================================================
--  StationInventory
--  Our pallets and the stations installed from them in ADS's Inventory tab,
--  under Tools & Equipment: sell them from there, or reset them to the shop.
--
--  * ADS only lists its own objects. The functions of ADS_Inventory that decide
--    what an object is and what can be done with it are wrapped, so list, buttons,
--    prices, permissions and the network stay ADS's own.
--  * The list needs a vehicle. A station is a placeable, so its first vehicle
--    (sump unit or dispenser) stands for it, and what is done to it goes to the station.
--  * Resetting a pallet moves it to the shop, as for ADS's tools. Resetting a
--    station packs it up again: a pallet with the same option at the shop.
--  * StationDismantle.lua packs a station on the spot with the same functions.
--  * A drum in the dispenser belongs to the farm. It stays where the dispenser was.
--  * The dispensers of the Fluid Service Station have a line of their own. Sold or packed alone,
--    they leave the drain station with platform, where another row can be installed.
--    That is a different placeable: it takes the station's place and its sump unit.
--  * A row of dispensers on a platform is a station of its own. When the drain station
--    is packed, the row goes on the same pallet. Sold can only be one after the other.
--  * A pan with waste in it can't be packed. The entry says so.
--
--  XML (placeable): placeable.stationDelivery
--    #pallet         pallet XML the station can be packed in. Only then it is listed.
--    #palletOption   saveId of the pallet's design option
--    #config         or: placeable configuration whose chosen saveId is that option
--    .dispensers     dispensers that belong to the station (the Fluid Service Station):
--      #palletOption   packed with it, this option of the pallet's DISPENSERS_DESIGN
--      #pallet         packed alone, on this pallet with the same option
--      #remainder      then the station becomes this placeable
--      #placeable      placeable XML with their name, image and price
--    .platform#dispensers
--                    placeable XML of the row that is packed with the station when it
--                    stands on the platform. Its own option is the one of the pallet
-- ==========================================================

StationInventory = {}

local ADS_MOD = "FS25_AdvancedDamageSystem"
local PALLET_SPEC = "spec_" .. g_currentModName .. ".stationDelivery"
local ICON = "images/icons/inventory/oilDispenserTrolley.dds"

local MAX_WASTE = 1     -- liters
local DISPENSERS_DESIGN = "design2"     -- of the platform pallet: which dispensers are on top

local hooksInstalled = false

local function getAds(name)
    local env = _G[ADS_MOD]
    return env ~= nil and env[name] or nil
end

local function isLive(object)
    return object ~= nil and not object.isDeleted and not object.isDeleting and not object.markedForDeletion
end

local function isPallet(object)
    return object[PALLET_SPEC] ~= nil
end

--- Station this vehicle stands for in the list, and the part of it if it is only that.
--- None while it is being packed.
local function getStation(vehicle)
    if not isLive(vehicle) or not (FluidChangeStationDispenser.isStation(vehicle) or FluidChangeStationSump.isSump(vehicle)) then
        return nil
    end
    local station, part = PlaceableFluidChangeStation.getStationOfVehicle(vehicle)
    if station ~= nil and station.fcsPallet ~= nil and not station.fcsIsBeingPacked then
        return station, part
    end
    return nil
end

local function getStationOrNil(object)
    if object == nil then
        return nil
    end
    return getStation(object)
end

--- What a part cost of the station's price.
local function getPartPrice(station, part)
    local storeItem = g_storeManager:getItemByXMLFilename(part.placeable)
    return math.min(storeItem ~= nil and storeItem.price or 0, station:getPrice())
end

--- The part as something ADS can work out a sale price for.
local function getPartForQuote(station, part)
    local price, sellPrice = station:getPrice(), station:getSellPrice()
    local partPrice = getPartPrice(station, part)
    return {
        fcsPallet = part.pallet,
        getPrice = function()
            return partPrice
        end,
        getSellPrice = function()
            return price > 0 and sellPrice * partPrice / price or 0
        end
    }
end

local function hasGunOut(vehicle)
    local spec = vehicle.spec_handToolHolders
    for _, holder in ipairs(spec ~= nil and spec.handToolHolders or {}) do
        if holder.getHandTool ~= nil and holder:getHandTool() == nil then
            return true
        end
    end
    return false
end

--- ADS looks at the listed vehicle only, a player may hold the gun of another one.
local function hasOtherGunOut(station, vehicle, part)
    for _, other in ipairs(PlaceableFluidChangeStation.getVehicles(station, part)) do
        if other ~= vehicle and hasGunOut(other) then
            return true
        end
    end
    return false
end

--- Text why the station can't be sold right now, or nil.
local function getSaleObstacle(station, vehicle, part)
    local canBeSold, text = station:canBeSold()
    if not canBeSold then
        return text or ""
    end
    return hasOtherGunOut(station, vehicle, part) and g_i18n:getText("fcs_pallet_gunOut") or nil
end

--- Text why the station can't be packed right now, or nil. The dispensers on its platform come along.
local function getPackingObstacle(station, vehicle, part)
    local canBePacked, text = PlaceableFluidChangeStation.getCanBePacked(station)
    if not canBePacked then
        return text or ""
    end
    local dispensers = PlaceableFluidChangeStation.getDispensersToPack(station)
    if dispensers ~= nil and dispensers.fcsIsBeingPacked then
        return g_i18n:getText("fcs_dismantle_notNow")
    end
    if hasOtherGunOut(station, vehicle, part) or dispensers ~= nil and hasOtherGunOut(dispensers) then
        return g_i18n:getText("fcs_pallet_gunOut")
    end
    if FluidChangeStationSump.isSump(vehicle) and (vehicle:getFillUnitFillLevel(1) or 0) > MAX_WASTE then
        return g_i18n:getText("fcs_pallet_notEmpty")
    end
    return nil
end

--- The same without ADS's own checks of the listed vehicle.
function StationInventory.getPackingObstacle(station, vehicle, part)
    return getPackingObstacle(station, vehicle, part) or (hasGunOut(vehicle) and g_i18n:getText("fcs_pallet_gunOut") or nil)
end

-- ----------------------------------------------------------
--  Server
-- ----------------------------------------------------------
--- Drums in the dispensers belong to the farm: they stay.
local function leaveDrums(station)
    local barrels = getAds("ADS_OilBarrels")
    PlaceableFluidChangeStation.releaseVehicles(station, function(vehicle)
        if barrels == nil or barrels.hasTrolleyDrum == nil or barrels.leaveDrumAndDeleteServer == nil
            or not barrels.hasTrolleyDrum(vehicle) then
            return false
        end
        barrels.leaveDrumAndDeleteServer(vehicle)
        return true
    end)
end

local function removeStation(station, isImmediate)
    leaveDrums(station)
    station:onSell()
    station:delete(isImmediate)
end

--- Loads what is left of the station without the part. onLoaded(placeable) gets nil if that fails.
local function loadRemainder(station, part, onLoaded)
    local storeItem = g_storeManager:getItemByXMLFilename(part.remainder)
    if storeItem == nil then
        Logging.error("StationInventory: station '%s' not found", tostring(part.remainder))
        return false
    end
    local configName = PlaceableFluidChangeStation.RAMP_CONFIG
    local x, y, z = getWorldTranslation(station.rootNode)
    local dx, _, dz = localDirectionToWorld(station.rootNode, 0, 0, 1)
    local data = PlaceableLoadingData.new()
    data:setStoreItem(storeItem)
    data:setConfigurations({[configName] = ConfigurationUtil.getConfigIdBySaveId(storeItem.xmlFilename, configName, station.fcsPalletOption)})
    data:setPropertyState(PlaceablePropertyState.OWNED)
    data:setOwnerFarmId(station:getOwnerFarmId())
    data:setPosition(x, y, z)
    data:setRotation(0, MathUtil.getYRotationFromDirection(dx, dz), 0)
    -- Not sent to clients and not in the savegame until it takes the station's place.
    data:setIsRegistered(false)
    data:load(function(_, placeable, loadingState)
        if loadingState ~= PlaceableLoadingState.OK and placeable ~= nil then
            placeable:delete()
            placeable = nil
        end
        onLoaded(placeable)
    end, StationInventory)
    return true
end

--- The remainder takes the place of the station, whose dispensers go.
local function replaceStation(station, remainder, price)
    remainder.price, remainder.age = price, station.age
    PlaceableFluidChangeStation.moveFirstVehicle(station, remainder)
    local name = station.nameCustom
    removeStation(station, true)
    remainder:finalizePlacement()
    remainder:register()
    if name ~= nil then
        remainder:setName(name)
    end
end

--- Sold, so the dispensers go at once. The remainder takes over as soon as it is loaded.
local function removeSoldPart(station, part)
    local price = station:getPrice() - getPartPrice(station, part)
    leaveDrums(station)
    for _, vehicle in ipairs(PlaceableFluidChangeStation.getVehicles(station, part)) do
        vehicle:delete()
    end
    station.price, station.fcsPart = price, nil
    station.fcsIsBeingPacked = true
    local isStarted = loadRemainder(station, part, function(remainder)
        station.fcsIsBeingPacked = nil
        if remainder ~= nil and isLive(station) then
            replaceStation(station, remainder, price)
        elseif remainder ~= nil then
            remainder:delete()
        end
    end)
    if not isStarted then
        station.fcsIsBeingPacked = nil
    end
end

local function setIsBeingPacked(order, isBeingPacked)
    order.station.fcsIsBeingPacked = isBeingPacked
    if order.dispensers ~= nil then
        order.dispensers.fcsIsBeingPacked = isBeingPacked
    end
end

local function getIsPacked(order)
    local station, pallet = order.station, order.pallet
    if order.hasFailed or not isLive(station) or not isLive(pallet) then
        return false
    end
    local farmId = station:getOwnerFarmId()
    if order.part ~= nil then
        return pallet:getOwnerFarmId() == farmId and order.remainder ~= nil and order.remainder:getOwnerFarmId() == farmId
    end
    -- The dispensers on the platform are still the ones that the pallet has on it.
    return pallet:getOwnerFarmId() == farmId and PlaceableFluidChangeStation.getCanBePacked(station)
        and PlaceableFluidChangeStation.getDispensersToPack(station) == order.dispensers
end

local function finishPacking(order)
    local station, pallet, dispensers = order.station, order.pallet, order.dispensers
    setIsBeingPacked(order, nil)
    local isPacked = getIsPacked(order)
    if not isPacked then
        for _, object in pairs({order.remainder, pallet}) do
            if isLive(object) then
                object:delete()
            end
        end
    elseif order.part ~= nil then
        local price = station:getPrice()
        pallet.price, pallet.age = getPartPrice(station, order.part), station.age
        replaceStation(station, order.remainder, price - pallet.price)
    else
        -- Packing it up does not make it any newer, and the pallet is worth what is on it.
        pallet.price, pallet.age = station:getPrice(), station.age
        if dispensers ~= nil then
            local price = pallet.price + dispensers:getPrice()
            if price > 0 then
                pallet.age = math.floor((pallet.price * station.age + dispensers:getPrice() * dispensers.age) / price + 0.5)
            end
            pallet.price = price
            removeStation(dispensers)
        end
        removeStation(station)
    end
    if order.onFinished ~= nil then
        order.onFinished(isPacked)
    end
end

local function onPartLoaded(order)
    order.numLoading = order.numLoading - 1
    if order.numLoading == 0 then
        finishPacking(order)
    end
end

function StationInventory:onPalletLoaded(vehicles, loadingState, order)
    order.pallet = vehicles ~= nil and vehicles[1] or nil
    if loadingState ~= VehicleLoadingState.OK then
        order.hasFailed = true
    end
    onPartLoaded(order)
end

--- Swaps the station for its pallet, or nothing happens. It comes to the shop, or where findPlace(size)
--- says: {x, y, z, yaw}, or nil. onFinished(isPacked) is called later, and only if this returns true.
--- With part (station.fcsPart) only that is packed. Without, a row on the platform is packed as well.
function StationInventory.packStationServer(station, findPlace, onFinished, part)
    local order = {station = station, part = part, onFinished = onFinished}
    local filename, designs = station.fcsPallet, {design = station.fcsPalletOption}
    if part ~= nil then
        filename, designs = part.pallet, {design = part.option}
    else
        order.dispensers = PlaceableFluidChangeStation.getDispensersToPack(station)
        if order.dispensers ~= nil then
            designs[DISPENSERS_DESIGN] = order.dispensers.fcsPalletOption
        elseif station.fcsPart ~= nil then
            designs[DISPENSERS_DESIGN] = station.fcsPart.option
        end
    end
    local storeItem = g_storeManager:getItemByXMLFilename(filename)
    if storeItem == nil then
        Logging.error("StationInventory: pallet '%s' not found", tostring(filename))
        return false
    end
    local configurations = {}
    for name, saveId in pairs(designs) do
        configurations[name] = ConfigurationUtil.getConfigIdBySaveId(storeItem.xmlFilename, name, saveId)
    end
    local data = VehicleLoadingData.new()
    data:setStoreItem(storeItem)
    data:setConfigurations(configurations)
    data:setPropertyState(VehiclePropertyState.OWNED)
    data:setOwnerFarmId(station:getOwnerFarmId())
    if findPlace ~= nil then
        local place = findPlace(StoreItemUtil.getSizeValues(storeItem.xmlFilename, "vehicle", 0, configurations))
        if place == nil then
            return false
        end
        data:setPosition(place.x, place.y, place.z)
        data:setRotation(0, place.yaw, 0)
        data:setIgnoreShopOffset(true)
    elseif not data:setLoadingPlace(g_currentMission.storeSpawnPlaces, {}) then
        g_currentMission:addIngameNotification(FSBaseMission.INGAME_NOTIFICATION_INFO, g_i18n:getText("fcs_pallet_shopFull"))
        return false
    end
    setIsBeingPacked(order, true)
    order.numLoading = 1
    if part ~= nil then
        order.numLoading = 2
        local isStarted = loadRemainder(station, part, function(remainder)
            order.remainder = remainder
            onPartLoaded(order)
        end)
        if not isStarted then
            setIsBeingPacked(order, nil)
            return false
        end
    end
    data:load(StationInventory.onPalletLoaded, StationInventory, order)
    return true
end

-- ----------------------------------------------------------
--  ADS
-- ----------------------------------------------------------
function StationInventory.installHooks()
    local inventory = getAds("ADS_Inventory")
    if hooksInstalled or inventory == nil or inventory.classifyVehicle == nil or inventory.collectItems == nil
        or inventory.getSellQuote == nil or inventory.sellItemServer == nil or inventory.resetToolToStoreServer == nil
        or inventory.getItemIcon == nil or inventory.canTeleport == nil or inventory.canSell == nil then
        return
    end
    hooksInstalled = true

    local origClassify = inventory.classifyVehicle
    inventory.classifyVehicle = function(object)
        if object ~= nil and object.fcsPallet ~= nil then
            return inventory.CATEGORY.TOOLS
        end
        if isLive(object) then
            if isPallet(object) and object.propertyState == VehiclePropertyState.OWNED or getStation(object) ~= nil then
                return inventory.CATEGORY.TOOLS
            end
        end
        return origClassify(object)
    end

    local origCanTeleport = inventory.canTeleport
    inventory.canTeleport = function(object, ...)
        local station, part = getStationOrNil(object)
        if station ~= nil and getPackingObstacle(station, object, part) ~= nil then
            return false
        end
        return origCanTeleport(object, ...)
    end
    local origCanSell = inventory.canSell
    inventory.canSell = function(object, ...)
        local station, part = getStationOrNil(object)
        if station ~= nil and getSaleObstacle(station, object, part) ~= nil then
            return false
        end
        return origCanSell(object, ...)
    end

    -- The vehicle itself has no price.
    local origQuote = inventory.getSellQuote
    inventory.getSellQuote = function(object, ...)
        local station, part = getStationOrNil(object)
        return origQuote(part ~= nil and getPartForQuote(station, part) or station or object, ...)
    end

    local origIcon = inventory.getItemIcon
    inventory.getItemIcon = function(object)
        if object ~= nil and (isPallet(object) or getStation(object) ~= nil) then
            return g_modManager:getModByName(ADS_MOD).modDir .. ICON
        end
        return origIcon(object)
    end

    local origCollect = inventory.collectItems
    inventory.collectItems = function(...)
        local items = origCollect(...)
        local ads = getAds("g_i18n")
        for _, entry in ipairs(items.tools) do
            local station, part = getStationOrNil(entry.object)
            if entry.object ~= nil and (station ~= nil or isPallet(entry.object)) then
                -- from ADS 0.13.6.0 the list doesn't ask getItemIcon any more
                entry.iconFilename, entry.iconTile = inventory.getItemIcon(entry.object), nil
            end
            if station ~= nil then
                local storeItem = g_storeManager:getItemByXMLFilename(part ~= nil and part.placeable or station.configFileName)
                entry.name = part ~= nil and storeItem ~= nil and storeItem.name or station:getName()
                entry.imageFilename = storeItem ~= nil and storeItem.imageFilename or entry.imageFilename
                entry.functionText = storeItem ~= nil and storeItem.functions ~= nil and table.concat(storeItem.functions, " ") or ""
                local saleObstacle, packingObstacle = getSaleObstacle(station, entry.object, part), getPackingObstacle(station, entry.object, part)
                -- from ADS 0.13.6.0 the list doesn't ask canSell any more
                entry.canSell = entry.canSell and saleObstacle == nil
                entry.canTeleport = entry.canTeleport and packingObstacle == nil
                if packingObstacle ~= nil and packingObstacle ~= saleObstacle then
                    entry.functionText = packingObstacle .. " " .. entry.functionText
                end
                if saleObstacle ~= nil then
                    entry.functionText = saleObstacle .. " " .. entry.functionText
                end
            end
            if station ~= nil or entry.object ~= nil and isPallet(entry.object) then
                entry.purposeText = ads:getText("ads_inv_purpose_fluids")
            end
        end
        return items
    end

    local origReset = inventory.resetToolToStoreServer
    inventory.resetToolToStoreServer = function(object, farmId)
        local station, part = getStationOrNil(g_server ~= nil and object or nil)
        if station == nil then
            return origReset(object, farmId)
        end
        return inventory.canTeleport(object, farmId) and StationInventory.packStationServer(station, nil, nil, part)
    end

    -- ADS checks the rights, pays and then deletes the object: the station instead of its dispenser.
    local origSell = inventory.sellItemServer
    inventory.sellItemServer = function(object, ...)
        local station, part = getStationOrNil(g_server ~= nil and object or nil)
        if station == nil then
            return origSell(object, ...)
        end
        if getSaleObstacle(station, object, part) ~= nil then
            return false
        end
        local ownDelete = rawget(object, "delete")
        object.delete = function(vehicle)
            vehicle.delete = ownDelete
            if part ~= nil then
                removeSoldPart(station, part)
            else
                removeStation(station)
            end
        end
        local isSold, offer = origSell(object, ...)
        object.delete = ownDelete
        return isSold, offer        -- offer: from ADS 0.13.6.0, the price the player confirms
    end
end
