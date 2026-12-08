# CS2: mixed-color ColorShift test on the Kobra X

Open **`mixed-fixtures/reference-sliced.3mf`** (the CS2 plate) as a project in Anycubic Slicer Next. Keep its saved settings and print plate 1 relief-up. Confirm **ACE 1=Cyan, 2=Magenta, 3=Yellow, 4=Black** before printing. Do not split the material parts, scale the model, or rearrange individual pieces.

The plate is **116 × 155 mm**, with a 0.84 mm solid black backing. Designed ridge height is 1.92 mm above that backing, total 2.76 mm. The slicer trims the thin tips; actual heights are recorded in the benchmark report. No supports are used. A separate prime tower is included and fits inside the 260 mm bed.

**Slicer estimate: 3 h 35 min, 45.37 g**, including the slicer's accounted purging/tower. Approximate filament usage: C 9.16 g, M 8.74 g, Y 6.54 g, K 20.93 g. These are estimates, not measured print results.

The saved settings use your existing CS1 CMYK profiles: 0.4 mm nozzle; textured PEI at 60 °C; black-only first layer 0.20 mm, then 0.08 mm; 220 °C first layer and C/M/K 205 °C, Y 220 °C afterwards. Prime tower and existing purge settings retained. No white or effect filament is required. Physical loaded slots and spool brands have not been independently observed; confirm the color mapping.

## This plate actually contains mixed recipes

Each directional face contains **24 horizontal layers**, repeatedly cycling two filaments. A face is not assigned one solid filament color. The color recipes are experimental screening candidates, not calibrated color predictions:

| Recipe | Bottom-to-top repeating sequence, each entry 0.08 mm | Dose ratio | Intended family to investigate |
|---|---|---|---|
| A | Yellow, Yellow, Magenta | Y:M = 2:1 | Warm/orange family |
| B | Cyan, Magenta, Magenta | C:M = 1:2 | Violet family |
| D | Cyan, Cyan, Yellow | C:Y = 2:1 | Green family |

The thin exposed bands can contribute spatial averaging as well as transmission/scattering through the material. This experiment tests that combined real appearance; it does not assume purely subtractive mixing or that these recipe families will achieve the named colors. The black backing also affects appearance. Layer order and thickness are fixed so later tests can distinguish recipe changes from geometry changes.

## Tile map

With UP readable and its arrow pointing away from you:

```
                UP ↑
        T0    T1    T2    T3
        T4    T5    T6    T7
        T8    T9   T10   T11
       T12   T13   T14   T15
```

Each patch is 24 × 25 mm. Tilt left/right across the ridges.

| Tile | Left-facing recipe | Right-facing recipe | Purpose |
|---|---|---|---|
| T0 | A | B | Main mixed-to-mixed test |
| T1 | B | A | Reversed test: the color preference should reverse |
| T2 | D | B | Second mixed-color pair |
| T3 | A | B | Coarser 6 mm pitch; other ridged patches use 4 mm |
| T4 | A | A | Same-mixture ridge reference for A |
| T5 | B | B | Same-mixture ridge reference for B |
| T6 | D | D | Same-mixture ridge reference for D |
| T7 | Pure C | Pure M | Pure-color directional control, not a success case for mixed ColorShift |
| T8 | Flat A | — | 12-layer planar stack reference |
| T9 | Flat B | — | 12-layer planar stack reference |
| T10 | Flat D | — | 12-layer planar stack reference |
| T11 | Flat M,Y alternating | — | 1:1 dose reference compared with 2:1 recipe A |
| T12–T15 | Pure C, M, Y, K respectively | — | Pure-filament appearance controls |

**The most meaningful comparison is T0 versus T4/T5 at the same viewing angle.** From the left, T0 should resemble the A ridge reference T4; from the right, it should resemble B reference T5. T1 should reverse that relationship. Flat stacks are included to reveal how angled exposure changes a recipe; they are not assumed to match the ridges optically. T3 changes slope as well as pitch and is an exploratory coarser construction.

## Inspect and photograph

