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

Stations on pallets, in the shop with the ADS vehicle maintenance items (needs ADS 0.13.5.0 or newer):

| Item | Price | What it is |
|---|---|---|
| Fluid Drain Station (Pallet) | 40,000 | The drain station, ramps on both sides, left or right |
| Fluid Drain Station with Platform (Pallet) | 70,000 / 85,000 / 90,000 / 95,000 | The drain station with a back platform, without dispensers or with three, four or five on top of the same pallet |
| Fluid Drain Pit (Pallet) | 40,000 | The drain pit, dug into the ground or into the floor of a building |
| Fluid Dispenser (Pallet) | 5,000 | One dispenser, fluid of your choice |
| Fluid Dispensers (Pallet) | 15,000 / 20,000 / 25,000 | Three, four or five dispensers, for the floor or the platform of a drain station |

- Take a pallet to the spot with forks and install it on foot, outside or inside a building. Comma and semicolon turn the station, the apostrophe key switches the 15 degree steps. With the newest ADS 0.13.6.0, hold the impact wrench to see the Install marker. With older ADS versions, keep your hands empty.
- With the newest ADS 0.13.6.0, hold the impact wrench at an installed station to take it down and pack it onto its pallet again. At the sump unit, a row of dispensers on the platform comes along on the same pallet. At the dispensers, only they come off.
- Dispensers pack separately from the platform they stand on, also those of the Fluid Service Station: use the impact wrench in front of the dispensers, or their own line in the ADS Inventory. The pan, platform and waste stay, so a row can be swapped for a larger one.
- Sell the pallets and the installed stations, or reset them to the shop, in the ADS menu under Inventory, Tools & Equipment.
- The pans catch oil and coolant drained with ADS. Empty the sump into an ADS waste drum with the oil gun on the sump unit.
- The sump units are wired in. With ADS 0.13.6.0 or newer, pumping out the pan adds to the farm's electricity bill while "Equipment needs power" is on in the ADS settings.
- Fill a dispenser by parking an ADS oil dispenser trolley carrying a 200 l drum next to it and using the trolley handle. It takes only its own fluid, in any quality. Take an empty drum off with free hands, or with a trolley that carries no drum. A full drum on the trolley is exchanged for the empty one. Each dispenser has its own ADS oil gun with a 50 m hose.
- Sump units and dispensers are locked in place after placement.

## Repository layout

- `mod/` - the mod as it goes into `FS25_ADSFluidService.zip` (modDesc, XMLs, Lua, i3d, store images).
- `blender/` - source .blend files for the pan variants, sumps and dispenser; `blender/pallets/` holds the pallets.
- `blender_scripts/` - Blender helper and build scripts (GIANTS I3D Exporter 10.0.2). `add_lods.py` adds the LOD1 and LOD2 meshes to the .blends, `fcs_export.py` exports a .blend without opening the user interface, and `patch_lods.py` finishes the station, sump and dispenser i3ds (LOD groups at 24 and 70 m, paint slot, pit concrete, meter digits). `add_sump_reel.py` put the hose reel and the power supply on the sumps. `add_gear_oil_dispenser.py` made the gear oil variant in the dispenser .blend. After exporting the dispenser, check that the `shapeId` in `mod/dispensers/hoseMaterial.i3d` is still the one of `hoseWindings_*`. The pallets are made by `make_dispenser_pallet.py` and `make_station_pallets.py` (`platform_stack.py` says how the dispensers lie on the platform pallet); run `patch_pallet_i3d.py` after exporting them. `render_store_images.py` and `make_store_dds.py` make the shop images.

## Install

Download the zip from the latest release and drop it into your FS25 `mods` folder.

## Status

0.1.0.8 is an early test release.
