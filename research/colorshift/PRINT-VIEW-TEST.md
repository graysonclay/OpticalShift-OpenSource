# OpticalShift view test

This plate tests two ideas from Perroni-Scharf & Rusinkiewicz, "Constructing Printable Surfaces with View-Dependent Appearance" (SIGGRAPH 2023):

1. **Predicting every angle.** Their occlusion model traces which parts of a ridged surface you see from any direction. `view/ribsim.py` applies it to our ribs, so the plate comes with predictions from 30° to 60° each way, not only at 45°.
2. **Clear filament mixes the two tilt images.** They saw colours bleed between views because light passes through thin bars. Our split ribs give each tilt image one 0.42 mm bead, and many filaments are quite clear. So from the left you partly see through the left bead into the right one. Three panels test a core bead between the two faces.

It is planned for a 5-slot set: 1 Blue, 2 Pink, 3 Yellow, 4 Black, 5 White. Give your own spools' hex and TD in a spool set (see `spools/example-5slot.json`); the colours are predicted by the open optics model (`view/optics.py`, see [OPTICS.md](OPTICS.md)).

## The three panels

Every panel shows the same three images. Panels are numbered 1, 2 and 3 on the front strip, left to right:

- **Straight down:** a pink disc.
- **From the L side:** a dark L on yellow, in the left half of the panel.
- **From the R side:** a dark R on blue, in the right half of the panel.

The letters sit in different halves on purpose. A ghost of the R in the left view, or of the L in the right view, lands on plain background, where it is easy to see.

| Panel | Rib | What it tests |
|---|---|---|
| 1 | 2 beads (0.84 mm): left face, right face | The current split design |
| 2 | 3 beads (1.26 mm): left face, **White** core, right face | A white core: blocks the other face and brightens the walls |
| 3 | 3 beads (1.26 mm): left face, **Black** core, right face | A black core: blocks the other face but darkens the walls |

All panels share these settings:
- ribs 36 layers tall on a 3 mm pitch;
- a 4-layer planned cap on 4 layers of black;
- 12-layer planned floors on a 0.44 mm black base;
- each panel 36 × 30 mm (12 ribs × 30 rows).

## The wall tiles

A row of five small tiles sits behind the panels (the far side, away from the numbers). Left to right they are Blue, Pink, Yellow, Black and White, in slot order. Each is 4 ribs × 10 rows (12 × 10 mm), with the panels' 2-bead ribs. Each rib is one filament from the floor to the top, with no black layers and no planned cap, and the groove floors are black.

They measure the one input every wall planner guesses: what a wall of each filament looks like from the side. Straight down, a tile shows its filament's cap over the black floor. Tilted past about 37°, the floor is hidden and you see the cap plus the side of the wall. The cap shares the view in the same proportion at every angle (0.28), so the wall alone is, in linear light:

    wall = floor + (tilted - straight down) / 0.72

`floor` is the Black tile seen straight down. Comparing these walls with the simulation fits `behind`, the brightness showing through the rib from behind, which is otherwise a guess.

## Print

| Setting | Value |
|---|---|
| File | `OUT/ViewTest.3mf` from the command below, sliced by you |
| ACE slots | 1 Blue, 2 Pink, 3 Yellow, 4 Black, 5 White; all "Anycubic PLA @Anycubic Kobra X 0.4 nozzle" |
| Printer | Kobra X, 0.4 mm nozzle; 0.20 mm first layer, 0.08 mm after |
| Plate | 128 × 62 mm, 4.28 mm tall |
| Slicer estimate | about 5 h and 60 g for this geometry (the wall tiles add about 1 h: each needs its filament in all 36 rib layers). Your stacks change it a little. |

Print it relief-up. Don't peel it and turn it over: the relief is the side you look at.

## Photos to take

Hold the plate with the UP arrow pointing away, so the ribs run away from you. Use even light, with all three panels and the five wall tiles in every shot:

