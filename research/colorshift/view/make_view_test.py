#!/usr/bin/env python3
"""OpticalShift view test: plan, simulate and build a 5-slot plate that tests two ideas from
Perroni-Scharf & Rusinkiewicz (SIGGRAPH 2023):

  1. Views at any angle. ribsim.py traces which parts of each rib period you see from any tilt, so the plate
     comes with predictions at 30 to 60 degrees each way, not just 45.
  2. Translucency mixes the two tilt images. Each rib face is one 0.42 mm bead, and these spools are clear, so
     from the left you partly see through the left bead into the right one. Three panels test a core bead:
       panel 1: two beads, no core (the current split design);
       panel 2: a White core bead between the faces;
       panel 3: a Black core bead between the faces.
     A core makes the rib 1.26 mm wide instead of 0.84, so the cap covers more of every view.

Each panel shows a pink ring straight down, a dark L on yellow from the left, and a dark R on blue from the
right. A faint R in the left view (or L in the right view) is the mixing this plate measures.

Stack colours come from an optics provider: the open hex + TD model in optics.py by default, or any program
that answers the same oracle request (--optics-cmd, see OPTICS.md). Spools are a hex + TD per slot
(--spools, default spools/example-5slot.json; see spools.py).

Everything this writes is [sim] until the print is photographed.

usage: make_view_test.py OUT_DIR [--spools SET.json] [--optics-cmd CMD] [--optics-timeout SECONDS] [--behind 0.2]
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import optics  # noqa: E402
import ribsim as rs  # noqa: E402
import spools as sp  # noqa: E402
import view_plate as vp  # noqa: E402

GEOMETRY = {'pitch': 3.0, 'bead': 0.42, 'layer': 0.08, 'floor_layers': 12, 'rib_layers': 36, 'cap_layers': 4,
            'k_under': 4, 'floor_cells': 3, 'row_mm': 1.0, 'n_ribs': 12, 'n_rows': 30, 'bead_layers': 5,
            'design_angle': 45}
PANELS = [{'label': '1', 'core': None, 'name': 'no core'},
          {'label': '2', 'core': vp.WHITE, 'name': 'White core'},
          {'label': '3', 'core': vp.BLACK, 'name': 'Black core'}]
COLOURS = {'top_bg': '#f2f2f2', 'top_ring': '#d04070', 'left_bg': '#e8c860', 'left_fg': '#303030',
           'right_bg': '#78b4e0', 'right_fg': '#303030'}
ANGLES = [30, 37, 45, 52, 60]
WALL_TILES = {'n_ribs': 4, 'n_rows': 10, 'tools': [vp.BLUE, vp.PINK, vp.YELLOW, vp.BLACK, vp.WHITE]}
SUPER = 5


# ---- target images ----
def ring(x, y, g):
    """The top image: a pink disc in the middle of the panel, between the two letters."""
    cx, cy = g['n_ribs'] * g['pitch'] / 2, g['n_rows'] * g['row_mm'] / 2
    return np.hypot(x - cx, y - cy) <= 5.5


def letter_L(c, r):
    """The left tilt image: an L in the left five rib columns."""
    return (1 <= c <= 2 and 3 <= r <= 26) or (23 <= r <= 26 and 1 <= c <= 4)


def letter_R(c, r):
    """The right tilt image: an R in the right five rib columns, so each letter's ghost lands on clear ground."""
    if 7 <= c <= 8 and 3 <= r <= 26:
        return True
    if (3 <= r <= 5 or 12 <= r <= 14) and 7 <= c <= 10:
        return True
    if 10 <= c <= 11 and 3 <= r <= 14:
        return True
    return 15 <= r <= 26 and abs(c - (8.5 + (r - 15) * 2.5 / 11)) <= 1.


