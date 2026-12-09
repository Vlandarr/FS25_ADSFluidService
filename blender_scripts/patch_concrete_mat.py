"""Post-export patch for fluidDrainPit.i3d: concrete_mat uses a base-game mapUS terrain
concrete (opaque diffuse copy in materials/ + base-game normal, standard shader, unitSize 4 m like on the map; the apron UVs in
fluidDrainPit.blend are planar at 0.25 UV/m). The exporter cannot reference $data textures
itself, so this rewrites the material after each export.
Usage in Blender: exec(open(path).read()); patch(r"...\\fluidDrainPit.i3d", "concrete02")"""
import re

BASE = "$data/maps/mapUS/textures/terrain/"


def patch(path, variant="concrete02"):
    s = open(path, encoding="utf-8").read()
    # The game's terrain diffuse keeps a height map in alpha (about 0), which makes a normal
    # material invisible, so the mod ships an opaque copy (materials/pitConcrete_diffuse.dds).
    # Its normal map keeps something else in blue (mean ~59), which a standard material reads as Z
    # and shades as dark streaks, so the mod also ships a normal with Z rebuilt from X/Y.
    tex = {"diffuse": "materials/pitConcrete_diffuse.png", "normal": "materials/pitConcrete_normal.png"}
    ids = [int(x) for x in re.findall(r'fileId="(\d+)"', s)]
    nxt = max(ids + [0]) + 1
    fid, new_files = {}, ""
    for key, fn in tex.items():
        m = re.search(r'<File fileId="(\d+)" filename="%s"' % re.escape(fn), s)
        if m:
            fid[key] = m.group(1)
        else:
            fid[key] = str(nxt)
            new_files += '    <File fileId="%d" filename="%s"/>\n' % (nxt, fn)
            nxt += 1
    if new_files:
        s = s.replace("</Files>", new_files + "  </Files>", 1)
    mat = re.search(r'<Material name="concrete_mat"[^>]*?(/>|>.*?</Material>)', s, re.S)
    if mat is None:
        raise RuntimeError("concrete_mat not found")
    mid = re.search(r'materialId="(\d+)"', mat.group(0)).group(1)
    new_mat = (
        '<Material name="concrete_mat" materialId="%s" specularColor="0.1 1 0">\n'
        '      <Texture fileId="%s"/>\n'
        '      <Normalmap fileId="%s"/>\n'
        '    </Material>'
    ) % (mid, fid["diffuse"], fid["normal"])
    s = s[: mat.start()] + new_mat + s[mat.end():]
    open(path, "w", encoding="utf-8").write(s)
    return new_mat
