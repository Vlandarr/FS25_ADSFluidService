"""Turns the PNGs of render_store_images.py into store images (needs Pillow, numpy and etcpak):
     python make_store_dds.py <folder with PNGs> <mod folder>
   512 x 512, BC7 with mipmaps like the ADS store images. Pixels without the object take the
   colour of its edge, otherwise compression and scaling leave coloured or dark specks around it."""
import os
import struct
import sys

import etcpak
import numpy as np
from PIL import Image

SIZE = 512
COPIES = {"store_fluidServiceStation": ("store_fluidChangeStation.dds", "icon_fluidChangeStation.dds")}


def fill_outside(rgb, alpha):
    """rgb premultiplied: spreads the edge colour over everything transparent, coarse to fine."""
    if rgb.shape[0] == 1:
        return rgb / np.maximum(alpha, 1e-6)
    small = [a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2, -1).mean((1, 3)) for a in (rgb, alpha)]
    behind = fill_outside(*small).repeat(2, 0).repeat(2, 1)
    return np.where(alpha > .02, rgb / np.maximum(alpha, 1e-6), behind)


def levels(path):
    image = np.asarray(Image.open(path).convert("RGBA"), np.float32) / 255
    alpha = image[..., 3:]
    rgb = np.where(image[..., :3] <= .04045, image[..., :3] / 12.92, ((image[..., :3] + .055) / 1.055) ** 2.4) * alpha
    while True:
        if rgb.shape[0] <= SIZE:
            linear = np.clip(fill_outside(rgb, alpha), 0, 1)
            srgb = np.where(linear <= .0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - .055)
            yield (np.concatenate([srgb, alpha], -1) * 255 + .5).astype(np.uint8)
        if rgb.shape[0] == 4:
            return
        rgb, alpha = (a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2, -1).mean((1, 3)) for a in (rgb, alpha))


def make_dds(path):
    data, count = b"", 0
    for level in levels(path):
        size = level.shape[0]
        data += etcpak.compress_bc7(level.tobytes(), size, size, etcpak.BC7CompressBlockParams())
        count += 1
    header = struct.pack("<4s7I44x", b"DDS ", 124, 0xA1007, SIZE, SIZE, SIZE * SIZE, 0, count)
    header += struct.pack("<2I4s5I", 32, 4, b"DX10", 0, 0, 0, 0, 0) + struct.pack("<5I", 0x401008, 0, 0, 0, 0)
    return header + struct.pack("<5I", 98, 3, 0, 1, 0) + data


if __name__ == "__main__":
    source, mod = sys.argv[1:3]
    for filename in sorted(os.listdir(source)):
        name, extension = os.path.splitext(filename)
        if extension == ".png" and name.startswith("store_"):
            dds = make_dds(os.path.join(source, filename))
            for target in [os.path.join("store", name + ".dds"), *COPIES.get(name, ())]:
                with open(os.path.join(mod, target), "wb") as f:
                    f.write(dds)
                print(target, len(dds))
