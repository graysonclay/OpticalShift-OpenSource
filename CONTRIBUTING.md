# Contributing to OpticalShift

Thanks for helping improve OpticalShift. This repository is the public AGPL-3.0 tree: plate generators, the any-angle rib model, the open hex + TD colour model, slicer and photo checkers, and the plates printed so far.

Only [@graysonclay](https://github.com/graysonclay) has merge access to `main`. Every outside change comes in through a pull request. @graysonclay reviews and merges.

Please read [CLA.md](CLA.md) before you open a pull request. The public tree stays AGPL-3.0.

## Contributor License Agreement (CLA)

Before your pull request can be merged, you must agree to the [Contributor License Agreement](CLA.md).

To sign, post a comment on your pull request with this exact line:

> `I agree to the CLA in CLA.md.`

If your pull request includes commits from more than one author, every author must post that comment on the PR. Please do not paste code patches in Issues for inclusion—submit them as a pull request so CLA sign-off is recorded.

## How to contribute

1. **Fork** [graysonclay/OpticalShift-OpenSource](https://github.com/graysonclay/OpticalShift-OpenSource) on GitHub.
2. **Clone** your fork and add this repository as `upstream`:

   ```sh
   git clone https://github.com/<your-username>/OpticalShift-OpenSource.git
   cd OpticalShift-OpenSource
   git remote add upstream https://github.com/graysonclay/OpticalShift-OpenSource.git
   ```

3. **Create a branch** from the latest `main`:

   ```sh
   git fetch upstream
   git checkout -b your-change-name upstream/main
   ```

4. **Make your change.** Keep pull requests focused. Do not add another colour model’s code, fitted parameters, or outputs to this tree. Colours come from `research/colorshift/view/optics.py` (hex + TD) or from an external local provider through `--optics-cmd` (see [research/colorshift/OPTICS.md](research/colorshift/OPTICS.md)).
5. **Run the Python test suite locally** (see below). GitHub Actions runs the same tests on pull requests.
6. **Push** the branch to your fork and **open a pull request** against `graysonclay/OpticalShift-OpenSource` `main`.
7. Fill in the pull request template, then post the CLA sign-off comment. @graysonclay will review. Only @graysonclay can merge to `main`.

## Run the tests locally

From the repository root, with Python 3.9 or later:

```sh
python3 -m venv .venv-colorshift
. .venv-colorshift/bin/activate
python -m pip install -r research/colorshift/requirements.txt
python -m unittest discover -s scripts/colorshift -p 'test_*.py' -v
```

On Windows, activate with `.venv-colorshift\Scripts\activate`.

The suite includes `scripts/colorshift/test_leak_guard.py`, which scans tracked files for private code, personal paths, and secrets. Tests never launch a slicer; they use stub G-code. Everything runs locally.

To generate a view-test plate after the tests pass:

```sh
python research/colorshift/view/make_view_test.py OUT --filaments research/colorshift/filaments/example-5slot.json
```

Replace the example filament file with your own spools’ hex and TD. Users never print, photograph, or send a calibration plate.

## Pull requests

- Target `main`.
- Describe what changed and why.
- Confirm the test suite passed locally.
- Post the CLA sign-off comment required by [CLA.md](CLA.md).
- Keep the AGPL-3.0 [LICENSE](LICENSE) unchanged.

Security reports do not belong in public issues or pull requests. See [SECURITY.md](SECURITY.md).

## Licence

By contributing, you agree that your contribution is licensed under AGPL-3.0 in this repository, and you agree to [CLA.md](CLA.md).
