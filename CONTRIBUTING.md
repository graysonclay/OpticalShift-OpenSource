# Contributing to OpticalShift

Thanks for helping improve OpticalShift. This repository is the public AGPL-3.0 tree: the app, plate generators, the any-angle rib model, the open hex + TD colour model, slicer and photo checkers, and the plates printed so far.

Only [@graysonclay](https://github.com/graysonclay) has merge access to `main`. Every outside change comes in through a pull request. @graysonclay reviews and merges.

Please read [CLA.md](CLA.md) before you open a pull request. The public tree stays AGPL-3.0.

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Report a bug or suggest a change.** Open an [issue](https://github.com/graysonclay/OpticalShift-OpenSource/issues/new/choose) and fill in the form: which part, your OS, your Python or Node version, and the commit or release you ran. For a larger change, open an issue first so the approach can be agreed before you write it.
- **Ask a question.** Use [Discussions](https://github.com/graysonclay/OpticalShift-OpenSource/discussions), not an issue.
- **Print a plate and photograph it.** Almost everything here is [sim]. Photos of a real print under the real viewing condition are the evidence the project needs most. Share them with the "Print report" issue form.
- **Fix or improve the code.** Issues labelled `good first issue` or `help wanted` are a good place to start.

## Contributor License Agreement (CLA)

Before your pull request can be merged, you must agree to the [Contributor License Agreement](CLA.md).

To sign, post a comment on your pull request with this exact line:

> `I agree to the CLA in CLA.md.`

Post it as plain text on a line of its own, or as the whole comment. Quoted or as code beside other words, it does not count.

If your pull request includes commits from more than one author, every author must post that comment on the PR. Please do not paste code patches in Issues for inclusion—submit them as a pull request so CLA sign-off is recorded.

### The `cla` check

A scheduled job (`.github/workflows/cla.yml`) sets a status named `cla` on each open pull request's latest commit, usually within a few hours (GitHub starts scheduled jobs late):

- **success:** the person who opened the pull request and the GitHub account of every commit author have each posted the line above in a comment of their own.
- **pending:** someone has not posted it yet. The status names them. Post the comment and wait for the next run.
- **failure:** a commit's author email is not linked to any GitHub account, so nobody can sign for it. Add that email to your account (GitHub → Settings → Emails), or set `git config user.email` to an email that is linked and rewrite the commit (`git commit --amend --no-edit --reset-author` for the last commit, or `git rebase -i` for older ones), then force-push. It also fails for a pull request of 250 commits or more, which GitHub cannot list in full: squash or split it.

The repository owner and the bots `dependabot[bot]` and `github-actions[bot]` need not sign. The check reads only commit authors: a co-author named only in a `Co-authored-by:` trailer must still post the comment, and the maintainer checks those by hand. The check reads a comment as it is now, so do not edit or delete your sign-off comment.

## Third-party code and licences

The public tree is AGPL-3.0, and under [CLA.md](CLA.md) the owner may also relicense contributions. So third-party code (copied files, vendored libraries, snippets longer than a few lines) may come in only under a permissive licence: MIT, BSD, Apache-2.0, ISC or Zlib. Never add code under the GPL family (GPL, LGPL or AGPL), even though GPL code is compatible with AGPL-3.0, because it cannot be relicensed. Keep the original licence notice with the code, and name the code and its licence in the pull request description. New dependencies follow the same rule.

The one exception is already here: the Kobra X slicer settings, which come from AGPL-3.0 slicer profiles ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). They stay under AGPL-3.0 and are not part of what the owner may relicense. Do not add more.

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
5. **Run the tests locally** (see below): the Python suite, and the app's tests if you changed `app/`. GitHub Actions runs both on every pull request: the Python suite on Linux and Windows (Python 3.11, and 3.14 on Linux), and the app's type-check, tests and build on Node 22, 24 and 26.
6. **Push** the branch to your fork and **open a pull request** against `graysonclay/OpticalShift-OpenSource` `main`.
7. Write the title and description in [the project's format](#title-and-description), then post the CLA sign-off comment. @graysonclay will review. Only @graysonclay can merge to `main`.

## Run the tests locally

From the repository root, with Python 3.11 to 3.14 (CI runs both ends):

```sh
python3 -m venv .venv-colorshift
. .venv-colorshift/bin/activate
python -m pip install -r research/colorshift/requirements.txt
python scripts/colorshift/run_tests.py
```

`run_tests.py` runs the suite on every CPU core and prints the slowest parts at the end. `python -m unittest discover -s scripts/colorshift -p 'test_*.py' -v` runs the same tests one after another.

On Windows, activate with `.venv-colorshift\Scripts\activate`.

The suite includes `scripts/colorshift/test_leak_guard.py`, which scans tracked files, and new files git does not ignore, for private code, personal paths, and secrets. Tests never launch a slicer; they use stub G-code. Everything runs locally.

`research/colorshift/requirements.txt` pins one set of packages for Python 3.11 and 3.12 and a newer numpy and shapely for 3.13 and 3.14, which the older pins have no wheels for.

### If the leak guard fails

`test_leak_guard.py` fails when a file you could commit holds something that must not be published: a tracked file, a new file git does not ignore (marked `(untracked)`), or a staged copy that differs from the file on disk (marked `(staged)`: run `git add` again after you clean the file). It names the file and the line, and for a blocked word it shows the word masked (its first letter and its length), because the list is kept as hashes so the test does not publish the words itself.

- **A personal path, email address or token** (a path into your own home folder on any system, a personal mail domain, an API key prefix): remove it. Use a path relative to the repository root, and never commit a key, even a revoked one.
- **A blocked word:** these name private colour models and data that may not enter this tree (see "Open code only" in [CLAUDE.md](CLAUDE.md)). Remove or rename what is on that line. If it is an innocent word that happens to match, say so in the pull request and @graysonclay will look; do not edit the guard's lists to make it pass.
- **Photo or 3MF metadata:** strip camera, GPS and date tags from photos, text chunks from PNGs, and the designer fields from 3MF files, and commit the cleaned file.

Run just the guard with `python -m unittest scripts/colorshift/test_leak_guard.py`.

To generate a view-test plate after the tests pass:

```sh
python research/colorshift/view/make_view_test.py OUT --spools research/colorshift/spools/example-5slot.json
```

Replace the example spool set with your own spools’ hex and TD. Users never print, photograph, or send a calibration plate.

## Working on the app

The app is in `app/`. You need Node 22 or later. Node 25 and later no longer come with corepack, so there run `npm install -g corepack` once first. Then:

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

An automated reviewer, Claude, leaves one comment headed "Automated review", usually within a few hours (GitHub starts scheduled jobs late), and rewrites it when you push again (at most five times for one pull request). It reads the title, the description, the diff and the changed files; it runs nothing. It skips drafts, and generated or binary files. Treat its findings as suggestions: fix what is right, and say why where it is wrong. It does not approve or block, and a clean review does not mean the change will be merged. Do not write text in a pull request that tells the reviewer what to conclude; it is told to report that.

- **Your first pull request.** The review runs by itself only for people who already have a merged contribution here. On a first pull request it waits until @graysonclay has looked at it and added the `review-ok` label. You do not need to ask.
- **Daily budget.** The reviews share a daily budget. When it is used up, the remaining pull requests are reviewed on a later run, so a review can take a day or more when it is busy.

1. **CI runs.** If this is your first pull request here, the maintainer has to approve the run first, so it may not start right away.
2. **You sign the CLA** with the comment above, and the `cla` status turns green.
3. **Area labels are added.** A scheduled job labels the pull request by the files it changes (see [Area labels](#area-labels)).
4. **@graysonclay reviews.** Expect questions or change requests. Push more commits to the same branch to answer them.
5. **@graysonclay merges** once the review is done. `main` only accepts pull requests whose required checks pass: the Python tests on Linux and Windows, and the app on Node 22 and 24. The format check is advice.

## Area labels

`.github/workflows/area-labels.yml` adds these labels to open pull requests from the files they change (a renamed file counts under both names):

| Label | Files |
|---|---|
| `area: app` | `app/**` |
| `area: planner` | `research/colorshift/view/**`, `research/colorshift/image/**`, and `planner.ts`, `targets.ts`, `walls.ts`, `plate.ts` in `app/src/opticalshift/` |
| `area: optics` | `optics.py`, `optics.ts`, `OPTICS.md` |
| `area: checkers` | `scripts/colorshift/**` |
| `area: ci` | `.github/**` |
| `area: docs` | every `*.md` file |

It only adds labels. If a label is wrong, remove it and it stays off. The labels also sort the release notes.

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
- **A pull request that names a blocked model is labelled `blocked-model` and closed automatically**, usually within a few hours (GitHub starts scheduled jobs late), with no comment. A pull request that names none is left as it is. The check reads the title, the branch name, the description, and the message and author of each commit (the first 250). It cannot tell why a model is named, so do not name a blocked model in a pull request that did not use one. To suggest a model for the list, open an issue, not a pull request.
- **Do not hide it.** A pull request found to use a blocked model without saying so is closed, and a merged one may be reverted.
- **Closed by mistake?** Reply on the closed pull request and @graysonclay will take a look.

## Pull requests

- Target `main`.
- Write the title and the description in the format above.
- Confirm the test suites you ran passed locally.
- Post the CLA sign-off comment required by [CLA.md](CLA.md).
- End with the model line, and use no model from the blocked list (see above).
- Add third-party code only under a permissive licence (see [Third-party code and licences](#third-party-code-and-licences)).
- Keep the AGPL-3.0 [LICENSE](LICENSE) unchanged.
- Add a line under "Unreleased" in [CHANGELOG.md](CHANGELOG.md) for a change users or contributors will notice.

Security reports do not belong in public issues or pull requests. See [SECURITY.md](SECURITY.md).

## Releases

Releases are tagged on `main` as `vX.Y.Z`. Until 1.0.0, a minor release (0.2.0) can change behaviour and a patch release (0.1.1) only fixes. Only @graysonclay cuts a release:

1. Open a pull request that moves the "Unreleased" entries in [CHANGELOG.md](CHANGELOG.md) under a new `## [X.Y.Z] - YYYY-MM-DD` heading, sets `version` in `app/package.json` to `X.Y.Z`, and passes CI. Merge it.
2. Tag the commit that pull request landed as on `main` (the ruleset allows squash and rebase merges, so there is no merge commit) and publish the release:

   ```sh
   git switch main && git pull
   git tag -a vX.Y.Z -m "OpticalShift X.Y.Z"
   git push origin vX.Y.Z
   gh release create vX.Y.Z --generate-notes
   ```

`--generate-notes` lists the merged pull requests since the last release, grouped by their labels as `.github/release.yml` sets out. A bug report names the release or the commit it was found on, so a fix can be tied to a version. Security fixes go to the latest release and `main` (see [SECURITY.md](SECURITY.md)).

## Licence

By contributing, you agree that your contribution is licensed under AGPL-3.0 in this repository, and you agree to [CLA.md](CLA.md).
