"""
FS25 material setup for the fluid change station and sump (GIANTS I3D Exporter 10.x).

Run in fluidChangeStation.blend, fluidChangeStationSump.blend and dispensers/fluidChangeStationDispenser.blend (Scripting tab > Run).
Every visible material gets:
  customShader                                  $data/shaders/vehicleShader.xml
  customParameterTemplate_brandColor_material   FS25 detail-library template (metalPainted, steelTreadPlate...)
  customParameter_colorScale / smoothnessScale  FS25 linear colour values
  materialSlotName                              for paint that the shop colour picker may change
These are the same keys the exporter's own Material Templates window writes.
The Blender base colour is set to the same value so the viewport matches the game.
"""

import bpy

GAME_DIR = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Farming Simulator 25\\"
SHADER = "$data/shaders/vehicleShader.xml"

PAINT_BLUE = "0.0350 0.0850 0.1700"      # default paint (slate blue), linear

# material name: (template, colorScale or None, smoothnessScale or None, materialSlotName or None)
MATERIALS = {
    # ---- placeable (fluidChangeStation.blend)
    "pan_mat":               ("metalPainted",            PAINT_BLUE,          "0.55", "fluidChangeStationPaint"),
    "grate_mat":             ("metalGalvanized",         None,                None,   None),
    "ramp_mat":              ("steelTreadPlate",         None,                None,   None),
    "valve_mat":             ("metalPainted",            "0.5000 0.0100 0.0100", "0.6", None),
    "platform_line_mat":     ("plasticPainted",          "0.9000 0.5500 0.0000", None, None),
    # ---- sump vehicle (fluidChangeStationSump.blend)
    "sump_cabinet_mat":      ("metalPainted",            PAINT_BLUE,          "0.55", "fluidChangeStationSumpPaint"),
    "sump_motor_mat":        ("metalPainted",            "0.4500 0.0300 0.0100", "0.6", None),
    "sump_motor_cowl_mat":   ("metalPainted",            "0.0300 0.0340 0.0360", "0.5", None),
    "sump_ctrl_box_mat":     ("metalPainted",            "0.3000 0.3100 0.3200", "0.45", None),
    "sump_steel_mat":        ("metalGalvanized",         None,                None,   None),
    "sump_hose_mat":         ("rubberBlackHoses",        None,                None,   None),
    "sump_rubber_mat":       ("rubberBlack",             None,                None,   None),
    "sump_sign_mat":         ("plasticPainted",          "0.9000 0.5500 0.0000", None, None),
    "sump_gauge_face_mat":   ("plasticPainted",          "0.8000 0.8000 0.8000", None, None),
    "sump_button_green_mat": ("plasticPainted",          "0.0000 0.3000 0.0300", None, None),
    "waste_oil_mat":         ("plasticPaintedShinyBlack", "0.0300 0.0200 0.0080", "1.0", None),
    "waste_coolant_mat":     ("plasticPaintedShinyBlack", "0.0200 0.2500 0.0500", "1.0", None),
    # ---- stationary dispensers (fluidChangeStationDispenser.blend)
    "disp_frame_mat":        ("metalPainted",            PAINT_BLUE,          "0.55", None),
    "disp_steel_mat":        ("metalGalvanized",         None,                None,   None),
    "disp_drum_mat":         ("metalPainted",            "0.0314 0.0314 0.0314", "0.5", None),
    "disp_rubber_mat":       ("rubberBlack",             None,                None,   None),
    "disp_webbing_mat":      ("plasticPainted",          "0.0690 0.0690 0.0690", "0.08", None),  # SHARED_GREYDARK
    "disp_pump_mat":         ("metalPainted",            "0.4500 0.0300 0.0100", "0.6", None),
    "disp_screen_mat":       ("plasticPaintedShinyBlack", "0.0100 0.0120 0.0120", "1.0", None),
    "disp_segment_mat":      ("plasticPainted",          "0.1000 0.8500 0.2000", None, None),
    "disp_led_low_mat":      ("plasticPainted",          "0.9000 0.1000 0.0500", None, None),
    "disp_text_mat":         ("plasticPainted",          "0.0200 0.0200 0.0200", None, None),
    "disp_text_light_mat":   ("plasticPainted",          "0.8000 0.8000 0.8000", None, None),
    "disp_label_motor_oil_mat": ("plasticPainted",       "0.8500 0.5500 0.0200", None, None),
    "disp_label_utto_mat":      ("metalPainted",         "0.2000 0.0314 0.0235", "0.5", None),   # ADS mat_drum_transmission_oil
    "disp_label_hydraulic_mat": ("metalPainted",         "0.4200 0.4400 0.4700", "0.6", None),   # ADS mat_drum_hydraulic_oil
    "disp_label_coolant_mat":   ("metalPainted",         "0.0157 0.0863 0.2588", "0.5", None),   # ADS mat_drum_coolant
}


def apply():
    settings = bpy.context.scene.I3D_UIexportSettings
    try:
        settings["i3D_gameLocationDisplay"] = GAME_DIR      # lets the exporter resolve $data/...
    except Exception:
        pass
    done, skipped = [], []
    for mat in bpy.data.materials:
        spec = MATERIALS.get(mat.name)
        if spec is None:
            skipped.append(mat.name)
            continue
        template, color, smooth, slot = spec
        for key in [k for k in mat.keys() if k.startswith(("customParameter", "customShader", "materialSlotName"))]:
            del mat[key]
        mat["customShader"] = SHADER
        mat["customParameterTemplate_brandColor_material"] = template
        if color:
            mat["customParameter_colorScale"] = color
        if smooth:
            mat["customParameter_smoothnessScale"] = smooth
        if slot:
            mat["materialSlotName"] = slot
        if color and mat.use_nodes:
            rgb = [float(v) for v in color.split()]
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
            mat.diffuse_color = (*rgb, 1.0)
        done.append(mat.name)
    return done, skipped


if __name__ == "__main__":
    print(apply())
