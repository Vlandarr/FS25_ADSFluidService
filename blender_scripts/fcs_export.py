"""Runs in the PC's Blender: blender --background --python fcs_export.py -- x.blend -> x.i3d next to it."""
import os
import sys
import traceback

import bpy

bpy.ops.wm.open_mainfile(filepath=sys.argv[-1], load_ui=False)
base = os.path.splitext(sys.argv[-1])[0]
log = open(base + ".log", "w")
try:
    s = bpy.context.scene.I3D_UIexportSettings
    s.i3D_gameLocationDisplay = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Farming Simulator 25\\"
    s.i3D_exportUseSoftwareFileName = False
    s.i3D_exportFileLocation = base + ".i3d"
    s.i3D_updateXMLOnExport = False
    s.i3D_updateXMLFilePath = ""
    s.i3D_binaryFiles = True
    s.i3D_exportRelativePaths = True
    s.i3D_exportGameRelativePath = True
    s.i3D_exportAxisOrientations = "BAKE_TRANSFORMS"
    s.i3D_exportApplyModifiers = True
    log.write(str({k: getattr(s, k) for k in dir(s) if k.startswith("i3D_export")}) + "\n")
    window = bpy.context.window_manager.windows[0]      # the exporter reads a 3D view
    area = window.screen.areas[0]
    area.type = "VIEW_3D"
    region = [r for r in area.regions if r.type == "WINDOW"][0]
    with bpy.context.temp_override(window=window, area=area, region=region):
        log.write(str(bpy.ops.i3d.panelexport_buttonexport(state=1)) + "\nDONE")
except Exception:
    log.write(traceback.format_exc() + "\nFAILED")
log.close()
