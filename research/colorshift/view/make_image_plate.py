#!/usr/bin/env python3
"""OpticalShift image plate for a 5-slot spool set: 1 cyan, 2 magenta, 3 yellow, 4 black, 5 white, each a hex and a TD
(--spools, spools.py). The default is the example set in spools/example-5slot.json.

One image straight down, a second when tilted, optionally a third on the right tilt, planned with the view
test's optics and rib model:

  - floors and caps: stacks for the top image, viewed from the top, on black, from the optics provider (the open
    hex + TD model in optics.py, or --optics-cmd). Floors within 12 layers, caps within 4 layers, on the fewest
    black layers that keep the wall from showing through any planned cap by more than 4 dE00 (a translucent
    black needs more).
  - walls: every rib layer is two 0.42 mm beads. Seen side-on, a layer's colour comes from the provider's layer
    model through both beads with `behind` showing through (make_view_test.Optics). The wall pattern is
    searched so the 45-degree view (ribsim.parts: cap top + visible wall band) lands nearest the tilt target.
      same tilt:  each layer is one filament across the whole rib, so both sides show the same image and the
                  clear beads cannot mix two images;
      split tilt: the left and right beads are planned for the left and right images. These clear spools mix
                  them (the view test measures how much).
  - the tilt image's lightness is squeezed into what the walls reach, never stretched (--tilt-fit none turns it off).
    --tilt-range-from says whose reach: common (default) = the most common cap of the top-image-only plan, taken
    before the caps are re-chosen; ends = one range for the whole image, taken after the caps are chosen: the dark
    end is the median darkest-reachable L* of the caps over the tilt image's darkest cells (fit position <= 2%),
    the light end the median lightest-reachable L* of the caps over its lightest (>= 98%). [sim] on v3 the logo
    ground ends up under black caps, which reach L* 33 but are aimed at the first common cap's 41.
  - caps (--caps tilt): a cap is the rib's top, so it is in BOTH views: about 28% of the straight-down
    view and about 28% of the 45-degree view. Planned for the top image alone, the top image's white highlights
    sit on the caps and show as bright streaks across the tilt image ([print] 2026-12-06, a plate planned with
    another optics provider and not in this repository). Each cap is
    instead chosen from blends of its top colour toward the tilt image's own colour there (CAP_BLENDS, mixed in
    linear light), minimising  top error + weight x tilt error. Both errors are of a whole period seen from a
    distance: straight down, the cap and its floor cells by area against the top image; at 45 degrees, the cap
    and its visible wall band by their ribsim.parts shares against the tilt image, taking the wall as the tilt
    image itself. That is deliberately not the wall model: the same print showed walls much darker
    and stronger than the [sim] fitted targets (a near-black ground where the fit asks for L* 42 grey), so caps
    aimed at the fitted grey would print as grey stripes. The walls are then planned under the chosen caps as
    before. --caps top plans caps for the top image only, as before.
  - caps (--caps front, the default): --caps tilt fixed the streaks but printed a worse straight-down image
    ([print] 2026-12-07, same provenance: half the caps went to the tilt image's near-black, so the front read darker
    with wider dark stripes). Up close every stripe is seen on its own, so
    this mode judges each cap by itself, not mixed into its period: keep the top colour (blend 0) unless the cap
    would be lighter than L* --cap-max-l over a darker tilt colour (a streak); then take the least blend that is
    not. Among the allowed blends, take the one nearest the tilt colour whose own error against the top colour is
    within --cap-free-de of the least allowed blend's (tilt colour that costs the front next to nothing).

The plate is a one-panel view-test plate, so view_plate.py builds it and view_plate_check.py checks its slice.
Everything this writes is [sim].

usage: make_image_plate.py OUT_DIR NAME --top A.png --tilt B.png [--tilt-right C.png] [--label 1]
                           [--spools SET.json] [--optics-cmd CMD] [--optics-timeout SECONDS] [--behind 0.2]
                           [--tilt-fit lightness|none]
                           [--caps front|tilt|top] [--cap-max-l 60] [--cap-free-de 3] [--cap-tilt-weight 1]
                           [--tilt-range-from common|ends]
                           [--keep-oracle-io]
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'image'))
import build_image_plate as bp  # noqa: E402
import make_view_test as mv  # noqa: E402
import prep_image as pi  # noqa: E402
import ribsim as rs  # noqa: E402
import spools as sp  # noqa: E402
import view_plate as vp  # noqa: E402

BEHINDS = (0.0, 0.2, 0.4)
ANGLES = (30, 45, 60)
SOLID = [5 * t + t for t in range(5)]          # bead pairs with one filament across the rib
CAP_BLENDS = (0, .25, .5, .75, 1)              # --caps front|tilt: cap = top colour blended this far toward the tilt
TILT_RANGE_FROM = ('common', 'ends')           # --tilt-range-from
TILT_END = .02                                 # --tilt-range-from ends: darkest / lightest cells by fit position


def geometry(prep, beads=2):
    g = dict(mv.GEOMETRY)
    for k in ('n_ribs', 'n_rows', 'floor_cells', 'row_mm', 'pitch', 'rib_layers'):
        g[k] = prep[k]
    assert abs(prep['rib'] - beads * g['bead']) < 1e-9 and prep['layer'] == g['layer'], prep
    assert prep['floor_layers'] == g['floor_layers'], prep
    g['sides'] = prep['sides']
    return g


class OneBead:
    """Side-on colours of a one-bead rib (sim only: view_plate builds two-bead ribs). Only same-filament
    'pairs' (SOLID) exist; every other pair is banned by the planner, so its entries are never used."""

    def __init__(self, oracle, behind):
        w = next(v for k, v in oracle['walls'].items() if abs(float(k) - behind) < 1e-9)
        if '0x1' not in w['solid']:
            raise SystemExit('this oracle reply has no one-bead walls ("solid" keys "Tx1", see OPTICS.md)')
        self.solid = {t: np.array(w['solid'][f'{t}x1']) for t in range(5)}
        self.PL = np.zeros((25, 3))
        for t in range(5):
            self.PL[5 * t + t] = self.solid[t]
        self.PR = self.PL


def optics(oracle, behind, beads):
    return mv.Optics(oracle, behind, None, 2) if beads == 2 else OneBead(oracle, behind)


def tilt_labs(grid):
    """(Labs per cell, the image's 1st and 99th percentile L*)."""
    labs = np.array([[rs.lab(rs.to_lin(h)) for h in row] for row in grid])
    ls = np.sort(labs[..., 0].ravel())
    return labs, ls[int(.01 * len(ls))], ls[min(len(ls) - 1, int(.99 * len(ls)))]


def tilt_position(grid):
    """Each cell's L* position 0..1 between the image's 1st and 99th percentile L*."""
    labs, a, b = tilt_labs(grid)
    return np.clip((labs[..., 0] - a) / max(b - a, 1e-6), 0, 1)


def fit_tilt(grid, lo, hi, mode):
    """Target Labs per cell. 'lightness' squeezes the image's 1st-99th percentile L* into [lo + 1, hi - 1]. An image
    whose range is already narrower than that is never stretched: it keeps its own contrast and moves only as far
    as it must, so a white tilt image is aimed at the lightest wall and a black one at the darkest. A range under
    2 L* wide has no room for the margin of 1 at each end: the margins meet in its middle instead of crossing, which
    would turn light and dark round."""
    labs, a, b = tilt_labs(grid)
    if mode == 'none':
        return labs
    out = labs.copy()
    edge = min(1., max(hi - lo, 0.) / 2)
    if b - a >= hi - lo - 2 * edge:
        out[..., 0] = lo + edge + np.clip((labs[..., 0] - a) / max(b - a, 1e-6), 0, 1) * (hi - lo - 2 * edge)
    else:
        move = max(lo + edge - a, min(hi - edge - b, 0.))
        out[..., 0] = np.clip(labs[..., 0] + move, lo + edge, hi - edge)
    return out


def ends_range(positions, picked, reach_of):
    """--tilt-range-from ends: one (lo, hi) for the whole tilt image, from the caps chosen over it. lo is the median
    darkest-reachable L* of the caps over the darkest cells (fit position <= TILT_END in any of `positions`, one
    grid of 0..1 per tilt image), hi the median lightest-reachable L* of those over the lightest (>= 1 - TILT_END).
    The most common chosen cap's reach if an end has no cells or the range is too narrow to fit into.
    picked[r][p]: the cap index chosen at cell (r, p); reach_of(cap index) -> (lo, hi)."""
    cells = [(r, p) for r in range(len(picked)) for p in range(len(picked[0]))]
    dark = [reach_of(picked[r][p])[0] for t in positions for r, p in cells if t[r, p] <= TILT_END]
    light = [reach_of(picked[r][p])[1] for t in positions for r, p in cells if t[r, p] >= 1 - TILT_END]
    if dark and light:
        lo, hi = float(np.median(dark)), float(np.median(light))
        if hi - lo > 2:
            return lo, hi
    return reach_of(Counter(i for row in picked for i in row).most_common(1)[0][0])


def best_cap(cap_lins, floor_part, want_top, tilt_imgs, cap_share_top, shares_45, weight):
    """Index of the cap (linear colours) that minimises  top error + weight x tilt error, both of a whole period
    seen from a distance. Straight down: cap_share_top x cap + floor_part (the floor cells' part, already weighted)
    against want_top. At 45 degrees: (pc x cap + pf x wall) / (pc + pf), shares_45 = (pc, pf), with the wall taken
    to be the tilt image itself, against that image; averaged over tilt_imgs (left, right)."""
    pc, pf = shares_45
    want = rs.lab(want_top)

    def score(cap):
        top = float(rs.de2000(rs.lab(cap_share_top * cap + floor_part), want))
        tilt = sum(float(rs.de2000(rs.lab((pc * cap + pf * img) / (pc + pf)), rs.lab(img))) for img in tilt_imgs)
        return top + weight * tilt / len(tilt_imgs)
    return min(range(len(cap_lins)), key=lambda i: score(np.asarray(cap_lins[i])))


def front_cap(cap_lins, want_cap, tilt_imgs, max_l, free):
    """--caps front: index of the cap (linear colours, in blend order) that keeps the top image's cap colour, except
    no cap lighter than L* max_l over a darker tilt colour (it streaks), and any blend toward the tilt colour that
    costs the cap itself at most `free` dE00 more against want_cap than the least allowed blend."""
    caps = [rs.lab(np.asarray(c)) for c in cap_lins]
    logo_lin = sum(tilt_imgs) / len(tilt_imgs)
    want, logo = rs.lab(want_cap), rs.lab(logo_lin)
    ok = [i for i, c in enumerate(caps) if c[0] <= max(max_l, logo[0] + 10)] or [len(caps) - 1]
    top = [float(rs.de2000(c, want)) for c in caps]
    near = [i for i in ok if top[i] <= top[ok[0]] + free]
    return min(near, key=lambda i: float(rs.de2000(caps[i], logo)))


def stats(v):
    v = np.sort(np.asarray(v, float).ravel())
    return {'mean': round(float(v.mean()), 2), 'p50': round(float(v[len(v) // 2]), 2),
            'p95': round(float(v[int(len(v) * .95)]), 2)}


def draw_top(g, rib_w, cols):
    """Straight-down picture at cell resolution: cols[r][p] = [cap, floor 1, floor 2, floor 3] linear colours."""
    xs, _ = vp.columns(g, None)
    im = Image.new('RGB', (round(g['n_ribs'] * g['pitch'] * mv.S), round(g['n_rows'] * g['row_mm'] * mv.S)))
    d = ImageDraw.Draw(im)
    for r in range(g['n_rows']):
        for p in range(g['n_ribs']):
            for j, c in enumerate(cols[r][p]):
                k = p * (2 + g['floor_cells']) + (0 if j == 0 else j + 1)
                a, b = xs[k], xs[k + (2 if j == 0 else 1)]
                d.rectangle([round(a * mv.S), round(r * g['row_mm'] * mv.S), round(b * mv.S) - 1,
                             round((r + 1) * g['row_mm'] * mv.S) - 1], fill=tuple(mv.rgb255(c)))
    return im


def sheet(columns, title):
    w, h = columns[0][1].size
    pad, head = 10, 18
    im = Image.new('RGB', (pad + len(columns) * (w + pad), head + pad + h + head), (24, 24, 28))
    d = ImageDraw.Draw(im)
    d.text((pad, 4), title, fill=(235, 235, 235))
    for i, (name, pic) in enumerate(columns):
        x = pad + i * (w + pad)
        d.text((x, head + pad // 2), name, fill=(220, 220, 220))
        im.paste(pic, (x, head + pad + head))
    return im


LABELS = ('1', '2', '3', '4')                  # --label: front-strip marks the font has (LABELS in planner.ts)
MAX_CAP_LAYERS = 6                             # --cap-layers: 5 filaments give 5**6 = 15625 cap stacks to search
MAX_K_UNDER = 5                                # the most black under a cap the planner picks (the through-black check)
MIN_WIDTH_HINT = 40                            # the bed check suggests widths down to this (mm)


def mm(x):
    """A size in mm for a message: at most one decimal (rounded half up, like toFixed), no trailing '.0'."""
    from decimal import ROUND_HALF_UP, Decimal
    s = str(Decimal(x).quantize(Decimal('0.1'), ROUND_HALF_UP))
    return s[:-2] if s.endswith('.0') else s


def bed_size(shell=vp.SHELL):
    """(x, y) mm of the printable area in the slicer project shell's settings (the 5-slot Kobra X: 260 x 260)."""
    return bp.bed_size(json.loads((Path(shell) / 'Metadata/project_settings.config').read_text(encoding='utf-8')))


def plate_size(width_mm, aspect, pitch, row_mm):
    """(pw, ph) mm of the one-panel plate for a top picture of width/height `aspect`, the same geometry as
    prep_image.prepare and view_plate.layout; None when the width is under one rib period."""
    n_ribs = int(width_mm // pitch)
    if n_ribs < 1:
        return None
    width = n_ribs * pitch
    n_rows = max(1, int(round(width / aspect / row_mm)))
    return 2 * bp.MARGIN + width, 2 * bp.MARGIN + bp.STRIP + n_rows * row_mm


def bed_problem(width_mm, aspect, pitch, row_mm, bed):
    """None if the plate fits the bed beside or in front of the prime tower (build_image_plate.place), else what to
    tell the user: the plate's size and the widest whole-mm width from MIN_WIDTH_HINT up to width_mm that fits."""
    bx, by = bed
    fits = lambda size: size is not None and bp.place(*size, bed) is not None     # noqa: E731
    size = plate_size(width_mm, aspect, pitch, row_mm)
    if size is None or fits(size):
        return None
    for w in range(int(width_mm // 1), MIN_WIDTH_HINT - 1, -1):
        if fits(plate_size(w, aspect, pitch, row_mm)):
            why = (f'larger than the {mm(bx)} x {mm(by)} mm bed' if size[0] > bx or size[1] > by else
                   f'which leaves no room for the prime tower on the {mm(bx)} x {mm(by)} mm bed')
            return (f'The plate would be {mm(size[0])} x {mm(size[1])} mm, {why}. '
                    f'Use a width of {w} mm or less for this picture.')
    return 'This picture is too tall for the bed at any width.'


def check_args(a):
    """Refuse options the planner cannot use, before anything is planned or written."""
    if a.tilt_range_from != 'common' and (a.tilt_range or a.tilt_fit == 'none'):
        raise SystemExit('--tilt-range-from ends needs the reach fit: not with --tilt-range or --tilt-fit none')
    if a.rib_beads == 1 and a.tilt_right:
        raise SystemExit('one-bead ribs have one wall for both sides: same tilt only')
    if a.optics_cmd:
        mv.optics_timeout(a.optics_timeout)          # a bad --optics-timeout or environment value stops here
    if a.label not in LABELS:
        raise SystemExit(f"--label must be one of {' '.join(LABELS)} (the front-strip font has no others), "
                         f'not {a.label!r}')
    if a.tilt_range and not a.tilt_range[1] - a.tilt_range[0] > 2:
        raise SystemExit(f'--tilt-range {mm(a.tilt_range[0])} {mm(a.tilt_range[1])}: HI must be more than 2 L* above '
                         'LO, or the tilt image is flattened or turned upside down')
    rib_w = a.rib_beads * mv.GEOMETRY['bead']
    if not a.pitch > rib_w:
        raise SystemExit(f'--pitch {a.pitch} mm leaves no groove beside a {mm(rib_w)} mm rib')
    if not a.row_mm > 0:
        raise SystemExit(f'--row-mm must be more than 0, not {a.row_mm}')
    if a.floor_cells < 1:
        raise SystemExit(f'--floor-cells must be at least 1, not {a.floor_cells}')
    if a.k_under is not None and a.k_under < 0:
        raise SystemExit(f'--k-under must be 0 or more black layers, not {a.k_under}')
    if not a.cap_free_de >= 0:
        raise SystemExit(f'--cap-free-de must be 0 or more, not {a.cap_free_de}')
    if not 1 <= a.cap_layers <= MAX_CAP_LAYERS:
        raise SystemExit(f'--cap-layers must be 1 to {MAX_CAP_LAYERS}, not {a.cap_layers}')
    top = a.cap_layers + (MAX_K_UNDER if a.k_under is None else a.k_under)
    if a.rib_layers <= top:
        raise SystemExit(f'--rib-layers {a.rib_layers} leaves no wall under a {a.cap_layers}-layer cap and up to '
                         f'{top - a.cap_layers} black layers: use at least {top + 1}')
    n_ribs = int(a.width_mm // a.pitch)
    if n_ribs < 1:
        raise SystemExit(f'width {mm(a.width_mm)} mm is narrower than one {mm(a.pitch)} mm rib period')
    narrow = vp.front_strip_too_narrow(n_ribs, a.pitch, a.label)
    if narrow is not None:
        raise SystemExit(f'{mm(n_ribs * a.pitch)} mm is too narrow for the front-strip marks (the label would overlap '
                         f'the UP arrow): make the plate at least {mm(narrow)} mm wide')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out', type=Path)
    ap.add_argument('name')
    ap.add_argument('--top', required=True, type=Path)
    ap.add_argument('--tilt', required=True, type=Path)
    ap.add_argument('--tilt-right', type=Path)
    ap.add_argument('--width-mm', type=float, default=100.)
    ap.add_argument('--label', default='1', help='mark printed in the front strip (one of 1 2 3 4)')
    ap.add_argument('--spools', type=Path, help='spool set JSON (spools.py): a hex and TD per channel; default '
                    'spools/example-5slot.json')
    ap.add_argument('--optics-cmd', help='external optics provider, run as CMD REQUEST OUT (see OPTICS.md)')
    ap.add_argument('--optics-timeout', type=float, metavar='SECONDS',
                    help=f'stop an --optics-cmd provider after this long (default ${mv.OPTICS_TIMEOUT_ENV} or 600)')
    ap.add_argument('--behind', type=float, default=0.2,
                    help='reflectance seen through a rib behind its far face (0 = black)')
    ap.add_argument('--tilt-fit', choices=('lightness', 'none'), default='lightness')
    ap.add_argument('--caps', choices=('front', 'tilt', 'top'), default='front',
                    help='front: top colour, minus streaks (default); tilt: each cap for both views by period; '
                         'top: plan caps for the top image only')
    ap.add_argument('--cap-max-l', type=float, default=60., help='--caps front: no cap lighter than this L* over a '
                    'tilt colour more than 10 L* darker than the cap allows (the cap may be up to tilt L* + 10)')
    ap.add_argument('--cap-free-de', type=float, default=3., help='--caps front: blend toward the tilt colour while '
                    'the cap costs at most this many dE00 more against the top colour')
    ap.add_argument('--cap-tilt-weight', type=float, default=1.,
                    help='--caps tilt: weight of the 45-degree error against the straight-down error')
    # geometry (the defaults are the printed plates'; anything else is for spacing studies until printed)
    ap.add_argument('--pitch', type=float, default=pi.GEOMETRY['pitch'], help='rib period, mm')
    ap.add_argument('--rib-layers', type=int, default=pi.GEOMETRY['rib_layers'])
    ap.add_argument('--row-mm', type=float, default=1., help='cell length along the ribs')
    ap.add_argument('--floor-cells', type=int, default=3, help='top-image cells across each groove')
    ap.add_argument('--cap-aim', choices=('image', 'fitted'), default='image',
                    help='--caps tilt: judge caps against the tilt image (default) or the fitted wall target')
    ap.add_argument('--k-under', type=int, help='black layers under the caps (default: the fewest that hide the wall)')
    ap.add_argument('--cap-backing', choices=('black', 'wall'), default='black',
                    help='black: caps planned and judged as if on opaque black (default); wall: judged on their '
                         'real rib column (cap, black under it, the wall below), so fewer black layers can work')
    ap.add_argument('--cap-layers', type=int, default=mv.GEOMETRY['cap_layers'], help='most layers in a cap')
    ap.add_argument('--rib-beads', type=int, choices=(1, 2), default=2,
                    help='1: one-bead ribs, same tilt only, simulation only (no 3MF)')
    ap.add_argument('--tilt-range', type=float, nargs=2, metavar=('LO', 'HI'),
                    help='fit the tilt image into this L* range instead of what this geometry reaches')
    ap.add_argument('--tilt-range-from', choices=TILT_RANGE_FROM, default='common',
                    help="whose reach the tilt image is fitted into: common (default) = the most common cap of the "
                         "top-image-only plan, before caps are re-chosen; ends = after the caps are chosen, the dark "
                         "end from the caps over the image's darkest cells, the light end from those over its lightest "
                         "(one mapping for the whole image)")
    ap.add_argument('--no-build', action='store_true', help='plan and simulate only: no preview, no 3MF')
    ap.add_argument('--keep-oracle-io', action='store_true',
                    help='keep the optics requests and replies in OUT (oracle-request.json, oracle-response.json, '
                         'oracle-caps-request.json, oracle-caps.json) for golden reference cases; the plan is the same')
    a = ap.parse_args(argv)
    check_args(a)
    spools = sp.load(a.spools)
    top_im = pi.load(a.top)
    too_big = bed_problem(a.width_mm, top_im.size[0] / top_im.size[1], a.pitch, a.row_mm, bed_size())
    if too_big:
        raise SystemExit(too_big)
    a.out = a.out.resolve()
    a.out.mkdir(parents=True, exist_ok=True)

    over = {k: v for k, v in (('pitch', a.pitch), ('rib_layers', a.rib_layers),
                              ('rib', a.rib_beads * mv.GEOMETRY['bead'])) if v != pi.GEOMETRY[k]}
    prep = pi.prepare(top_im, pi.load(a.tilt), pi.load(a.tilt_right) if a.tilt_right else None, a.width_mm,
                      row_mm=a.row_mm, floor_cells=a.floor_cells, **over)
    prep['sources'] = {k: {'name': v.name, 'sha256': hashlib.sha256(v.read_bytes()).hexdigest()}
                       for k, v in (('top', a.top), ('tilt', a.tilt), ('tilt_right', a.tilt_right)) if v}
    (a.out / f'{a.name}.targets.json').write_text(json.dumps(prep))
    g = geometry(prep['geometry'], a.rib_beads)
    g['cap_layers'] = a.cap_layers
    T = prep['targets']
    split = g['sides'] == 2
    rib_w = a.rib_beads * g['bead']
    allowed = None if split else SOLID

    behinds = sorted(set(BEHINDS) | {a.behind})
    req = a.out / 'oracle-request.json'
    req.write_text(json.dumps({
        'floor_targets': sorted({h for row in T['floor'] for h in row}),
        'cap_targets': sorted({h for row in T['cap'] for h in row}),
        'cap_layers': g['cap_layers'], 'floor_layers': g['floor_layers'], 'bead_layers': g['bead_layers'],
        'behind': behinds}))
    oracle_path = a.out / f'{a.name}.oracle.json'
    oracle = mv.run_oracle(req, oracle_path, a.optics_cmd, spools, a.optics_timeout)
    if a.keep_oracle_io:
        (a.out / 'oracle-response.json').write_bytes(oracle_path.read_bytes())   # NAME.oracle.json gets the caps merged in
        req = a.out / 'oracle-request.tmp.json'         # later requests must not overwrite the kept one
    else:
        req.unlink()

    def black_under():
        # the fewest black layers under the caps that keep every wall from showing through by more than 4 dE00
        through = oracle['cap_through_black_dE00']
        ok = [int(k) for k, v in through.items() if v <= 4]
        if a.k_under is not None:
            g['k_under'] = a.k_under
            if a.k_under not in ok:
                print(f'WARNING: --k-under {a.k_under} lets the walls show through the caps by up to '
                      f"{through.get(str(a.k_under), '?')} dE00 (limit 4); --cap-backing wall judges caps on the real column")
        elif not ok:
            # no checked count hides the walls: take the most black checked and say so (the plan still builds)
            g['k_under'] = max(int(k) for k in through)
            print(f"WARNING: walls show through the caps by up to {through[str(g['k_under'])]} dE00 with "
                  f"{g['k_under']} black layers under them (limit 4) [sim]: a more opaque black (a lower TD) hides them")
        else:
            g['k_under'] = min(ok)
        G = g['pitch'] - a.rib_beads * g['bead']
        band = round(min(g['rib_layers'] * g['layer'], G) / g['layer'])     # face layers seen at 45 degrees
        if band - g['cap_layers'] - g['k_under'] < 1:
            raise SystemExit(f"no wall shows at 45 degrees: {band} face layers seen, {g['cap_layers']} cap + "
                             f"{g['k_under']} black on top")
        print(f"black under the caps: {g['k_under']} layers (through-black worst dE00 {through})")
    black_under()

    stacks, lins, index = [], [], {}

    def intern(s, lin):
        key = tuple(s)
        if key not in index:
            index[key] = len(stacks)
            stacks.append(list(s))
            lins.append([round(v, 6) for v in lin])
        return index[key]

    cap_idx = [[intern(oracle['cap'][h]['stack'], oracle['cap'][h]['lin']) for h in row] for row in T['cap']]
    floor_idx = [[intern(oracle['floor'][h]['stack'], oracle['floor'][h]['lin']) for h in row] for row in T['floor']]
    assert max(len(stacks[i]) for row in floor_idx for i in row) <= g['floor_layers']
    assert max(len(stacks[i]) for row in cap_idx for i in row) <= g['cap_layers']

    opt = optics(oracle, a.behind, a.rib_beads)
    common = Counter(i for row in cap_idx for i in row).most_common(1)[0][0]
    sides = ('left', 'right')

    def fit():
        lo, hi = mv.reach(g, rib_w, opt, stacks[common], np.array(lins[common]), allowed)
        flo, fhi = a.tilt_range or (lo, hi)
        return lo, hi, {'left': fit_tilt(T['tilt_left'], flo, fhi, a.tilt_fit),
                        'right': fit_tilt(T['tilt_right'], flo, fhi, a.tilt_fit)}
    lo, hi, fitted = fit()

    fc = g['floor_cells']
    fw = (g['pitch'] - rib_w) / fc

    def aim(side, r, p):
        """The tilt colour a cap is judged against: the image itself (default, what the [print] showed the
        walls reach) or, with --cap-aim fitted, the fitted target the wall model plans for (self-consistent sim)."""
        if a.cap_aim == 'fitted':
            return mv.lab_to_lin(fitted[side][r, p])
        return rs.to_lin(T[f'tilt_{side}'][r][p])
    cands = [[[(0., T['cap'][r][p])] for p in range(g['n_ribs'])] for r in range(g['n_rows'])]
    if a.caps in ('tilt', 'front'):
        # cap candidates: the top colour blended toward the cell's tilt colour (both sides' mean), linear light
        for r in range(g['n_rows']):
            for p in range(g['n_ribs']):
                top = rs.to_lin(T['cap'][r][p])
                tilt = (aim('left', r, p) + aim('right', r, p)) / 2
                cands[r][p] += [(t, rs.to_hex((1 - t) * top + t * tilt)) for t in CAP_BLENDS if t > 0]
        new = sorted({h for row in cands for cell in row for _, h in cell} - set(oracle['cap']))
        req.write_text(json.dumps({'floor_targets': [], 'cap_targets': new, 'cap_layers': g['cap_layers'],
                                   'floor_layers': g['floor_layers'], 'bead_layers': g['bead_layers'],
                                   'behind': behinds}))
        if a.keep_oracle_io:
            req.replace(a.out / 'oracle-caps-request.json')     # overwrites a kept one on Windows too
            more = mv.run_oracle(a.out / 'oracle-caps-request.json', a.out / 'oracle-caps.json', a.optics_cmd, spools,
                                 a.optics_timeout)
        else:
            more = mv.run_oracle(req, a.out / 'oracle-caps.json', a.optics_cmd, spools, a.optics_timeout)
            req.unlink()
            (a.out / 'oracle-caps.json').unlink()
        oracle['cap'].update(more['cap'])
        oracle['cap_through_black_dE00'] = {k: max(v, more['cap_through_black_dE00'][k])
                                            for k, v in oracle['cap_through_black_dE00'].items()}
        oracle_path.write_text(json.dumps(oracle))
        k_before = g['k_under']
        black_under()
        if g['k_under'] != k_before:
            lo, hi, fitted = fit()
        print(f'cap candidates: {len(new)} more cap colours planned', flush=True)

    def top_period(cap_lin, r, p):
        """Straight-down colour of period (r, p) with this cap colour (cap_lin 0: the floor cells' part only)."""
        cells = [np.array(lins[floor_idx[r][p * fc + c]]) for c in range(fc)]
        return (rib_w * cap_lin + fw * sum(cells)) / g['pitch']

    shares = rs.parts(g['design_angle'], rib_w, g['rib_layers'] * g['layer'], g['pitch'] - rib_w)[:2]

    reach_of_cap = {}

    def reach_of(ci):
        if ci not in reach_of_cap:
            reach_of_cap[ci] = mv.reach(g, rib_w, opt, stacks[ci], np.array(lins[ci]), allowed)
        return reach_of_cap[ci]

    def choose(cap_top):
        """Pick each cell's cap (cap_top(r, p, i): candidate i's colour seen from the top), then plan its wall.
        Returns walls, costs, chosen, cache and the wall targets (lo, hi, fitted) the walls were planned for."""
        picks = []
        for r in range(g['n_rows']):
            prow = []
            for p in range(g['n_ribs']):
                if len(cands[r][p]) > 1:
                    want = (rib_w * rs.to_lin(T['cap'][r][p]) +
                            fw * sum(rs.to_lin(T['floor'][r][p * fc + c]) for c in range(fc))) / g['pitch']
                    seen = [cap_top(r, p, i) for i in range(len(cands[r][p]))]
                    if a.caps == 'front':
                        k = front_cap(seen, rs.to_lin(T['cap'][r][p]), [aim(s, r, p) for s in ('left', 'right')],
                                      a.cap_max_l, a.cap_free_de)
                    else:
                        k = best_cap(seen, top_period(0, r, p), want, [aim(s, r, p) for s in ('left', 'right')],
                                     rib_w / g['pitch'], shares, a.cap_tilt_weight)
                else:
                    k = 0
                t, h = cands[r][p][k]
                prow.append((t, intern(oracle['cap'][h]['stack'], oracle['cap'][h]['lin'])))
            picks.append(prow)
        wlo, whi, wfit = lo, hi, fitted
        if a.tilt_range_from == 'ends':
            wlo, whi = ends_range([tilt_position(T[f'tilt_{s}']) for s in sides],
                                  [[ci for _, ci in row] for row in picks], reach_of)
            wfit = {s: fit_tilt(T[f'tilt_{s}'], wlo, whi, a.tilt_fit) for s in sides}
        cache, walls, costs, chosen = {}, [], [], Counter()
        for r in range(g['n_rows']):
            wrow = []
            for p in range(g['n_ribs']):
                t, ci = picks[r][p]
                tl, tr = wfit['left'][r, p], wfit['right'][r, p]
                key = (ci, *np.round(tl).astype(int), *np.round(tr).astype(int))
                if key not in cache:
                    cache[key] = mv.plan_wall(g, rib_w, opt, stacks[ci], np.array(lins[ci]), np.round(tl),
                                              np.round(tr), allowed)
                pat, c = cache[key]
                cap_idx[r][p] = ci
                chosen[t] += 1
                wrow.append(pat)
                costs.append(c)
            walls.append(wrow)
            if r % 10 == 9:
                print(f'walls: row {r + 1}/{g["n_rows"]}, {len(cache)} distinct', flush=True)
        return walls, costs, chosen, cache, (wlo, whi, wfit)

    walls, costs, chosen, cache, wall_fit = choose(lambda r, p, i: np.array(oracle['cap'][cands[r][p][i][1]]['lin']))
    cap_top = None
    if a.cap_backing == 'wall':
        beads = ('left',) if a.rib_beads == 1 else ('left', 'right')

        def columns_of(cap, pat):
            """Bottom-first tool columns of one rib, one per bead: floor pad, wall, black under the cap, cap."""
            n = g['rib_layers'] - len(cap) - g['k_under']
            return [tuple([vp.BLACK] * g['floor_layers'] + [pat[j % len(pat)][s] for j in range(n)][::-1] +
                          [vp.BLACK] * g['k_under'] + list(cap)) for s in range(len(beads))]

        def predict(cols):
            seqs = sorted(set(cols))
            req.write_text(json.dumps({'floor_targets': [], 'cap_targets': [], 'cap_layers': g['cap_layers'],
                                       'floor_layers': g['floor_layers'], 'bead_layers': g['bead_layers'],
                                       'behind': [a.behind], 'sequences': [list(s) for s in seqs]}))
            out = mv.run_oracle(req, a.out / 'oracle-columns.json', a.optics_cmd, spools, a.optics_timeout)
            req.unlink()
            (a.out / 'oracle-columns.json').unlink()
            return dict(zip(seqs, (np.array(v) for v in out['sequences_lin'])))

        # the caps' real top colours over the walls just planned, then pick again and re-plan the walls
        cand_cols = [[[columns_of(oracle['cap'][h]['stack'], walls[r][p]) for _, h in cands[r][p]]
                      for p in range(g['n_ribs'])] for r in range(g['n_rows'])]
        seen = predict([c for row in cand_cols for cell in row for cols in cell for c in cols])
        walls, costs, chosen, cache, wall_fit = choose(lambda r, p, i: np.mean([seen[c] for c in cand_cols[r][p][i]], 0))
        # and the real top colours of what was finally chosen, for the simulation
        final = [[columns_of(stacks[cap_idx[r][p]], walls[r][p]) for p in range(g['n_ribs'])]
                 for r in range(g['n_rows'])]
        seen = predict([c for row in final for cols in row for c in cols])
        cap_top = [[np.mean([seen[c] for c in cols], 0) for cols in row] for row in final]
        print('caps re-picked on their real rib columns', flush=True)
    lo, hi, fitted = wall_fit           # the range and targets the walls were planned for (the plan records these)
    if a.tilt_range_from != 'common':
        print(f'tilt range from {a.tilt_range_from}: L* {lo:.1f}-{hi:.1f}', flush=True)
    # drop stacks no cell uses (cap candidates that lost), keeping first-use order
    used = sorted({i for row in cap_idx for i in row} | {i for row in floor_idx for i in row})
    remap = {old: new for new, old in enumerate(used)}
    stacks, lins = [stacks[i] for i in used], [lins[i] for i in used]
    cap_idx = [[remap[i] for i in row] for row in cap_idx]
    floor_idx = [[remap[i] for i in row] for row in floor_idx]

    panel = {'label': a.label, 'core': None, 'name': 'split tilt' if split else 'same tilt', 'rib_w': rib_w,
             'reach_lightness_45': [round(lo, 1), round(hi, 1)], 'cap': cap_idx, 'floor': floor_idx, 'wall': walls,
             'fitted_tilt_targets': {s: [[rs.to_hex(mv.lab_to_lin(v)) for v in row] for row in fitted[s]] for s in sides}}
    if cap_top is not None:
        panel['cap_top_lin'] = [[[round(float(v), 6) for v in c] for c in row] for row in cap_top]
    cap_seen = (lambda r, p: np.array(lins[cap_idx[r][p]])) if cap_top is None else (lambda r, p: cap_top[r][p])
    plan = {'title': f'OpticalShift image plate {a.name}', 'evidence': '[sim]', 'optics': mv.optics_info(oracle),
            'spools': spools, 'geometry': g, 'behind': a.behind, 'tilt_fit': a.tilt_fit,
            'caps': {'mode': a.caps, **({'tilt_weight': a.cap_tilt_weight} if a.caps == 'tilt' else {}),
                     **({'max_l': a.cap_max_l, 'free_dE00': a.cap_free_de} if a.caps == 'front' else {}),
                     'blends': list(CAP_BLENDS) if a.caps != 'top' else [0],
                     'cells_by_blend': {str(k): v for k, v in sorted(chosen.items())}},
            'cap_through_black_dE00': oracle['cap_through_black_dE00'], 'panels': [panel], 'stacks': stacks,
            'lin': lins, 'targets': T, 'sources': prep['sources']}

    # ---- simulation ----
    top_err = [rs.de2000(rs.lab(np.array(lins[floor_idx[r][c]])), rs.lab(rs.to_lin(T['floor'][r][c])))
               for r in range(g['n_rows']) for c in range(len(T['floor'][0]))]
    want_top = [rs.lab((rib_w * rs.to_lin(T['cap'][r][p]) +
                        fw * sum(rs.to_lin(T['floor'][r][p * fc + c]) for c in range(fc))) / g['pitch'])
                for r in range(g['n_rows']) for p in range(g['n_ribs'])]
    top_per = [rs.de2000(rs.lab(top_period(cap_seen(r, p), r, p)), want_top[r * g['n_ribs'] + p])
               for r in range(g['n_rows']) for p in range(g['n_ribs'])]
    cap_l = np.array([[rs.lab(rs.to_lin(h))[0] for h in row] for row in T['cap']])
    bright = cap_l >= np.percentile(cap_l, 90)             # where the top image's highlights sit on the caps
    sim = {'top_floor_cells_dE00': stats(top_err), 'top_period_dE00': stats(top_per),
           'tilt_vs_fitted_target_dE00': {}, 'tilt_45_on_brightest_tenth_of_caps_dE00': {},
           'wall_search_cost_dE00_left_plus_right': stats(costs)}
    views = {}
    for behind in behinds:
        o = optics(oracle, behind, a.rib_beads)
        for side in sides:
            for angle in ANGLES:
                v = mv.panel_views(g, rib_w, plan, panel, o, oracle, angle, side)
                err = rs.de2000(rs.lab(v), fitted[side])
                sim['tilt_vs_fitted_target_dE00'].setdefault(str(behind), {})[f'{side} {angle}'] = stats(err)
                if angle == 45:
                    sim['tilt_45_on_brightest_tenth_of_caps_dE00'].setdefault(str(behind), {})[side] = stats(err[bright])
                if behind == a.behind:
                    views[(side, angle)] = v
    plan['sim'] = sim
    if a.tilt_range:
        plan['tilt_range'] = a.tilt_range
    if a.tilt_range_from != 'common':
        plan['tilt_range_from'] = a.tilt_range_from
    plan_path = a.out / f'{a.name}.plan.json'
    plan_path.write_text(json.dumps(plan))
    summary = {'stacks': len(stacks), 'distinct_walls': len(cache), 'reach_lightness_45': panel['reach_lightness_45'],
               'caps': plan['caps'], 'highlights_45': sim['tilt_45_on_brightest_tenth_of_caps_dE00'][str(a.behind)],
               'sim': {k: v for k, v in sim.items() if k not in ('tilt_vs_fitted_target_dE00',
                                                                 'tilt_45_on_brightest_tenth_of_caps_dE00')},
               'tilt_45': {s: sim['tilt_vs_fitted_target_dE00'][str(a.behind)][f'{s} 45'] for s in sides}}
    if a.no_build or a.rib_beads == 1:
        print(json.dumps(summary, indent=1))
        return plan

    # ---- preview ----
    lin = lambda i: np.array(lins[i])                                     # noqa: E731
    top_sim = [[[cap_seen(r, p)] + [lin(floor_idx[r][p * fc + c]) for c in range(fc)]
                for p in range(g['n_ribs'])] for r in range(g['n_rows'])]
    top_tgt = [[[rs.to_lin(T['cap'][r][p])] + [rs.to_lin(T['floor'][r][p * fc + c]) for c in range(fc)]
                for p in range(g['n_ribs'])] for r in range(g['n_rows'])]
    fit_pic = {s: mv.draw_view(g, 0, np.array([[mv.lab_to_lin(v) for v in row] for row in fitted[s]]), 0, s)
               for s in sides}
    cols = [('top target', draw_top(g, rib_w, top_tgt)), ('straight down [sim]', draw_top(g, rib_w, top_sim)),
            ('left target (fitted)', fit_pic['left']), ('from left 45° [sim]', mv.draw_view(g, rib_w, views[('left', 45)], 45, 'left')),
            ('from right 45° [sim]', mv.draw_view(g, rib_w, views[('right', 45)], 45, 'right')),
            ('right target (fitted)', fit_pic['right'])]
    title = f"OpticalShift {a.name}, {spools['name']} [sim], behind {a.behind}"
    near = sheet(cols, f'{title}: rib scale')
    far = sheet([(n, im.filter(ImageFilter.GaussianBlur(1.5 * mv.S))) for n, im in cols], f'{title}: about 1 m away')
    pv = Image.new('RGB', (near.width, near.height + far.height), (24, 24, 28))
    pv.paste(near, (0, 0))
    pv.paste(far, (0, near.height))
    pv.save(a.out / f'{a.name}-preview.png')

    vp.write(plan_path, a.out / f'{a.name}.3mf')
    print(json.dumps(summary, indent=1))
    return plan


if __name__ == '__main__':
    main()
