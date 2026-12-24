#!/usr/bin/env python3
"""Open optics for OpticalShift plates: filament layer colours from a hex colour and a TD value.

Every colour this predicts is [sim]. The formula is textbook optics; five general constants are set from photos of
printed swatches. No spool is measured or looked up, and photos of real prints are the only evidence that counts.

The model
---------
A filament is a uniform layer that absorbs and scatters light (Kubelka-Munk two-flux theory). With h its hex colour in
linear sRGB, per channel, and TD its "transmission distance" in mm as filament makers and HueForge users quote it:
  - a thick piece reflects R_inf = SHINE + (1 - SHINE) h, at most R_MAX. That is the hex colour plus the light any
    plastic surface returns, so black never prints darker than about L* 24. It fixes K/S = (1 - R_inf)^2 / (2 R_inf);
  - scattering per mm:  S = (SCATTER + WHITE_SCATTER * min(h) + HUE_SCATTER * h) * (TD_REF / TD)^TD_POWER.  White
    pigment scatters far more than dyes do, and the lowest channel tells a pale filament from a saturated one.
A layer d mm thick then has the closed-form Kubelka-Munk reflectance r and transmittance t:
    a = 1 + K/S,  b = sqrt(a^2 - 1),  x = b S d,
    r = sinh x / (a sinh x + b cosh x),  t = b / (a sinh x + b cosh x).
TD acts as a thickness: K and S both grow by (TD_REF / TD)^TD_POWER, so a higher TD is always more see-through.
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

MODEL = 'open-km-td-v3.1'
LAYER = 0.08                 # mm per printed layer
# General constants, fitted to photos of printed swatches (OPTICS.md). The same for every filament.
SHINE = 0.04                 # light the surface returns whatever is under it
R_MAX = 0.985                # keeps K/S above 0 for pure white
SCATTER = 0.21               # per mm at TD_REF, any filament
WHITE_SCATTER = 8.           # per mm at TD_REF, added for a white one
HUE_SCATTER = 1.3            # per mm at TD_REF, added in the channels a filament reflects
TD_REF = 10.                 # mm
TD_POWER = 0.5
TIE = 1e-9                   # dE00: candidates this close to the best are the same colour, and the earlier is taken
ROUNDING = 1e-9              # dE00 squared: more than the rounding error of least_de2000
# dE00's rotation term is sin(60 exp(-((hue - 275) / 25)^2)) RC: [cos of the angle from hue 275, the most the sine is
# from that angle on], for 0, 35, 50 and 75 degrees, rounded up.
ROTATION = ((1., .8661), (.81915, .1475), (.64278, .0193), (.25881, .0002))
BLUE = (.0871557427, -.9961946981)                              # the direction of hue 275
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
    """Absorption and scattering, per channel and per mm, of a filament with linear hex colour `h` and TD `td` mm."""
    if td <= 0:
        raise ValueError(f'TD must be positive, got {td}')
    h = np.asarray(h, float)
    r_inf = np.minimum(SHINE + (1 - SHINE) * h, R_MAX)
    s = (SCATTER + WHITE_SCATTER * float(h.min()) + HUE_SCATTER * h) * (TD_REF / td) ** TD_POWER
    return s * (1 - r_inf) ** 2 / (2 * r_inf), s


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


def least_de2000(labs, t):
    """A bound dE00 is never below, squared, from each of `labs` to the one Lab `t`: far cheaper than dE00, because it
    needs no hue angle. The lightness and chroma parts are dE00's own. The hue part takes the most its divisor can be
    (T is at most 1.93). The rotation term takes away at most r (C^2 + H^2), with r = RC / 2 * the ROTATION its mean
    hue allows, which is next to nothing outside the blues."""
    L, a, b = labs.T
    c7 = ((np.sqrt(a * a + b * b) + np.hypot(t[1], t[2])) / 2) ** 7
    g = 1.5 - .5 * np.sqrt(c7 / (c7 + 25 ** 7))
    c1, c2 = np.sqrt((g * a) ** 2 + b * b), np.sqrt((g * t[1]) ** 2 + t[2] ** 2)
    dc2 = (c2 - c1) ** 2
    dh2 = np.maximum((g * (t[1] - a)) ** 2 + (t[2] - b) ** 2 - dc2, 0)
    mean, mid2 = (c1 + c2) / 2, ((L + t[0]) / 2 - 50) ** 2
    m7 = mean ** 7
    x, y = g * (a * c2 + t[1] * c1), b * c2 + t[2] * c1             # points along the mean hue
    size, blue = np.sqrt(x * x + y * y), x * BLUE[0] + y * BLUE[1]
    turn = np.full(len(labs), ROTATION[0][1])
    for cos, most in ROTATION[1:]:
        turn[(blue < size * cos) & (size > 1e-3 * c1 * c2)] = most  # (opposite hues have no clear mean)
    r = turn * np.sqrt(m7 / (m7 + 25 ** 7))
    return ((t[0] - L) / (1 + .015 * mid2 / np.sqrt(20 + mid2))) ** 2 + (1 - r) * (
        dc2 / (1 + .045 * mean) ** 2 + dh2 / (1 + .015 * 1.93 * mean) ** 2)


def nearest(model, stacks, backing, targets):
    """{hex: (stack, lin)} for each target hex: the stack whose prediction is nearest in dE00, over every candidate.
    Candidates within TIE of the best resolve to the earlier stack.

    A candidate whose least_de2000 is already above the dE00 of one that was scored cannot win, so it is left out
    before the full formula runs, and one too far off in lightness before that (S_L is below 1.76): the result is the
    same as scoring them all."""
    lins = model.predict_many(padded(stacks), backing)
    labs = rs.lab(lins)
    order = np.argsort(labs[:, 0], kind='stable')
    labs = labs[order]
    light = labs[:, 0]
    out = {}
    for h in targets:
        t = rs.lab(rs.to_lin(h))
        first = int(((labs - t) ** 2).sum(-1).argmin())                 # near enough to rule most of the others out
        bound = float(rs.de2000(labs[first], t)) + TIE
        lo, hi = np.searchsorted(light, (t[0] - 1.76 * bound, t[0] + 1.76 * bound))
        idx = lo + np.flatnonzero(least_de2000(labs[lo:hi], t) <= bound ** 2 + ROUNDING)
        de = rs.de2000(labs[idx], t[None, :])
        best = int(order[idx[de <= de.min() + TIE]].min())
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
