#!/usr/bin/env python3
"""OpticalShift view-test plate: build the 5-slot Kobra X 3MF from plan.json (made by make_view_test.py).

Panels sit side by side, each a field of ribs running along Y. Per panel, layers above the 0.44 mm black
base, bottom to top:
  - floor: 12 layers. Each groove cell is the planned stack for the top image, padded with black under it;
    under the ribs it is black.
  - ribs:  36 layers on the floor, at the left edge of each 3 mm period. A rib is two 0.42 mm beads (left
    face, right face) or three (left face, core, right face). Each face bead is the dithered wall for its
    own tilt, the core is one filament all the way up, then `k_under` black layers and the planned cap run
    across the whole rib.
Wall tiles (a row behind the panels, slot order left to right): ribs that are one filament from the floor to
the top, on black floors. Straight down they show the filament's cap; tilted, its side-on wall.
Tools are slot - 1: 0 Blue, 1 Pink, 2 Yellow, 3 Black, 4 White (Anycubic PLA preset, every slot).

usage: view_plate.py <plan.json> <out.3mf> [--shell DIR]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'image'))
import build_image_plate as bp  # noqa: E402
sys.path.insert(0, str(HERE))
import spools as sp  # noqa: E402

BLUE, PINK, YELLOW, BLACK, WHITE = range(5)
TOOLS = (BLUE, PINK, YELLOW, BLACK, WHITE)
NAMES = {BLUE: 'Blue', PINK: 'Pink', YELLOW: 'Yellow', BLACK: 'Black', WHITE: 'White'}
SHELL = HERE.parent / 'source-settings-5slot'
GAP = 6.            # flat base between panels


def columns(g, core):
    """X edges within a panel (mm from its left edge) and per column (kind, period, index).
    Rib columns are the beads, left to right: index 0 the left face, 'core', then the right face."""
    beads = ['left', 'core', 'right'] if core is not None else ['left', 'right']
    rib_w = g['bead'] * len(beads)
    fw = (g['pitch'] - rib_w) / g['floor_cells']
    xs, kinds = [0.], []
    for p in range(g['n_ribs']):
        x = p * g['pitch']
        for i, b in enumerate(beads):
            xs.append(x + (i + 1) * g['bead'])
            kinds.append(('rib', p, b))
        for c in range(g['floor_cells']):
            xs.append(x + rib_w + (c + 1) * fw)
            kinds.append(('floor', p, c))
    return xs, kinds


def wall_tools(plan, panel, r, p, bead):
    """Bottom-to-top tools of one face bead (or the core) below the black under the cap."""
    g = plan['geometry']
    cap = plan['stacks'][panel['cap'][r][p]]
    n = g['rib_layers'] - len(cap) - g['k_under']
    if bead == 'core':
        return [panel['core']] * n
    pat = panel['wall'][r][p]                       # top-first list of [left tool, right tool]
    side = 0 if bead == 'left' else 1
    return [pat[j % len(pat)][side] for j in range(n)][::-1]


def panel_cells(plan, i):
    """{(col, row, layer): tool} for panel i above the base. Row 0 is the far edge."""
    g, panel = plan['geometry'], plan['panels'][i]
    xs, kinds = columns(g, panel['core'])
    fl, ku = g['floor_layers'], g['k_under']
    out = {}
    for r in range(g['n_rows']):
        for col, (kind, p, b) in enumerate(kinds):
            if kind == 'floor':
                s = plan['stacks'][panel['floor'][r][p * g['floor_cells'] + b]]
                assert len(s) <= fl, len(s)
                tools = [BLACK] * (fl - len(s)) + s
            else:
                cap = plan['stacks'][panel['cap'][r][p]]
                rib = wall_tools(plan, panel, r, p, b) + [BLACK] * ku + cap
                assert len(rib) == g['rib_layers'], (len(rib), g['rib_layers'])
                tools = [BLACK] * fl + rib
            for k, t in enumerate(tools):
                out[(col, r, k)] = t
    return out


def tile_geometry(plan):
    """Geometry of the wall tiles: the panels' ribs, fewer of them, two beads, no core."""
    g, t = plan['geometry'], plan['wall_tiles']
    return dict(g, n_ribs=t['n_ribs'], n_rows=t['n_rows'])


def tile_cells(plan, j):
    """{(col, row, layer): tool} for wall tile j: every rib bead is the tile's filament from the floor to the
    top (no black under a cap, no planned cap), and the groove floors are black."""
    g = tile_geometry(plan)
    tool = plan['wall_tiles']['tools'][j]
    _, kinds = columns(g, None)
    fl = g['floor_layers']
    out = {}
    for r in range(g['n_rows']):
        for col, (kind, _, _) in enumerate(kinds):
            tools = [BLACK] * fl + ([tool] * g['rib_layers'] if kind == 'rib' else [])
            for k, t in enumerate(tools):
                out[(col, r, k)] = t
    return out


def areas(plan):
    """Every relief area in build order: (kind, index, geometry, x edges, cells)."""
    out = []
    for i, panel in enumerate(plan['panels']):
        g = plan['geometry']
        out.append(('panel', i, g, columns(g, panel['core'])[0], panel_cells(plan, i)))
    if plan.get('wall_tiles'):
        g = tile_geometry(plan)
        for j in range(len(plan['wall_tiles']['tools'])):
            out.append(('tile', j, g, columns(g, None)[0], tile_cells(plan, j)))
    return out