def top_targets(g, rib_w):
    """Per row: cap colour per period and floor colours per cell, area means in linear light."""
    bg, fg = rs.to_lin(COLOURS['top_bg']), rs.to_lin(COLOURS['top_ring'])
    fw = (g['pitch'] - rib_w) / g['floor_cells']
    caps, floors, cover = [], [], []
    for r in range(g['n_rows']):
        ys = r * g['row_mm'] + (np.arange(SUPER) + .5) / SUPER * g['row_mm']
        crow, frow, vrow = [], [], []
        for p in range(g['n_ribs']):
            x = p * g['pitch']
            cells = [(x, x + rib_w)] + [(x + rib_w + c * fw, x + rib_w + (c + 1) * fw) for c in range(g['floor_cells'])]
            for j, (a, b) in enumerate(cells):
                xs = a + (np.arange(SUPER) + .5) / SUPER * (b - a)
                X, Y = np.meshgrid(xs, ys)
                f = ring(X, Y, g).mean()
                (crow if j == 0 else frow).append(rs.to_hex((1 - f) * bg + f * fg))
            X, Y = np.meshgrid(x + (np.arange(4 * SUPER) + .5) / (4 * SUPER) * g['pitch'], ys)
            vrow.append(float(ring(X, Y, g).mean()))
        caps.append(crow), floors.append(frow), cover.append(vrow)
    return caps, floors, cover


def tilt_targets(g):
    """Per row and period: (left target hex, right target hex, L letter?, R letter?)."""
    out = []
    for r in range(g['n_rows']):
        out.append([(COLOURS['left_fg'] if letter_L(p, r) else COLOURS['left_bg'],
                     COLOURS['right_fg'] if letter_R(p, r) else COLOURS['right_bg'],
                     letter_L(p, r), letter_R(p, r)) for p in range(g['n_ribs'])])
    return out


# ---- optics ----
OPTICS_TIMEOUT = 600.      # seconds an --optics-cmd provider may take per request, unless --optics-timeout or
OPTICS_TIMEOUT_ENV = 'OPTICALSHIFT_OPTICS_TIMEOUT'     # this environment variable says otherwise


def optics_timeout(value=None):
    """Seconds an --optics-cmd provider may take: `value`, else $OPTICALSHIFT_OPTICS_TIMEOUT, else 600."""
    if value is None:
        env = os.environ.get(OPTICS_TIMEOUT_ENV)
        try:
            value = float(env) if env else OPTICS_TIMEOUT
        except ValueError:
            raise SystemExit(f'{OPTICS_TIMEOUT_ENV} must be a number of seconds, not {env!r}') from None
    if not value > 0:
        raise SystemExit(f'the optics timeout must be more than 0 seconds, not {value}')
    return float(value)


def split_command(cmd, posix=None):
    """--optics-cmd as an argument list. POSIX shell rules, except on Windows (posix=False), where backslashes in
    paths are kept and one pair of surrounding quotes is taken off each word."""
    posix = os.name != 'nt' if posix is None else posix
    words = shlex.split(cmd, posix=posix)
    if not posix:
        words = [w[1:-1] if len(w) >= 2 and w[0] == w[-1] and w[0] in '"\'' else w for w in words]
    if not words:
        raise SystemExit('--optics-cmd is empty')
    return words


def check_reply(request, reply, source):
    """Refuse a reply that does not answer the request (see OPTICS.md): every requested floor and cap target, a
    walls entry per requested behind, the through-black check for 1 to 5 black layers, black_inf, pure_top when
    rib_layers is set, and one colour per requested sequence: what the planners read."""
    def bad(why):
        raise SystemExit(f'the optics reply from {source} {why} (see research/colorshift/OPTICS.md)')
    if not isinstance(reply, dict):
        bad('is not a JSON object')
    for key in ('floor', 'cap', 'walls', 'cap_through_black_dE00'):
        if not isinstance(reply.get(key), dict):
            bad(f'has no "{key}" object')
    n_tools = len(request.get('filaments') or optics.load_filaments())
    for kind in ('floor', 'cap'):
        for h in request.get(f'{kind}_targets') or []:
            entry = reply[kind].get(h)
            if not isinstance(entry, dict) or not isinstance(entry.get('stack'), list) or \
                    not isinstance(entry.get('lin'), list) or len(entry['lin']) != 3:
                bad(f'has no {kind} stack and colour for {h}')
            if not all(isinstance(t, int) and 0 <= t < n_tools for t in entry['stack']):
                bad(f'has a {kind} stack for {h} with tools outside the spool set: {entry["stack"]}')
    through = reply['cap_through_black_dE00']
    if not all(isinstance(through.get(str(k)), (int, float)) for k in range(1, 6)):
        bad('has no through-black numbers for 1 to 5 black layers in "cap_through_black_dE00"')
    if not _is_lin(reply.get('black_inf')):
        bad('has no "black_inf" colour')
    for behind in request.get('behind') or []:
        w = [v for k, v in reply['walls'].items() if _is_close(k, behind)]
        if not w or not isinstance(w[0], dict) or not isinstance(w[0].get('pair'), dict) or \
                not isinstance(w[0].get('solid'), dict):
            bad(f'has no walls (pair and solid) for behind {behind}')
    if request.get('rib_layers'):
        pure = reply.get('pure_top')
        if not isinstance(pure, dict) or not all(_is_lin(pure.get(str(t))) for t in range(n_tools)):
            bad('has no "pure_top" colour for every tool (the request sets rib_layers)')
    if request.get('sequences'):
        seqs = reply.get('sequences_lin') or []
        if len(seqs) != len(request['sequences']) or not all(_is_lin(v) for v in seqs):
            bad(f'has {len(seqs)} colours in "sequences_lin" for {len(request["sequences"])} requested sequences')
    return reply


