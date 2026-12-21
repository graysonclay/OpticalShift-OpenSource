# Changelog

Notable changes to OpticalShift, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases are tagged `vX.Y.Z` on `main` (see "Releases" in [CONTRIBUTING.md](CONTRIBUTING.md)). Unless a line says otherwise, results are [sim].

## [Unreleased]

### Added

- Contributor tooling: YAML issue forms (bug, feature, print report) with required fields, questions routed to GitHub Discussions, a scheduled `cla` status check that reads the sign-off comments, automatic `area: ...` labels on pull requests, release-note categories, and this changelog.
- Docs: how the automated review, the `cla` check, area labels, releases and the leak guard work for contributors, and the licence rule for third-party code (permissive licences only, never GPL-family).

### Changed

- CI hardening: GitHub Actions pinned to full commit SHAs, dependency update automation, and tighter limits on what the scheduled jobs that hold a token or the review key may do and spend.
- The code of conduct is now the Contributor Covenant 2.1, with a route for reports about the maintainer. The security policy names the supported versions and a 7-day acknowledgement aim.
- Python 3.13 and 3.14 install from wheels: `requirements.txt` keeps the old pins for 3.9 to 3.12 and uses newer numpy and shapely from 3.13.

### Fixed

- App fixes found in an audit of the app's planner, workspace and build.
- Python planner and checker fixes found in the same audit, including the G-code checkers and their tests.

## [0.1.0] - 2026-12-20

The first public release.

### Added

- The OpticalShift app (`app/`): pictures, five spools (hex + TD) and a width in; a simulated tilt preview and a Kobra X 5-slot 3MF out. It runs locally in the browser.
- The 5-slot planners: the view test (`make_view_test.py`) and image plates (`make_image_plate.py`), the any-angle rib model, and the open hex + TD colour model (`optics.py`, with its TypeScript twin `optics.ts`). Golden cases keep the Python and TypeScript planners in step.
- Slicer G-code checkers, photo scorers and the plate benchmark, with tests that use stub G-code.
- Print guides for the view test, CS1 to CS5, posts, recipe controls and sheet walls; archived unsliced and sliced plates; CS3 observations with photos [print].
- Contribution scaffolding: CONTRIBUTING.md, the CLA, the code of conduct, the security policy, the pull request format check, the blocked-model policy and the Claude review.

[Unreleased]: https://github.com/graysonclay/OpticalShift-OpenSource/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/graysonclay/OpticalShift-OpenSource/releases/tag/v0.1.0
