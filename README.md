# OpticalShift

OpticalShift makes FDM prints that show one colour or image straight on and another when you tilt them across raised ribs. This repository holds the app, the plate generators, an any-angle rib model, an open colour model for filament layers, slicer and photo checkers, and the plates printed so far.

## How it works

- **A flat colour stack can't shift.** Tilting a flat print changes its colour by only about 2 dE [sim]. The effect needs relief.
- **Ribs make the shift.** Ribs run front to back. Straight down you see the rib caps and the groove floors. Tilted about 45° across the ribs, the floors are hidden and you see the cap tops plus the wall facing you.
- **Current geometry:** ribs 0.84 mm wide (two beads) on a 3 mm pitch, 36 layers of 0.08 mm tall, on a 12-layer floor and a 0.44 mm black base. Caps and floors are planned colour stacks; rib walls are layer sequences chosen for the tilt colour.
- **Evidence labels:** every claim is tagged [sim], [slicer], [paper] or [print]. Simulations rank designs; only photos of real prints decide.

## What's here

- **App:** [`app/`](app/) is the OpticalShift app (Vite, React and TypeScript). You give it pictures, five spools (a hex and a TD each) and a width. It shows a simulated tilt preview (Front, Left, Right, 0 to 60°) and exports a Kobra X 5-slot 3MF. The planner is `app/src/opticalshift/`, a TypeScript port of `research/colorshift/view/make_image_plate.py`. Colours come from the open hex + TD model (`app/src/opticalshift/optics.ts`, the same model as `view/optics.py`). It runs in your browser on your own computer, binds to 127.0.0.1 and calls no network service. There is no packaged desktop installer in this repository. Every preview is [sim].
- **View test (5-slot):** [print guide](research/colorshift/PRINT-VIEW-TEST.md). Predicts every tilt angle with an occlusion model after Perroni-Scharf & Rusinkiewicz (SIGGRAPH 2023), tests whether a white or black core bead stops the two tilt images mixing through clear filament, and measures each filament's side-on wall colour on five single-filament tiles ([generator and model](research/colorshift/view/), [checker](scripts/colorshift/view_plate_check.py)).
- **Image plates (5-slot):** `research/colorshift/view/make_image_plate.py` turns one image for straight down and one (or two) for the tilt into a Kobra X plate. It takes a spool set (`--spools`), a cap mode (`--caps front|tilt|top`, front is the default) and the lightness range for the tilt image (`--tilt-range-from common|ends`).
- **Reference cases:** `scripts/colorshift/make_app_golden.py` writes the cases in `app/src/tests/golden/`. They hold the Python planner and the app's planner to the same results.
- **Open optics:** [OPTICS.md](research/colorshift/OPTICS.md). The planners take each spool's hex colour and TD and predict layer colours with a simple Kubelka-Munk model (`view/optics.py`). Any other colour model can plug in as a local command.
- **Printed and earlier plates:** [CS3 observations and photos](research/colorshift/cs3-observations/) (CS3 showed a visible shift), [CS4](research/colorshift/PRINT-CS4.md), [CS5](research/colorshift/PRINT-CS5.md), [sheet walls](research/colorshift/PRINT-SHEET-WALLS.md) (printed; judged worse than layer bands), [posts](research/colorshift/PRINT-POSTS.md), [recipe controls](research/colorshift/PRINT-RECIPE-CONTROLS.md), and the [CS0 feasibility study](research/feasibility/PLAN.md).
- **Benchmark:** [guide](research/colorshift/README.md).

## Run it

### Python tools

From the repository root, with Python 3.11 to 3.14 (CI runs both ends):

```sh
python3 -m venv .venv-colorshift
. .venv-colorshift/bin/activate
python -m pip install -r research/colorshift/requirements.txt
python scripts/colorshift/run_tests.py
python research/colorshift/view/make_view_test.py OUT --spools research/colorshift/spools/example-5slot.json
```

Replace the example spool set with your own: a name, hex and TD for each channel (cyan, magenta, yellow, black, white). Slice the 3MF in Anycubic Slicer Next with arrange and orient off, then check the slice with `.venv-colorshift/bin/python scripts/colorshift/view_plate_check.py PLAN MODEL --sliced SLICED`. Everything runs locally.

### App

You need Node 22 or later. Node 25 and later no longer come with corepack, so there run `npm install -g corepack` once first. Then:

```sh
cd app
corepack pnpm install
corepack pnpm dev
```

Then open the address it prints (http://127.0.0.1:5173). Other commands, also from `app/`:

- **Tests:** `corepack pnpm test`
- **Type-check:** `corepack pnpm typecheck`
- **Build:** `corepack pnpm build`

See [app/README.md](app/README.md) for more.

### CI

GitHub Actions runs two workflows on pushes and pull requests to main. Their checks are the ones `main` requires:

- **ColorShift regression gate** (`colorshift.yml`): the Python tests on Linux and Windows (Python 3.11) with the plate benchmarks. The `colorshift` check passes only when the Linux tests, the benchmarks and, on a pull request, the base branch's leak guard all did. The same tests also run on Python 3.14, which `main` does not require.
- **OpticalShift app** (`app.yml`): the app's type-check, tests and build on Node 22 and 24, and on Node 26, which `main` does not require.

Five more workflows look at pull requests themselves. All but the first run on a schedule from main and never check out or run a pull request's code:

- **Pull request format** (`pr-format.yml`) checks the title and description against [CONTRIBUTING.md](CONTRIBUTING.md). It is advice, not a required check.
- **Claude review** (`claude-review.yml`) leaves one "Automated review" comment on each open pull request that is not a draft, usually within a few hours (GitHub starts scheduled jobs late). It does not approve or block. It is the only workflow that holds a secret, the Claude API key.
- **Model policy** (`model-policy.yml`) labels `blocked-model` and closes a pull request that names a model on [.github/blocked-models.txt](.github/blocked-models.txt). It posts no comment, and leaves every other pull request alone.
- **CLA** (`cla.yml`) sets the `cla` status on each open pull request: green once every author has posted the sign-off comment from [CLA.md](CLA.md).
- **Area labels** (`area-labels.yml`) adds `area: ...` labels to open pull requests from the files they change.

Releases are tagged `vX.Y.Z` on main; see [CHANGELOG.md](CHANGELOG.md) and "Releases" in [CONTRIBUTING.md](CONTRIBUTING.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to fork the repository, run the tests, and open a pull request. Only [@graysonclay](https://github.com/graysonclay) merges to `main`. Contributors agree to [CLA.md](CLA.md).

## CMYKForge

OpticalShift is a project from the maker of [CMYKForge](https://cmykforge.org), a separate paid app for Windows, macOS and Linux that turns photos into full-colour prints on multi-material FDM printers. OpticalShift does not need it.

## Support

A voluntary donation helps fund open-source Project OpticalShift development and CI hardware: [donate via Stripe](https://donate.stripe.com/cNi14na680mLbJb7ngdIA0e). A donation includes no licence. OpticalShift remains available under AGPL-3.0.

## Licence

Copyright (C) 2026 graysonclay. OpticalShift is free and open-source software under the [GNU Affero General Public License v3.0](LICENSE): you may use, study, change and share it, and sell prints made with it. Anyone who distributes it, or a changed version, or runs a changed version as a network service, must release their source under the same licence. The Kobra X slicer settings come from another project: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
