# Optics providers

The 5-slot planners (`view/make_view_test.py`, `view/make_image_plate.py`) don't contain a colour model. They ask an
**optics provider** one or two questions per plate, the *oracle request*, and plan everything from the replies.

- **Default: the open model**, `view/optics.py` (`open-km-td-v3`). Each filament is a Kubelka-Munk layer built from
  its hex colour and its TD; layers stack with the Stokes adding rule. Every prediction is [sim]. The module docstring
  has the formulas, and "Where the constants come from" below says how far to trust them.
- **Any other model** plugs in with `--optics-cmd "CMD"`. The planner runs `CMD REQUEST.json REPLY.json` and reads
  the reply. The command can be any local program; nothing in this repository calls a network service.
- **The app** carries the same open model in TypeScript, `app/src/opticalshift/optics.ts`. It answers the same
  request with the same reply.

## Spools

Filaments come from a spool set, a JSON file (`--spools`, default `spools/example-5slot.json`; `view/spools.py`
checks it):

```json
{
  "name": "My set",
  "cyan":    {"name": "Blue",   "hex": "#3A9AD9", "td": 8.0},
  "magenta": {"name": "Pink",   "hex": "#E8708A", "td": 8.0},
  "yellow":  {"name": "Yellow", "hex": "#F5D400", "td": 8.0},
  "black":   {"name": "Black",  "hex": "#202020", "td": 0.4},
  "white":   {"name": "White",  "hex": "#F4F4F4", "td": 3.0}
}
```

The channels are the five slots in order: slot 1 cyan, 2 magenta, 3 yellow, 4 black, 5 white. The example values
are placeholders; use your own spools'. The planners write the set into each request as `filaments`, a list in slot
order, so the request format below is the same whatever file the spools came from.

## Request

```json
{
  "floor_targets": ["#rrggbb", ...],   // colours wanted straight down on the groove floors
  "cap_targets":   ["#rrggbb", ...],   // colours wanted straight down on the rib caps
  "cap_layers": 4,                     // most layers a cap stack may use
  "floor_layers": 12,                  // most layers a floor stack may use (optional, default 12)
  "bead_layers": 5,                    // a 0.42 mm bead counts as this many 0.08 mm layers side-on
  "behind": [0.0, 0.2, 0.4],           // grey reflectances seen through a rib behind its far face
  "rib_layers": 36,                    // optional: also predict one-filament ribs (wall tiles)
  "sequences": [[3, 3, 0, 4], ...],    // optional: any stacks of tool indices, bottom first, to predict
  "filaments": [{"name": "Blue", "hex": "#3A9AD9", "td": 8.0}, ...]
}
```

## Reply

Colours are linear sRGB triples (0..1). Stacks are tool indices (slot - 1), bottom to top, seen from the top.

| Key | What |
|---|---|
| `floor`, `cap` | `{hex: {"stack": [...], "lin": [r, g, b]}}`: the chosen stack per target and its predicted colour on opaque black |
| `black_inf` | colour of a thick black stack (the groove floor under the ribs) |
| `cap_through_black_dE00` | `{"1".."5": dE00}`: worst change of any planned cap when k black layers separate it from a 30-layer wall of each filament, against the cap on opaque black |
| `walls` | `{behind: {"pair": {"near|core|far": lin}, "solid": {"TxB": lin}}}`: a rib layer seen side-on. `pair` keys are tool indices with core -1 (none), black or white; the stack is far bead, core, near bead, each `bead_layers` thick, on `behind`. `solid` is tool T through B beads (1, 2 or 3) |
| `pure_top` | `{tool: lin}`: a `rib_layers` rib of one filament seen from the top on black (only when `rib_layers` is set) |
| `sequences_lin` | `[lin, ...]`: each of the request's `sequences` seen from the top on black, in the same order (empty without `sequences`) |
| `bead_layers`, `cap_layers` | echoed from the request |
| `optics` | optional description of the provider; copied into the plan |
| `evidence` | `"[sim]"` |

## How the open model picks a stack

- **Candidates.** Caps are every sequence of up to `cap_layers` tools. Floors are up to three runs of one tool each,
  within `floor_layers`.
- **No black at the bottom.** A floor or cap lies on opaque black, so black layers at its bottom repeat the colour
  of a shorter stack. Candidates that start with black are dropped, except black alone.
- **Nearest by dE00.** Candidates are shortlisted by Lab distance, then ranked by dE00 against the target.
- **Ties go to the earlier candidate.** Two candidates with the same distance resolve the same way every time, in
  the Python and in the app.

## Where the constants come from

The seven constants in `open-km-td-v3` are general: the same for every filament, with no table of known spools. They
were fitted to photos of printed swatch plates in three filament brands, seen straight down. `v2` had no fitted
constants. Average distance between predicted and photographed colour (dE00, lower is closer), from hex and TD alone:

| Swatches | v2 | v3 formula |
|---|---|---|
| Brand 1, constants fitted on brands 2 and 3 | 17.2 | 7.3 |
| Brand 2, constants fitted on brands 1 and 3 | 12.8 | 9.8 |
| Brand 3, constants fitted on brands 1 and 2 | 15.0 | 10.2 |
| **Brand 4, not opened until the constants were frozen** | **14.3** | **13.2** |

**Brand 4 is the fair test, and v3 missed its target there.** The target was at least 2.0 closer with a 95% interval
below 0; the result was 1.1 closer, with an interval of -2.2 to 0.0. The shape of the formula was chosen after seeing
all of the first three brands, so those rows flatter it. Three faults are known:

- A thick stack drifts from the filament's own hex: 5 to 16 dE00 for the example spools, most for yellow.
- TD changes little for a near-white filament, and nothing for `#FFFFFF`.
- A translucent black looks too solid. The TD 1.2 black in golden case c hides the walls after 3 layers here, where v2
  needs more than 5, so the "walls show through" warning no longer fires and plans put less black under the caps. No
  photo has tested which is right. `test_the_translucent_black_case_warns_instead_of_failing` fails because of it.

Nothing here was measured on ribs or walls, or at a tilt.

## Checks

- `scripts/colorshift/test_optics.py` checks the open model and that an external command gives the same reply as
  the in-process call.
- `app/src/tests/` checks the TypeScript model against replies the Python wrote
  (`app/src/tests/golden/`, from `scripts/colorshift/make_app_golden.py`).

Change the model in both languages together, and give it a new name in `optics.MODEL` when its results change.
