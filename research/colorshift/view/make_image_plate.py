#!/usr/bin/env python3
"""OpticalShift image plate for a 5-slot set (1 Blue, 2 Pink, 3 Yellow, 4 Black, 5 White; see filaments/).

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
  - the tilt image's lightness is stretched into what the walls reach, as before (--tilt-fit none turns it off).

The plate is a one-panel view-test plate, so view_plate.py builds it and view_plate_check.py checks its slice.
Everything this writes is [sim].

usage: make_image_plate.py OUT_DIR NAME --top A.png --tilt B.png [--tilt-right C.png] [--label 1]
                           [--filaments FILE] [--optics-cmd CMD] [--behind 0.2] [--tilt-fit lightness|none]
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
import make_view_test as mv  # noqa: E402
import optics  # noqa: E402
import prep_image as pi  # noqa: E402
import ribsim as rs  # noqa: E402
import view_plate as vp  # noqa: E402

BEHINDS = (0.0, 0.2, 0.4)
ANGLES = (30, 45, 60)
SOLID = [5 * t + t for t in range(5)]          # bead pairs with one filament across the rib


def geometry(prep):
    g = dict(mv.GEOMETRY)
    for k in ('n_ribs', 'n_rows', 'floor_cells', 'row_mm', 'pitch'):
        g[k] = prep[k]
    assert abs(prep['rib'] - 2 * g['bead']) < 1e-9 and prep['layer'] == g['layer'], prep
    assert prep['rib_layers'] == g['rib_layers'] and prep['floor_layers'] == g['floor_layers'], prep
    g['sides'] = prep['sides']
    return g


def fit_tilt(grid, lo, hi, mode):
    """Target Labs per cell. 'lightness' stretches the image's 1st-99th percentile L* into [lo + 1, hi - 1]."""
    labs = np.array([[rs.lab(rs.to_lin(h)) for h in row] for row in grid])
    if mode == 'none':
        return labs
    ls = np.sort(labs[..., 0].ravel())
    a, b = ls[int(.01 * len(ls))], ls[min(len(ls) - 1, int(.99 * len(ls)))]
    t = np.clip((labs[..., 0] - a) / max(b - a, 1e-6), 0, 1)
    out = labs.copy()
    out[..., 0] = lo + 1 + t * (hi - lo - 2)
    return out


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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out', type=Path)
    ap.add_argument('name')
    ap.add_argument('--top', required=True, type=Path)
    ap.add_argument('--tilt', required=True, type=Path)
    ap.add_argument('--tilt-right', type=Path)
    ap.add_argument('--width-mm', type=float, default=100.)
    ap.add_argument('--label', default='1', help='mark printed in the front strip (one of 1 2 3)')
    ap.add_argument('--filaments', type=Path, default=optics.DEFAULT_FILAMENTS,
                    help='hex + TD per slot (JSON); slot 4 is black and slot 5 white')
    ap.add_argument('--optics-cmd', help='external optics provider, run as CMD REQUEST OUT (see OPTICS.md)')
    ap.add_argument('--behind', type=float, default=0.2,
                    help='reflectance seen through a rib behind its far face (0 = black)')
    ap.add_argument('--tilt-fit', choices=('lightness', 'none'), default='lightness')
    a = ap.parse_args(argv)
    a.out = a.out.resolve()
    a.out.mkdir(parents=True, exist_ok=True)

    prep = pi.prepare(pi.load(a.top), pi.load(a.tilt), pi.load(a.tilt_right) if a.tilt_right else None, a.width_mm)
    prep['sources'] = {k: {'name': v.name, 'sha256': hashlib.sha256(v.read_bytes()).hexdigest()}
                       for k, v in (('top', a.top), ('tilt', a.tilt), ('tilt_right', a.tilt_right)) if v}
    (a.out / f'{a.name}.targets.json').write_text(json.dumps(prep))
    g = geometry(prep['geometry'])
    T = prep['targets']
    split = g['sides'] == 2
    rib_w = 2 * g['bead']
    allowed = None if split else SOLID

    behinds = sorted(set(BEHINDS) | {a.behind})
    req = a.out / 'oracle-request.json'
    req.write_text(json.dumps({
        'floor_targets': sorted({h for row in T['floor'] for h in row}),
        'cap_targets': sorted({h for row in T['cap'] for h in row}),
        'cap_layers': g['cap_layers'], 'floor_layers': g['floor_layers'], 'bead_layers': g['bead_layers'],
        'behind': behinds, 'filaments': optics.load_filaments(a.filaments)}))
    oracle = mv.run_oracle(req, a.out / f'{a.name}.oracle.json', a.optics_cmd)
    req.unlink()
    # the fewest black layers under the caps that keep every wall from showing through by more than 4 dE00
    through = oracle['cap_through_black_dE00']
    ok = [int(k) for k, v in through.items() if v <= 4]
    if not ok:
        raise SystemExit(f'walls show through every checked black layer count under the caps: {through}')
    g['k_under'] = min(ok)
    print(f"black under the caps: {g['k_under']} layers (through-black worst dE00 {through})")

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

    opt = mv.Optics(oracle, a.behind, None, 2)
    common = Counter(i for row in cap_idx for i in row).most_common(1)[0][0]
    lo, hi = mv.reach(g, rib_w, opt, stacks[common], np.array(lins[common]), allowed)
    sides = ('left', 'right')
    fitted = {'left': fit_tilt(T['tilt_left'], lo, hi, a.tilt_fit),
              'right': fit_tilt(T['tilt_right'], lo, hi, a.tilt_fit)}

    cache, walls, costs = {}, [], []
    for r in range(g['n_rows']):
        wrow = []
        for p in range(g['n_ribs']):
            ci = cap_idx[r][p]
            tl, tr = fitted['left'][r, p], fitted['right'][r, p]
            key = (ci, *np.round(tl).astype(int), *np.round(tr).astype(int))
            if key not in cache:
                cache[key] = mv.plan_wall(g, rib_w, opt, stacks[ci], np.array(lins[ci]), np.round(tl), np.round(tr),
                                          allowed)
            pat, c = cache[key]
            wrow.append(pat)
            costs.append(c)
        walls.append(wrow)
        if r % 10 == 9:
            print(f'walls: row {r + 1}/{g["n_rows"]}, {len(cache)} distinct', flush=True)

    panel = {'label': a.label, 'core': None, 'name': 'split tilt' if split else 'same tilt', 'rib_w': rib_w,
             'reach_lightness_45': [round(lo, 1), round(hi, 1)], 'cap': cap_idx, 'floor': floor_idx, 'wall': walls,
             'fitted_tilt_targets': {s: [[rs.to_hex(mv.lab_to_lin(v)) for v in row] for row in fitted[s]] for s in sides}}
    plan = {'title': f'OpticalShift image plate {a.name}', 'evidence': '[sim]', 'optics': mv.optics_info(oracle),
            'geometry': g, 'behind': a.behind, 'tilt_fit': a.tilt_fit,
            'cap_through_black_dE00': oracle['cap_through_black_dE00'], 'panels': [panel], 'stacks': stacks,
            'lin': lins, 'targets': T, 'sources': prep['sources']}

    # ---- simulation ----
    top_err = [rs.de2000(rs.lab(np.array(lins[floor_idx[r][c]])), rs.lab(rs.to_lin(T['floor'][r][c])))
               for r in range(g['n_rows']) for c in range(len(T['floor'][0]))]
    sim = {'top_floor_cells_dE00': stats(top_err), 'tilt_vs_fitted_target_dE00': {},
           'wall_search_cost_dE00_left_plus_right': stats(costs)}
    views = {}
    for behind in behinds:
        o = mv.Optics(oracle, behind, None, 2)
        for side in sides:
            for angle in ANGLES:
                v = mv.panel_views(g, rib_w, plan, panel, o, oracle, angle, side)
                err = rs.de2000(rs.lab(v), fitted[side])
                sim['tilt_vs_fitted_target_dE00'].setdefault(str(behind), {})[f'{side} {angle}'] = stats(err)
                if behind == a.behind:
                    views[(side, angle)] = v
    plan['sim'] = sim
    plan_path = a.out / f'{a.name}.plan.json'
    plan_path.write_text(json.dumps(plan))

    # ---- preview ----
    lin = lambda i: np.array(lins[i])                                     # noqa: E731
    fc = g['floor_cells']
    top_sim = [[[lin(cap_idx[r][p])] + [lin(floor_idx[r][p * fc + c]) for c in range(fc)]
                for p in range(g['n_ribs'])] for r in range(g['n_rows'])]
    top_tgt = [[[rs.to_lin(T['cap'][r][p])] + [rs.to_lin(T['floor'][r][p * fc + c]) for c in range(fc)]
                for p in range(g['n_ribs'])] for r in range(g['n_rows'])]
    fit_pic = {s: mv.draw_view(g, 0, np.array([[mv.lab_to_lin(v) for v in row] for row in fitted[s]]), 0, s)
               for s in sides}
    cols = [('top target', draw_top(g, rib_w, top_tgt)), ('straight down [sim]', draw_top(g, rib_w, top_sim)),
            ('left target (fitted)', fit_pic['left']), ('from left 45° [sim]', mv.draw_view(g, rib_w, views[('left', 45)], 45, 'left')),
            ('from right 45° [sim]', mv.draw_view(g, rib_w, views[('right', 45)], 45, 'right')),
            ('right target (fitted)', fit_pic['right'])]
    title = f'OpticalShift {a.name}, 5-slot [sim], behind {a.behind}'
    near = sheet(cols, f'{title}: rib scale')
    far = sheet([(n, im.filter(ImageFilter.GaussianBlur(1.5 * mv.S))) for n, im in cols], f'{title}: about 1 m away')
    pv = Image.new('RGB', (near.width, near.height + far.height), (24, 24, 28))
    pv.paste(near, (0, 0))
    pv.paste(far, (0, near.height))
    pv.save(a.out / f'{a.name}-preview.png')

    vp.write(plan_path, a.out / f'{a.name}.3mf')
    print(json.dumps({'stacks': len(stacks), 'distinct_walls': len(cache), 'reach_lightness_45': panel['reach_lightness_45'],
                      'sim': {k: v for k, v in sim.items() if k != 'tilt_vs_fitted_target_dE00'},
                      'tilt_45': {s: sim['tilt_vs_fitted_target_dE00'][str(a.behind)][f'{s} 45'] for s in sides}}, indent=1))


if __name__ == '__main__':
    main()
