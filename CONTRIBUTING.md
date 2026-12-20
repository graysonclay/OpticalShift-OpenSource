# Contributing to OpticalShift

Thanks for helping improve OpticalShift. This repository is the public AGPL-3.0 tree: the app, plate generators, the any-angle rib model, the open hex + TD colour model, slicer and photo checkers, and the plates printed so far.

Only [@graysonclay](https://github.com/graysonclay) has merge access to `main`. Every outside change comes in through a pull request. @graysonclay reviews and merges.

Please read [CLA.md](CLA.md) before you open a pull request. The public tree stays AGPL-3.0.

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Report a bug or suggest a change.** Open an [issue](https://github.com/graysonclay/OpticalShift-OpenSource/issues). For a larger change, open an issue first so the approach can be agreed before you write it.
- **Print a plate and photograph it.** Almost everything here is [sim]. Photos of a real print under the real viewing condition are the evidence the project needs most.
- **Fix or improve the code.** Issues labelled `good first issue` or `help wanted` are a good place to start.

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

4. **Make your change.** Keep pull requests focused. Do not add another colour model’s code, fitted parameters, or outputs to this tree. Colours come from `research/colorshift/view/optics.py` (hex + TD), from its TypeScript twin `app/src/opticalshift/optics.ts`, or from an external local provider through `--optics-cmd` (see [research/colorshift/OPTICS.md](research/colorshift/OPTICS.md)).
5. **Run the tests locally** (see below): the Python suite, and the app's tests if you changed `app/`. GitHub Actions runs both on every pull request: the Python suite on Linux and Windows, and the app's type-check, tests and build on Node 22 and 24.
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
python research/colorshift/view/make_view_test.py OUT --spools research/colorshift/spools/example-5slot.json
```

Replace the example spool set with your own spools’ hex and TD. Users never print, photograph, or send a calibration plate.

## Working on the app

The app is in `app/`. With Node 22 or later:

```sh
cd app
corepack pnpm install
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build
corepack pnpm dev
```

`corepack pnpm dev` serves the app on 127.0.0.1 only.

The app's planner (`app/src/opticalshift/`) is a TypeScript port of the Python image planner and of the open model. Two rules keep them the same:

- **Change both.** A change to the planner, the image targets or the model goes into the Python and the TypeScript in the same pull request.
- **Regenerate the golden cases.** Run `python scripts/colorshift/make_app_golden.py` and commit what it writes to `app/src/tests/golden/`. The app's tests replay those cases.

## What happens after you open a pull request

1. **CI runs.** If this is your first pull request here, the maintainer has to approve the run first, so it may not start right away.
2. **You sign the CLA** with the comment above.
3. **@graysonclay reviews.** Expect questions or change requests. Push more commits to the same branch to answer them.
4. **@graysonclay merges** once the review is done. `main` only accepts pull requests whose checks all pass.

## AI-written code

- **Say which models.** Under "AI models used" in the pull request template, name every AI model that wrote or edited code in the pull request, or write "none".
- **Some models are not accepted.** The list is [.github/blocked-models.txt](.github/blocked-models.txt). Do not send code written or edited with a model on it.
- **A pull request that names a blocked model is closed automatically**, usually within half an hour. The check reads the title, the branch name, the "AI models used" answer, and every commit's message and author.
- **Do not hide it.** A pull request found to use a blocked model without saying so is closed, and a merged one may be reverted.
- **Closed by mistake?** Reply on the closed pull request and @graysonclay will take a look.

## Pull requests

- Target `main`.
- Describe what changed and why.
- Confirm the test suites you ran passed locally.
- Post the CLA sign-off comment required by [CLA.md](CLA.md).
- Name the AI models used, and use none from the blocked list (see above).
- Keep the AGPL-3.0 [LICENSE](LICENSE) unchanged.

Security reports do not belong in public issues or pull requests. See [SECURITY.md](SECURITY.md).

## Licence

By contributing, you agree that your contribution is licensed under AGPL-3.0 in this repository, and you agree to [CLA.md](CLA.md).
