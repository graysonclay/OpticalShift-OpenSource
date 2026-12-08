# CS-0 print sheet

**File:** `CS0-ColorShift-Kobra-X-sliced.3mf`. Open it in Anycubic Slicer Next and print plate 1. If the slicer asks to re-slice, keep the file's settings.

## Setup

| Setting | Value |
|---|---|
| Printer | Kobra X with ACE, 0.4 nozzle, textured PEI |
| Slot 1 / 2 / 3 / 4 | Cyan / Magenta / Yellow / Black |
| Layers | 0.20 first layer (black base only), then 0.08 |
| Size | 88 x 85 x 2.36 mm, centred, relief face-up |
| Predicted | 1 h 28 min, 20.6 g including prime tower (slicer prediction, not print-confirmed) |

Check the slot order before starting: this plate uses C/M/Y/K in slots 1-4, not the CMY arrangement with magenta in slot 4.

## Tiles

Ridges run front-to-back when "UP" reads correctly, with the arrow pointing to the back of the bed.

| Tile | What it is | From the left | From the right |
|---|---|---|---|
| T0 | Control: 2 mm teeth, all magenta | Magenta | Magenta |
| T1 | 2 mm teeth, 0.6 skin, black core | Magenta | Yellow |
| T2 | Same teeth | Cyan | Magenta |
| T3 | 3 mm teeth, 0.84 skin | Magenta | Yellow |
| T4 | Magenta ribs on yellow floor, 1.26 mm period (head-on: yellow and magenta stripes) | Mostly magenta | Mostly magenta |
| T5 | Flat control: magenta over yellow | Same | Same |

## Checking it

Peel it and hold it with "UP" readable. Look from about 45° left, then 45° right, then head-on, at arm's length and at 1 m, under soft room light.

1. Do T1 or T2 read as two different colours left vs right, while T0 and T5 don't?
2. Do you accept how the stripes look at arm's length and at 1 m? This is a judgement by eye; no score overrides it.
3. Are ribs and teeth intact, without blobs or strings?

Take one photo each from left, right and head-on, plus a close-up of any defect. If all three pass, go on to the tilt-rig photos for rule 4. If any fail, stop there rather than going finer.

## Evidence status

- Slicer: Anycubic Slicer Next 2.0.0.3; cross-sections rebuilt from the G-code (`CS0-gcode-cross-sections.png`, `CS0-gcode-top-view.png`). These are slightly wider than real beads.
- Nothing here is print-confirmed. T4 side views depend on the ribs hiding the floor, which is untested.
