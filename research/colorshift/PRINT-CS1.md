# ColorShift CS1 — Kobra X physical test

Open **`fixtures/reference-sliced.3mf`** (the CS1 plate) as a project in **Anycubic Slicer Next**. Use the saved printer, process and filament settings. Print plate 1 with the relief facing up. Do not scale, rotate individual parts, separate the colors, or auto-arrange the component meshes. The unsliced project (`fixtures/reference.3mf`) is included for editing/re-slicing.

## Filaments and settings

| ACE slot | Material | Saved nozzle temperature after first layer |
|---|---|---|
| 1 / T0 | Cyan PLA | 205 °C |
| 2 / T1 | Magenta PLA | 205 °C |
| 3 / T2 | Yellow PLA (saved High Speed profile) | 220 °C |
| 4 / T3 | Black PLA | 205 °C |

Verify the physical ACE slot mapping in the print dialog: **C / M / Y / K**, not the older CMY mapping with magenta in slot 4. These are the settings carried over from the CS0 Kobra X CMYK project; spool brands and physically loaded slots were not independently observed. No white or special-effect filament is needed.

- Kobra X, 0.4 mm nozzle, textured PEI, bed 60 °C.
- First layer 0.20 mm, black backing only; subsequent layers 0.08 mm.
- First-layer nozzle settings are 220 °C; backing is 0.84 mm thick.
- 100% infill, no supports, prime tower enabled. Saved purge matrix and 0.7 flush multiplier retained from CS0.
- Outer walls slowed to 35 mm/s and inner walls to 60 mm/s for this experiment.
- Plate footprint: **88 × 120 mm**, centered at X130/Y130. Prime tower is separate and also inside the bed.
- Slicer estimate: **2 h 9 min, 25.07 g**, including the tower/purging accounted for by the slicer. Approximately C 2.96 g, M 5.20 g, Y 4.22 g, K 12.69 g. These are predictions.
- Source maximum height: 2.60 mm. Actual highest sliced extrusion: **2.36 mm**, 28 deposited layer levels. Thin tips are omitted by the slicer; preserve this slice for the first comparison.

## Layout and purpose

Hold the plate so UP is readable and the arrow points away from you. Ridges run front-to-back. Look from the left and right, across the ridges.

```
              UP ↑
       T6     T7     T8
       T0     T1     T2
       T3     T4     T5
```

| Tile | Test | Design pitch / ridge height above backing | Actual top Z |
|---|---|---|---|
| T0 | Magenta on both faces, black core: directional-geometry control | 2.00 / 0.96 mm | 1.72 mm |
| T1 | Magenta left face, yellow right face, black core: reference | 2.00 / 0.96 mm (~44°) | 1.72 mm |
| T2 | Cyan left face, magenta right face, black core | 2.00 / 0.96 mm | 1.72 mm |
| T3 | Coarser magenta/yellow ridges, black core | 3.00 / 1.52 mm (~45°) | 2.28 mm |
| T4 | Magenta ribs on yellow floor: symmetric occlusion test | 1.26 mm rib period, 0.42 mm rib width | 2.36 mm |
| T5 | Flat yellow 0.32 mm + magenta 0.16 mm: layer-stack control | Flat | 1.32 mm |
| T6 | Shallower magenta/yellow ridges, black core | 2.00 / 0.56 mm (~29°) | 1.32 mm |
| T7 | Steeper magenta/yellow ridges, black core | 2.00 / 1.76 mm (~60°) | 2.36 mm |
| T8 | Same exterior as T1, but **no black inside the ridges** | 2.00 / 0.96 mm | 1.72 mm |

All tiles share the black backing. T8 replaces the black core with full colored half-ridges; it does not remove the backing. T1 vs T8 measures the net effect of that change, including added colored material, rather than isolating scattering alone. T3 also has a thicker colored shell, so it tests the coarser construction as a whole.

The face colors are the intended geometric assignments, not promises of measured appearance. T1/T2/T3/T6/T7/T8 should favor their left-face material from the left and their right-face material from the right. T4 should tend toward magenta from both sides as the ribs hide the yellow floor. It is not a two-image switch. T0 and T5 may still change brightness/gloss with lighting.

## Capture the result

1. Let the plate cool, remove it, and check that ribs are intact and colors are not visibly contaminated by incomplete purging.
2. Under broad, steady room lighting, compare head-on, about 30° left/right and about 45° left/right, measured from the surface normal. Keep UP pointing upward in every photo. Move the camera around the stationary plate when possible, so the lighting on it stays fixed.
3. Lock exposure and white balance. Include a neutral reference beside the plate. Avoid changing light sources between views.
4. Compare T1 against T0 and T5 for actual hue changes beyond ordinary shading. Compare T6/T1/T7 for slope, T1/T3 for coarser geometry, and T1/T8 for the core treatment.
5. Photograph the whole plate from left, center and right, and a close-up of any blobs, missing ridges, stringing or wrong colors. Also judge stripe visibility at arm's length and about 1 m.

This is an experimental geometry plate using solid filament colors. It does not claim calibrated mixed-color recipes, animation-quality appearance, or a validated ColorShift feature. A clear repeatable difference on this plate identifies what to test next; no difference is useful evidence too.

## Validation and known slicer notices

Anycubic Slicer Next 2.0.0.3 completed slicing successfully. Independent checks found 433 closed, consistently wound positive-volume shells and zero inter-material volume overlap in the source geometry. Sliced cross-sections contain the expected tools in all nine tiles; the first layer is black only. The included images reconstruct extrusion paths, not optical appearance or exact bead shape. Small white gaps in those diagrams can be artifacts of the simplified bead drawing.

The slicer reports `outside=false` and `support_used=false`. It retains a bed-temperature advisory because the saved 60 °C bed is above the saved 54 °C vitrification value for some PLA profiles. These are the existing CS0 settings, not a new high-temperature profile. The CLI also logged `calc_exclude_triangles:Unable to create exclude triangles`; it still exported the slice and object definition. Object cancellation was not tested. No physical print has been performed.

## Source

The CS1 generator is `research/colorshift/build_plate.py`, adapted from the CS0 generator (`research/feasibility/cs0/build_cs0.py`). `python scripts/colorshift/bench.py --campaign cs1` rebuilds and checks it. Slice with the saved project settings in Anycubic Slicer Next, with arrange and orient disabled.