1. Cool and remove the plate. Check for contaminated colors, missing layers, detached ridges and strings. Keep UP oriented identically for every capture.
2. Under fixed broad lighting, view head-on and at about −45°/+45° from the surface normal. Move the camera around the stationary print rather than rotating the print under a small lamp. Lock exposure and white balance; include a neutral/color reference.
3. Check whether **each view looks like a mixture distinct from the pure controls**, not merely whether it changes color. Compare T0/T1 to T4/T5, and T2 to T6/T5. Record if bands are objectionable at arm's length and at 1 m.
4. Capture left, center and right photos plus close-ups of defects. One plate is a screening experiment. The quantitative benchmark's physical gate requires three independently printed plates and measured Lab values.

Do not infer success from the slicer colors. The cross-section image shows the actual sliced filament assignments, not predicted visual mixing.

## Updated benchmark

From the branch checkout with the documented Python environment activated:

```sh
python scripts/colorshift/bench.py
python scripts/colorshift/bench.py --watch
python scripts/colorshift/bench.py --slicer /Applications/AnycubicSlicerNext.app/Contents/MacOS/AnycubicSlicerNext --require-slice
```

The default is now **mixed CS2**. `--campaign cs1` preserves the earlier geometry-only test. CS1 fixtures remain unchanged.

CS2 checks:

- Closed, non-overlapping, bed-connected source solids and fixed geometry/material-volume tolerances.
- Actual 24-layer material order on **both faces of every tooth** in T0–T6, at a central Y cross-section. This is read from the exported volume, not generator metadata.
- Both expected ingredients contributing at least 10% of opaque projected area in their intended ±45° views. This is a geometric screening condition, not a predicted mixed RGB color.
- Left/right geometric distribution difference for the four directional mixed tests.
- In the actual G-code, the correct material supplies at least 75% of deposited extrusion in each sampled face/layer region across the **first twelve relief layers** of T0–T6. All four complete recipe cycles must survive. Samples avoid the face seam and use the middle Y band. The narrower upper layers remain covered by height/volume/reference comparisons, not an exhaustive material-order proof.
- Matching slice geometry, stable settings, source/reference hashes, tool survival and print-cost limits.

To validate physical mixed color, use the `physical-template.json` schema and capture all T0–T15 at −45°, 0°, +45° for three independent prints. Preserve source-file hashes and actual spool IDs. Submit instrument-measured Lab or an explicitly documented calibrated photographic measurement process; ordinary auto-exposed phone RGB is not measured Lab.

```sh
python scripts/colorshift/bench.py --candidate /path/to/exact-printed-unsliced.3mf --physical /path/to/measurements.json --require-physical
```

Provisional measured criteria for T0–T3: each directional view must be within **12 DeltaE76** of its same-recipe ridge reference at that angle; at least **5 a*b* units from every pure control**; left/right chromatic separation at least **10 a*b* units** and at least **5 above the same-mixture control's angle-dependent shift**; repeat spread no more than 5 a*b* units. These are engineering screening thresholds, not validated product specifications or DeltaE00. Flat references and center views are required recorded diagnostics. T3 uses the available 4 mm reference geometry, so its error also reflects that geometry difference.

No measured results are supplied. A geometry/slice pass cannot certify optical mixing. The physical gate says NOT_RUN until real data exists. Known-bad tests explicitly reject pure-face replacements, changed recipe order, deleted yellow extrusion, and measured outcomes that differ directionally but fail mixed-reference fidelity.

## Slicer notices and provenance

Anycubic Slicer Next 2.0.0.3 completed slicing; its metadata reports `outside=false` and `support_used=false`. It reports the inherited PLA bed-temperature advisory (60 °C bed versus 54 °C softening value for some profiles) and an unsupported traditional-timelapse notice. Do not rely on timelapse for this test. The CLI also logs its existing exclude-triangle notice; object cancellation has not been tested. Neither these notices nor a valid slice establish a successful physical print.

CS1 is retained as the simpler geometric control campaign. This plate is a purpose-built experiment, not an export from a finished app.