def layout(plan):
    """Plate size, each panel's relief origin (its left edge, image row 0 at +Y), and each wall tile's origin.
    The wall tiles sit in a row behind the panels (far side), left to right in slot order."""
    g = plan['geometry']
    pw_panel = g['n_ribs'] * g['pitch']
    n = len(plan['panels'])
    pw = 2 * bp.MARGIN + n * pw_panel + (n - 1) * GAP
    y_panels = bp.MARGIN + bp.STRIP
    ph = 2 * bp.MARGIN + bp.STRIP + g['n_rows'] * g['row_mm']
    origins = [(bp.MARGIN + i * (pw_panel + GAP), y_panels) for i in range(n)]
    tiles = []
    if plan.get('wall_tiles'):
        tg = tile_geometry(plan)
        tw = tg['n_ribs'] * tg['pitch']
        k = len(plan['wall_tiles']['tools'])
        step = (pw - 2 * bp.MARGIN - tw) / (k - 1)
        assert step >= tw + 3, step
        y_tiles = y_panels + g['n_rows'] * g['row_mm'] + GAP
        tiles = [(bp.MARGIN + j * step, y_tiles) for j in range(k)]
        ph += GAP + tg['n_rows'] * tg['row_mm']
    return pw, ph, origins, tiles


def build(plan):
    pw, ph, origins, tiles = layout(plan)
    plate = bp.Plate(TOOLS)
    plate.box(BLACK, 0, 0, pw, ph, 0, bp.BASE)
    nboxes = 0
    for (kind, i, g, xs, cells), (x0, y0) in zip(areas(plan), origins + tiles):
        n = g['n_rows']
        boxes = bp.merge(cells)
        nboxes += len(boxes)
        for t, c0, c1, r0, r1, k0, k1 in boxes:
            ya, yb = y0 + (n - r1) * g['row_mm'], y0 + (n - r0) * g['row_mm']
            plate.box(t, x0 + xs[c0], ya, xs[c1] - xs[c0], yb - ya, bp.BASE + k0 * bp.STEP, (k1 - k0) * bp.STEP)
        if kind == 'panel':
            plate.text(plan['panels'][i]['label'], x0 + 8, bp.MARGIN - 1)
    front_marks(plate, pw)
    return plate, nboxes, (pw, ph)


def front_marks(plate, pw):
    """The front strip's UP arrow (centred), L and R (at the corners); the panel labels are drawn per panel."""
    cx, ty = pw / 2, bp.MARGIN - 1
    plate.box(YELLOW, cx - .63, ty, 1.26, 4.2, bp.BASE, .24)
    for j, hw in enumerate((2.52, 1.68, .84)):
        plate.box(YELLOW, cx - hw / 2, ty + 4.2 + j * .42, hw, .42, bp.BASE, .24)
    plate.text('L', bp.MARGIN, ty)
    plate.text('R', pw - bp.MARGIN - 2.52, ty)


def marks_overlap(n_ribs, pitch, label):
    """Whether a one-panel plate n_ribs periods wide has front-strip marks that collide."""
    pw = 2 * bp.MARGIN + n_ribs * pitch
    plate = bp.Plate(TOOLS)
    plate.text(label, bp.MARGIN + 8, bp.MARGIN - 1)
    front_marks(plate, pw)
    return bool(bp.overlaps(plate))


def front_strip_too_narrow(n_ribs, pitch, label):
    """The narrowest one-panel relief (whole periods, mm) whose front-strip marks do not collide, or None when
    n_ribs is wide enough (frontStripTooNarrow in app/src/opticalshift/plate.ts). Lets a planner refuse a width
    before planning rather than at the 3MF build ("overlapping solid pairs")."""
    if not marks_overlap(n_ribs, pitch, label):
        return None
    n = n_ribs + 1
    while marks_overlap(n, pitch, label) and n < 1000:
        n += 1
    return n * pitch


def write(plan_path, out, shell=SHELL):
    plan = json.loads(Path(plan_path).read_text())
    plate, nboxes, size = build(plan)
    bad = bp.overlaps(plate)
    if bad:
        raise SystemExit(f'{len(bad)} overlapping solid pairs, e.g. {bad[:3]}')
    names, colours = (sp.names(plan['spools']), sp.colours(plan['spools'])) if 'spools' in plan else (NAMES, None)
    ox, oy = bp.write_3mf(plate, size, shell, out, plan.get('title', 'OpticalShift view test'), names=names,
                          colours=colours)
    pw, ph, origins, tiles = layout(plan)
    Path(out).with_suffix('.layout.json').write_text(json.dumps({
        'PW': pw, 'PH': ph, 'ox': ox, 'oy': oy, 'base_mm': bp.BASE, 'panel_origins': origins, 'tile_origins': tiles,
        'plan_sha256': hashlib.sha256(Path(plan_path).read_bytes()).hexdigest()}))
    counts = {names[t]: len(v) for t, v in plate.parts.items()}
    print(f'plate {pw:.1f} x {ph:.1f} mm, {len(origins)} panels, {len(tiles)} wall tiles, {nboxes} relief boxes, '
          f'parts {counts}')
    return plate


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('plan', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--shell', type=Path, default=SHELL)
    a = p.parse_args(argv)
    write(a.plan, a.out, a.shell)


if __name__ == '__main__':
    main()
