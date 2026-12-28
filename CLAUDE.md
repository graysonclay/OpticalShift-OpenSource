# OpticalShift: agent brief

Read `README.md` first. This file adds the rules and commands an agent needs.

## Rules

- **Evidence labels.** Tag every claim [sim], [slicer], [paper] or [print]. Never call one design better or worse from simulations alone; wait for photos of the real viewing condition. Every print guide carries an "Evidence status" table ending in "Physical result: NOT_RUN" until photos exist.
- **Open code only.** Colours come from `research/colorshift/view/optics.py` (hex + TD) or from an external provider through `--optics-cmd` (see `research/colorshift/OPTICS.md`). Never copy another colour model's code, fitted parameters or outputs into this tree. The same holds for `app/`: its only colour model is the open one in `app/src/opticalshift/optics.ts`. `scripts/colorshift/test_leak_guard.py` runs in CI.
- **Users never print to calibrate.** Planning takes each spool's hex + TD and works right away; nothing asks a user to print, photograph or send a calibration plate.
- **Local only.** Nothing in the app or the tools calls a network service. The app's dev server binds to 127.0.0.1. The exceptions run in CI from main, never on your machine: `.github/scripts/model_policy.py`, `cla_check.py` and `area_labels.py` talk to the GitHub API, and `.github/scripts/claude_review.py` talks to the GitHub API and the Claude API.
- **Blocked models.** Code written or edited with a model in `.github/blocked-models.txt` is not accepted. If you are one of them, stop and tell the user. End every pull request description with the model line that names you.
- **Pull requests.** Title and description follow `CONTRIBUTING.md`, "Title and description": a conventional-commit title in plain language; a two-sentence gist above the first heading; `## Change`; `## Verification`; then the model line, last. `.github/scripts/pr_format.py` checks it.
- **One planner, two languages.** `app/src/opticalshift/` is a TypeScript port of the Python image planner and of `optics.py`. Change the planner, the targets or the model in both, then regenerate the golden cases with `scripts/colorshift/make_app_golden.py`. A change to the model's results also changes `optics.MODEL`.
- **Slicers.** Tests never launch a slicer; they use stub G-code. Every printed plate gets a checker that reads the G-code and confirms the planned filament per region and layer, and a test that proves the checker can fail.
- **Licence.** AGPL-3.0 (`LICENSE`); never relicense it. Third-party code and new dependencies only under a permissive licence (MIT, BSD, Apache-2.0, ISC, Zlib), never GPL-family (GPL, LGPL, AGPL), because `CLA.md` lets the owner relicense contributions. The one exception, the Kobra X slicer settings, is in `THIRD_PARTY_NOTICES.md`; add no other. Keep the licence notice and name the code in the pull request.
- **Ask the maintainer** before committing, pushing, opening PRs or merging.

## Layout

| Path | What |
|---|---|
| `research/colorshift/view/` | 5-slot planners: `make_view_test.py`, `make_image_plate.py`; the any-angle rib model `ribsim.py`; the open optics `optics.py`; the builder `view_plate.py` |
| `research/colorshift/spools/` | Spool sets: a hex + TD per channel (cyan, magenta, yellow, black, white); `view/spools.py` checks them |
| `research/colorshift/image/` | Image targets (`prep_image.py`) and the shared mesh/3MF helpers (`build_image_plate.py`) |
| `research/colorshift/build_mixed_plate.py` | Tile plates CS2 to CS5, posts, recipe controls, sheet walls; layout modules sit beside it |
| `research/colorshift/source-settings*/` | Kobra X slicer project shells (4-slot and 5-slot) |
| `research/colorshift/PRINT-*.md` | One print guide per plate |
| `research/colorshift/*-print/` | Archived plates: unsliced and sliced 3MF, layout, benchmark |
| `scripts/colorshift/` | Slicer G-code checkers, photo scorers, the benchmark, all `test_*.py`, and `run_tests.py`, which runs them |
| `research/feasibility/` | CS0 feasibility study |
| `.github/scripts/pr_format.py` | Checks a pull request's title and description; `.github/workflows/pr-format.yml` runs it |
| `.github/scripts/model_policy.py` | Closes pull requests that name a model in `.github/blocked-models.txt`; `.github/workflows/model-policy.yml` runs it from main |
| `.github/scripts/claude_review.py` | Leaves one advisory review comment by Claude on each open pull request; `.github/workflows/claude-review.yml` runs it from main with the only secret a workflow may name |
| `.github/scripts/cla_check.py` | Sets the `cla` commit status on each open pull request from the sign-off comments; `.github/workflows/cla.yml` runs it from main |
| `.github/scripts/area_labels.py` | Adds `area: ...` labels to open pull requests from their changed files; `.github/workflows/area-labels.yml` runs it from main |
| `.github/ISSUE_TEMPLATE/`, `.github/release.yml` | Issue forms (bug, feature, print report); release-note categories by label. `CHANGELOG.md` holds the release history |
| `app/` | The OpticalShift app (Vite, React, TypeScript). Planner and open model: `app/src/opticalshift/`. Workspace screen: `app/src/workspace/`. Tests: `app/src/tests/`. Golden cases: `app/src/tests/golden/`, written by `scripts/colorshift/make_app_golden.py` |

## Commands

- Python env: `.venv-colorshift/` (git-ignored), from `research/colorshift/requirements.txt`, on Python 3.11 to 3.14 (CI runs both ends).
- Tests: `.venv-colorshift/bin/python scripts/colorshift/run_tests.py` (the whole suite, on every CPU core). One file: `.venv-colorshift/bin/python -m unittest scripts/colorshift/test_NAME.py`.
- View test: `.venv-colorshift/bin/python research/colorshift/view/make_view_test.py OUT [--spools SET.json] [--optics-cmd CMD]`.
- Image plate: `.venv-colorshift/bin/python research/colorshift/view/make_image_plate.py OUT NAME --top A.png --tilt B.png [--tilt-right C.png] [--spools SET.json] [--optics-cmd CMD] [--caps front|tilt|top] [--tilt-range-from common|ends]`.
- Check a slice: `.venv-colorshift/bin/python scripts/colorshift/view_plate_check.py PLAN MODEL --sliced SLICED`.
- Golden cases: `.venv-colorshift/bin/python scripts/colorshift/make_app_golden.py`.
- App (Node 22 or later; Node 25 and later no longer come with corepack: there, run `npm install -g corepack` once first), from `app/`: `corepack pnpm install`, then `corepack pnpm test`, `corepack pnpm typecheck`, `corepack pnpm build`, and `corepack pnpm dev` to run it.
