# Matched mixed-color controls for OpticalShift

Use this optional plate to test whether combining cyan and magenta changes the tilted appearance, and combining yellow and magenta changes the front appearance. Every patch has CS5 T6 flared ribs. The column determines the recipe for the floor and caps. The row determines the walls. Black backing, widths, spacing, height, layer order within each recipe and orientation match the candidate. ACE 1 cyan, 2 magenta, 3 yellow, 4 black. Use the pre-sliced Kobra X 0.4 mm project with its saved 0.20/0.08 mm layers.

| Wall recipe / floor and cap | Yellow–magenta–yellow | Pure magenta | Pure yellow |
|---|---|---|---|
| Cyan–magenta–magenta | T0 (CS5 T6) | T1 | T2 |
| Pure magenta | T3 | T4 | T5 |
| Pure cyan | T6 | T7 | T8 |

Read with UP away. First compare T0 with T1 and T2 from overhead. Then compare T0 with T3 and T6 at the same tilt. Each comparison changes one recipe and preserves the geometric shading pattern. Look for a reproducible difference from **both** pure substitutions. A visibly purple patch that looks identical to its magenta-wall control would be weak evidence for mixing. If the controls show separation, also judge the whole patch for banding at the intended viewing distance.

For close comparisons, fix the camera and lamp, slide each patch to the same marked point, and lock exposure and white balance. Keep the same plate azimuth when sliding. Capture centered overhead photos for T0/T1/T2 and centered left/right tilted photos for T0/T3/T6. Repeat the T0 shot after moving the plate away and back to establish capture variability. Keep originals.

Generate with build_mixed_plate.py source-settings Recipe-controls.3mf --recipe-controls from research/colorshift. Verify with scripts/colorshift/recipe_bench.py MODEL --sliced SLICED from the repository root. The validator compares all nine wall silhouettes across nine views with the archived CS5 T6 mesh, and each rib and sampled floor region against the expected sliced material schedule.

## Scoring the centered captures

For the quantitative screen, use the same matte neutral-gray card, fixed under the same light, visible beside the tile in every shot. Capture four frames per view (12 total). Use T0, the two substitutions and a separately repositioned T0 repeat. This applies to the matched recipe plate. Ordinary CS4/CS5 plate-ranking photos have a different protocol.

Copy recipe-control-print/capture-template.json beside your original photos. Enter a print identifier and filenames. For each image enter tile_corners as four [x,y] pairs in displayed, EXIF-oriented pixel coordinates. With UP pointing away these are the near-left, near-right, far-right and far-left corners of the patch footprint. The first edge crosses the ridges. Enter gray_xyxy as [left,top,right,bottom] for an even patch of gray card outside the tile, at least 8 × 8 pixels. Use sRGB JPEG/PNG files or an RGB file with an embedded profile.

    python scripts/colorshift/recipe_photos.py path/to/capture-template.json --require-pass > score.json

The screen corrects a common color cast using the card, averages the central four rib periods in linear light and compares chromaticity at equal luminance. For each view it checks whether T0 is distinguishable from both pure substitutions and lies between their chromaticities within a provisional tolerance. It returns inconclusive for unstable repeats, poorly separated controls or a candidate far from the endpoint axis. A pass additionally requires a front-to-side change on both sides. Distance thresholds are provisional screening settings. Materials can mix nonlinearly. Inconclusive results warrant inspection.

Each report contains per-shot banding measurements (chroma and relative brightness across ribs), crop coordinates, file hashes, control distances and repeat variability. A single-print color separation pass does not qualify stripe uniformity, hue accuracy or between-print repeatability. Use separate centered images to compare geometries. A neutral card handles common lighting casts but cannot correct different illumination on the card and rib surfaces.
