# Optics providers

The 5-slot planners (`view/make_view_test.py`, `view/make_image_plate.py`) don't contain a colour model. They ask an
**optics provider** one question per plate, the *oracle request*, and plan everything from its reply.

- **Default: the open model**, `view/optics.py`. Each filament is a Kubelka-Munk layer built from its hex colour and
  its TD; layers stack with the Stokes adding rule. Every prediction is [sim] and not fitted to photos. The
  module docstring has the formulas.
- **Any other model** plugs in with `--optics-cmd "CMD"`. The planner runs `CMD REQUEST.json REPLY.json` and reads
  the reply. The command can be any local program; nothing in this repository calls a network service.

Filaments come from a JSON file (`--filaments`, default `filaments/example-5slot.json`): five `{name, hex, td}`
entries in slot order, slot 4 black and slot 5 white. The example values are placeholders; use your own spools'.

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
| `walls` | `{behind: {"pair": {"near|core|far": lin}, "solid": {"TxB": lin}}}`: a rib layer seen side-on. `pair` keys are tool indices with core -1 (none), black or white; the stack is far bead, core, near bead, each `bead_layers` thick, on `behind`. `solid` is tool T through B beads (2 or 3) |
| `pure_top` | `{tool: lin}`: a `rib_layers` rib of one filament seen from the top on black (only when `rib_layers` is set) |
| `bead_layers`, `cap_layers` | echoed from the request |
| `optics` | optional description of the provider; copied into the plan |
| `evidence` | `"[sim]"` |

`scripts/colorshift/test_optics.py` checks the open model and that an external command gives the same reply as
the in-process call.
