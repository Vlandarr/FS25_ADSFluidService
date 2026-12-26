-- ==========================================================
--  PitFloorCut
--  Lets a Fluid Drain Pit stand inside a building, sunk into its floor.
--
--  A building's floor is part of one big mesh, so it cannot be removed.
--  Instead the building's own meshes get a copy of the game's buildingShader
--  (shaders/pitCutBuildingShader.xml) that leaves out the pixels inside the
--  pit's outline. The floor keeps its collision; the grate is level with it.
--
--  XML: placeable.indoorPit
--    #halfSize   half length (x) and half width (z) of the apron
--    #apronTop   height of the apron's surface above the station root
--
--  * A pit counts as indoors when the whole apron lies in one indoor area of a
--    building with a flat floor and at least one mesh drawn with buildingShader.
--    Everywhere else it is placed like before.
--  * Indoors: walls and other things in the way still block it, the building's
--    own floor and triggers do not. The apron is set level with the floor, and
--    the ground under the pan is lowered although the building blocks the area.
--    The construction menu's free mode never touches the ground, so there the
--    pit lowers it itself once it is placed.
--  * Whether a pit is indoors is saved and sent to clients. Each client cuts the
--    floor itself.
-- ==========================================================

PitFloorCut = {}

local MOD_DIR = g_currentModDirectory
local SPEC = "spec_" .. g_currentModName .. ".pitFloorCut"
local MATERIAL_FILE = "shaders/pitCutMaterials.i3d"

local APRON_ABOVE_FLOOR = 0.006     -- floor collisions sit a few mm below the visible floor
local PREVIEW_ABOVE_FLOOR = 0.03    -- while placing, the floor is not cut yet
local CUT_INSET = 0.01              -- apron overlaps the edge of the cut
local CUT_BELOW, CUT_ABOVE = 0.5, 0.06   -- together twice HALF_HEIGHT in make_pit_cut_shader.py
local GROUND_BELOW_FLOOR = 0.01
local MAX_FLOOR_HEIGHT = 1.5        -- floor above the building's root
local MAX_FLOOR_STEP = 0.03
local WALL_CHECK_BOTTOM, WALL_CHECK_TOP = 0.15, 1.95
local MAX_GROUND_ABOVE_PAN = 0.1   -- higher ground is lowered after placing
local HOST_SEARCH_TIME = 60000      -- ms, buildings may load after the pit

-- buildingShader variation of the building -> child of pitCutMaterials.i3d
local MATERIAL_INDEX = {[""] = 0, colorScale = 1, customParallax = 2, colorScale_customParallax = 3}
local SHADER_PARAMETERS = {
    "dirtMossSmoothness", "dirtMossMix", "dirtMossTint", "placeableColorScale", "snowScale", "wetnessScale",
    "porosityBySmoothness", "checkUV1WetnessSnow", "colorScale0", "colorScale1", "colorScale2", "colorScale3",
    "colorScale4", "colorScale5", "colorScale6", "colorScale7"
}

local cutShapes = {}                -- building shape with a cut material -> pit, or false
local materialRoot, materialRequestId = nil, nil

-- ----------------------------------------------------------
--  Building the pit stands in
-- ----------------------------------------------------------
local function getApronPoints(spec, x, z, rotY)
    local dirX, dirZ = MathUtil.getDirectionFromYRotation(rotY)
    local points = {{x, z}}
    for _, s in ipairs({{-1, -1}, {1, -1}, {-1, 1}, {1, 1}}) do
        local sx, sz = s[1] * spec.halfX, s[2] * spec.halfZ
        table.insert(points, {x + dirZ * sx + dirX * sz, z - dirX * sx + dirZ * sz})
    end
    return points
end

