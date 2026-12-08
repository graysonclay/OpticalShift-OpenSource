"""Verify the sheet-wall plate: opaque geometry views from the mesh, and per-sheet, per-layer
materials from the sliced G-code. Neither predicts colour; the print decides that."""
import argparse, json, re, sys, zipfile
from pathlib import Path
import numpy as np
from metrics import read_meshes, section, visible_fractions, topology, sliced_metrics, sha
from rectangular import clipped_fraction
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'research/colorshift'))
from sheet_layout import WALLS, PITCH, SHEET, RIB, WALL_LAYERS, WARM, STEP

TEETH = round(24 / PITCH)


def wall_z(layout):
    base = layout.get('base_mm', .84)
    return base + 3 * STEP, base + (3 + WALL_LAYERS) * STEP


def expected(kind, mats, layer, sheet):
    """Material of wall layer `layer` (0-based) in sheet `sheet` (0 = left face)."""
    return mats[layer % len(mats)] if kind == 'band' else mats[sheet]


def geometry(model, layout):
    meshes = read_meshes(model)
    topology(meshes)
    report = {}
    for i, (kind, mats) in enumerate(WALLS):
        tx, ty = layout['tiles'][f'T{i}']
        seg, tools = section(meshes, layout['oy'] + ty + 12.517)
        z = seg[:, :, 1].mean(axis=1)
        lo, hi = wall_z(layout)
        in_wall = (z > lo + 1e-6) & (z < hi - 1e-6)
        views = {}
        for angle in (-45, 0, 45):
            actual = visible_fractions(seg, tools, layout['ox'] + tx, angle)
            wall = visible_fractions(seg, in_wall.astype(int), layout['ox'] + tx, angle)[1]
            views[angle] = {'materials': actual, 'wall_share': wall}
        if views[0]['materials'][WARM[-1]] < .998:
            raise ValueError(f'T{i}: overhead is not the warm cap/floor')
        if kind == 'sheet':
            for angle, face in ((-45, mats[0]), (45, mats[-1])):
                if views[angle]['materials'][face] < .5 * views[angle]['wall_share']:
                    raise ValueError(f'T{i}: outer sheet does not face the {angle} view')
        report[f'T{i}'] = views
    return report


def sliced_sheets(sliced, layout):
    with zipfile.ZipFile(sliced) as z:
        lines = z.read('Metadata/plate_1.gcode').decode().splitlines()
    dose = np.zeros((len(WALLS), TEETH, 3, WALL_LAYERS, 4))
    boxes = []
    for i in range(len(WALLS)):
        tx, ty = layout['tiles'][f'T{i}']
        for tooth in range(TEETH):
            left = layout['ox'] + tx + PITCH * tooth + (PITCH - RIB) / 2
            for s in range(3):
                # inner 0.22 mm of each 0.42 sheet: a bead centred in its own sheet lands here
                boxes.append((i, tooth, s, left + s * SHEET + .1, left + (s + 1) * SHEET - .1,
                              layout['oy'] + ty + 8, layout['oy'] + ty + 17))
    z0 = wall_z(layout)[0]
    x = y = 0.; layer = None; tool = None
    for line in lines:
        if line.startswith(';Z:'):
            k = round((float(line[3:]) - z0) / STEP) - 1
            layer = k if 0 <= k < WALL_LAYERS else None
        if line in ('T0', 'T1', 'T2', 'T3'):
            tool = int(line[1])
        if line.startswith('M82'):
            raise ValueError('absolute extrusion (M82) is not supported: slice with relative E (M83)')
        if not line.startswith(('G0 ', 'G1 ')):
            continue
        f = {k: float(v) for k, v in re.findall(r'([XYE])(-?[\d.]+)', line.split(';')[0])}
        nx, ny = f.get('X', x), f.get('Y', y)
        if layer is not None and f.get('E', 0) > 0 and tool is not None and (x, y) != (nx, ny):
            for i, tooth, s, l, r, b, t in boxes:
                if max(y, ny) < b or min(y, ny) > t or max(x, nx) < l or min(x, nx) > r:
                    continue
                dose[i, tooth, s, layer, tool] += f['E'] * clipped_fraction(x, y, nx, ny, l, r, b, t)
        x, y = nx, ny
    errors = []
    for i, (kind, mats) in enumerate(WALLS):
        for tooth in range(TEETH):
            for s in range(3):
                for k in range(WALL_LAYERS):
                    d = dose[i, tooth, s, k]; want = expected(kind, mats, k, s)
                    if d[want] < .005 or d[want] < .9 * d.sum():
                        errors.append(f'T{i} rib {tooth} sheet {s} layer {k + 1}: '
                                      f'want T{want}, got {np.round(d, 3).tolist()}')
    share = {f'T{i}': np.round(dose[i].sum(axis=(0, 2)) / max(dose[i].sum(), 1e-9), 3).tolist()
             for i in range(len(WALLS))}
    return errors, share


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('model', type=Path)
    p.add_argument('--sliced', type=Path)
    a = p.parse_args()
    layout = json.loads(a.model.with_suffix('.layout.json').read_text())
    report = {'physical': 'NOT_RUN', 'model_sha256': sha(a.model), 'geometry': geometry(a.model, layout)}
    if a.sliced:
        errors, share = sliced_sheets(a.sliced, layout)
        report.update(slice=sliced_metrics(a.sliced, layout), sliced_sha256=sha(a.sliced),
                      sheet_errors=errors[:40], sheet_error_count=len(errors), wall_tool_share=share)
    print(json.dumps(report, indent=2))
    if a.sliced and report['sheet_error_count']:
        sys.exit(1)
