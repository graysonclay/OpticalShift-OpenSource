# Sheet walls vs layer bands

Does a rib wall made of upright side-by-side sheets mix colour, and how does it compare with 0.08 mm layer bands? Every tile has identical ribs, floor and cap. Only the wall construction changes.

**File:** `sheet-wall-print/Sheet-walls-Kobra-X-sliced.3mf`. Open it in Anycubic Slicer Next, keep the saved settings and print plate 1 relief-up.

## Setup

| | |
|---|---|
| Printer | Kobra X, 0.4 nozzle, textured PEI, bed 60 °C |
| ACE slots | 1 cyan, 2 magenta, 3 yellow, 4 black (same as CS1-CS5) |
| Layers | 0.20 first layer (black only), then 0.08 |
| Plate | 88 x 120 mm, 3.8 mm tall; black base 4 layers (0.44 mm) |
| Slicer estimate | 3 h 52 min, 36.8 g including tower, 79 filament changes |

## Geometry (all tiles)

- 8 ribs per tile at a 3 mm pitch.
- Each rib is 1.26 mm wide, three 0.42 mm beads.
- 2.88 mm wall, the CS3 T5 height that gave the strongest printed shift.
- Yellow/magenta/yellow floor and cap, so every tile looks the same warm colour from above.

## Tiles

With UP pointing away, read rows left to right: T0-T2 at the back, T6-T8 at the front. "Left" means the face you see when looking from the left.

| Tile | Wall | Why |
|---|---|---|
| T0 | Layer bands C/M/M (the cool recipe) | Reference: the current method |
| T1 | Sheets M\|C\|M | Does cyan inside magenta make violet? |
| T2 | Sheets C\|M\|C | Does magenta inside cyan make violet? |
| T3 | Layer bands C/C/M | Second band dose, to compare with T2 |
| T4 | Sheets C\|M\|M | Left/right flip: cyan from the left, magenta from the right |
| T5 | Sheets C\|K\|M | Same flip, black divider in the middle |
| T6 | Pure magenta wall | Control |
| T7 | Pure cyan wall | Control |
| T8 | Sheets M\|M\|C | T4 mirrored: the flip must reverse |

## What to look at

Use soft fixed light. Look overhead, then about 45° from the left and from the right, at arm's length and at 1 m.

1. **Does sheet mixing work?** Compare T1 with T6 (pure magenta) and T0. If T1 looks the same as T6, the inner cyan does nothing. If T1 sits between T6 and T0, sheets mix. Do the same for T2 against T7 (pure cyan).
2. **Bands vs sheets:** which of T0, T1 and T2 gives the most convincing violet?
3. **Flip:** do T4 and T5 look cyan from the left and magenta from the right, and does T8 do the opposite?
4. **Look:** do any walls show visible fine banding up close (T0, T3) or seams between sheets (T1, T2, T4, T5, T8)?

Take one overhead photo and one from each 45° side, keeping the plate still, with exposure and white balance locked if you can. Add close-ups of any defects.

## Evidence status

- **Slicer:** Anycubic Slicer Next 2.0.0.3. `scripts/colorshift/sheet_walls.py` read the G-code and found the intended filament in every sheet of every layer of every rib: 9 tiles x 8 ribs x 3 sheets x 36 layers, no errors.
- **Only warning:** the same 60 °C bed advisory as earlier plates.
- **Model:** opaque rays show each outer sheet facing its view, about 50% of the tilted view (the warm cap is most of the rest). It cannot predict whether light through a 0.42 mm sheet mixes the colours. My ray model (ColorShift feasibility sim) guessed the outer sheet dominates; that guess is what this print tests.
- **Physical:** NOT_RUN.

Rebuild: `python build_mixed_plate.py source-settings sheet-wall-print/Sheet-walls.3mf --sheet-walls` from `research/colorshift`. Verify from the repo root: `python scripts/colorshift/sheet_walls.py research/colorshift/sheet-wall-print/Sheet-walls.3mf --sliced research/colorshift/sheet-wall-print/Sheet-walls-Kobra-X-sliced.3mf`.