local function getIsInArea(area, x, z)
    local x0, _, z0 = getWorldTranslation(area.start)
    local x1, _, z1 = getWorldTranslation(area.width)
    local x2, _, z2 = getWorldTranslation(area.height)
    local ax, az, bx, bz = x1 - x0, z1 - z0, x2 - x0, z2 - z0
    local det = ax * bz - az * bx
    if math.abs(det) < 0.0001 then
        return false
    end
    local px, pz = x - x0, z - z0
    local u, v = (px * bz - pz * bx) / det, (ax * pz - az * px) / det
    return u >= 0 and u <= 1 and v >= 0 and v <= 1
end

local function getHasIndoorAreaFor(placeable, points)
    local indoor = placeable.spec_indoorAreas
    for _, area in ipairs(indoor ~= nil and indoor.areas or {}) do
        local containsAll = true
        for _, p in ipairs(points) do
            if not getIsInArea(area, p[1], p[2]) then
                containsAll = false
                break
            end
        end
        if containsAll then
            return true
        end
    end
    return false
end

local floorRay = {}
function floorRay:onFloorHit(nodeId, x, y, z, distance)
    if g_currentMission:getNodeObject(nodeId) == self.placeable and (self.y == nil or y > self.y) then
        self.y = y
    end
    return true
end

local function getFloorHeight(placeable, points)
    local _, rootY, _ = getWorldTranslation(placeable.rootNode)
    local mask = CollisionFlag.BUILDING + CollisionFlag.STATIC_OBJECT
    local lowest, highest
    for _, p in ipairs(points) do
        floorRay.placeable, floorRay.y = placeable, nil
        raycastAll(p[1], rootY + MAX_FLOOR_HEIGHT, p[2], 0, -1, 0, MAX_FLOOR_HEIGHT + 1, "onFloorHit", floorRay, mask)
        local y = floorRay.y
        floorRay.placeable = nil
        if y == nil then
            return nil
        end
        lowest, highest = math.min(lowest or y, y), math.max(highest or y, y)
    end
    if highest - lowest > MAX_FLOOR_STEP then
        return nil
    end
    return highest
end

--- A material without a texture reports a generated one that cannot be loaded again.
local function getIsTextureFile(filename)
    return filename ~= nil and filename ~= "" and not filename:find("gen_singleColorTexture", 1, true)
end

--- Index of the cut material for this shape, nil if its floor cannot be cut.
local function getMaterialIndex(node)
    if not getHasClassId(node, ClassIds.SHAPE) or getIsNonRenderable(node) then
        return nil
    end
    local material = getMaterial(node, 0)
    if material == nil or material == 0 then
        return nil
    end
    local shader = getMaterialCustomShaderFilename(material)
    if shader == nil or shader:find("/buildingShader.xml", 1, true) == nil
        or not getIsTextureFile(getMaterialDiffuseMapFilename(material)) then
        return nil
    end
    return MATERIAL_INDEX[getMaterialCustomShaderVariation(material) or ""]
end

--- Whether this shape already has a cut material. Forgets node ids that belong
--- to another shape by now, because the building was sold in the meantime.
local function getIsCutShape(node)
    if cutShapes[node] == nil then
        return false
    end
    if getHasClassId(node, ClassIds.SHAPE) and getHasShaderParameter(node, "pitCutBox") then
        return true
    end
    cutShapes[node] = nil
    return false
end

local function collectShapes(node, shapes)
    if getIsCutShape(node) or getMaterialIndex(node) ~= nil then
        table.insert(shapes, node)
    end
    for i = 0, getNumOfChildren(node) - 1 do
        collectShapes(getChildAt(node, i), shapes)
    end
    return shapes
end

--- One pit per building: its meshes have room for one cut (see make_pit_cut_shader.py).
local function getCanBeCut(self, placeable)
    for _, other in ipairs(g_currentMission.placeableSystem.placeables) do
        local spec = other[SPEC]
        if other ~= self and spec ~= nil and spec.isIndoor and not other.markedForDeletion then
            local x, _, z = getWorldTranslation(other.rootNode)
            if getHasIndoorAreaFor(placeable, {{x, z}}) then
                return false
            end
        end
    end
    return #collectShapes(placeable.rootNode, {}) > 0
end

