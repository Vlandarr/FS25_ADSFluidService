# FS25_ADSFluidService

Fluid service placeables for Farming Simulator 25, built for the
Advanced Damage System (ADS) mod. Requires `FS25_AdvancedDamageSystem`.

## Store items

| Item | Price | What it is |
|---|---|---|
| Fluid Service Station | 90,000 | Drive-over drain pan (9 x 4 m, steel grate, ramps), sump unit, and a back platform with four fixed fluid dispensers |
| Fluid Drain Station | 40,000 | Drive-over drain pan with ramps and the sump unit |
| Fluid Drain Pit | 40,000 | Drain pan sunk into the ground (grate at ground level) with a flush concrete apron and the sump unit |
| Fluid Dispensing Station (Motor Oil / UTTO / Hydraulic Oil / Coolant) | 5,000 each | One fixed ADS fluid dispenser |
| Fluid Dispensing Station (Multi-Fluid) | 15,000 / 20,000 / 25,000 | Three, four or five dispensers in one row, 10 cm apart (store option Dispensers). The five-dispenser set adds gear oil and is only offered when the installed ADS version has it |

- The pans catch oil and coolant drained with ADS. Empty the sump into an ADS waste drum with the oil gun on the sump unit.
- Fill a dispenser by parking an ADS oil dispenser trolley carrying a 200 l drum next to it and using the trolley handle. Each dispenser has its own ADS oil gun (hoses 3 m longer than stock).
- Sump units and dispensers are locked in place after placement.

## Repository layout

- `mod/` - the mod as it goes into `FS25_ADSFluidService.zip` (modDesc, XMLs, Lua, i3d, store images).
- `blender/` - source .blend files for the pan variants, sumps and dispenser.
- `blender_scripts/` - Blender helper and build scripts (GIANTS I3D Exporter 10.0.2). After exporting `fluidDrainPit.i3d`, run `patch_concrete_mat.py` on it; after exporting a sump i3d, add `materialSlotName="fluidChangeStationSumpPaint"` to `sump_cabinet_mat`. `add_gear_oil_dispenser.py` made the gear oil variant in the dispenser .blend. Before exporting the dispenser, unhide every object (the exporter writes hidden ones as `visibility="false"`, and the .blend is saved with most of them hidden); afterwards run `patch_i3d` from `build_fluid_change_station_dispenser.py`, and check that the `shapeId` in `mod/dispensers/hoseMaterial.i3d` is still the one of `hoseWindings_*`.

## Install

Download the zip from the latest release and drop it into your FS25 `mods` folder.

## Status

0.1.0.4 is an early test release.
