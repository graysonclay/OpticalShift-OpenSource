# ColorShift: feasibility and plan

2026-10-31. **CS-0 approved and built (see `cs0/PRINT-CS0.md`).** Later prints are in `research/colorshift/`.

Evidence labels: **[sim]** my model, **[slicer]** slicer check, **[paper]** published, **[print]** none yet.

## Bottom line

- A flat colour stack can't do this. The refraction-corrected path at 60° is only 1.22x longer, which moves colour about 2.4 dE00 on average (p95 3.1) [sim, open model]. The concept's stack won't shift visibly.
- Surface relief can. Each ridge has two faces in different filaments, and tilting hides one and shows the other. Modelled shift at ±45° is large, well above the flat-stack change even with a pessimistic 30% crosstalk guess [sim].
- **It is a fine stripe pattern.** Neighbouring ridges are different colours on purpose, and the stripes will be visible at hand distance.
- The real result will be a two-view flip along one tilt axis with few colours. It is not a smooth warm/cool shift on a photo in any direction.

## Mechanisms

| Mechanism | Physically real? | Printable on Kobra X? | Stripes or pattern? | Verdict |
|---|---|---|---|---|
| Sawtooth relief: two flanks, black core | Yes. Occlusion needs no pigment trick | Sliced OK [slicer] | **Yes** | Best image route |
| Louver: ribs over a different floor colour | Yes. Head-on vs tilted, same both ways | Sliced OK [slicer] | Yes | Simplest, one flip only |
| Two-sided upright rib, black divider | Yes | Period 2.1 mm, 3 beads wide | Yes | Coarser than sawtooth, weaker in M/Y |
| Print standing on edge (period 0.7-1.3 mm in Z) | Yes, large [sim] | Unproven: tall thin part, a change on nearly every layer | Yes | Hold. Finest stripes, but no image across layers yet |
| Flat stack only | About 2 dE00 [sim] | Yes | No | Dead |
| Chameleon/interference filament as top layer | Yes [vendor/patent], not tested here | Needs a special spool | **No** | Only no-pattern route. Shifts the whole surface, gives no second image |
| Dual-colour silk filament | Yes on walls [CNC Kitchen] | Depends on toolpath direction, which a 3MF can't control; stripes on top surfaces | Stripes anyway | Reject |
| Lenticular lens / barrier grid | Yes, with clear optical parts | FDM clear is hazy; needs sub-bead interlacing | Yes | Reject |

Closest published work: Perroni-Scharf & Rusinkiewicz (SIGGRAPH 2023) built self-occluding coloured bars on a **Stratasys J55 PolyJet at 300 dpi**, not FDM. They report colour mixing between views from material translucency, worse at narrow bars. Two views separated cleanly only beyond about 40° elevation or 60° azimuth. I found no published FDM demonstration.

## Limits

- **Period:** 0.42 mm line width sets the floor. Louver 1.26 mm (rib 0.42 + gap 0.84); sawtooth about 2 mm with a black core. The 0.25 nozzle gives about 0.81 mm louver [slicer, not printed].
- **Slicer check:** PrusaSlicer at 0.08 kept all 14 ribs on both nozzles and every tooth, single-body test only. A 3 mm tooth lost its top 0.16 mm. Multi-body and Anycubic Slicer Next are still untested.
- **Stripes:** at 300 mm, 2 mm is 2.6 cycles/degree, near peak human sensitivity. Colour stripes blur out past about 1.3 m (11-12 c/deg limit) and light/dark ones past about 3.4 m (30 c/deg). 1.26 mm period: about 0.8 m and 2.2 m. Tilted views show mostly one face, so head-on is the worst view.
- **Image resolution:** one view pixel per tooth across the ridges, so a 100 mm print gives about 50 columns per view.
- **Colour:** a flank is one or two beads deep, so expect a handful of colours per view, not the full gamut of flat stacks. A layer model fitted to flat 0.08 mm stacks seen from above can't predict this.
- **Orientation:** the relief must print face-up and needs an orientation mark.
- **Model gaps [sim]:** no shadowing in grooves, gloss, refraction at flanks, rounded beads or light spreading sideways. Side-on colour is extrapolated from layer slabs. The 30% crosstalk is a guess. Treat the numbers as a ranking only.

## Smallest test print: CS-0

No image: flat tiles only, built by a standalone script.

- **Plate:** 6 tiles of 25 x 25 mm, plus an arrow and "UP" text moulded in the relief.
- **Settings:** Kobra X, 0.4 nozzle, 0.08 layers, C/M/Y/K spools, face-up, peeled after printing.

| Tile | Geometry | Purpose |
|---|---|---|
| T0 | Sawtooth P2 H1, **both flanks magenta** | Control: same relief, shift must be near 0 |
| T1 | Sawtooth P2 H1, magenta/yellow, skin 0.6, black core | Main candidate |
| T2 | Same, cyan/magenta | Warm/cool pair |
| T3 | Sawtooth P3 H1.5, magenta/yellow | Coarser: more colour, more stripe |
| T4 | Louver: magenta ribs on yellow floor, P1.26 H1 | Finest period |
| T5 | Flat magenta/yellow stack | Flat control |

**Pass rules, fixed before printing:**
1. By eye at 45° left vs right, T1 or T2 reads as two different colours while T0 and T5 do not.
2. The stripes look acceptable at arm's length and at 1 m. This is a judgement by eye; no score overrides it.
3. Ribs and teeth are intact, without blobs or strings.
4. Only if 1-3 pass: tilt-rig ProRAW photos. T1/T2 must show at least 10 dE across ±45°, and T0 at most 2.

**Fail:** stop. The plan doesn't get reworked into a finer pattern.

## After CS-0

1. **CS-1, a two-image plate:** one small logo pair, still from a script. Proves a recognisable flip, not just colour.
2. **CS-2, flank colour measurement:** a coupon to measure real face colours, so predictions come from print data.

## Sources

- [Perroni-Scharf & Rusinkiewicz 2023](https://arxiv.org/abs/2306.07449)
- [CNC Kitchen on dual-colour filament](https://www.cnckitchen.com/blog/dual-color-dichromatic-3d-printing-filament)
- [Colour shift pigments patent US10124530](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10124530)
- [Isoluminant grating limits](https://pmc.ncbi.nlm.nih.gov/articles/PMC1309545)
- [Siegwardt 2024, iridescent FDM filaments](https://universaar.uni-saarland.de/bitstream/20.500.11880/39295/1/Advanced%20Optical%20Materials%20-%202024%20-%20Siegwardt%20-%20Filaments%20for%203D%20Printing%20of%20Iridescent%20Structural%20Colors.pdf)
- Sim code: `sim/` beside this file. `python research/colorshift/view/optics.py slabs research/feasibility/sim/slabs.json` writes per-layer slabs from the open hex + TD model; then run `ridge.py slabs.json` and `flat.py` in `sim/` for the numbers per candidate.