--- Building around the apron at this position, and the height of its floor.
local function findBuilding(self, x, z, rotY)
    local spec = self[SPEC]
    local points = getApronPoints(spec, x, z, rotY)
    for _, placeable in ipairs(g_currentMission.placeableSystem.placeables) do
        if placeable ~= self and placeable.rootNode ~= nil and not placeable.markedForDeletion
            and getHasIndoorAreaFor(placeable, points) then
            local floorY = getFloorHeight(placeable, points)
            if floorY ~= nil and getCanBeCut(self, placeable) then
                return placeable, floorY
            end
        end
    end
    return nil, nil
end

local function getRootPose(self)
    local x, y, z = getWorldTranslation(self.rootNode)
    local dirX, _, dirZ = localDirectionToWorld(self.rootNode, 0, 0, 1)
    return x, y, z, MathUtil.getYRotationFromDirection(dirX, dirZ)
end

-- ----------------------------------------------------------
--  Cutting the floor
-- ----------------------------------------------------------
local function getCutMaterial(index)
    if materialRoot == nil then
        local root, requestId = g_i3DManager:loadSharedI3DFile(MOD_DIR .. MATERIAL_FILE, false, false)
        if root == nil or root == 0 then
            Logging.warning("PitFloorCut: could not load '%s', the building floor stays closed", MATERIAL_FILE)
            return nil
        end
        materialRoot, materialRequestId = root, requestId
    end
    return getMaterial(getChildAt(materialRoot, index), 0)
end

local function replaceMaterial(node)
    local original = getMaterial(node, 0)
    local material = getCutMaterial(getMaterialIndex(node))
    if material == nil then
        return false
    end
    local diffuse, normal = getMaterialDiffuseMapFilename(original), getMaterialNormalMapFilename(original)
    local gloss, mask = getMaterialGlossMapFilename(original), getMaterialCustomMapFilename(original, "mMaskMap")
    local variation = getMaterialCustomShaderVariation(original) or ""
    local parallax = variation:find("customParallax", 1, true) and getMaterialCustomMapFilename(original, "mParallaxMap")
    material = setMaterialDiffuseMapFromFile(material, diffuse, true, true, false)
    if getIsTextureFile(normal) then
        material = setMaterialNormalMapFromFile(material, normal, true, false, false)
    end
    if getIsTextureFile(gloss) then
        material = setMaterialGlossMapFromFile(material, gloss, true, false, false)
    end
    if getIsTextureFile(mask) then
        material = setMaterialCustomMapFromFile(material, "mMaskMap", mask, true, false, false)
    end
    if parallax and getIsTextureFile(parallax) then
        material = setMaterialCustomMapFromFile(material, "mParallaxMap", parallax, true, false, false)
    end

    local values = {}
    for _, name in ipairs(SHADER_PARAMETERS) do
        if getHasShaderParameter(node, name) then
            values[name] = {getShaderParameter(node, name)}
        end
    end
    setMaterial(node, material, 0)
    for name, v in pairs(values) do
        setShaderParameter(node, name, v[1], v[2], v[3], v[4], false)
    end
    return true
end

--- Quaternion of the rotation with these axes, without its w, which is made positive.
local function getQuaternion(ax, ay, az, bx, by, bz)
    local cx, cy, cz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    local w = math.sqrt(math.max(0, 1 + ax + by + cz)) * 0.5
    local x = math.sqrt(math.max(0, 1 + ax - by - cz)) * 0.5
    local y = math.sqrt(math.max(0, 1 - ax + by - cz)) * 0.5
    local z = math.sqrt(math.max(0, 1 - ax - by + cz)) * 0.5
    -- the largest one is safe to divide by
    if w >= x and w >= y and w >= z then
        x, y, z = (bz - cy) / (4 * w), (cx - az) / (4 * w), (ay - bx) / (4 * w)
    elseif x >= y and x >= z then
        w, y, z = (bz - cy) / (4 * x), (bx + ay) / (4 * x), (cx + az) / (4 * x)
    elseif y >= z then
        w, x, z = (cx - az) / (4 * y), (bx + ay) / (4 * y), (cy + bz) / (4 * y)
    else
        w, x, y = (ay - bx) / (4 * z), (cx + az) / (4 * z), (cy + bz) / (4 * z)
    end
    if w < 0 then
        return -x, -y, -z
    end
    return x, y, z
