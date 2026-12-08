# Broken ribs and square posts

Optional follow-up to CS4, Kobra X, ACE 1 cyan / 2 magenta / 3 yellow / 4 black. Estimated 1 h 40 min, 15.19 g. Same 0.20 mm first layer, 0.08 mm subsequent layers. With UP pointing away, compare the central portions of the patches left to right.

| Label | Geometry | Question |
|---|---|---|
| T0 | Staggered 0.60 × 6.40 mm segments, 0.80 mm longitudinal gaps, 3 mm transverse pitch, 1.92 mm colored wall | Does the warm front look more even, and is the tilted violet still strong enough? |
| T1 | Continuous rib with the same transverse width, pitch, wall and recipes as T0 | Isolate the effect of interrupting the rib. |
| T2 | Staggered 0.80 × 0.80 mm square posts, 0.48 mm longitudinal gaps, 2 mm transverse pitch, 2.88 mm colored wall | Does the strong crosswise shift survive changes in viewing direction, and are individual bright dots visible? |

All three have mixed yellow/magenta/yellow floors and caps, and cyan/magenta/magenta walls. Complete posts only at the outer edges. Compare centered overhead and from 45° across the ribs under fixed lighting. Also rotate the viewing direction slightly around the plate at the same tilt.

post_search.py OUT screens 576 segmented profiles. It measures first-hit coverage in two dimensions and simulates floor illumination from a diffuse hemisphere. In report.json, views are wall fractions at 5°, 35°, 45° across, then 45° with 15°/90° azimuth. Light values are mean irradiance fraction and RMS brightness divided by the mean at Gaussian blur widths 0, 0.25 and 0.50 mm. The coupons block uses a finer spatial/angular grid. These are opaque infinite-period predictions, with equal cap/floor reflectance and no bounce light. Finite patch edges, shadows, translucent filament and actual bead shape can change the result. Square posts here are staggered with unequal spacing on the two axes.

Generate from research/colorshift using build_mixed_plate.py source-settings Posts.3mf --posts. Post-slice verification uses scripts/colorshift/post_slice.py MODEL SLICED. It checks positive extrusion clipped to each post footprint, layer/tool assignment, nominal-volume ratio (provisional bounds 0.75–1.25), floor sequence and stray extrusion centerlines in the gaps. These ratios describe slicer commands, not measured extrusion. The initially screened 3.2 mm segments with clipped end fragments failed this check. Their rejection is archived alongside the final report.

For full-patch assessment use the [end-filled version C](post-print/end-filled/READ-ME.md). The infinite repeating pattern approximates central coverage, and the empty ends of the original coupon measurably reduce projected side coverage across the full patch.
