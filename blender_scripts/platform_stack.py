"""
How the dispensers lie on top of the pallet of the Fluid Drain Station with Platform. Used by
make_station_pallets.py (timbers, straps, collisions) and patch_pallet_i3d.py (places the dispensers).
Blender axes in metres: x along the pallet, z up, -y is its front.
"""

FLUIDS = ["motorOil", "uttoOil", "coolant", "hydraulicOil", "gearOil"]     # as in the row, left to right
SIZES = (3, 4, 5)
BED = 2.035             # they lie on their right side, on three bearers
HEIGHT = 0.995          # width of a dispenser, now its height
DEPTH, PAIR_DEPTH = 0.82, 0.90      # of a single one, and of two laid head to tail into each other
GAP = 0.02
AREA = (-1.24, 1.42)    # free between the sump and the stairs
FRAME = (0.40, 0.49, 1.24)          # origin of a dispenser: from its back, its side and its middle


def get_stack(size):
    """[(fluid, x, y, z, facing)], x of the left and the right end. facing: +1 looks to +x, -1 to -x"""
    width = (size % 2) * (DEPTH + GAP) + (size // 2) * (PAIR_DEPTH + GAP) - GAP
    left = x = AREA[0] + (AREA[1] - AREA[0] - width) / 2
    backs = []
    if size % 2:
        backs.append((x + DEPTH, -1))
        x += DEPTH + GAP
    for _ in range(size // 2):
        backs += [(x, 1), (x + PAIR_DEPTH, -1)]
        x += PAIR_DEPTH + GAP
    return ([(fluid, back + facing * FRAME[0], -facing * FRAME[2], BED + FRAME[1], facing)
             for fluid, (back, facing) in zip(FLUIDS, backs)], left, left + width)