end

local function setCut(node, cut)
    if cut == nil then
        setShaderParameter(node, "pitCutPos", 0, 0, 0, 0, false)
        return
    end
    -- The shader compares in mesh space, which does not depend on the camera. The mesh may be
    -- turned or scaled in there; a scaled axis changes length on the way.
    local x, y, z = worldToLocal(node, cut.x, cut.y + (CUT_ABOVE - CUT_BELOW) * 0.5, cut.z)
    local ax, ay, az = worldDirectionToLocal(node, cut.dirX, 0, cut.dirZ)
    local bx, by, bz = worldDirectionToLocal(node, 0, 1, 0)
    local cx, cy, cz = worldDirectionToLocal(node, -cut.dirZ, 0, cut.dirX)
    local lengthA, lengthB = math.sqrt(ax * ax + ay * ay + az * az), math.sqrt(bx * bx + by * by + bz * bz)
    local lengthC = math.sqrt(cx * cx + cy * cy + cz * cz)
    local qx, qy, qz = getQuaternion(ax / lengthA, ay / lengthA, az / lengthA, bx / lengthB, by / lengthB, bz / lengthB)
    setShaderParameter(node, "pitCutPos", x, y, z, cut.halfX * lengthA, false)
    setShaderParameter(node, "pitCutBox", qx, qy, qz, cut.halfZ * lengthC, false)
end

