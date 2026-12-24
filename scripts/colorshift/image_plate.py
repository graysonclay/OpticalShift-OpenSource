"""Check a sliced OpticalShift image plate against its plan, cell by cell and layer by layer.

Every extruding G-code move is sampled every 0.05 mm. A sample counts toward a cell only if it lies
inside the cell, clear of its edges (where neighbouring perimeters overlap), so the check reads what
the slicer lays in the middle of each cap, wall sheet and floor cell. A cell-layer passes when the
planned filament has the majority of the extrusion there. The slice fails when a cell-layer has another
filament's majority, when under 95% of all cell-layers are sampled, or when any one region (caps, walls,
floors) has more than 5% of its cell-layers unsampled. This checks toolpaths only; colour comes from the print.

usage: python scripts/colorshift/image_plate.py PLAN.json MODEL.3mf --sliced SLICED [--plate N]
(MODEL.layout.json must sit next to MODEL.3mf. SLICED is a sliced 3MF or a plain .gcode file; --plate picks the
plate of a 3MF that holds more than one.)"""
import argparse
import hashlib
import json
import re
import sys
import zipfile
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'research/colorshift/image'))
from build_image_plate import STEP, cell_tools, column_edges  # noqa: E402

MIN_SAMPLED = .95     # a slice whose toolpaths cover fewer planned cell-layers than this fails the check
MAX_REGION_MISSING = .05   # ... and so does one where any region (caps, walls, floors ...) has more unsampled than this

SAMPLE = .05
TOOL = re.compile(r'T(\d+)\s*(?:;.*)?')              # a tool change, with or without a comment after it
MAX_TOOL = 63         # T255, T1000 and the like are a printer's own commands (unload, park), not a filament
UNSUPPORTED = re.compile(r'G(2|3|91)(?![\d.])')     # arcs and relative positioning (G90 / G28 are fine)
INSET_X = .1
INSET_Y = .15


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def gcode_lines(sliced, plate=None):
    """The G-code lines of a sliced 3MF, or of a plain .gcode file. A 3MF holds one file per sliced plate, in any
    order: with more than one, `plate` (a number) says which, and leaving it out is an error, not a guess."""
    sliced = Path(sliced)
    if not sliced.is_file():
        raise SystemExit(f'no sliced file at {sliced}')
    if not zipfile.is_zipfile(sliced):
        if sliced.suffix.lower() != '.gcode':
            raise SystemExit(f'{sliced.name} is neither a sliced 3MF nor a .gcode file')
        if plate is not None:
            raise SystemExit('--plate is for a sliced 3MF: a .gcode file holds one plate')
        return sliced.read_text(encoding='utf-8', errors='replace').splitlines()
    with zipfile.ZipFile(sliced) as z:
        names = [n for n in z.namelist() if n.endswith('.gcode')]
        if not names:
            raise SystemExit(f'{sliced.name} holds no G-code: slice it, then export the sliced plate')
        if plate is not None:
            wanted = [n for n in names if n.rsplit('/', 1)[-1] == f'plate_{plate}.gcode']
            if not wanted:
                raise SystemExit(f"{sliced.name} has no sliced plate {plate}: it holds {', '.join(sorted(names))}")
            names = wanted
        elif len(names) > 1:
            raise SystemExit(f"{sliced.name} holds {len(names)} sliced plates ({', '.join(sorted(names))}): "
                             'pick one with --plate N')
        return z.read(names[0]).decode('utf-8', 'replace').splitlines()


def extrusion_samples(lines, base, n_layers):
    """(x, y, layer, tool, filament mm) every SAMPLE mm along each extruding move, in bed coordinates.
    Layers count from 0 above the base; moves outside the relief layers are skipped. E must be relative (M83,
    what Anycubic Slicer Next writes): absolute E (M82) is refused rather than misread or silently dropped, and so
    are arcs (G2, G3) and relative positioning (G91), which this reads only as straight absolute moves."""
    x = y = 0.
    layer = tool = None
    for line in lines:
        if line.startswith(';Z:'):
            k = round((float(line[3:]) - base) / STEP) - 1
            layer = k if 0 <= k < n_layers else None
            continue
        change = TOOL.fullmatch(line)
        if change:
            n = int(change.group(1))
            tool = n if n <= MAX_TOOL else tool
            continue
        if line.startswith('M82'):
            raise ValueError('absolute extrusion (M82) is not supported: slice with relative E (M83)')
        if UNSUPPORTED.match(line):
            raise ValueError(f'{line.split()[0]} is not supported (arcs or relative moves would be misread): '
                             'slice without arc fitting and with absolute XY')
        if not line.startswith(('G0 ', 'G1 ')):
            continue
        f = {k: float(v) for k, v in re.findall(r'([XYE])(-?[\d.]+)', line.split(';')[0])}
        nx, ny = f.get('X', x), f.get('Y', y)
        e = f.get('E', 0)
        if layer is not None and tool is not None and e > 0 and (nx, ny) != (x, y):
            length = float(np.hypot(nx - x, ny - y))
            m = max(1, int(length / SAMPLE))
            t = (np.arange(m) + .5) / m
            per = e / m
            for sx, sy in zip((x + t * (nx - x)).tolist(), (y + t * (ny - y)).tolist()):
                yield sx, sy, layer, tool, per
        x, y = nx, ny


