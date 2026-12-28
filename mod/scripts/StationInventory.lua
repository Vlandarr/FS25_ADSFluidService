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
--  * A drum in the dispenser belongs to the farm. It stays where the dispenser was.
--  * A pan with waste in it can't be packed, a platform with dispensers on it
--    neither packed nor sold. The entry says so.
--
--  XML (placeable): placeable.stationDelivery
--    #pallet         pallet XML the station can be packed in. Only then it is listed.
--    #palletOption   saveId of the pallet's design option
--    .extraPallet(?)#filename, #option
--                    further pallets it is packed on (the Fluid Service Station: platform
--                    and dispensers). All of them come, or it stays where it is.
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

--- Station this vehicle stands for in the list. None while it is being packed.
local function getStation(vehicle)
    if not isLive(vehicle) or not (FluidChangeStationDispenser.isStation(vehicle) or FluidChangeStationSump.isSump(vehicle)) then
        return nil
    end
    local station = PlaceableFluidChangeStation.getStationOfVehicle(vehicle)
    if station ~= nil and station.fcsPallet ~= nil and not station.fcsIsBeingPacked then
        return station
    end
    return nil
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
local function getObstacle(station, vehicle)
    local canBeSold, text = station:canBeSold()
    if not canBeSold then
        return text or "", false
    end
    -- ADS looks at the listed vehicle only, a player may hold the gun of another one.
    for _, other in ipairs(PlaceableFluidChangeStation.getVehicles(station)) do
        if other ~= vehicle and hasGunOut(other) then
            return g_i18n:getText("fcs_pallet_gunOut"), false
        end
    end
    if FluidChangeStationSump.isSump(vehicle) and (vehicle:getFillUnitFillLevel(1) or 0) > MAX_WASTE then
        return g_i18n:getText("fcs_pallet_notEmpty"), true
    end
    return nil
end

-- ----------------------------------------------------------
--  Server
-- ----------------------------------------------------------
local function removeStation(station)
    local barrels = getAds("ADS_OilBarrels")
    PlaceableFluidChangeStation.releaseVehicles(station, function(vehicle)
        if barrels == nil or barrels.hasTrolleyDrum == nil or barrels.leaveDrumAndDeleteServer == nil
            or not barrels.hasTrolleyDrum(vehicle) then
            return false
        end
        barrels.leaveDrumAndDeleteServer(vehicle)
        return true
    end)
    station:onSell()
    station:delete()
end

local function finishPacking(order)
    local station = order.station
    station.fcsIsBeingPacked = nil
    local isComplete = not order.hasFailed and isLive(station)
    local farmId = isComplete and station:getOwnerFarmId() or nil
    for _, item in ipairs(order.items) do
        isComplete = isComplete and isLive(item.pallet) and item.pallet:getOwnerFarmId() == farmId
    end
    if not isComplete then
        for _, item in ipairs(order.items) do
            if isLive(item.pallet) then
                item.pallet:delete()
            end
        end
        return
    end
    -- Packing it up does not make it any newer. All pallets together are worth what the station cost.
    local price = station:getPrice()
    for i = #order.items, 1, -1 do
        local pallet = order.items[i].pallet
        pallet.price = i == 1 and price or math.min(pallet:getPrice(), price)
        pallet.age = station.age
        price = price - pallet.price
    end
    removeStation(station)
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

--- Either every pallet of the station finds a place at the shop, or nothing happens.
local function packStationServer(station)
    local order = {station = station, items = {{filename = station.fcsPallet, option = station.fcsPalletOption}}}
    for _, extra in ipairs(station.fcsExtraPallets or {}) do
        table.insert(order.items, {filename = extra.filename, option = extra.option})
    end
    local usedPlaces = {}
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
        if not data:setLoadingPlace(g_currentMission.storeSpawnPlaces, usedPlaces) then
            g_currentMission:addIngameNotification(FSBaseMission.INGAME_NOTIFICATION_INFO, g_i18n:getText("fcs_pallet_shopFull"))
            return false
        end
        item.data = data
    end
    station.fcsIsBeingPacked = true
    order.numLoading = #order.items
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
        local station = object ~= nil and getStation(object) or nil
        if station ~= nil and getObstacle(station, object) ~= nil then
            return false
        end
        return origCanTeleport(object, ...)
    end
    local origCanSell = inventory.canSell
    inventory.canSell = function(object, ...)
        local station = object ~= nil and getStation(object) or nil
        if station ~= nil then
            local text, isOnlyForPacking = getObstacle(station, object)
            if text ~= nil and not isOnlyForPacking then
                return false
            end
        end
        return origCanSell(object, ...)
    end

    -- The vehicle itself has no price.
    local origQuote = inventory.getSellQuote
    inventory.getSellQuote = function(object, ...)
        return origQuote(object ~= nil and getStation(object) or object, ...)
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
            local station = entry.object ~= nil and getStation(entry.object) or nil
            if entry.object ~= nil and (station ~= nil or isPallet(entry.object)) then
                -- from ADS 0.13.6.0 the list doesn't ask getItemIcon any more
                entry.iconFilename, entry.iconTile = inventory.getItemIcon(entry.object), nil
            end
            if station ~= nil then
                local storeItem = g_storeManager:getItemByXMLFilename(station.configFileName)
                entry.name = station:getName()
                entry.imageFilename = storeItem ~= nil and storeItem.imageFilename or entry.imageFilename
                entry.functionText = storeItem ~= nil and storeItem.functions ~= nil and table.concat(storeItem.functions, " ") or ""
                local obstacle, isOnlyForPacking = getObstacle(station, entry.object)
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
        local station = g_server ~= nil and object ~= nil and getStation(object) or nil
        if station == nil then
            return origReset(object, farmId)
        end
        return inventory.canTeleport(object, farmId) and packStationServer(station)
    end

    -- ADS checks the rights, pays and then deletes the object: the station instead of its dispenser.
    local origSell = inventory.sellItemServer
    inventory.sellItemServer = function(object, ...)
        local station = g_server ~= nil and object ~= nil and getStation(object) or nil
        if station == nil then
            return origSell(object, ...)
        end
        local obstacle, isOnlyForPacking = getObstacle(station, object)
        if obstacle ~= nil and not isOnlyForPacking then
            return false
        end
        local ownDelete = rawget(object, "delete")
        object.delete = function(vehicle)
            vehicle.delete = ownDelete
            removeStation(station)
        end
        local isSold, offer = origSell(object, ...)
        object.delete = ownDelete
        return isSold, offer        -- offer: from ADS 0.13.6.0, the price the player confirms
    end
end