local function cutFloor(self, building, floorY)
    local spec = self[SPEC]
    local x, _, z = getWorldTranslation(self.rootNode)
    local dirX, _, dirZ = localDirectionToWorld(self.rootNode, 1, 0, 0)
    local cut = {x = x, y = floorY, z = z, dirX = dirX, dirZ = dirZ, halfX = spec.halfX - CUT_INSET, halfZ = spec.halfZ - CUT_INSET}
    spec.cutNodes = {}
    for _, node in ipairs(collectShapes(building.rootNode, {})) do
        if cutShapes[node] == nil and replaceMaterial(node) then
            cutShapes[node] = false
        end
        if cutShapes[node] == false then
            cutShapes[node] = self
            setCut(node, cut)
            table.insert(spec.cutNodes, node)
        end
    end
    spec.building = building
    Logging.info("PitFloorCut: cut %d meshes of '%s'", #spec.cutNodes, tostring(building.configFileName))
    if #spec.cutNodes == 0 then
        Logging.warning("PitFloorCut: could not cut the floor of '%s'", tostring(building.configFileName))
    end
end

--- Closes the floor again. The shapes keep the cut material: without a cut it
--- draws the same as before, and the original one may be unloaded by now.
local function closeFloor(self, buildingIsGone)
    local spec = self[SPEC]
    for _, node in ipairs(spec.cutNodes or {}) do
        if buildingIsGone or not entityExists(node) then
            cutShapes[node] = nil
        elseif cutShapes[node] == self then
            cutShapes[node] = false
            setCut(node, nil)
        end
    end
    spec.cutNodes, spec.building = nil, nil
    if g_currentMission.isExitingGame then
        cutShapes = {}
    end
    if next(cutShapes) == nil and materialRoot ~= nil then
        if entityExists(materialRoot) then
            delete(materialRoot)
        end
        g_i3DManager:releaseSharedI3DFile(materialRequestId)
        materialRoot, materialRequestId = nil, nil
    end
end

--- Cuts the floor as soon as the building is there.
local function startCut(self)
    local spec = self[SPEC]
    if not self.isClient or g_dedicatedServer ~= nil or spec.building ~= nil or spec.search ~= nil then
        return
    end
    local search = {timeLeft = HOST_SEARCH_TIME, wait = 0}
    function search:update(dt)
        self.timeLeft, self.wait = self.timeLeft - dt, self.wait - dt
        if self.wait > 0 then
            return
        end
        self.wait = 500
        local x, _, z, rotY = getRootPose(self.pit)
        local building, floorY = findBuilding(self.pit, x, z, rotY)
        if building ~= nil then
            cutFloor(self.pit, building, floorY)
        elseif self.timeLeft > 0 then
            return
        else
            Logging.info("PitFloorCut: no building found around the indoor pit")
        end
        spec.search = nil
        g_currentMission:removeUpdateable(self)
    end
    search.pit = self
    spec.search = search
    g_currentMission:addUpdateable(search)
end

-- ----------------------------------------------------------
--  Specialization
-- ----------------------------------------------------------
function PitFloorCut.prerequisitesPresent(specializations)
    return true
end

function PitFloorCut.registerOverwrittenFunctions(placeableType)
    SpecializationUtil.registerOverwrittenFunction(placeableType, "getHasOverlap", PitFloorCut.getHasOverlap)
    SpecializationUtil.registerOverwrittenFunction(placeableType, "getDeformationObjects", PitFloorCut.getDeformationObjects)
    SpecializationUtil.registerOverwrittenFunction(placeableType, "applyDeformation", PitFloorCut.applyDeformation)
    SpecializationUtil.registerOverwrittenFunction(placeableType, "setPreviewPosition", PitFloorCut.setPreviewPosition)
end

function PitFloorCut.registerEventListeners(placeableType)
    for _, name in ipairs({"onLoad", "onPreFinalizePlacement", "onFinalizePlacement", "onReadStream", "onWriteStream", "onDelete"}) do
        SpecializationUtil.registerEventListener(placeableType, name, PitFloorCut)
    end
end

function PitFloorCut.registerXMLPaths(schema, basePath)
    schema:setXMLSpecializationType("PitFloorCut")
    schema:register(XMLValueType.VECTOR_2, basePath .. ".indoorPit#halfSize", "Half length and half width of the apron")
    schema:register(XMLValueType.FLOAT, basePath .. ".indoorPit#apronTop", "Height of the apron above the root", 0)
    schema:setXMLSpecializationType()
end

function PitFloorCut.registerSavegameXMLPaths(schema, basePath)
    schema:setXMLSpecializationType("PitFloorCut")
    schema:register(XMLValueType.BOOL, basePath .. "#isIndoor", "Pit is sunk into a building's floor", false)
    schema:setXMLSpecializationType()
end

function PitFloorCut:onLoad(savegame)
    local spec = self[SPEC]
    local halfSize = self.xmlFile:getValue("placeable.indoorPit#halfSize", nil, true)
    if halfSize ~= nil then
        spec.halfX, spec.halfZ = halfSize[1], halfSize[2]
        spec.apronTop = self.xmlFile:getValue("placeable.indoorPit#apronTop", 0)
        spec.isActive = true
    end
    spec.isIndoor = false
end

function PitFloorCut:loadFromXMLFile(xmlFile, key)
    self[SPEC].isIndoor = xmlFile:getValue(key .. "#isIndoor", false)
end

function PitFloorCut:saveToXMLFile(xmlFile, key, usedModNames)
    if self[SPEC].isIndoor then
        xmlFile:setValue(key .. "#isIndoor", true)
    end
end

function PitFloorCut:onReadStream(streamId, connection)
    self[SPEC].isIndoor = streamReadBool(streamId)
    if self[SPEC].isIndoor then
        startCut(self)
    end
end

function PitFloorCut:onWriteStream(streamId, connection)
    streamWriteBool(streamId, self[SPEC].isIndoor)
end

function PitFloorCut:setPreviewPosition(superFunc, x, y, z, rotX, rotY, rotZ)
    if self[SPEC].isActive then
        local _, floorY = findBuilding(self, x, z, rotY)
        if floorY ~= nil then
            y = floorY + PREVIEW_ABOVE_FLOOR - self[SPEC].apronTop
        end
    end
    return superFunc(self, x, y, z, rotX, rotY, rotZ)
end

local overlapCheck = {}
function overlapCheck:onOverlap(nodeId)
    if self.isBlocking(nodeId) then
        self.hasOverlap, self.node = true, nodeId
        return false
    end
    return true
end

local function getHasBoxOverlap(pit, area, x, z, rotY, bottom, top, isBlocking)
    local dirX, dirZ = MathUtil.getDirectionFromYRotation(rotY)
    local centerX = x + dirX * area.center.z + dirZ * area.center.x
    local centerZ = z + dirZ * area.center.z - dirX * area.center.x
    overlapCheck.hasOverlap, overlapCheck.node, overlapCheck.isBlocking = false, nil, isBlocking
    overlapBox(centerX, (bottom + top) * 0.5, centerZ, 0, rotY + area.rotYOffset, 0,
        area.size.x * 0.5, (top - bottom) * 0.5, area.size.z * 0.5,
        "onOverlap", overlapCheck, pit:getPlacementOverlapMask(), true, true, true, true)
    return overlapCheck.hasOverlap, overlapCheck.node
end

--- Logs why a spot indoors is refused, once per reason.
local function logRefusal(self, reason)
    local spec = self[SPEC]
    if spec.refusal ~= reason then
        spec.refusal = reason
        Logging.info("PitFloorCut: spot refused, %s", reason)
    end
end

--- Indoors the building itself always overlaps the pit, so its floor has to be
--- told from its walls: things in the way are looked for above the floor, and at
--- floor level only other placeables count. Triggers are never in the way: the
--- one that switches a garage's lights fills the whole room.
function PitFloorCut:getHasOverlap(superFunc, x, y, z, rotY, checkFunc)
    local building, floorY
    if self[SPEC].isActive then
        building, floorY = findBuilding(self, x, z, rotY)
    end
    if building == nil then
        return superFunc(self, x, y, z, rotY, checkFunc)
    end

    local function isInTheWay(nodeId)
        if getHasTrigger(nodeId) then
            return false
        end
        if checkFunc ~= nil then
            return checkFunc(nodeId)
        end
        return self:isValidOverlapNode(nodeId)
    end
    local function isOtherPlaceable(nodeId)
        local object = g_currentMission:getNodeObject(nodeId)
        return object ~= nil and object ~= building and object ~= self and object.spec_placement ~= nil and isInTheWay(nodeId)
    end
    for _, area in ipairs(self.spec_placement.testAreas) do
        local hasOverlap, node = getHasBoxOverlap(self, area, x, z, rotY, floorY + WALL_CHECK_BOTTOM, floorY + WALL_CHECK_TOP, isInTheWay)
        if not hasOverlap then
            hasOverlap, node = getHasBoxOverlap(self, area, x, z, rotY, floorY - 0.05, floorY + WALL_CHECK_BOTTOM, isOtherPlaceable)
        end
        if hasOverlap then
            logRefusal(self, string.format("'%s' is in the way", getName(node)))
            return true, node
        end
        if self:getHasOverlapWithDensityHeight(area, x, z, rotY) then
            logRefusal(self, "there is loose material on the floor")
            return true, nil
        end
    end
    return false, nil
end

--- Indoors the ground is lowered without asking the blocked area map, which the
--- building has filled, and the map is left as the building set it.
function PitFloorCut:getDeformationObjects(superFunc, terrainRootNode, forBlockingOnly, isBlocking)
    local spec = self[SPEC]
    if not spec.isActive then
        return superFunc(self, terrainRootNode, forBlockingOnly, isBlocking)
    end
    if spec.isPlaced and not spec.isIndoor then
        return superFunc(self, terrainRootNode, forBlockingOnly, isBlocking)
    end
    local x, _, z, rotY = getRootPose(self)
    if spec.isIndoor and forBlockingOnly then
        return {}
    end
    local building, floorY = findBuilding(self, x, z, rotY)
    if building == nil then
        return superFunc(self, terrainRootNode, forBlockingOnly, isBlocking)
    end
    if forBlockingOnly or terrainRootNode == nil or terrainRootNode == 0 then
        return {}
    end

    local leveling = self.spec_leveling
    local _, buildingY, _ = getWorldTranslation(building.rootNode)
    local groundY = math.min(buildingY, floorY - GROUND_BELOW_FLOOR)
    local deformation = TerrainDeformation.new(terrainRootNode)
    for _, area in ipairs(leveling.levelAreas) do
        local x0, y0, z0 = getWorldTranslation(area.start)
        local x1, _, z1 = getWorldTranslation(area.width)
        local x2, _, z2 = getWorldTranslation(area.height)
        local _, rootY, _ = getWorldTranslation(self.rootNode)
        -- pan: as deep below the floor as it is below the root; ring around it: building ground
        local depth = y0 - rootY
        local areaY = depth < -0.1 and floorY + depth - GROUND_BELOW_FLOOR or groundY
        deformation:addArea(x0, areaY, z0, x1 - x0, 0, z1 - z0, x2 - x0, 0, z2 - z0, -1, false)
    end
    deformation:setOutsideAreaConstraints(leveling.maxSmoothDistance, leveling.maxSlope, leveling.maxEdgeAngle)
    return {deformation}
end

function PitFloorCut:applyDeformation(superFunc, isPreview, callback)
    if not self[SPEC].isActive then
        return superFunc(self, isPreview, callback)
    end
    return superFunc(self, isPreview, function(errorCode, displacedVolume, blockedObjectName)
        if errorCode ~= TerrainDeformation.STATE_SUCCESS then
            logRefusal(self, string.format("the ground cannot be lowered (%s, %s)", tostring(errorCode), tostring(blockedObjectName)))
        end
        callback(errorCode, displacedVolume, blockedObjectName)
    end)
end

--- Lowers the ground under the pan if placing the pit has not done it (free mode).
local function lowerGround(self)
    local x, _, z = getWorldTranslation(self.rootNode)
    local _, panY, _ = getWorldTranslation(self.spec_leveling.levelAreas[1].start)
    if getTerrainHeightAtWorldPos(g_terrainNode, x, 0, z) < panY + MAX_GROUND_ABOVE_PAN then
        return
    end
    Logging.info("PitFloorCut: lowering the ground under the pit")
    self:applyDeformation(false, function() end)
end

function PitFloorCut:onPreFinalizePlacement()
    local spec = self[SPEC]
    if not spec.isActive or self.propertyState == PlaceablePropertyState.CONSTRUCTION_PREVIEW then
        return
    end
    spec.isPlaced = true
    if self.isServer and not self.isLoadedFromSavegame then
        local x, _, z, rotY = getRootPose(self)
        local building, floorY = findBuilding(self, x, z, rotY)
        if building ~= nil then
            spec.isIndoor = true
            setWorldTranslation(self.rootNode, x, floorY + APRON_ABOVE_FLOOR - spec.apronTop, z)
        end
    end
end

function PitFloorCut:onFinalizePlacement()
    local spec = self[SPEC]
    if not spec.isActive or self.propertyState == PlaceablePropertyState.CONSTRUCTION_PREVIEW then
        return
    end
    g_messageCenter:subscribe(MessageType.PLACEABLE_PRE_DELETE, PitFloorCut.onPlaceablePreDelete, self)
    if spec.isIndoor then
        if self.isServer and not self.isLoadedFromSavegame then
            lowerGround(self)
        end
        startCut(self)
    end
end

function PitFloorCut:onPlaceablePreDelete(placeable)
    if placeable ~= nil and placeable == self[SPEC].building then
        closeFloor(self, true)
    end
end

function PitFloorCut:onDelete()
    local spec = self[SPEC]
    if spec == nil then
        return
    end
    if spec.search ~= nil then
        g_currentMission:removeUpdateable(spec.search)
        spec.search = nil
    end
    if spec.building ~= nil then
        closeFloor(self, false)
    end
end
