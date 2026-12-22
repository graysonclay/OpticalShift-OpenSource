# OpticalShift app

The app plans an OpticalShift image plate: a print that shows one picture straight on and another when you tilt it
across its ribs.

- **In:** a front picture, a tilt picture (and optionally a different one for the right side), five spools with a
  hex colour and a TD each, and the print width.
- **Out:** a simulated view you can tilt (Front, Left, Right, 0 to 60°), the plate's size, layers, colour swaps
  and filament, and a 5-slot 3MF for the Anycubic Kobra X.

It is a local app that runs in your browser. There is no packaged desktop installer in this repository.

## Run it

You need Node 22 or later. Node 25 and later no longer come with corepack, so there run `npm install -g corepack` once first. Then, from this folder:

```sh
corepack pnpm install
corepack pnpm dev
```

Then open the address it prints (http://127.0.0.1:5173).

| Command | What it does |
|---|---|
| `corepack pnpm dev` | Serve the app on 127.0.0.1 while you work on it |
| `corepack pnpm test` | Run the tests |
| `corepack pnpm typecheck` | Type-check the TypeScript |
| `corepack pnpm build` | Type-check, then build the app into `dist/` |
| `corepack pnpm preview` | Serve the built app on 127.0.0.1 |

The built app in `dist/` has to be served: opening `dist/index.html` as a file does not work, because browsers do
not load its module scripts and planner worker from a `file://` page. Use `corepack pnpm preview`, then open the
address it prints (http://127.0.0.1:5173).

The plate has to fit the Kobra X bed (260 x 260 mm, from the slicer project the 3MF is written with) with room for
the prime tower at the back left. The app centres the plate when it can and moves it right or forward when the
tower needs the space, so keep arrange off in the slicer. The height follows the front picture, so a tall picture
needs a narrower width; when a plate would be too big, the app says so and names the widest width that fits that
picture (200 mm for a square one).

## What the preview is

- **Simulated, not a photo.** Every colour and every view the app shows is [sim]. Only photos of a real print say
  how a plate looks.
- **A simple model.** Colours come from the open hex + TD model (`src/opticalshift/optics.ts`): textbook
  Kubelka-Munk layers with a few general constants fitted to photos of flat swatches. It is not calibrated to your
  spools, and it missed its target on a brand it had not seen (`research/colorshift/OPTICS.md`). Gloss, shadows in the grooves, light between
  ribs and bead shape are not modelled.
- **Your spools matter.** The app opens with placeholder spool values. Replace each hex and TD with your own
  spool's before you trust a plan.

## Layout

| Path | What |
|---|---|
| `src/opticalshift/` | The planner and the open colour model: image targets, stack and wall planning, tilt preview, plate geometry, 3MF writer. A TypeScript port of `research/colorshift/view/make_image_plate.py` and `optics.py` |
| `src/workspace/` | The screen: pictures, spools, simulated view, export. The planner runs in a worker |
| `src/tests/` | Tests, and the golden cases in `src/tests/golden/` |

The golden cases are runs of the Python planner, written by `scripts/colorshift/make_app_golden.py` in the
repository root. The tests replay them, so the app and the Python give the same plan. Change the planner or the
model in both languages together, then regenerate the cases.

## Privacy

Everything runs on your computer. The dev and preview servers bind to 127.0.0.1. The app calls no network service,
and your pictures never leave the computer.

## Licence

AGPL-3.0, the same as the rest of the repository. See [LICENSE](../LICENSE).
