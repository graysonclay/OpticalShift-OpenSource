# CS3 rectangular-ridge test

Open CS3-Kobra-X-sliced.3mf in Anycubic Slicer Next as a sliced plate. Match slot 1 to cyan, 2 magenta, 3 yellow, and 4 black. The Kobra X profile uses the 0.4 mm nozzle, 0.20 mm first layer and 0.08 mm thereafter. Print relief-up at the saved scale. Estimated 3 h 32 min and 41.40 g.

With UP pointing away, read each row left to right. Every rectangular rib repeats on a 4 mm pitch.

| Tiles | What varies |
|---|---|
| T0–T3 | 1.92 mm violet-recipe wall, topped by a 0.24 mm warm cap. Top widths in order are 0.8, 1.2, 1.6, 2.0 mm. |
| T4–T7 | Same widths, taller 2.88 mm violet-recipe wall and same cap. |
| T8 | CS2 T0 triangles, printed alongside the rectangles. |
| T9, T10 | Flat warm and cool recipe references. |
| T11 | T0 geometry with the warm recipe throughout, to reveal shadow/texture striping. |
| T12–T15 | Pure cyan, magenta, yellow and black references. |

Floor and cap each use three layers in yellow/magenta/yellow order. Wall layers repeat cyan/magenta/magenta. Orange and violet are intended appearances. Backing, translucency, surface finish and shadow can affect what you see.

Keep the light and plate fixed. With the ribs running front to back, photograph from directly above and from 45° to the left and right. Lock exposure and white balance. Compare T0 and T4 first. Look for a warm front that matches T9 across the patch, minimal visible bands, and a mixed violet from either side. A patch that only looks yellow from above fails the mixing goal. Compare against the pure controls as well as T8 and T11. Record the winner or record that none meets both goals.

For a numerical front-stripe comparison, crop the central four complete periods of each patch from the same overhead sRGB photo. Keep ribs vertical, avoid borders and glare, and use the same scale. Run scripts/colorshift/stripe_photo.py on each PNG with Python, Pillow and NumPy. Lower p95 column ΔE76 means less visible banding; the chromatic-only score helps separate hue changes from shadows. Also inspect the median Lab relative to T9 and pure yellow. These camera-relative metrics are for ranking under the same capture conditions.

Generate using build_mixed_plate.py source-settings CS3.3mf --rectangular from research/colorshift. Run python scripts/colorshift/rectangular.py PATH/CS3.3mf --sliced PATH/CS3-Kobra-X-sliced.3mf from the repo root, keeping CS3.layout.json beside CS3.3mf. Mesh visibility uses opaque rays. It cannot predict a measured mixed hue.
