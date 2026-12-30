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
--  * A pan with waste in it can't be packed, a platform with dispensers on it
--    neither packed nor sold. The entry says so.
--
--  XML (placeable): placeable.stationDelivery
--    #pallet         pallet XML the station can be packed in. Only then it is listed.
--    #palletOption   saveId of the pallet's design option
--    .extraPallet(?)#filename, #option
--                    further pallets it is packed on (the Fluid Service Station: platform
--                    and dispensers). All of them come, or it stays where it is.
--    .extraPallet(?)#remainder, #placeable
--                    this part comes off alone too: placeable XML of what is left, and
--                    the one that has the part's name, image and price
--    #config         or: placeable configuration whose chosen saveId is that option
-- ==========================================================

StationInventory = {}

local ADS_MOD = "FS25_AdvancedDamageSystem"
local PALLET_SPEC = "spec_" .. g_currentModName .. ".stationDelivery"
local ICON = "images/icons/inventory/oilDispenserTrolley.dds"

local MAX_WASTE = 1     -- liters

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
        fcsPallet = part.filename,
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

--- Why the station can't be packed or sold right now: text, and whether that is only true for packing.
local function getObstacle(station, vehicle, part)
    local canBeSold, text = station:canBeSold()
    if not canBeSold then
        return text or "", false
    end
    -- ADS looks at the listed vehicle only, a player may hold the gun of another one.
    for _, other in ipairs(PlaceableFluidChangeStation.getVehicles(station, part)) do
        if other ~= vehicle and hasGunOut(other) then
            return g_i18n:getText("fcs_pallet_gunOut"), false
        end
    end
    if FluidChangeStationSump.isSump(vehicle) and (vehicle:getFillUnitFillLevel(1) or 0) > MAX_WASTE then
        return g_i18n:getText("fcs_pallet_notEmpty"), true
    end
    return nil
end

--- Why the station can't be packed right now, without ADS's own checks of the listed vehicle.
function StationInventory.getPackingObstacle(station, vehicle, part)
    return (getObstacle(station, vehicle, part)) or (hasGunOut(vehicle) and g_i18n:getText("fcs_pallet_gunOut") or nil)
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
    station.price, station.fcsPart, station.fcsExtraPallets = price, nil, {}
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

local function finishPacking(order)
    local station = order.station
    station.fcsIsBeingPacked = nil
    local isComplete = not order.hasFailed and isLive(station)
    local farmId = isComplete and station:getOwnerFarmId() or nil
    for _, item in ipairs(order.items) do
        isComplete = isComplete and isLive(item.pallet) and item.pallet:getOwnerFarmId() == farmId
    end
    if order.part ~= nil then
        isComplete = isComplete and order.remainder ~= nil and order.remainder:getOwnerFarmId() == farmId
    end
    if not isComplete then
        if order.remainder ~= nil then
            order.remainder:delete()
        end
        for _, item in ipairs(order.items) do
            if isLive(item.pallet) then
                item.pallet:delete()
            end
        end
        if order.onFinished ~= nil then
            order.onFinished(false)
        end
        return
    end
    -- Packing it up does not make it any newer. All pallets together are worth what the station cost.
    local price = station:getPrice()
    if order.part ~= nil then
        local pallet, partPrice = order.items[1].pallet, getPartPrice(station, order.part)
        pallet.price, pallet.age = partPrice, station.age
        replaceStation(station, order.remainder, price - partPrice)
        if order.onFinished ~= nil then
            order.onFinished(true)
        end
        return
    end
    for i = #order.items, 1, -1 do
        local pallet = order.items[i].pallet
        pallet.price = i == 1 and price or math.min(pallet:getPrice(), price)
        pallet.age = station.age
        price = price - pallet.price
    end
    removeStation(station)
    if order.onFinished ~= nil then
        order.onFinished(true)
    end
end

function StationInventory:onPalletLoaded(vehicles, loadingState, args)
    local order = args.order
    args.item.pallet = vehicles ~= nil and vehicles[1] or nil
    if loadingState ~= VehicleLoadingState.OK then
        order.hasFailed = true
    end
    order.numLoading = order.numLoading - 1
    if order.numLoading == 0 then
        finishPacking(order)
    end
