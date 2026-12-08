# OpticalShift: agent brief

Read `README.md` first. This file adds the rules and commands an agent needs.

## Rules

- **Evidence labels.** Tag every claim [sim], [slicer], [paper] or [print]. Never call one design better or worse from simulations alone; wait for photos of the real viewing condition. Every print guide carries an "Evidence status" table ending in "Physical result: NOT_RUN" until photos exist.
- **Open code only.** Colours come from `research/colorshift/view/optics.py` (hex + TD) or from an external provider through `--optics-cmd` (see `research/colorshift/OPTICS.md`). Never copy another colour model's code, fitted parameters or outputs into this tree. `scripts/colorshift/test_leak_guard.py` runs in CI.
- **Users never print to calibrate.** Planning takes filament hex + TD and works right away; nothing asks a user to print, photograph or send a calibration plate.
- **Local only.** Nothing here calls a network service.
- **Slicers.** Tests never launch a slicer; they use stub G-code. Every printed plate gets a checker that reads the G-code and confirms the planned filament per region and layer, and a test that proves the checker can fail.
- **Licence.** AGPL-3.0 (`LICENSE`). Only add code under a licence compatible with it, and never relicense it.
- **Ask the maintainer** before committing, pushing, opening PRs or merging.

## Layout

| Path | What |
|---|---|
| `research/colorshift/view/` | 5-slot planners: `make_view_test.py`, `make_image_plate.py`; the any-angle rib model `ribsim.py`; the open optics `optics.py`; the builder `view_plate.py` |
| `research/colorshift/filaments/` | Filament files (hex + TD per slot) |
| `research/colorshift/image/` | Image targets (`prep_image.py`) and the shared mesh/3MF helpers (`build_image_plate.py`) |
| `research/colorshift/build_mixed_plate.py` | Tile plates CS2 to CS5, posts, recipe controls, sheet walls; layout modules sit beside it |
| `research/colorshift/source-settings*/` | Kobra X slicer project shells (4-slot and 5-slot) |
| `research/colorshift/PRINT-*.md` | One print guide per plate |
| `research/colorshift/*-print/` | Archived plates: unsliced and sliced 3MF, layout, benchmark |
| `scripts/colorshift/` | Slicer G-code checkers, photo scorers, the benchmark, and all `test_*.py` |
| `research/feasibility/` | CS0 feasibility study |

## Commands

- Python env: `.venv-colorshift/` (git-ignored), from `research/colorshift/requirements.txt`.
- Tests: `.venv-colorshift/bin/python -m unittest discover -s scripts/colorshift -p 'test_*.py'`.
- View test: `.venv-colorshift/bin/python research/colorshift/view/make_view_test.py OUT [--filaments FILE] [--optics-cmd CMD]`.
- Image plate: `.venv-colorshift/bin/python research/colorshift/view/make_image_plate.py OUT NAME --top A.png --tilt B.png [--tilt-right C.png]`.
- Check a slice: `scripts/colorshift/view_plate_check.py PLAN MODEL --sliced SLICED`.
