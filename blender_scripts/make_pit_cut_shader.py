"""Makes mod/shaders/pitCutBuildingShader.xml from the game's own data/shaders/buildingShader.xml.

The copy draws exactly like buildingShader, but leaves out the pixels inside one box
(PitFloorCut.lua sets it), so a Fluid Drain Pit can be seen through a building's floor.
Run it again when a game update changes buildingShader.xml:
    python make_pit_cut_shader.py <game>/data/shaders/buildingShader.xml ../mod/shaders/pitCutBuildingShader.xml

A mesh may be turned inside its building (some mods export with Z up), so the box is given in
mesh space with its own rotation, as a quaternion without its w, which is never negative.

The parameters must stay small: no variation of the game's shaders has more than 208 bytes of
parameters. With four boxes this one had 320, and the game crashed as soon as it was used.
"""
import re
import sys

MAX_PARAMETER_BYTES = 256
HALF_HEIGHT = 0.28    # of the box, (CUT_BELOW + CUT_ABOVE) / 2 in PitFloorCut.lua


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
        parameter % ("pitCutPos", "pitCutPos", "0 0 0 0", "XYZ - centre in mesh space, W - half length; 0 = off")
        + parameter % ("pitCutBox", "pitCutBox", "0 0 0 0", "XYZ - rotation in mesh space (quaternion without w), W - half width")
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
    alpha = (
        "#if defined( VISIBILITY_CUT )\n"
        "    alpha *= float(In.vs.visibilityTexCoords.y > object.visibilityCutThreshold);\n#endif\n")
    s = replace_once(
        s, alpha,
        alpha + "#if defined( PIT_CUT )\n    {\n"
        "        float3 mCutOffset = In.vs.localPosition.xyz - object.pitCutPos.xyz;\n"
        "        float3 mCutAxis = object.pitCutBox.xyz;\n"
        "        float mCutW = sqrt(max(0.0, 1.0 - dot(mCutAxis, mCutAxis)));\n"
        "        float3 mCutTurn = 2.0 * cross(mCutOffset, mCutAxis);\n"
        "        float3 mInBox = abs(mCutOffset + mCutW * mCutTurn + cross(mCutTurn, mCutAxis));\n"
        "        bool mIsCut = mInBox.x < object.pitCutPos.w && mInBox.y < %s && mInBox.z < object.pitCutBox.w;\n"
        "        alpha = mIsCut ? 0.0 : 1.0;\n    }\n#endif\n" % HALF_HEIGHT)
    check_parameter_size(s)
    return s


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8", newline="") as f:
        result = make(f.read())
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
        f.write(result)