end

--- Either every pallet of the station finds a place, or nothing happens. They come to the shop, or
--- where findPlaces(sizes) says: a list of {x, y, z, yaw}, or nil. onFinished(isPacked) is
--- called later, and only if this returns true. With part (station.fcsPart) only that is packed.
function StationInventory.packStationServer(station, findPlaces, onFinished, part)
    local order = {station = station, part = part, onFinished = onFinished, items = {}}
    if part == nil then
        table.insert(order.items, {filename = station.fcsPallet, option = station.fcsPalletOption})
    end
    for _, extra in ipairs(station.fcsExtraPallets or {}) do
        if part == nil or extra == part then
            table.insert(order.items, {filename = extra.filename, option = extra.option})
        end
    end
    local usedPlaces, sizes = {}, {}
    for _, item in ipairs(order.items) do
        local storeItem = g_storeManager:getItemByXMLFilename(item.filename)
        if storeItem == nil then
            Logging.error("StationInventory: pallet '%s' not found", tostring(item.filename))
            return false
        end
        local configurations = {}
        if item.option ~= nil then
            configurations.design = ConfigurationUtil.getConfigIdBySaveId(storeItem.xmlFilename, "design", item.option)
        end
        local data = VehicleLoadingData.new()
        data:setStoreItem(storeItem)
        data:setConfigurations(configurations)
        data:setPropertyState(VehiclePropertyState.OWNED)
        data:setOwnerFarmId(station:getOwnerFarmId())
        if findPlaces ~= nil then
            table.insert(sizes, StoreItemUtil.getSizeValues(storeItem.xmlFilename, "vehicle", 0, configurations))
        elseif not data:setLoadingPlace(g_currentMission.storeSpawnPlaces, usedPlaces) then
            g_currentMission:addIngameNotification(FSBaseMission.INGAME_NOTIFICATION_INFO, g_i18n:getText("fcs_pallet_shopFull"))
            return false
        end
        item.data = data
    end
    if findPlaces ~= nil then
        local places = findPlaces(sizes)
        if places == nil then
            return false
        end
        for i, item in ipairs(order.items) do
            local place = places[i]
            item.data:setPosition(place.x, place.y, place.z)
            item.data:setRotation(0, place.yaw, 0)
            item.data:setIgnoreShopOffset(true)
        end
    end
    station.fcsIsBeingPacked = true
    order.numLoading = #order.items
    if part ~= nil then
        order.numLoading = order.numLoading + 1
        local isStarted = loadRemainder(station, part, function(remainder)
            order.remainder = remainder
            order.numLoading = order.numLoading - 1
            if order.numLoading == 0 then
                finishPacking(order)
            end
        end)
        if not isStarted then
            station.fcsIsBeingPacked = nil
            return false
        end
    end
    for _, item in ipairs(order.items) do
        item.data:load(StationInventory.onPalletLoaded, StationInventory, {order = order, item = item})
    end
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
        if station ~= nil and getObstacle(station, object, part) ~= nil then
            return false
        end
        return origCanTeleport(object, ...)
    end
    local origCanSell = inventory.canSell
    inventory.canSell = function(object, ...)
        local station, part = getStationOrNil(object)
        if station ~= nil then
            local text, isOnlyForPacking = getObstacle(station, object, part)
            if text ~= nil and not isOnlyForPacking then
                return false
            end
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
                local obstacle, isOnlyForPacking = getObstacle(station, entry.object, part)
                if obstacle ~= nil then
                    -- from ADS 0.13.6.0 the list doesn't ask canSell any more
                    entry.canTeleport, entry.canSell = false, entry.canSell and isOnlyForPacking
                    entry.functionText = obstacle .. " " .. entry.functionText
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
        local obstacle, isOnlyForPacking = getObstacle(station, object, part)
        if obstacle ~= nil and not isOnlyForPacking then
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
