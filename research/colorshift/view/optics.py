#!/usr/bin/env python3
"""Open optics for OpticalShift plates: filament layer colours from a hex colour and a TD value.

Every colour this predicts is [sim]. The formula is textbook optics; seven general constants are set from photos of
printed swatches. No spool is measured or looked up, and photos of real prints are the only evidence that counts.

The model
---------
A filament is a uniform layer that absorbs and scatters light (Kubelka-Munk two-flux theory). With h its hex colour in
linear sRGB, per channel, and TD its "transmission distance" in mm as filament makers and HueForge users quote it:
  - absorption per mm:  K = ABSORB * A * (TD_REF / TD)^TD_POWER + ABSORB_MIN,  A = -ln(HEX_FLOOR + (1 - HEX_FLOOR) h).
    A dark channel absorbs more, and so does a low TD. The floor is there because a hex channel of 0 only means the
    colour is outside sRGB, not that the plastic returns no light;
  - scattering per mm:  S = SCATTER + WHITE_SCATTER * min(h),  the same for all three channels. White pigment scatters
    far more than dyes do, and the lowest channel is what tells a pale filament from a saturated one.
A layer d mm thick then has the closed-form Kubelka-Munk reflectance r and transmittance t:
    a = 1 + K/S,  b = sqrt(a^2 - 1),  x = b S d,
    r = sinh x / (a sinh x + b cosh x),  t = b / (a sinh x + b cosh x).
Known faults: a thick stack does not return to the filament's hex (up to 16 dE00 away for the example spools), and TD acts
through absorption only, so it changes little for a near-white filament and nothing for #FFFFFF.
Layers stack with the Stokes adding rule: a layer (r, t) on a backing R reflects r + t^2 R / (1 - r R).
Stacks here are bottom-to-top tool indices, seen from the top, so the last tool is nearest the eye.
Not modelled: the air/plastic surface (gloss, internal reflection), light travelling sideways, bead shape.
The same model runs in the app (app/src/opticalshift/optics.ts); scripts/colorshift/make_app_golden.py writes the
cases that hold the two together.

The oracle
----------
The plate planners (make_view_test.py, make_image_plate.py) ask an optics provider for an "oracle": the stacks
for each target colour and the side-on colours of every rib-wall layer. `oracle(request)` is this module's
provider. Any other program can stand in for it: see OPTICS.md for the request and reply format, and
`--optics-cmd` in the planners.

usage:
  optics.py oracle REQUEST.json OUT.json     answer an oracle request with the open model
  optics.py slabs [SPOOLS.json] OUT.json     per-layer r/t of the first four filaments (research/feasibility/sim)
"""
import argparse
import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ribsim as rs  # noqa: E402

MODEL = 'open-km-td-v3'
LAYER = 0.08                 # mm per printed layer
# General constants, fitted to photos of printed swatches (OPTICS.md). The same for every filament.
HEX_FLOOR = 0.01             # light a hex channel of 0 still stands for
ABSORB = 1.05                # per mm, for A = 1 at TD_REF
ABSORB_MIN = 0.001           # per mm; keeps pure white finite
TD_REF = 10.                 # mm
TD_POWER = 0.24
SCATTER = 0.85               # per mm, any filament
WHITE_SCATTER = 2.2          # per mm, added for a white one
DEFAULT_FILAMENTS = HERE.parent / 'spools' / 'example-5slot.json'
CHANNELS = ('cyan', 'magenta', 'yellow', 'black', 'white')      # slot order of a spool set (spools.py)
BLACK = 3                    # tool index of the black filament in a 5-slot set (slot 4)


def load_filaments(path=None):
    """[{name, hex, td}] in slot order from a spool set (spools.py), a {"filaments": [...]} file or a bare list."""
    data = json.loads(Path(path or DEFAULT_FILAMENTS).read_text(encoding='utf-8'))
    if isinstance(data, dict) and 'filaments' not in data:
        return [{k: data[c][k] for k in ('name', 'hex', 'td') if k in data[c]} for c in CHANNELS]
    return data['filaments'] if isinstance(data, dict) else data


def coefficients(h, td):
    """Absorption (per channel) and scattering, both per mm, of a filament with linear hex colour `h` and TD `td` mm."""
    if td <= 0:
        raise ValueError(f'TD must be positive, got {td}')
    h = np.asarray(h, float)
    k = -ABSORB * np.log(HEX_FLOOR + (1 - HEX_FLOOR) * h) * (TD_REF / td) ** TD_POWER + ABSORB_MIN
    return k, SCATTER + WHITE_SCATTER * float(h.min())


