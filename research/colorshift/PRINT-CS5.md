# CS5 shape comparison

Use the supplied Kobra X sliced plate with 0.4 mm nozzle and ACE 1 cyan, 2 magenta, 3 yellow, 4 black. Estimated 3 h 08 min and 38.07 g. First layer 0.20 mm, subsequent layers 0.08 mm. The floors and caps use yellow–magenta–yellow. Walls repeat cyan–magenta–magenta.

| Patch | Cross-section | Pitch mm | Widths mm | Cool wall mm |
|---|---|---:|---|---:|
| T0 | Flare from floor to cap | 3 | .48 to .80 | 2.40 |
| T1 | Straight lower half then flare to lip | 3 | .48 to .80 | 2.40 |
| T2 | Shallow waist | 3 | .80 to .72 to .80 | 2.16 |
| T3 | CS4 T0 straight control | 3 | .80 | 2.16 |
| T4 | Finer flare | 2.4 | .48 to .64 | 1.92 |
| T5 | Thicker stem flare | 3 | .64 to .80 | 2.16 |
| T6 | Flare selected for shadow and side coverage | 3 | .48 to .72 | 2.16 |
| T7 | CS4 T1 straight control | 2 | .48 | 1.44 |

T8 is the triangle. T9 and T10 are flat mixed references, T11 is an all-warm rib, and T12–T15 are pure CMYK. All rectangular and shaped caps are 0.24 mm thick.

Compare T6 against T3 on the same print. View overhead, a little off-center, then at 30° and 45° on both sides with the light fixed. Check for a continuous warm face and whether the side shift appears later than on T3. Compare T5 if the narrow T6 stems print irregularly. Inspect at your normal viewing distance.

The sweep compares six symmetric profile families. It rejects cool wall exposed overhead and side wall shares more than four percentage points below CS4 T0 at 30°, 35°, 45° or 55°. It scores near-front exposure and also checks the fraction of the overhead area occupied by floor in shadow under a single 30° light. This is a geometric shadow proxy. Actual stripe contrast depends on diffuse illumination, material, reflections and extrusion shape.

Reproduce from the repository root with Python 3 and research/colorshift/requirements.txt installed:

    python research/colorshift/shape_search.py > search.csv
    python research/colorshift/build_mixed_plate.py research/colorshift/source-settings CS5.3mf --cs5
    python scripts/colorshift/shape_bench.py CS5.3mf --sliced CS5-Kobra-X-sliced.3mf

The sliced check samples tool identity in each rib and floor, and estimates rib widths from long extrusions across each tile midpoint using filament diameter, relative E and layer height. The sensitivity range is a dimensional stress scenario, not a statistical confidence interval.