1. Straight down.
2. From the L side at about 30°, 45° and 60° from straight down: tilt the plate so you look across the ribs from the L side.
3. The same three from the R side.

For each shot, note roughly what you see: the letter, a ghost of the other letter, and the pink disc. The wall tiles need nothing written down; their colours come from the photos. A phone photo at arm's length is enough. ProRAW is better.

## What the simulation predicts

`make_view_test.py` prints and saves (`ViewTest.plan.json`, `sim`) the predicted letter contrast, ghost and pink-disc showing per panel, side and angle, for `behind` 0, 0.2 and 0.4, and draws them in `ViewTest-preview.png`. All of it is [sim] from the open model. What to expect in general:

- **Panel 1:** both letters from either side: the far bead shows through the near one.
- **Panel 2:** a cleaner letter and brighter walls; the white core blocks the far bead.
- **Panel 3:** separation as clean as panel 2, but darker walls and fainter letters.
- **The pink disc shows in every tilt view.** The cap tops always cover rib/pitch of the view: 28% on panel 1 and 42% on panels 2 and 3.
- **Angle:** letters are strongest between about 35° and 45°. They fade by 60°, where only the top 13–16 layers of the face show and half or more of those are cap and black. Below about 37° (31° on panels 2 and 3) the groove floor starts to show.
- **Black under the cap.** A translucent black lets the wall show through the cap. The planner refuses to build if 4 black layers leave more than 4 dE00 of wall showing; use a more opaque black (a lower TD) or raise `k_under` in `GEOMETRY` (`make_view_test.py`).

## Make it again

From the repository root:

    .venv-colorshift/bin/python research/colorshift/view/make_view_test.py OUT [--spools SET.json] [--optics-cmd CMD] [--behind 0.2]

This plans the stacks and walls with the optics provider (the open model by default), simulates every angle into `ViewTest-preview.png` and `ViewTest.plan.json` (`sim`), and builds `ViewTest.3mf` with `view/view_plate.py` from the 5-slot shell in `source-settings-5slot/`. Then slice it in Anycubic Slicer Next (arrange and orient off) and check the slice:

    PYTHONPATH=scripts/colorshift .venv-colorshift/bin/python scripts/colorshift/view_plate_check.py OUT/ViewTest.plan.json OUT/ViewTest.3mf --sliced OUT/ViewTest-Kobra-X-sliced.3mf

## Evidence status

| Evidence | Status |
|---|---|
| Caps and floors | [sim] The open hex + TD model (`view/optics.py`): Kubelka-Munk layers from each filament's hex and TD, viewed from the top on an opaque black backing. Five general constants are fitted to photos of flat printed swatches ([OPTICS.md](OPTICS.md)); nothing is fitted to photos of this plate. |
| Wall colours | [sim] Each wall layer is modelled as a horizontal row of beads seen side-on: far face, then core, then near face, each 5 layers of 0.08 mm (0.40 mm against the 0.42 mm bead). Behind the rib is a flat reflectance of 0.2. Not validated: light also enters from above and from the neighbouring ribs, and the bead shape is ignored. |
| Angle model | [sim] An orthographic occlusion model after Perroni-Scharf & Rusinkiewicz (2023, section 3). Shadows, gloss and light bouncing between ribs are not modelled. |
| Mixing between tilt images | [sim] Panels 1–3 are the test. The sheet-wall plate printed earlier was judged worse for mixing, which fits panel 1's prediction. |
| Wall tiles | [sim] The same wall model as the panels. Physical: NOT_RUN. |
| Toolpaths | `view_plate_check.py` checks a slice cell by cell and layer by layer. Its tests run on stub G-code and prove it flags a swapped core and a swapped wall tile. |
| Solids | Every box is a closed prism, and the builder refuses any plate where two boxes share volume. |
| Physical result | NOT_RUN. No verdict until the photos exist. |