def km_layer(k, s, d):
    """Reflectance and transmittance (per channel) of a Kubelka-Munk layer d mm thick."""
    a = 1 + k / s
    b = np.sqrt(a * a - 1)
    x = b * s * d
    # the closed form divided through by cosh x, so a thick or very absorbing layer does not overflow
    u, sech = np.tanh(x), 2 * np.exp(-x) / (1 + np.exp(-2 * x))
    den = a * u + b
    return u / den, b * sech / den


class Model:
    """Per-layer r and t of each filament (arrays of shape (tools, 3))."""

    def __init__(self, filaments, layer=LAYER):
        self.filaments = filaments
        self.layer = layer
        r, t = [], []
        for f in filaments:
            lr, lt = km_layer(*coefficients(rs.to_lin(f['hex']), float(f['td'])), layer)
            r.append(lr)
            t.append(lt)
        self.r, self.t = np.array(r), np.array(t)

    def predict(self, stack, backing):
        """Linear colour of a bottom-to-top stack of tool indices on a backing reflectance (3,)."""
        R = np.asarray(backing, float)
        for tool in stack:
            r, t = self.r[tool], self.t[tool]
            R = r + t * t * R / (1 - r * R)
        return R

    def predict_many(self, stacks, backing):
        """Like predict for an (N, L) int array of tools padded with -1 at the bottom (an empty layer)."""
        stacks = np.asarray(stacks)
        R = np.broadcast_to(np.asarray(backing, float), (len(stacks), 3)).copy()
        r_all = np.vstack([self.r, np.zeros(3)])            # index -1 is the empty layer: r 0, t 1
        t_all = np.vstack([self.t, np.ones(3)])
        for j in range(stacks.shape[1]):
            r, t = r_all[stacks[:, j]], t_all[stacks[:, j]]
            R = r + t * t * R / (1 - r * R)
        return R


# ---- stack search ----
def all_stacks(n_tools, max_layers):
    """Every sequence of 1..max_layers tools (used for caps: 5 tools x 4 layers is 780 stacks)."""
    out = []
    for n in range(1, max_layers + 1):
        out += [list(s) for s in itertools.product(range(n_tools), repeat=n)]
    return out


def run_stacks(n_tools, max_layers, max_runs=3):
    """Stacks of up to `max_runs` runs of one tool each, 1..max_layers layers in all (used for floors)."""
    out = []
    for k in range(1, max_runs + 1):
        for tools in itertools.product(range(n_tools), repeat=k):
            if any(a == b for a, b in zip(tools, tools[1:])):
                continue
            for cuts in itertools.combinations(range(1, max_layers + 1), k):
                lengths = [cuts[0]] + [b - a for a, b in zip(cuts, cuts[1:])]
                out.append([t for t, n in zip(tools, lengths) for _ in range(n)])
    return out


def padded(stacks):
    width = max(len(s) for s in stacks)
    return np.array([[-1] * (width - len(s)) + s for s in stacks])


def on_black(stacks, black):
    """Candidates for a stack that lies on opaque black: black layers at its bottom change nothing, so every stack
    that starts with black goes, except black alone. One stack per colour keeps the choice the same everywhere."""
    return [s for s in stacks if s[0] != black or len(s) == 1]


def nearest(model, stacks, backing, targets, shortlist=24, chunk=256):
    """{hex: (stack, lin)} for each target hex: the stack whose prediction is nearest in dE00.
    Candidates are shortlisted by Euclidean Lab distance (ties: the earlier stack), then ranked by dE00 (ties: the
    earlier stack, which is never the longer one)."""
    lins = model.predict_many(padded(stacks), backing)
    labs = rs.lab(lins)
    out = {}
    targets = list(targets)
    for i in range(0, len(targets), chunk):
        part = targets[i:i + chunk]
        tl = rs.lab(np.array([rs.to_lin(h) for h in part]))
        d76 = ((tl[:, None, :] - labs[None, :, :]) ** 2).sum(-1)
        k = min(shortlist, len(stacks))
        short = np.sort(np.argsort(d76, axis=1, kind='stable')[:, :k], axis=1)
        for h, t, idx in zip(part, tl, short):
            de = rs.de2000(labs[idx], t[None, :])
            best = int(idx[int(np.argmin(de))])
            out[h] = (list(stacks[best]), lins[best])
    return out


