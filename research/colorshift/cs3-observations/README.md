# CS3 first print, three-view registration

The input is one physical CS3 plate photographed in three positions, with photo 2 nominally overhead. The supplied JPEG files are identified by SHA-256 in registered-scores.json. With NumPy and Pillow installed, reproduce via:

    python scripts/colorshift/registered_photos.py research/colorshift/cs3-print/CS3.layout.json research/colorshift/cs3-observations/landmarks.json photo1.jpg photo2.jpg photo3.jpg

Each entry reports the minimum, median and maximum across deliberate crop shifts. Purple coverage also varies the RGB threshold. These ranges measure processing sensitivity on the same image. Camera repeatability and print repeatability require independent captures and prints.

The four-period crop is rectified to the plane defined by flat control patches. Tall ribs introduce parallax relative to that plane. Pose estimates assume a common focal length, centered principal point, negligible distortion and undistorted 24 × 25 mm controls. RMS pixel errors on control patches held out of registration were 3.6, 2.7 and 8.0 respectively. Patch-to-camera angle is an estimate in the plane perpendicular to the ribs. Use it to detect position bias, especially on a full plate shot. The JPEGs provide no focal-length metadata.

CS3 T1 scored 11.3–12.5 for front stripes and T5 scored 27.2–29.2 across the nine overhead crops. Both were viewed at an estimated 2.6° across the ribs. T5 had more purple coverage from both sides. Overhead angles across the four plate columns ranged from about +14° to −19°. This makes same-column comparisons stronger than a single full-plate ranking.

Across the eight rectangular tiles, the mean absolute difference between model wall fraction and classified purple fraction in the two side photos was 11.8 percentage points when both photos were treated as 45° and 6.5 points when using the inferred angle of each tile. These fractions measure related but distinct things. This comparison uses the same images for registration and evaluation and does not establish out-of-sample prediction accuracy.

For the CS5 T6/T3 decision, use the full plate views for context and also take one centered overhead image of each finalist from the same marked camera position, sliding the plate under the camera. This removes the between-column viewing-angle difference. Keep light, focus, distance, and exposure consistent. Use the same procedure for side comparisons if the full-plate result is close.

## Testing the purple threshold against physical color controls

mixed_photo.py accepts the same arguments as registered_photos.py. It uses linear RGB chromaticities of T9, T10, T12, T13 and T14 within each photo. It learns reference centers and acceptance radii on one strip of each flat control and checks a disjoint strip. Low-signal and clipped samples or ambiguous/out-of-range chromaticities are unassigned. The distance thresholds are diagnostic and uncalibrated.

On these images, the flat magenta and cool-recipe controls were separable. About 55–57% of T5 angled crop samples passed the original purple threshold, but virtually none matched either flat reference under these stricter limits. That result does not establish whether the wall hue is pure or mixed. The surface orientation, backing and illumination differ. PRINT-RECIPE-CONTROLS.md describes the matched-geometry experiment to address this gap.

## Rib-scale brightness and color

rib_contrast.py rectifies the overhead image, samples four complete periods away from the edges, removes a gradual linear lighting trend and compares corresponding positions across ribs. The metrics include the within-period lightness share of squared Lab variation, chromatic variation after normalizing linear-light luminance, and a held-out-period check. The three values per metric are the minimum, median and maximum across three longitudinal crop positions on one print.

For CS3 T1 and T5 the median within-period lightness shares were 83% and 90%. T8 triangles gave 36%. The exact phase pattern at T1 predicted individual ribs weakly (held-out R² 0.09), so this supports a difference in the kind of contrast and does not identify which precise surface produced every dark band. The flat warm T9 lightness RMS was 0.43 versus 6.45 for T1 and 13.44 for T5.

groove_light.py models the visible fraction of a uniform diffuse sky from each point on the groove floor. Its predictions agreed with the measured lightness RMS ordering for 24 of 28 pairs across the eight CS3 rectangles, including all four same-width height comparisons. All eight came from one shot and this is an exploratory comparison. Occlusion, direct lighting, camera response, material transmission, reflections and color below the top surface can change the result. Gaussian blur widths are sensitivity scenarios in millimeters on the print, not calibrated viewing distances.

    python scripts/colorshift/rib_contrast.py overhead.jpg research/colorshift/cs3-print/CS3.layout.json research/colorshift/cs3-observations/landmarks.json > rib-contrast.json
    python scripts/colorshift/groove_light.py rib-contrast.json > groove-light.json
