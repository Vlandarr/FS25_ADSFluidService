-- ==========================================================
--  FluidChangeStationSump
--  Makes the fluid change station's sump unit work with Advanced Damage System (ADS):
--
--  * Registers oilCatchArea with ADS as a stream receiver, so oil or coolant
--    drained from a vehicle parked over the pan fills this fill unit
--    (same call ADS's own drain pan and drain cart use).
--  * Lets the ADS oil gun hanging on this unit pump the sump into an aimed,
--    purchased ADS waste drum, like the ADS oil drain cart.
--  * Is wired into the building like ADS's wall heaters: no plug, and the farm
--    pays for the pump on its ADS electricity bill (ADS 0.13.6.0 or newer, while
--    the setting "Equipment needs power" is on). Older versions have no bill.
--
--  ADS keeps the drain-cart checks in local functions, so the sump presents
--  itself as a parked drain cart: it gets an idle drain-cart spec table, and
--  three ADS functions are wrapped so the cart-only actions (fold/insert,
--  custom gun dock) are skipped for the sump and the normal hand tool holder
--  action takes and returns the gun.
--  Written against ADS 0.13.0.0, electricity against 0.13.6.0. Re-check after ADS updates.
-- ==========================================================

FluidChangeStationSump = {}

local ADS_MOD = "FS25_AdvancedDamageSystem"
local SPEC = "spec_" .. g_currentModName .. ".fluidChangeStationSump"
local ADS_CART_SPEC = "spec_" .. ADS_MOD .. ".adsOilDrainCart"
local WASTE_FILL_UNIT = 1

local hooksInstalled = false

-- The hand tool holder only resolves paths inside this mod, so
-- fluidChangeStationSump.xml names a placeholder file (ADS_OIL_GUN_TOKEN) and the
-- placeholder is swapped for the ADS oil gun's real path here. This must be
-- hooked when the script is sourced, because the holder loads before onLoad.
local OIL_GUN_TOKEN = "ADS_OIL_GUN_TOKEN"
local OIL_GUN_PATH = "objects/oilDispenser/oilGun.xml"

local function resolveOilGun(value)
    if type(value) == "string" and string.find(value, OIL_GUN_TOKEN, 1, true) ~= nil then
        local adsMod = g_modManager ~= nil and g_modManager:getModByName(ADS_MOD) or nil
        if adsMod ~= nil and adsMod.modDir ~= nil then
            return adsMod.modDir .. OIL_GUN_PATH
        end
        Logging.error("FluidChangeStationSump: %s is not loaded, the oil gun cannot be spawned", ADS_MOD)
    end
    return value
end

if HandToolLoadingData ~= nil and HandToolLoadingData.setFilename ~= nil then
    local origSetFilename = HandToolLoadingData.setFilename
    HandToolLoadingData.setFilename = function(self, filename, ...)
        return origSetFilename(self, resolveOilGun(filename), ...)
    end
else
    Logging.warning("FluidChangeStationSump: HandToolLoadingData.setFilename not found, oil gun path remap skipped")
end

--- ADS globals live in the ADS mod environment.
local function getAds(name)
    local env = _G[ADS_MOD]
    if type(env) == "table" and env[name] ~= nil then
        return env[name]
    end
    return _G[name]
end

function FluidChangeStationSump.isSump(vehicle)
    return vehicle ~= nil and type(vehicle) == "table" and vehicle[SPEC] ~= nil
end
local isSump = FluidChangeStationSump.isSump

local function getHolderVehicle(handTool)
    local tethered = handTool ~= nil and handTool.spec_tethered or nil
    local holder = tethered ~= nil and tethered.attachedHolder or nil
    return holder ~= nil and holder.parent or nil
end

--- ADS counts a tool's consumption only while its appliance is plugged into an
--- outlet. The sump gets a fixed supply of its own farm (spec.supply) for as long
--- as its pump runs. ADS calls toolChanged when a pump starts, goes on or stops,
--- and works out the load, the tariff and the bill itself.
local function installElectricity()
    local electricity, mains, outlets = getAds("ADS_Electricity"), getAds("ADS_MainsCord"), getAds("ADS_PowerOutlet")
    if electricity == nil or electricity.toolChanged == nil or electricity.connect == nil or electricity.disconnect == nil
        or mains == nil or mains.getToolLoadKW == nil or mains.isPowerRequired == nil
        or outlets == nil or outlets.getLoadKW == nil then
        return
    end
    local origToolChanged = electricity.toolChanged
    electricity.toolChanged = function(tool, ...)
        local sump = getHolderVehicle(tool)
        if not isSump(sump) or not sump.isServer then
            return origToolChanged(tool, ...)
        end
        local spec = sump[SPEC]
        if not spec.isMetered and mains.isPowerRequired() and mains.getToolLoadKW(sump) > 0 then
            spec.isMetered = electricity.connect(sump, spec.supply) == true
        end
        origToolChanged(tool, ...)
        if spec.isMetered and mains.getToolLoadKW(sump) <= 0 then
            FluidChangeStationSump.disconnectSupply(sump)
        end
    end

    -- The kW shown on the wall meter and in the ADS menu.
    local origLoad = outlets.getLoadKW
    outlets.getLoadKW = function(outlet, ...)
        if outlet ~= nil and outlet.fcsSump ~= nil then
            return (mains.getToolLoadKW(outlet.fcsSump))
        end
        return origLoad(outlet, ...)
    end
end

function FluidChangeStationSump.disconnectSupply(sump)
    local spec = sump[SPEC]
    if spec ~= nil and spec.isMetered then
        spec.isMetered = false
        getAds("ADS_Electricity").disconnect(sump)      -- counts what was used up to now
    end
end

local function installHooks()
    if hooksInstalled then return true end
    local drainCart, pushCart = getAds("ADS_OilDrainCart"), getAds("ADS_PushCart")
    if drainCart == nil or pushCart == nil then return false end
    hooksInstalled = true

    -- The oil gun asks for its "carrier" to decide that it pumps waste out of
    -- it (instead of pouring fresh oil). Answer for guns hanging on a sump.
    local origCarrier = pushCart.getGunCarrier
    pushCart.getGunCarrier = function(handTool)
        local vehicle = getHolderVehicle(handTool)
        if isSump(vehicle) then
            return vehicle, vehicle[SPEC].hoseStart, nil, nil
        end
        return origCarrier(handTool)
    end

    -- The drain cart blocks the vanilla holder action and uses its own dock
    -- action. The sump keeps the vanilla take / return action.
    local origBlocks = drainCart.blocksHolderAction
    drainCart.blocksHolderAction = function(activatable)
        local holder = activatable ~= nil and activatable.handToolHolder or nil
        if holder ~= nil and isSump(holder.parent) then
            return false
        end
        return origBlocks(activatable)
    end

    -- No cart-specific look actions (fold handle, insert under tractor) on the sump.
    local origLook = drainCart.getLookAction
    drainCart.getLookAction = function(player)
        local cart, moveKey, gunKey = origLook(player)
        if isSump(cart) then
            return nil
        end
        return cart, moveKey, gunKey
    end

    installElectricity()
    return true
end

function FluidChangeStationSump.prerequisitesPresent(specializations)
    return SpecializationUtil.hasSpecialization(FillUnit, specializations)
end

function FluidChangeStationSump.initSpecialization()
    local schema = Vehicle.xmlSchema
    schema:setXMLSpecializationType("FluidChangeStationSump")
    schema:register(XMLValueType.NODE_INDEX, "vehicle.fluidChangeStationSump#hoseStart", "Start node of the ADS oil gun hose")
    schema:setXMLSpecializationType()
end

function FluidChangeStationSump.registerEventListeners(vehicleType)
    SpecializationUtil.registerEventListener(vehicleType, "onLoad", FluidChangeStationSump)
    SpecializationUtil.registerEventListener(vehicleType, "onLoadFinished", FluidChangeStationSump)
    SpecializationUtil.registerEventListener(vehicleType, "onRegistered", FluidChangeStationSump)
    SpecializationUtil.registerEventListener(vehicleType, "onChangedFillType", FluidChangeStationSump)
    SpecializationUtil.registerEventListener(vehicleType, "onDelete", FluidChangeStationSump)
end

--- Autoload mods (Universal Autoload) treat a vehicle as cargo when its
--- specializationsByName lists "pallet". The sump and dispensers use the pallet
--- base type but are fixtures, so this vehicle gets its own copy of the list
--- without that entry. The original table is shared by every vehicle of the type
--- and stays as it is; the pallet specialization itself keeps working.
function FluidChangeStationSump.hideFromAutoload(vehicle)
    if vehicle.specializationsByName == nil then return end
    local specializationsByName = {}
    for name, specialization in pairs(vehicle.specializationsByName) do
        if name ~= "pallet" then
            specializationsByName[name] = specialization
        end
    end
    vehicle.specializationsByName = specializationsByName
end

function FluidChangeStationSump:onLoad(savegame)
    StationInventory.installHooks()
    local spec = self[SPEC]
    FluidChangeStationSump.hideFromAutoload(self)

    -- ADS's drain cart checks call cart:getIsControlled(), which only drivable
    -- vehicles have. The sump is a pallet and is never driven.
    if self.getIsControlled == nil then
        self.getIsControlled = function()
            return false
        end
    end
    local function node(name)
        return I3DUtil.indexToObject(self.components, name, self.i3dMappings)
    end
    spec.catchArea = node("oilCatchArea")
    spec.surface = node("fluidSurface")
    spec.hoseStart = self.xmlFile:getValue("vehicle.fluidChangeStationSump#hoseStart", nil, self.components, self.i3dMappings)
        or node("hoseStart")

    -- What ADS wants to know of an outlet: that it is neither mobile nor a generator, and who pays.
    spec.supply = {
        fcsSump = self,
        adsPowerOutlet = {},
        getOwnerFarmId = function()
            return self:getOwnerFarmId()
        end
    }

    if not installHooks() then
        Logging.xmlWarning(self.xmlFile, "FluidChangeStationSump: Advanced Damage System not found, pan will not collect fluids")
        return
    end

    -- Present the sump to ADS as a parked, idle drain cart (phase 0 = IDLE),
    -- so ADS's waste pump accepts it as the gun's source.
    if self[ADS_CART_SPEC] == nil then
        self[ADS_CART_SPEC] = {phase = 0, lowered = false, isFluidChangeStationSump = true}
    end
end

-- The sump is a fixture of the station: never pushed, towed or knocked over.
-- Same lock as the dispensers (the i3d component is kinematic too).
function FluidChangeStationSump:onLoadFinished(savegame)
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

function FluidChangeStationSump:onRegistered()
    local spec = self[SPEC]
    local drainCart = getAds("ADS_OilDrainCart")
    if drainCart ~= nil and spec.catchArea ~= nil then
        -- no spout: ADS treats the catch area as a rectangle (local +-1 in X and Z)
        drainCart.registerStreamReceiver(self, spec.catchArea, nil, spec.surface)
    end
end

function FluidChangeStationSump:onChangedFillType(fillUnitIndex, fillType)
    local drainCart = getAds("ADS_OilDrainCart")
    if drainCart ~= nil and fillUnitIndex == WASTE_FILL_UNIT then
        drainCart.onChangedFillType(self, fillUnitIndex, fillType)
    end
end

function FluidChangeStationSump:onDelete()
    FluidChangeStationSump.disconnectSupply(self)
    local drainCart = getAds("ADS_OilDrainCart")
    if drainCart ~= nil then
        drainCart.unregisterStreamReceiver(self)
    end
end