# ---- the oracle ----
def oracle(request):
    """Answer a planner's oracle request (see OPTICS.md) with the open model."""
    filaments = request.get('filaments') or load_filaments()
    model = Model(filaments)
    n_tools = len(filaments)
    black = int(request.get('black_tool', BLACK))
    lin6 = lambda v: [round(float(x), 6) for x in v]       # noqa: E731

    black_inf = model.predict([black] * 40, np.zeros(3))
    seen_on_black = lambda s: model.predict(s, black_inf)   # noqa: E731

    floor_layers = int(request.get('floor_layers') or 12)
    floor = {h: {'stack': s, 'lin': lin6(v)} for h, (s, v) in
             nearest(model, on_black(run_stacks(n_tools, floor_layers), black), black_inf,
                     request.get('floor_targets', [])).items()}
    cap = {h: {'stack': s, 'lin': lin6(v)} for h, (s, v) in
           nearest(model, on_black(all_stacks(n_tools, int(request['cap_layers'])), black), black_inf,
                   request.get('cap_targets', [])).items()}

    # How much of the wall shows through k black layers under a cap: the worst dE00 of a cap on k black layers
    # over a 30-layer wall of each filament, against the same cap on opaque black, over the planned caps.
    through = {}
    cap_stacks = {tuple(c['stack']) for c in cap.values()}
    for k in range(1, 6):
        worst = 0.
        for s in cap_stacks:
            ref = rs.lab(seen_on_black(list(s)))
            for t in range(n_tools):
                v = rs.lab(seen_on_black([t] * 30 + [black] * k + list(s)))
                worst = max(worst, float(rs.de2000(v, ref)))
        through[str(k)] = round(worst, 3)

    # Wall layers seen side-on: a rib layer is a row of beads, far bead at the backing end and the near bead at
    # the eye: [far x n, core x n, near x n] on a grey `behind`. Cores: none (-1), black, and the last tool
    # (white in a 5-slot set).
    n = int(request['bead_layers'])
    cores = [-1, black, n_tools - 1]
    walls = {}
    for behind in request['behind']:
        backing = np.full(3, float(behind))
        p = lambda tools: lin6(model.predict(tools, backing))     # noqa: E731
        pair = {}
        for core in cores:
            for far in range(n_tools):
                for near in range(n_tools):
                    seq = [far] * n + ([core] * n if core >= 0 else []) + [near] * n
                    pair[f'{near}|{core}|{far}'] = p(seq)
        solid = {f'{t}x{beads}': p([t] * (n * beads)) for beads in (1, 2, 3) for t in range(n_tools)}
        walls[str(behind)] = {'pair': pair, 'solid': solid}

    pure_top = {}
    if request.get('rib_layers'):
        pure_top = {str(t): lin6(seen_on_black([t] * int(request['rib_layers']))) for t in range(n_tools)}
    # Any tool sequences (bottom first), seen from the top on black: e.g. a rib's whole column.
    sequences_lin = [lin6(seen_on_black(list(s))) for s in request.get('sequences') or []]

    return {
        'evidence': '[sim]',
        'pure_top': pure_top, 'sequences_lin': sequences_lin,
        'optics': {'model': MODEL, 'layer_mm': LAYER, 'viewing': 'top',
                   'tools': [f"{f.get('name', i)} {f['hex']} TD {f['td']:g}" for i, f in enumerate(filaments)]},
        'black_inf': lin6(black_inf), 'bead_layers': n, 'cap_layers': int(request['cap_layers']),
        'cap_through_black_dE00': through, 'floor': floor, 'cap': cap, 'walls': walls,
    }


def slabs(filaments, tools=(0, 1, 2, 3)):
    """Per-layer r and t of four filaments plus an opaque black 'bed', for research/feasibility/sim."""
    model = Model(filaments)
    return {'r': model.r[list(tools)].round(5).tolist(), 't': model.t[list(tools)].round(5).tolist(),
            'bed': [round(float(v), 5) for v in model.predict([BLACK] * 40, np.zeros(3))],
            'evidence': '[sim]', 'model': MODEL}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    o = sub.add_parser('oracle')
    o.add_argument('request', type=Path)
    o.add_argument('out', type=Path)
    s = sub.add_parser('slabs')
    s.add_argument('filaments', type=Path, nargs='?', default=DEFAULT_FILAMENTS)
    s.add_argument('out', type=Path)
    a = ap.parse_args(argv)
    if a.cmd == 'oracle':
        res = oracle(json.loads(a.request.read_text(encoding='utf-8')))
        a.out.write_text(json.dumps(res))
        print(f"floors {len(res['floor'])}, caps {len(res['cap'])}, cap through black {res['cap_through_black_dE00']}")
    else:
        a.out.write_text(json.dumps(slabs(load_filaments(a.filaments))))


if __name__ == '__main__':
    main()