def bin_cell(xs, n_rows, row_mm, sx, sy):
    """(col, row) of a relief-relative sample clear of the cell edges, or None."""
    if sx < 0 or sy < 0 or sx >= xs[-1] or sy >= n_rows * row_mm:
        return None
    c = bisect_right(xs, sx) - 1
    if sx - xs[c] < INSET_X or xs[c + 1] - sx < INSET_X:
        return None
    band = sy / row_mm
    rb = int(band)
    if (band - rb) * row_mm < INSET_Y or (rb + 1 - band) * row_mm < INSET_Y:
        return None
    return c, n_rows - 1 - rb


def doses(plan, layout, lines):
    """{(col, row, layer): Counter(tool -> filament mm)} for samples inside cells."""
    g = plan['geometry']
    xs, _ = column_edges(g)
    rx = layout['ox'] + layout['relief_origin'][0]
    ry = layout['oy'] + layout['relief_origin'][1]
    out = defaultdict(Counter)
    for sx, sy, layer, tool, per in extrusion_samples(lines, layout['base_mm'], g['floor_layers'] + g['rib_layers']):
        cell = bin_cell(xs, g['n_rows'], g['row_mm'], sx - rx, sy - ry)
        if cell:
            out[(cell[0], cell[1], layer)][tool] += per
    return out


def check(plan, layout, lines):
    want = cell_tools(plan)
    got = doses(plan, layout, lines)
    _, kinds = column_edges(plan['geometry'])
    fl = plan['geometry']['floor_layers']
    stats = defaultdict(Counter)
    errors = []
    for (c, r, k), tool in sorted(want.items()):
        kind = kinds[c][0]
        region = 'floor' if k < fl else ('cap' if k >= fl + plan['geometry']['rib_layers'] - len(
            plan['stacks'][plan['cap'][r][kinds[c][1]]]) else 'rib below cap')
        region = f'{kind} column, {region}' if kind == 'rib' else 'groove floor'
        d = got.get((c, r, k))
        if not d:
            stats[region]['no samples'] += 1
            continue
        total = sum(d.values())
        share = d[tool] / total
        if share >= .5:
            stats[region]['planned tool has majority'] += 1
            if share >= .9:
                stats[region]['planned tool >= 90%'] += 1
        else:
            stats[region]['WRONG tool'] += 1
            if len(errors) < 40:
                errors.append({'col': c, 'row': r, 'layer_above_base': k + 1, 'want': f'T{tool}',
                               'got': {f'T{t}': round(v, 4) for t, v in d.items()}})
    wrong = sum(s['WRONG tool'] for s in stats.values())
    sampled = sum(s['planned tool has majority'] + s['WRONG tool'] for s in stats.values())
    return {'cell_layers': len(want), 'sampled': sampled, 'wrong': wrong,
            'by_region': {k: dict(v) for k, v in sorted(stats.items())}, 'first_errors': errors}


def failures(report):
    """Why a check() report fails, or [] when it passes: too few cell-layers sampled over the plate, any region
    with more than MAX_REGION_MISSING of its cell-layers unsampled (a missing cap is a small share of the plate but
    all of the cap), or any cell-layer where another filament has the majority."""
    out = []
    if report['sampled'] < MIN_SAMPLED * report['cell_layers']:
        out.append(f"only {report['sampled']} of {report['cell_layers']} cell-layers sampled (need {MIN_SAMPLED:.0%}): "
                   'the slice is missing relief, misplaced or unreadable')
    for region, counts in report['by_region'].items():
        n = counts.get('no samples', 0) + counts.get('planned tool has majority', 0) + counts.get('WRONG tool', 0)
        if counts.get('no samples', 0) > MAX_REGION_MISSING * n:
            out.append(f"{region}: {counts['no samples']} of {n} cell-layers have no toolpath "
                       f'(at most {MAX_REGION_MISSING:.0%} may): the slice is missing part of it')
    if report['wrong']:
        out.append(f"{report['wrong']} cell-layers have another filament than planned")
    return out


def summary(lines):
    keys = ('total layer number', 'max_z_height', 'total filament used [g]', 'total filament change',
            'estimated printing time (normal mode)')
    out = {}
    for line in lines:
        for k in keys:
            if line.startswith(f'; {k}'):
                out[k] = line.split('=', 1)[-1].split(':', 1)[-1].strip()
    return out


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
