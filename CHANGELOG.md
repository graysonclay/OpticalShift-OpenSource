# Changelog

Notable changes to OpticalShift, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases are tagged `vX.Y.Z` on `main` (see "Releases" in [CONTRIBUTING.md](CONTRIBUTING.md)). Unless a line says otherwise, results are [sim].

## [Unreleased]

### Added

- Contributor tooling: YAML issue forms (bug, feature, print report) with required fields, questions routed to GitHub Discussions, a scheduled `cla` status check that reads the sign-off comments, automatic `area: ...` labels on pull requests, release-note categories, and this changelog.
- Docs: how the automated review, the `cla` check, area labels, releases and the leak guard work for contributors, where the slicer settings come from (`THIRD_PARTY_NOTICES.md`), and the licence rule for third-party code (permissive licences only, never GPL-family).

### Changed

- CI answers sooner with the same tests: `scripts/colorshift/run_tests.py` runs the Python suite on every CPU core, the plate benchmarks run beside the tests and report even when a test fails, and the Python image planner's wall search no longer scores moves it cannot make. The plans are the same.
- The open colour model is `open-km-td-v3` (now `v3.1`, which predicts the same colours): the same textbook layers, with five general constants fitted to photos of flat swatches in four brands instead of none. Leaving each brand out in turn, predictions are 6 to 10 dE00 closer on three brands and 1 closer on the fourth. In one side-by-side print, colours seen straight down came out clearly closer (24 chips: about 19 to 12 dE00); the tilted picture did not improve. `OPTICS.md` has the results and their limits.
- Floors and caps use the closest colour the spools can print. The search used to drop good matches, mostly for saturated colours, before it compared them properly: over the three golden cases the mean floor error falls from 6.2 to 5.1, 6.2 to 5.1 and 4.1 to 3.9 dE00. [sim]
- The Python tools need Python 3.11 or later, because the pinned Pillow 13 does. CI also tests Python 3.14 and Node 26.
- Two more models are on the blocked list: Grok 4.5 and Grok 4.6.
- The docs say how to get corepack on Node 25 and later, and that the scheduled pull request jobs usually take a few hours.
- The app is built with React 19, TypeScript 7, Vite 7 and Vitest 5. It looks and works the same.
- CI hardening: GitHub Actions pinned to full commit SHAs, dependency update automation, and tighter limits on what the scheduled jobs that hold a token or the review key may do and spend.
- The code of conduct is now the Contributor Covenant 2.1, with a route for reports about the maintainer. The security policy names the supported versions and a 7-day acknowledgement aim.
- The README links to CMYKForge, the photo-to-print app OpticalShift comes from.
- Python 3.13 and 3.14 install from wheels: `requirements.txt` uses newer numpy and shapely from 3.13.

### Fixed

- Export no longer fails with "Maximum call stack size exceeded" on large plates with a different picture for each side.
- Large plates leave room for the prime tower: the plate moves right or forward when it has to, and a width that leaves no room is refused with the widest one that fits (200 mm for a square picture). The tower is saved where all of it is on the bed. [slicer] for the tower's size, from the archived slices; no 5-slot image plate has been sliced yet.
- Spools that reach almost one lightness no longer turn light and dark round in the tilt picture: it comes out in one even lightness. [sim]
- A tilt picture with little or no contrast keeps its own lightness instead of being stretched: a plain white one is planned light, not at the darkest colour the walls reach. [sim]
- The `cla` check no longer takes a sign-off line marked as a quote or as code for an agreement when the comment says anything else.
- The leak guard also reads new files before you `git add` them, and the staged copy of a file you have since changed. Until now a local run passed over both.
- The Python tests re-plan all three golden cases, so a change to the split-tilt planner cannot pass unnoticed.
- The app no longer reloads and loses your pictures the first time you add a second one after installing, its buttons are no longer covered in a narrow window, and the preview redraws when the window changes size.
- App fixes found in an audit of the app's planner, workspace and build.
- The image plate and view test slice checkers read plain `.gcode` files, two-digit tool numbers and tool changes with a comment, ask which plate to check when a 3MF holds several (`--plate N`) instead of taking the first, and name a missing sliced file instead of stopping with a traceback.
- Python planner and checker fixes found in the same audit, including the G-code checkers and their tests.
- CI checks that the review job's locked packages match their hashes, so an update that would stop the automated reviews cannot be merged.

## [0.1.0] - 2026-12-20

The first public release.

### Added

- The OpticalShift app (`app/`): pictures, five spools (hex + TD) and a width in; a simulated tilt preview and a Kobra X 5-slot 3MF out. It runs locally in the browser.
- The 5-slot planners: the view test (`make_view_test.py`) and image plates (`make_image_plate.py`), the any-angle rib model, and the open hex + TD colour model (`optics.py`, with its TypeScript twin `optics.ts`). Golden cases keep the Python and TypeScript planners in step.
- Slicer G-code checkers, photo scorers and the plate benchmark, with tests that use stub G-code.
- Print guides for the view test, CS1 to CS5, posts, recipe controls and sheet walls; archived unsliced and sliced plates; CS3 observations with photos [print].
- Contribution scaffolding: CONTRIBUTING.md, the CLA, the code of conduct, the security policy, the pull request format check, the blocked-model policy and the Claude review.

[Unreleased]: https://github.com/graysonclay/OpticalShift-OpenSource/compare/444b825d9d346d19816c647038f234417f097d1f...HEAD
[0.1.0]: https://github.com/graysonclay/OpticalShift-OpenSource/tree/444b825d9d346d19816c647038f234417f097d1f
