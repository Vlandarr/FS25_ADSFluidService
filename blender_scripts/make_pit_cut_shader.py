"""Makes mod/shaders/pitCutBuildingShader.xml from the game's own data/shaders/buildingShader.xml.

The copy draws exactly like buildingShader, but leaves out the pixels inside up to four boxes
(PitFloorCut.lua sets them), so a Fluid Drain Pit can be seen through a building's floor.
Run it again when a game update changes buildingShader.xml:
    python make_pit_cut_shader.py <game>/data/shaders/buildingShader.xml ../mod/shaders/pitCutBuildingShader.xml
"""
import sys

MAX_CUTS = 4


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError("expected exactly one %r, found %d" % (old, text.count(old)))
    return text.replace(old, new)


def defaults(value):
    return "".join('\n            <Default index="%d">%s</Default>' % (i, value) for i in range(MAX_CUTS))


def make(source):
    s = source.replace("\r\n", "\n")
    s = replace_once(s, "    </Groups>", '        <Group name="pitCut"         define="PIT_CUT"/>\n    </Groups>')
    parameter = (
        '        <Parameter name="%s" target="%s" type="float4" group="pitCut" arraySize="' + str(MAX_CUTS) + '" '
        'defaultValue="0 0 0 0" minValue="-10000 -10000 -10000 -10000" maxValue="10000 10000 10000 10000" '
        'description="%s">%s\n        </Parameter>\n'
    )
    s = replace_once(
        s, "    </Parameters>",
        parameter % ("pitCutPos", "pitCutPos", "XY - centre x and z, ZW - lowest and highest y, in mesh space", defaults("0 0 0 0"))
        + parameter % ("pitCutBox", "pitCutBox", "XY - direction of the box's long side (x, z), ZW - half length and half width; 0 = off", defaults("1 0 0 0"))
        + "    </Parameters>")
    variation = (
        '        <Variation name = "%s" groups="%s">\n<![CDATA[\n'
        '    // leaves out the pixels inside the pitCut boxes\n%s    #define PIT_CUT\n    #define ALPHA_TESTED\n]]>\n        </Variation>\n'
    )
    s = replace_once(
        s, "    </Variations>",
        variation % ("pitCut", "base pitCut", "")
        + variation % ("colorScale_pitCut", "base colorScale pitCut", "    #define COLOR_SCALE\n")
        + "    </Variations>")
    s = replace_once(
        s, "#if defined( VISIBILITY_CUT )\n    float visibilityCutThreshold;\n#endif\n",
        "#if defined( VISIBILITY_CUT )\n    float visibilityCutThreshold;\n#endif\n"
        "#if defined( PIT_CUT )\n    float4 pitCutPos[%d];\n    float4 pitCutBox[%d];\n#endif\n" % (MAX_CUTS, MAX_CUTS))
    alpha = (
        "#if defined( VISIBILITY_CUT )\n"
        "    alpha *= float(In.vs.visibilityTexCoords.y > object.visibilityCutThreshold);\n#endif\n")
    s = replace_once(
        s, alpha,
        alpha + "#if defined( PIT_CUT )\n    alpha = 1.0;\n"
        "    for (int pitCutIndex = 0; pitCutIndex < %d; ++pitCutIndex) {\n"
        "        float4 mCutPos = object.pitCutPos[pitCutIndex];\n"
        "        float4 mCutBox = object.pitCutBox[pitCutIndex];\n"
        "        float2 mCutOffset = In.vs.localPosition.xz - mCutPos.xy;\n"
        "        float mAlong  = abs(mCutOffset.x * mCutBox.x + mCutOffset.y * mCutBox.y);\n"
        "        float mAcross = abs(mCutOffset.y * mCutBox.x - mCutOffset.x * mCutBox.y);\n"
        "        if (mAlong < mCutBox.z && mAcross < mCutBox.w && In.vs.localPosition.y > mCutPos.z && In.vs.localPosition.y < mCutPos.w) {\n"
        "            alpha = 0.0;\n        }\n    }\n#endif\n" % MAX_CUTS)
    return s


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8", newline="") as f:
        result = make(f.read())
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
        f.write(result)
