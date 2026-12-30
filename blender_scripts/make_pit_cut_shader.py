"""Makes mod/shaders/pitCutBuildingShader.xml from the game's own data/shaders/buildingShader.xml.

The copy draws exactly like buildingShader, but leaves out the pixels inside one box
(PitFloorCut.lua sets it), so a Fluid Drain Pit can be seen through a building's floor.
Run it again when a game update changes buildingShader.xml:
    python make_pit_cut_shader.py <game>/data/shaders/buildingShader.xml ../mod/shaders/pitCutBuildingShader.xml

The box is in world space, compared with the final position of each vertex. Do not compare In.position:
in a building whose doors are bound to the same mesh (skinBindNodeIds, e.g. garageBigService) every door
has its own origin there, and the cut left strips in the doors.
The parameters must stay small: no variation of the game's shaders has more than 208 bytes.
"""
import re
import sys

MAX_PARAMETER_BYTES = 256
HALF_HEIGHT = 0.28    # of the box, (CUT_BELOW + CUT_ABOVE) / 2 in PitFloorCut.lua

# worldPosition is relative to the camera, whose position is in invViewMatrix
VERTEX = """#if defined( PIT_CUT )
    {
        float3 mFromPit = worldPosition.xyz + (float3(invViewMatrix[0][3], invViewMatrix[1][3], invViewMatrix[2][3]) - object.pitCutPos.xyz);
        float2 mAlong = object.pitCutBox.xy;
        Out.pitCutOffset = float3(dot(mFromPit.xz, mAlong), mFromPit.y, mFromPit.z * mAlong.x - mFromPit.x * mAlong.y);
    }
#endif
"""
PIXEL = """#if defined( PIT_CUT )
    {
        float3 mInBox = abs(In.vs.pitCutOffset);
        bool mIsCut = mInBox.x < object.pitCutPos.w && mInBox.y < %s && mInBox.z < object.pitCutBox.w;
        alpha = mIsCut ? 0.0 : 1.0;
    }
#endif
""" % HALF_HEIGHT


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError("expected exactly one %r, found %d" % (old, text.count(old)))
    return text.replace(old, new)


def check_parameter_size(shader):
    """Every parameter counts 4 bytes per component, arrays 16 per entry."""
    groups = {}
    for tag in re.findall(r"<Parameter [^>]*>", shader):
        a = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', tag))
        count = int(a.get("arraySize", 0))
        components = int(a["type"][5:] or 1)
        groups[a["group"]] = groups.get(a["group"], 0) + (16 * count if count else 4 * components)
    for name, used in re.findall(r'<Variation name = "([^"]*)" groups="([^"]*)"', shader):
        size = sum(groups.get(g, 0) for g in used.split())
        if size > MAX_PARAMETER_BYTES:
            raise RuntimeError("variation %s has %d bytes of parameters" % (name, size))


def make(source):
    s = source.replace("\r\n", "\n")
    s = replace_once(s, "    </Groups>", '        <Group name="pitCut"         define="PIT_CUT"/>\n    </Groups>')
    parameter = (
        '        <Parameter name="%s" target="%s" type="float4" group="pitCut" defaultValue="%s" '
        'minValue="-10000 -10000 -10000 -10000" maxValue="10000 10000 10000 10000" description="%s"/>\n'
    )
    s = replace_once(
        s, "    </Parameters>",
        parameter % ("pitCutPos", "pitCutPos", "0 0 0 0", "XYZ - centre in the world, W - half length; 0 = off")
        + parameter % ("pitCutBox", "pitCutBox", "0 0 0 0", "XY - world X and Z of the length direction, W - half width")
        + "    </Parameters>")
    variation = (
        '        <Variation name = "%s" groups="%s">\n<![CDATA[\n'
        '    // leaves out the pixels inside the pitCut box\n%s    #define PIT_CUT\n    #define ALPHA_TESTED\n]]>\n        </Variation>\n'
    )
    s = replace_once(
        s, "    </Variations>",
        variation % ("pitCut", "base pitCut", "")
        + variation % ("colorScale_pitCut", "base colorScale pitCut", "    #define COLOR_SCALE\n")
        + variation % ("customParallax_pitCut", "base customParallax pitCut", "    #define CUSTOM_PARALLAX\n")
        + variation % ("colorScale_customParallax_pitCut", "base colorScale customParallax pitCut",
                       "    #define COLOR_SCALE\n    #define CUSTOM_PARALLAX\n")
        + "    </Variations>")
    s = replace_once(
        s, "#if defined( VISIBILITY_CUT )\n    float visibilityCutThreshold;\n#endif\n",
        "#if defined( VISIBILITY_CUT )\n    float visibilityCutThreshold;\n#endif\n"
        "#if defined( PIT_CUT )\n    float4 pitCutPos;\n    float4 pitCutBox;\n#endif\n")
    varying = "#if defined( VISIBILITY_CUT )\n    float2 visibilityTexCoords : TEXCOORDn;\n#endif\n"
    s = replace_once(s, varying, varying + "#if defined( PIT_CUT )\n    float3 pitCutOffset : TEXCOORDn;\n#endif\n")
    vertex = "    Out.localNormal = normalize(In.normal.xyz);\n"
    s = replace_once(s, vertex, vertex + VERTEX)
    alpha = (
        "#if defined( VISIBILITY_CUT )\n"
        "    alpha *= float(In.vs.visibilityTexCoords.y > object.visibilityCutThreshold);\n#endif\n")
    s = replace_once(s, alpha, alpha + PIXEL)
    check_parameter_size(s)
    return s


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8", newline="") as f:
        result = make(f.read())
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
        f.write(result)
