# CS4 finer rectangular ridges

Print CS4-Kobra-X-sliced.3mf with ACE slots 1 cyan, 2 magenta, 3 yellow and 4 black. Saved Kobra X 0.4 mm nozzle, first layer 0.20 mm then 0.08 mm. Estimate 3 h 21 min and 40.15 g. UP points away. Floor and cap remain yellow/magenta/yellow and wall remains repeating cyan/magenta/magenta.

| Patch | Pitch mm | Top mm | Colored wall mm | Purpose |
|---|---:|---:|---:|---|
| T0 | 3 | .80 | 2.16 | Finest passing with top at least two nozzle diameters |
| T1 | 2 | .48 | 1.44 | Finest passing in full grid, narrow rib |
| T2 | 4 | 1.20 | 2.40 | CS3 midpoint |
| T3 | 4 | 1.20 | 1.92 | Original CS3 T1 |
| T4 | 4 | 1.20 | 2.88 | Original CS3 T5 |
| T5 | 3 | .80 | 1.92 | T0 minus one wall cycle |
| T6 | 2 | .48 | 1.20 | T1 minus one wall cycle |
| T7 | 2.4 | .80 | 1.68 | Intermediate pitch |

T8 is the triangle comparison. T9 and T10 are flat warm and cool references. T11 has the warm mix throughout. T12–T15 are pure CMYK references.

Photograph straight overhead and at equal angles on each side, with fixed light, distance, exposure and white balance. Compare T0 and T1 against T3 for front banding and T4 for mixed side color. Inspect T1 for broken or uneven ribs. At ordinary viewing distance, record which patch looks most uniform overhead while still looking violet from both sides.

The sweep tests 814 designs against CS3 T5 projected cool-wall coverage at 5°, 30° and 45°. Fourteen match or improve all three limits. The ranking prioritizes finer repetition as a hypothesis for reducing visible banding. It does not predict shadow contrast, material color or strength. The cap stays 0.24 mm even on the thinner ribs.

From the repository root, run research/colorshift/sweep_rectangles.py via Python for the CSV. Generate via build_mixed_plate.py with source-settings, an output path and --cs4. Run scripts/colorshift/rectangular.py on the output with --cs4 and --sliced followed by the sliced file path. The evaluator uses the adjacent layout JSON, first-hit opaque mesh visibility, closed solid checks and interior G-code samples from every wall and floor.

## Scoring this print

Use the three full-plate views in left, overhead, right order. If available, add the three centered overhead views of T0, T1 and T3, with the same zoom, focus, light and exposure. These extra shots resolve the substantial difference in local viewing angle between columns on a full-plate image.

From the repo root run:

    python scripts/colorshift/cs4_photos.py research/colorshift/cs4-print/CS4.layout.json landmarks.json left.jpg overhead.jpg right.jpg --centered centered.json > comparison.json

The landmarks format and model corner order are illustrated in research/colorshift/cs3-observations/landmarks.json and scripts/colorshift/registered_photos.py. Mark at least three visible flat patches in each full-plate photo. Use corner coordinates in the pixel array loaded by Pillow; export oriented sRGB images if needed. The three full-plate images must share dimensions and focal length. For the optional centered.json, map each of T0, T1 and T3 to a file and four displayed pixel corners. List the near-left, near-right, far-right, far-left patch corners with UP away: the first edge goes across the ribs. This metadata can be prepared after capture. When centered shots are absent omit --centered.

Each crop spans 12 mm across the ribs: exactly four periods of T0, six of T1, and three of T3. The reported ranges come from shifting the crop and varying the purple threshold. They measure processing sensitivity on one image. The comparison only declares a lower score when ranges separate by more than one stripe unit or three percentage points of purple coverage. These are provisional engineering margins. Raw scores stay available even when the screening rule declines to rank them.

Whole-plate front comparisons require both estimated cross-rib angles within 5° of normal. Side comparisons require the same side, both between 30° and 60°, observed from opposite sides over the pair of photos. Differences over 5° between the two compared patches are flagged. Centered shots supply separate front scores and must have comparable magnification and corner geometry. The purple threshold tracks the visible shift, not exact mixed hue. If a front looks washed out, compare it to T9 directly. Side results use each side separately, since averaging could hide a one-sided loss.
