# OpticalShift post coupon, end-filled version C

Same three labels and CMYK mapping as the original post plate. Use Posts-C-Kobra-X-sliced.3mf if you choose to print the revised coupon. Estimated 1 h 40 min, 15.24 g. T0 fills the longitudinal ends of every column, with two 0.8 mm gaps per column. Neighboring columns displace the gaps by a quarter period. T1 is the continuous-rib control and T2 is the square-post comparison. Compare once at the center and once across the full T0 patch.

The finite model reads the exported 3MF solids, checks each post's cyan/magenta wall and yellow/magenta/yellow cap, projects finite wall and cap area across a floor-anchored crop, and checks against independent sampled rays. It simulates diffuse illumination on both caps and floors including occlusion by taller adjacent patches. It also screens a 50/50 mixture of diffuse light and one directional source across 24 orientations. The assumed equal cap/floor reflectance and opaque matte surfaces limit physical predictions. Crops measure the 24 × 25 mm patch or an 18 × 17 mm center. The direct view calculations include no perspective or bead rounding.

Original, half-period and quarter-period end treatments gave respectively 48.8%, 58.4% and 59.4% whole-patch wall coverage at 45°. The matched continuous control gave 63.5%. Their worst T0 sliced post-layer volume ratios were 83.6%, 76.5% and 82.5%. Version C gives the strongest side view of these segmented variants and more slicer margin than the half-period version.

Generate with build_mixed_plate.py source-settings Posts-C.3mf --posts --fill-ends. Inspect with post_slice.py Posts-C.3mf Posts-C-Kobra-X-sliced.3mf --fill-ends and finite_posts.py Posts-C.3mf --directions 256 --step .075.
