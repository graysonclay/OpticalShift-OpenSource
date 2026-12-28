"""Check a sliced OpticalShift view-test plate against its plan, panel by panel, cell by cell, layer by layer, and
its single-filament wall tiles.

Same method as image_plate.py: every extruding move is sampled every 0.05 mm, a sample counts toward a cell
only clear of its edges, and a cell-layer passes when the planned filament has the majority there. Each
0.42 mm bead of a rib (left face, core, right face) is its own cell, so this also shows that the slicer laid
the core as its own line. The pass rule is image_plate.failures: no wrong filament, 95% of the plate's
cell-layers sampled, and no region (a panel's caps, a bead of its walls, a wall tile ...) more than 5% unsampled.
This checks toolpaths only; colour comes from the print.

usage: python scripts/colorshift/view_plate_check.py PLAN.json MODEL.3mf --sliced SLICED [--plate N]
(MODEL.layout.json must sit next to MODEL.3mf. SLICED is a sliced 3MF or a plain .gcode file; --plate picks the
plate of a 3MF that holds more than one.)"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'research/colorshift/view'))
from image_plate import bin_cell, extrusion_samples, failures, gcode_lines, sha, summary  # noqa: E402
import view_plate as vp  # noqa: E402


def area_origins(plan, layout):
    return [(layout['ox'] + x, layout['oy'] + y)
            for x, y in layout['panel_origins'] + (layout.get('tile_origins') or [])]


def doses(plan, layout, lines):
    """{(area, col, row, layer): Counter(tool -> filament mm)}, areas in vp.areas order."""
    g = plan['geometry']
    zones = [(o, xs, ag) for (_, _, ag, xs, _), o in zip(vp.areas(plan), area_origins(plan, layout))]
    out = defaultdict(Counter)
    for sx, sy, layer, tool, per in extrusion_samples(lines, layout['base_mm'], g['floor_layers'] + g['rib_layers']):
        for i, ((rx, ry), xs, ag) in enumerate(zones):
            cell = bin_cell(xs, ag['n_rows'], ag['row_mm'], sx - rx, sy - ry)
            if cell:
                out[(i, cell[0], cell[1], layer)][tool] += per
                break
    return out


def area_columns(plan, kind, i):
    """Column kinds of area i (view_plate.columns)."""
    if kind == 'tile':
        return vp.columns(vp.tile_geometry(plan), None)[1]
    return vp.columns(plan['geometry'], plan['panels'][i]['core'])[1]


def region_of(plan, kind, i, c, r, k, kinds=None):
    """The region a cell-layer counts toward. kinds: area_columns(plan, kind, i), when the caller has it."""
    g = plan['geometry']
    kinds = kinds or area_columns(plan, kind, i)
    if kind == 'tile':
        name = vp.NAMES[plan['wall_tiles']['tools'][i]]
        if kinds[c][0] == 'floor':
            return f'wall tile {name}: groove floor'
        return f'wall tile {name}: ' + ('under the rib' if k < g['floor_layers'] else 'rib')
    panel = plan['panels'][i]
    kd, p, bead = kinds[c]
    cap_n = len(plan['stacks'][panel['cap'][r][p]])
    if kd == 'floor':
        region = 'groove floor'
    elif k < g['floor_layers']:
        region = 'under the rib'
    elif k >= g['floor_layers'] + g['rib_layers'] - cap_n:
        region = 'rib cap'
    elif k >= g['floor_layers'] + g['rib_layers'] - cap_n - g['k_under']:
        region = 'black under the cap'
    else:
        region = f'rib wall, {bead} bead'
    return f"panel {panel['label']}: {region}"


def check(plan, layout, lines):
    got = doses(plan, layout, lines)
    stats = defaultdict(Counter)
    errors = []
    total = 0
    for a, (kind, i, _, _, cells) in enumerate(vp.areas(plan)):
        kinds = area_columns(plan, kind, i)
        for (c, r, k), tool in sorted(cells.items()):
            total += 1
            region = region_of(plan, kind, i, c, r, k, kinds)
            d = got.get((a, c, r, k))
            if not d:
                stats[region]['no samples'] += 1
                continue
            share = d[tool] / sum(d.values())
            if share >= .5:
                stats[region]['planned tool has majority'] += 1
                if share >= .9:
                    stats[region]['planned tool >= 90%'] += 1
            else:
                stats[region]['WRONG tool'] += 1
                if len(errors) < 40:
                    errors.append({'area': region.split(':')[0], 'col': c, 'row': r, 'layer_above_base': k + 1,
                                   'want': f'T{tool}', 'got': {f'T{t}': round(v, 4) for t, v in d.items()}})
    wrong = sum(s['WRONG tool'] for s in stats.values())
    sampled = sum(s['planned tool has majority'] + s['WRONG tool'] for s in stats.values())
    return {'cell_layers': total, 'sampled': sampled, 'wrong': wrong,
            'by_region': {k: dict(v) for k, v in sorted(stats.items())}, 'first_errors': errors}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('plan', type=Path)
    p.add_argument('model', type=Path)
    p.add_argument('--sliced', type=Path, required=True)
    p.add_argument('--plate', type=int, help='the plate to check, when the sliced 3MF holds more than one')
    a = p.parse_args(argv)
    plan = json.loads(a.plan.read_text())
    layout = json.loads(a.model.with_suffix('.layout.json').read_text())
    if layout.get('plan_sha256') != sha(a.plan):
        raise SystemExit('the model was not built from this plan (plan_sha256 mismatch)')
    lines = gcode_lines(a.sliced, a.plate)
    report = {'physical': 'NOT_RUN', 'plan_sha256': sha(a.plan), 'model_sha256': sha(a.model),
              'sliced_sha256': sha(a.sliced), 'slice': summary(lines), **check(plan, layout, lines)}
    print(json.dumps(report, indent=1))
    bad = failures(report)
    for why in bad:
        print(f'FAIL: {why}', file=sys.stderr)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
