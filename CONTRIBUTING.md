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
7. Write the title and description in [the project's format](#title-and-description), then post the CLA sign-off comment. @graysonclay will review. Only @graysonclay can merge to `main`.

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

An automated reviewer, Claude, leaves one comment headed "Automated review", usually within half an hour of your last push, and rewrites it when you push again (at most five times for one pull request). It reads the title, the description, the diff and the changed files; it runs nothing. It skips drafts, and generated or binary files. Treat its findings as suggestions: fix what is right, and say why where it is wrong. It does not approve or block, and a clean review does not mean the change will be merged. Do not write text in a pull request that tells the reviewer what to conclude; it is told to report that.

1. **CI runs.** If this is your first pull request here, the maintainer has to approve the run first, so it may not start right away.
2. **You sign the CLA** with the comment above.
3. **@graysonclay reviews.** Expect questions or change requests. Push more commits to the same branch to answer them.
4. **@graysonclay merges** once the review is done. `main` only accepts pull requests whose required checks pass: the Python tests on Linux and Windows, and the app on Node 22 and 24. The format check is advice.

## Title and description

A reviewer should know what a pull request does from its first two sentences.

**Title.** A conventional commit in plain language that says what is different now: `type(scope): summary`.

- **Type:** `feat`, `fix`, `perf`, `docs`, `test`, `chore` or `revert`.
- **Scope (optional):** `app`, `planner`, `optics`, `plates`, `checkers`, `ci`, `docs` or `repo`, and no other. Join two with a comma.
- **Summary:** what a user or contributor will notice, not what you edited. "the tilt preview no longer flickers", not "update preview.ts". At most 100 characters in all, and no full stop.

**Description.** Four parts, in this order:

1. **The gist.** Two sentences above the first heading: what was wrong or missing, and what this pull request does about it. Plain words, no heading.
2. **`## Change`.** What you changed, in as much depth as a reviewer needs.
3. **`## Verification`.** What you ran or printed and what you saw. Label claims [sim], [slicer], [paper] or [print], and say what you could not check. "Tests pass" alone is not enough.
4. **The model line**, last. Exactly `Written with MODEL in TOOL.` or `No AI model was used.`, with your model and tool named. Only a tool's own "Generated with" line may follow it.

More sections are fine between the gist and the model line, such as a before-and-after table. Keep to one problem per pull request.

<!-- example: start -->
An example:

**Title:** `fix(app): the tilt preview no longer flickers while a plan is running`

```markdown
The tilt preview flickered whenever a plan was still running. It now keeps the last finished picture until the next one is ready.

## Change

- The preview holds the last frame while the worker plans, and swaps it when the new plan arrives.
- The slider stays usable during a plan.

## Verification

- `corepack pnpm test`: 54 passed, with one new test for the held frame.
- Dragged the tilt slider during a plan in Edge and Firefox: no flicker. [sim]
- Not checked: Safari.

Written with Claude Fable 5.2 in Claude Code.
```
<!-- example: end -->

The "Pull request format" check runs on every pull request and says what to fix. It runs again when you edit the title or the description.

## AI-written code

- **Say which model.** End the description with the model line (see [Title and description](#title-and-description)).
- **Some models are not accepted.** The list is [.github/blocked-models.txt](.github/blocked-models.txt). Do not send code written or edited with a model on it. A name after a `!` there is accepted: Muse Wonder Full is, Muse Wonder is not.
- **A pull request that names a blocked model is labelled `blocked-model` and closed automatically**, usually within half an hour, with no comment. A pull request that names none is left as it is. The check reads the title, the branch name, the description, and the message and author of each commit (the first 250). It cannot tell why a model is named, so do not name a blocked model in a pull request that did not use one. To suggest a model for the list, open an issue, not a pull request.
- **Do not hide it.** A pull request found to use a blocked model without saying so is closed, and a merged one may be reverted.
- **Closed by mistake?** Reply on the closed pull request and @graysonclay will take a look.

## Pull requests

- Target `main`.
- Write the title and the description in the format above.
- Confirm the test suites you ran passed locally.
- Post the CLA sign-off comment required by [CLA.md](CLA.md).
- End with the model line, and use no model from the blocked list (see above).
- Keep the AGPL-3.0 [LICENSE](LICENSE) unchanged.

Security reports do not belong in public issues or pull requests. See [SECURITY.md](SECURITY.md).

## Licence

By contributing, you agree that your contribution is licensed under AGPL-3.0 in this repository, and you agree to [CLA.md](CLA.md).