def _is_lin(v):
    """A colour as the reply gives it: three numbers."""
    return isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v)


def _is_close(key, value):
    try:
        return abs(float(key) - float(value)) < 1e-9
    except (TypeError, ValueError):
        return False


def run_oracle(request, out, optics_cmd=None, spools=None, timeout=None):
    """Answer an oracle request (a JSON file) and write the reply to `out`. With `optics_cmd`, run that program as
    `CMD REQUEST OUT` instead of the open model (see OPTICS.md for the format). `out` is removed first, so a reply
    left by an earlier run is never read; the provider must write a new one within `timeout` seconds (default
    optics_timeout()). Either reply is checked against the request (check_reply).
    spools: a spools.check()ed set, written into the request as its `filaments` (None: the request's own, or the
    example set)."""
    if spools is not None:
        r = json.loads(Path(request).read_text())
        r['filaments'] = sp.filaments(spools)
        Path(request).write_text(json.dumps(r))
    req = json.loads(Path(request).read_text())
    Path(out).unlink(missing_ok=True)
    if optics_cmd:
        timeout = optics_timeout(timeout)
        cmd = split_command(optics_cmd) + [str(Path(request).resolve()), str(Path(out).resolve())]
        try:
            subprocess.run(cmd, check=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise SystemExit(f'the optics provider took longer than {timeout:g} s and was stopped: {optics_cmd} '
                             f'(--optics-timeout or {OPTICS_TIMEOUT_ENV} allows longer)') from None
        except subprocess.CalledProcessError as e:
            raise SystemExit(f'the optics provider failed with exit status {e.returncode}: {optics_cmd}') from None
        except OSError as e:
            raise SystemExit(f'the optics provider could not be started: {optics_cmd} ({e})') from None
        if not Path(out).is_file():
            raise SystemExit(f'the optics provider wrote no reply to {Path(out).name}: {optics_cmd}')
        try:
            reply = json.loads(Path(out).read_text())
        except ValueError as e:
            raise SystemExit(f'the optics reply from {optics_cmd} is not JSON: {e}') from None
        return check_reply(req, reply, optics_cmd)
    reply = optics.oracle(req)
    Path(out).write_text(json.dumps(reply))
    return check_reply(req, json.loads(Path(out).read_text()), 'the open model')


def optics_info(oracle):
    """What made the oracle (the open model, or a provider's own description)."""
    return oracle.get('optics') or {'provider': 'external'}


# ---- walls ----
class Optics:
    """Side-on colours for one panel (one core choice) and one 'behind' value."""

    def __init__(self, oracle, behind, core, beads):
        w = next(v for k, v in oracle['walls'].items() if abs(float(k) - behind) < 1e-9)
        c = -1 if core is None else core
        # pair index i = 5 * left tool + right tool; from the left the left bead is near.
        self.PL = np.array([w['pair'][f'{a}|{c}|{b}'] for a in range(5) for b in range(5)])
        self.PR = np.array([w['pair'][f'{b}|{c}|{a}'] for a in range(5) for b in range(5)])
        self.solid = {t: np.array(w['solid'][f'{t}x{beads}']) for t in range(5)}


def spread(counts, n):
    """Even interleave of counts over n layers, top layer first."""
    used, out = np.zeros(len(counts)), []
    for p in range(n):
        s = np.where(counts > used, counts * (p + 1) / n - used, -np.inf)
        best = int(np.argmax(s))
        used[best] += 1
        out.append(best)
    return out


def reach(g, rib_w, opt, cap_stack, cap_lin, allowed=None):
    """(lowest, highest) L* of the 45-degree view over walls of one bead pair, for this cap. `allowed` limits the
    bead pairs (indices 5 * left tool + right tool); None allows all 25."""
    G = g['pitch'] - rib_w
    pc, pf, _, d = rs.parts(g['design_angle'], rib_w, g['rib_layers'] * g['layer'], G)
    band = d / g['layer']
    top_n = len(cap_stack) + g['k_under']
    s_top = sum(opt.solid[t] for t in cap_stack) + g['k_under'] * opt.solid[vp.BLACK]
    ls = []
    for P in (opt.PL, opt.PR):
        f = (s_top + (band - top_n) * P) / band
        ls.append(rs.lab((pc * cap_lin + pf * f) / (pc + pf))[:, 0][slice(None) if allowed is None else allowed])
    ls = np.concatenate(ls)
    return float(ls.min()), float(ls.max())


def fit_lightness(bg, fg, lo, hi):
    """Reachable target Labs: the dark letter at the darkest reachable L* (lo + 1), the background at its own
    L* clipped to hi - 1, a and b kept. The cap tops cover part of every tilt view, so no wall reaches black."""
    b, f = rs.lab(rs.to_lin(bg)), rs.lab(rs.to_lin(fg))
    return {bg: np.array([min(max(b[0], lo + 1), hi - 1), b[1], b[2]]), fg: np.array([lo + 1, f[1], f[2]])}


def plan_wall(g, rib_w, opt, cap_stack, cap_lin, tl, tr, allowed=None):
    """Top-first pattern of (left tool, right tool) layers whose 45-degree views land nearest tl and tr (Lab).
    Local search over layer counts (25 bead pairs, or only the `allowed` ones), from the best uniform walls."""
    banned = np.ones(25, bool)
    banned[np.arange(25) if allowed is None else allowed] = False
    free = np.flatnonzero(~banned)
    G = g['pitch'] - rib_w
    pc, pf, _, d = rs.parts(g['design_angle'], rib_w, g['rib_layers'] * g['layer'], G)
    band = d / g['layer']
    top_n = len(cap_stack) + g['k_under']
    n = int(round(band)) - top_n
    s_top = sum(opt.solid[t] for t in cap_stack) + g['k_under'] * opt.solid[vp.BLACK]
    scale = (band - top_n) / n

    def views(sum_l, sum_r):
        fl = (s_top + scale * sum_l) / band
        fr = (s_top + scale * sum_r) / band
        return (pc * cap_lin + pf * fl) / (pc + pf), (pc * cap_lin + pf * fr) / (pc + pf)

    def cost(sum_l, sum_r):
        vl, vr = views(sum_l, sum_r)
        return rs.de2000(rs.lab(vl), tl) + rs.de2000(rs.lab(vr), tr)

    uni = np.where(banned, np.inf, cost(n * opt.PL, n * opt.PR))
    best_counts, best_cost = None, np.inf
    for start in np.argsort(uni)[:5]:
        c = np.zeros(25, int)
        c[start] = n
        cur = uni[start]
        for _ in range(400):
            sl, sr = c @ opt.PL, c @ opt.PR
            src = np.flatnonzero(c)                               # only moves that are possible: from a type in use ...
            dl = opt.PL[None, free, :] - opt.PL[src, None, :]     # ... to an allowed one
            dr = opt.PR[None, free, :] - opt.PR[src, None, :]
            cc = cost(sl + dl, sr + dr)
            a, b = np.unravel_index(np.argmin(cc), cc.shape)
            if cc[a, b] >= cur - 1e-6:
                break
            c[src[a]] -= 1
            c[free[b]] += 1
            cur = cc[a, b]
        if cur < best_cost:
            best_counts, best_cost = c.copy(), cur
    order = spread(best_counts.astype(float), n)
    return [[k // 5, k % 5] for k in order], float(best_cost)


def lab_to_lin(lab):
    L, a, b = lab
    fy = (L + 16) / 116
    f = np.array([fy + a / 500, fy, fy - b / 200])
    xyz = np.where(f > 6 / 29, f ** 3, 3 * (6 / 29) ** 2 * (f - 4 / 29)) * rs.D65
    return np.clip(np.linalg.solve(rs.M, xyz), 0, 1)


# ---- views ----
def face(g, opt, cap_stack, pattern, side):
    """Top-first linear colours of one face of a rib (side 'left' or 'right')."""
    P = opt.PL if side == 'left' else opt.PR
    cols = [opt.solid[t] for t in reversed(cap_stack)] + [opt.solid[vp.BLACK]] * g['k_under']
    wall_n = g['rib_layers'] - len(cap_stack) - g['k_under']
    cols += [P[5 * pattern[j % len(pattern)][0] + pattern[j % len(pattern)][1]] for j in range(wall_n)]
    return np.array(cols)


def panel_views(g, rib_w, plan, panel, opt, oracle, angle, side):
    """[rows][periods] linear colours of one panel seen from `angle` on `side` (angle 0 = straight down)."""
    gg = dict(g, rib_w=rib_w)
    fw = (g['pitch'] - rib_w) / g['floor_cells']
    base = np.array(oracle['black_inf'])
    lin = lambda i: np.array(plan['lin'][i])                       # noqa: E731
    out = []
    for r in range(g['n_rows']):
        row = []
        for p in range(g['n_ribs']):
            cap_i = panel['cap'][r][p]
            cap_lin = np.array(panel['cap_top_lin'][r][p]) if 'cap_top_lin' in panel else lin(cap_i)
            cells = [lin(panel['floor'][r][p * g['floor_cells'] + c]) for c in range(g['floor_cells'])]
            if angle == 0:
                v = (rib_w * cap_lin + fw * sum(cells)) / g['pitch']
            else:
                f = face(g, opt, plan['stacks'][cap_i], panel['wall'][r][p], side)
                if side == 'left':      # the groove to the left of the rib, next to it first
                    strip = ([lin(panel['floor'][r][(p - 1) * g['floor_cells'] + c])
                              for c in reversed(range(g['floor_cells']))] if p > 0 else [base] * g['floor_cells'])
                else:
                    strip = cells
                v = rs.period_view(angle, gg, cap_lin, f, strip, [fw] * g['floor_cells'])
            row.append(v)
        out.append(row)
    return np.array(out)


def region_stats(view, mask_a, mask_b):
    """dE00 between the mean colours of two cell sets of a [rows][periods] view (None if one is empty)."""
    if not mask_a.any() or not mask_b.any():
        return None
    a, b = view[mask_a].mean(0), view[mask_b].mean(0)
    return round(float(rs.de2000(rs.lab(a), rs.lab(b))), 2)


def metrics(view, side, tt, cover, fitted):
    own = np.array([[c[2] if side == 'left' else c[3] for c in row] for row in tt])
    other = np.array([[c[3] if side == 'left' else c[2] for c in row] for row in tt])
    ring_m = np.array(cover) > .5
    clear = ~ring_m & (np.array(cover) < .05)
    target = np.array([[fitted[side][c[0] if side == 'left' else c[1]] for c in row] for row in tt])
    err = rs.de2000(rs.lab(view), target)
    return {
        'mean_dE00_to_fitted_target': round(float(err.mean()), 2),
        'letter_contrast_dE00': region_stats(view, own & ~other & clear, ~own & ~other & clear),
        'other_letter_ghost_dE00': region_stats(view, ~own & other & clear, ~own & ~other & clear),
        'top_ring_ghost_dE00': region_stats(view, ~own & ~other & ring_m, ~own & ~other & clear),
    }


# ---- wall tiles ----
TILE_ANGLES = [0, 30, 45, 60]


def tile_sim(g, oracle, behinds):
    """Predicted views of each wall tile: a rib that is one filament from floor to top, on a black floor.
    The tile is symmetric, so one value per angle serves both sides. `wall` is the side-on colour alone, which
    the photos recover as floor + (tilt - straight down) / face share (see PRINT-VIEW-TEST.md)."""
    rib_w = 2 * g['bead']
    gg = dict(g, rib_w=rib_w)
    fw = (g['pitch'] - rib_w) / g['floor_cells']
    floor = np.array(oracle['black_inf'])
    out = {}
    for behind in behinds:
        opt = Optics(oracle, behind, None, 2)
        rows = {}
        for t in WALL_TILES['tools']:
            cap = np.array(oracle['pure_top'][str(t)])
            face_cols = np.array([opt.solid[t]] * g['rib_layers'])
            v = {('straight down' if a == 0 else f'tilt {a}'):
                 rs.to_hex(rs.period_view(a, gg, cap, face_cols, [floor] * g['floor_cells'], [fw] * g['floor_cells']))
                 for a in TILE_ANGLES}
            rows[vp.NAMES[t]] = {**v, 'cap': rs.to_hex(cap), 'wall': rs.to_hex(opt.solid[t]), 'floor': rs.to_hex(floor)}
        out[str(behind)] = rows
    return out


def tile_sheet(plan, behind, width):
    """Swatches of the predicted wall-tile views, one column per tile."""
    rows = plan['wall_tiles']['sim'][str(behind)]
    keys = ['straight down'] + [f'tilt {a}' for a in TILE_ANGLES[1:]] + ['wall']
    sw, pad, head = 60, 10, 18
    im = Image.new('RGB', (width, head + pad + len(keys) * (sw + pad) + head), (24, 24, 28))
    d = ImageDraw.Draw(im)
    d.text((pad, 4), f'Wall tiles [sim], behind {behind}: one filament from floor to top, black floor '
                     f'(last row: the side-on wall alone)', fill=(235, 235, 235))
    for i, (name, v) in enumerate(rows.items()):
        x = pad + 90 + i * (sw + 40)
        d.text((x, head), name, fill=(220, 220, 220))
        for j, k in enumerate(keys):
            y = head + pad + 6 + j * (sw + pad)
            if i == 0:
                d.text((pad, y + sw // 2 - 6), k, fill=(220, 220, 220))
            d.rectangle([x, y, x + sw, y + sw], fill=tuple(rgb255(rs.to_lin(v[k]))))
    return im


# ---- drawing ----
S = 6


def draw_view(g, rib_w, view, angle, side, plan_panel=None):
    """Unforeshortened picture of a view: each period drawn as floor | face | cap shares (mirrored for right)."""
    im = Image.new('RGB', (round(g['n_ribs'] * g['pitch'] * S), round(g['n_rows'] * g['row_mm'] * S)))
    d = ImageDraw.Draw(im)
    for r in range(g['n_rows']):
        for p in range(g['n_ribs']):
            x0, y0 = p * g['pitch'] * S, r * g['row_mm'] * S
            d.rectangle([round(x0), round(y0), round(x0 + g['pitch'] * S) - 1, round(y0 + g['row_mm'] * S) - 1],
                        fill=tuple(int(round(v)) for v in rgb255(view[r][p])))
    return im


def rgb255(lin):
    h = rs.to_hex(lin)
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def sheet(g, columns, title):
    """columns: [(heading, [image per panel])]."""
    w, h = columns[0][1][0].size
    pad, head = 10, 18
    n_rows = len(columns[0][1])
    im = Image.new('RGB', (pad + len(columns) * (w + pad), head + pad + n_rows * (h + pad + head)), (24, 24, 28))
    d = ImageDraw.Draw(im)
    d.text((pad, 4), title, fill=(235, 235, 235))
    for i, (name, ims) in enumerate(columns):
        for j, pic in enumerate(ims):
            x, y = pad + i * (w + pad), head + pad + j * (h + pad + head)
            d.text((x, y), f'{name} | panel {PANELS[j]["label"]}', fill=(220, 220, 220))
            im.paste(pic, (x, y + head))
    return im


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out', type=Path)
    ap.add_argument('--spools', type=Path, help='spool set JSON (spools.py): a hex and TD per channel; default '
                    'spools/example-5slot.json')
    ap.add_argument('--optics-cmd', help='external optics provider, run as CMD REQUEST OUT (see OPTICS.md)')
    ap.add_argument('--optics-timeout', type=float, metavar='SECONDS',
                    help=f'stop an --optics-cmd provider after this long (default ${OPTICS_TIMEOUT_ENV} or 600)')
    ap.add_argument('--behind', type=float, default=0.2,
                    help='reflectance seen through a rib behind its far face (0 = black)')
    a = ap.parse_args(argv)
    a.out = a.out.resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    g = dict(GEOMETRY)
    tt = tilt_targets(g)

    # top-image targets per panel (cap and floor cells depend on the rib width)
    tops = []
    for panel in PANELS:
        rib_w = g['bead'] * (3 if panel['core'] is not None else 2)
        tops.append(top_targets(g, rib_w))
    floor_t = sorted({h for _, fl, _ in tops for row in fl for h in row})
    cap_t = sorted({h for cp, _, _ in tops for row in cp for h in row})
    behinds = sorted({0.0, a.behind, 0.4})
    req = a.out / 'oracle-request.json'
    req.write_text(json.dumps({'floor_targets': floor_t, 'cap_targets': cap_t, 'cap_layers': g['cap_layers'],
                               'bead_layers': g['bead_layers'], 'behind': behinds, 'rib_layers': g['rib_layers']}))
    spools = sp.load(a.spools)
    oracle = run_oracle(req, a.out / 'oracle.json', a.optics_cmd, spools, a.optics_timeout)
    req.unlink()
    if oracle['cap_through_black_dE00'][str(g['k_under'])] > 4:
        raise SystemExit(f"walls show through {g['k_under']} black layers under the caps: {oracle['cap_through_black_dE00']}")

    stacks, lins, index = [], [], {}

    def intern(s, lin):
        key = tuple(s)
        if key not in index:
            index[key] = len(stacks)
            stacks.append(list(s))
            lins.append([round(v, 6) for v in lin])
        return index[key]

    plan = {'title': 'OpticalShift view test', 'evidence': '[sim]', 'optics': optics_info(oracle),
            'spools': spools, 'geometry': g, 'behind': a.behind, 'cap_through_black_dE00': oracle['cap_through_black_dE00'],
            'colours': COLOURS, 'panels': [], 'stacks': stacks, 'lin': lins}
    cache = {}
    for panel, (caps, floors, cover) in zip(PANELS, tops):
        beads = 3 if panel['core'] is not None else 2
        rib_w = g['bead'] * beads
        opt = Optics(oracle, a.behind, panel['core'], beads)
        cap_idx = [[intern(oracle['cap'][h]['stack'], oracle['cap'][h]['lin']) for h in row] for row in caps]
        floor_idx = [[intern(oracle['floor'][h]['stack'], oracle['floor'][h]['lin']) for h in row] for row in floors]
        bg_cap = cap_idx[0][0]                              # the corner cap: top background
        lo, hi = reach(g, rib_w, opt, stacks[bg_cap], np.array(lins[bg_cap]))
        fitted = {'left': fit_lightness(COLOURS['left_bg'], COLOURS['left_fg'], lo, hi),
                  'right': fit_lightness(COLOURS['right_bg'], COLOURS['right_fg'], lo, hi)}
        walls, wall_cost = [], []
        for r in range(g['n_rows']):
            wrow = []
            for p in range(g['n_ribs']):
                ci = cap_idx[r][p]
                tl, tr = tt[r][p][0], tt[r][p][1]
                key = (panel['label'], ci, tl, tr)
                if key not in cache:
                    cache[key] = plan_wall(g, rib_w, opt, stacks[ci], np.array(lins[ci]),
                                           fitted['left'][tl], fitted['right'][tr])
                pat, c = cache[key]
                wrow.append(pat)
                wall_cost.append(c)
            walls.append(wrow)
        plan['panels'].append({**panel, 'rib_w': round(rib_w, 3), 'reach_lightness_45': [round(lo, 1), round(hi, 1)],
                               'fitted_tilt_targets': {s: {h: rs.to_hex(lab_to_lin(v)) for h, v in f.items()} for s, f in fitted.items()}, 'cap': cap_idx, 'floor': floor_idx, 'wall': walls,
                               'ring_cover': cover, 'targets': {'cap': caps, 'floor': floors}})
        print(f"panel {panel['label']} ({panel['name']}): {len(walls) * g['n_ribs']} walls, "
              f"{sum(1 for k in cache if k[0] == panel['label'])} distinct, mean 45-degree cost "
              f"{np.mean(wall_cost):.2f} dE00 (left + right)")
    plan['tilt_targets'] = [[[c[0], c[1]] for c in row] for row in tt]

    # ---- simulate every angle; mixing depends on what shows through, so try three 'behind' values ----
    sim = {}
    pics = {}
    for behind in behinds:
        for i, panel in enumerate(plan['panels']):
            beads = 3 if panel['core'] is not None else 2
            opt = Optics(oracle, behind, panel['core'], beads)
            for side in ('left', 'right'):
                for angle in ANGLES:
                    v = panel_views(g, panel['rib_w'], plan, panel, opt, oracle, angle, side)
                    sim.setdefault(str(behind), {}).setdefault(panel['label'], {})[f'{side} {angle}'] = metrics(v, side, tt, panel['ring_cover'],
                                                                                                    {s: {h: rs.lab(rs.to_lin(x)) for h, x in f.items()} for s, f in panel['fitted_tilt_targets'].items()})
                    if behind == a.behind:
                        pics[(i, side, angle)] = v
            if behind == a.behind:
                v0 = panel_views(g, panel['rib_w'], plan, panel, opt, oracle, 0, 'top')
                pics[(i, 'top', 0)] = v0
                tgt = np.array([[(panel['rib_w'] * rs.to_lin(panel['targets']['cap'][r][p]) +
                                  sum(rs.to_lin(h) for h in panel['targets']['floor'][r][p * 3:(p + 1) * 3]) *
                                  (g['pitch'] - panel['rib_w']) / 3) / g['pitch'] for p in range(g['n_ribs'])]
                                for r in range(g['n_rows'])])
                ring_m = np.array(panel['ring_cover']) > .5
                clear = np.array(panel['ring_cover']) < .05
                sim.setdefault(str(behind), {})[panel['label']]['top'] = {
                    'mean_dE00_to_target': round(float(rs.de2000(rs.lab(v0), rs.lab(tgt)).mean()), 2),
                    'ring_contrast_dE00': region_stats(v0, ring_m, clear)}
    plan['sim'] = sim
    plan['wall_tiles'] = dict(WALL_TILES, sim=tile_sim(g, oracle, behinds))
    plan_path = a.out / 'ViewTest.plan.json'
    plan_path.write_text(json.dumps(plan))

    # ---- pictures ----
    def col(key, name):
        return (name, [draw_view(g, plan['panels'][i]['rib_w'], pics[(i,) + key], key[1], key[0]) for i in range(len(PANELS))])

    def target_pics(side):
        out = []
        for i in range(len(PANELS)):
            v = np.array([[rs.to_lin(c[0] if side == 'left' else c[1]) for c in row] for row in tt])
            out.append(draw_view(g, 0, v, 0, side))
        return out

    cols = [('left target', target_pics('left'))]
    cols += [col(('left', t), f'from left {t}°') for t in (60, 45, 30)]
    cols += [col(('top', 0), 'straight down')]
    cols += [col(('right', t), f'from right {t}°') for t in (30, 45, 60)]
    cols += [('right target', target_pics('right'))]
    near = sheet(g, [(n, ims) for n, ims in cols], f'OpticalShift view test [sim], behind {a.behind}: rib scale')
    far = sheet(g, [(n, [im.filter(ImageFilter.GaussianBlur(1.5 * S)) for im in ims]) for n, ims in cols],
                f'OpticalShift view test [sim], behind {a.behind}: about 1 m away (1.5 mm blur)')
    tiles = tile_sheet(plan, a.behind, near.width)
    pv = Image.new('RGB', (near.width, near.height + far.height + tiles.height), (24, 24, 28))
    pv.paste(near, (0, 0))
    pv.paste(far, (0, near.height))
    pv.paste(tiles, (0, near.height + far.height))
    pv.save(a.out / 'ViewTest-preview.png')

    vp.write(plan_path, a.out / 'ViewTest.3mf')
    print(json.dumps(sim[str(a.behind)], indent=1))


if __name__ == '__main__':
    main()
