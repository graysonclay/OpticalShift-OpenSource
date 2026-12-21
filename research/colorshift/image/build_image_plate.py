#!/usr/bin/env python3
"""OpticalShift image plate, 4-slot (C, M, Y, K): build the Kobra X 3MF from a plan.json that gives a stack per cell.
The 5-slot planner and builder (view/make_image_plate.py, view/view_plate.py) reuse the mesh helpers here.

Layers above the 0.44 mm black base, bottom to top:
  - floor: 12 layers everywhere. Each groove cell is the planned stack for the top image, padded with
    black underneath; under the ribs it is black.
  - ribs:  36 layers on top of the floor, 0.84 mm wide at the left edge of each 3 mm period: the
    dithered wall, one black layer, then the planned cap. With two sides the wall is two 0.42 mm
    sheets, the left one planned for the left tilt and the right one for the right tilt.
A front strip carries an UP arrow and L / R marks. Ribs run along Y; tilt the print left and right.

Cells of the same filament are merged into boxes (layers first, then rows, then columns), so the
mesh stays small. Every box is a closed prism; one object per filament, slot 1 C, 2 M, 3 Y, 4 K.

usage: build_image_plate.py <unpacked Kobra X shell dir> <plan.json> <out.3mf> [--preview out.png]
"""
import argparse
import json
import re
import zipfile
from xml.sax.saxutils import escape
from collections import defaultdict
from pathlib import Path

C, M, Y, K = 0, 1, 2, 3
STEP = .08
BASE = .44          # 0.20 first layer + 3 x 0.08, black
MARGIN = 4.
STRIP = 8.          # front strip for the orientation marks
NAMES = {C: 'Cyan', M: 'Magenta', Y: 'Yellow', K: 'Black'}
FONT = {'U': ['101', '101', '101', '101', '111'], 'P': ['111', '101', '111', '100', '100'],
        'L': ['100', '100', '100', '100', '111'], 'R': ['110', '101', '110', '101', '101'],
        '1': ['010', '110', '010', '010', '111'], '2': ['111', '001', '111', '100', '111'],
        '3': ['111', '001', '011', '001', '111'], '4': ['101', '101', '111', '001', '001']}


def column_edges(g):
    """X edges (mm, from the image's left edge) and per-column (kind, period, index)."""
    xs, kinds = [0.], []
    fw = (g['pitch'] - g['rib']) / g['floor_cells']
    for p in range(g['n_ribs']):
        x = p * g['pitch']
        xs += [x + g['rib'] / 2, x + g['rib']]
        kinds += [('rib', p, 0), ('rib', p, 1)]
        for c in range(g['floor_cells']):
            xs.append(x + g['rib'] + (c + 1) * fw)
            kinds.append(('floor', p, c))
    return xs, kinds


def cell_tools(plan):
    """{(col, row, layer): tool} for the whole relief above the base. Row 0 is the far edge."""
    g, stacks = plan['geometry'], plan['stacks']
    fl, rl, ku = g['floor_layers'], g['rib_layers'], g['k_under']
    xs, kinds = column_edges(g)
    out = {}
    for r in range(g['n_rows']):
        for col, (kind, p, i) in enumerate(kinds):
            if kind == 'floor':
                floor = stacks[plan['floor'][r][p * g['floor_cells'] + i]]
                tools = [K] * (fl - len(floor)) + floor
            else:
                tools = [K] * fl
                wall = stacks[(plan['wall_left'] if i == 0 else plan['wall_right'])[r][p]]
                cap = stacks[plan['cap'][r][p]]
                rib = wall + [K] * ku + cap
                assert len(rib) == rl, (len(rib), rl)
                tools = tools + rib
            for k, t in enumerate(tools):
                out[(col, r, k)] = t
    return out


def runs(values):
    """Split sorted ints into half-open runs of consecutive values: [(start, stop), ...]."""
    out = []
    for v in values:
        if out and v == out[-1][1]:
            out[-1][1] = v + 1
        else:
            out.append([v, v + 1])
    return [tuple(r) for r in out]


def merge(cells):
    """Greedy box merge of {(col, row, layer): tool}. Returns [(tool, c0, c1, r0, r1, k0, k1)], half-open:
    same-tool layers of a cell first, then consecutive rows with the same layer run, then adjacent columns."""
    by_cr = defaultdict(dict)
    for (c, r, k), t in cells.items():
        by_cr[(c, r)][k] = t
    zruns = defaultdict(list)
    for (c, r), layers in by_cr.items():
        ks = sorted(layers)
        for t in set(layers.values()):
            for k0, k1 in runs([k for k in ks if layers[k] == t]):
                zruns[(c, k0, k1, t)].append(r)
    rowruns = defaultdict(list)
    for (c, k0, k1, t), rows in zruns.items():
        for r0, r1 in runs(sorted(rows)):
            rowruns[(r0, r1, k0, k1, t)].append(c)
    boxes = []
    for (r0, r1, k0, k1, t), cols in rowruns.items():
        for c0, c1 in runs(sorted(cols)):
            boxes.append((t, c0, c1, r0, r1, k0, k1))
    return sorted(boxes)


class Plate:
    def __init__(self, tools=(C, M, Y, K)):
        self.parts = {t: [] for t in tools}

    def box(self, tool, x, y, w, d, z, h):
        self.parts[tool].append((x, y, z, x + w, y + d, z + h))

    def text(self, s, x, y, px=.84, tool=Y, h=.24):
        for ch in s:
            for r, row in enumerate(FONT[ch]):
                for col, v in enumerate(row):
                    if v == '1':
                        self.box(tool, x + col * px, y + (4 - r) * px, px, px, BASE, h)
            x += 4 * px
        return x


def layout(plan):
    """Plate, relief origin and sizes. The relief's far edge (image row 0) is at +Y."""
    g = plan['geometry']
    pw = 2 * MARGIN + g['width_mm']
    ph = 2 * MARGIN + STRIP + g['height_mm']
    return pw, ph, MARGIN, MARGIN + STRIP


def build(plan):
    g = plan['geometry']
    pw, ph, x0, y0 = layout(plan)
    plate = Plate()
    plate.box(K, 0, 0, pw, ph, 0, BASE)
    xs, _ = column_edges(g)
    n = g['n_rows']
    boxes = merge(cell_tools(plan))
    for t, c0, c1, r0, r1, k0, k1 in boxes:
        # row r spans y in [y0 + (n-1-r)*row, y0 + (n-r)*row]; rows r0..r1-1 together:
        ya, yb = y0 + (n - r1) * g['row_mm'], y0 + (n - r0) * g['row_mm']
        plate.box(t, x0 + xs[c0], ya, xs[c1] - xs[c0], yb - ya, BASE + k0 * STEP, (k1 - k0) * STEP)
    # orientation: UP arrow at the front centre, L and R at the front corners
    cx, ty = pw / 2, MARGIN - 1
    plate.box(Y, cx - .63, ty, 1.26, 4.2, BASE, .24)
    for j, hw in enumerate((2.52, 1.68, .84)):
        plate.box(Y, cx - hw / 2, ty + 4.2 + j * .42, hw, .42, BASE, .24)
    plate.text('L', MARGIN, ty)
    plate.text('R', pw - MARGIN - 2.52, ty)
    if cx + 3 + 8 * .84 < pw - MARGIN - 2.52 - 1:     # room for the word between the arrow and R
        plate.text('UP', cx + 3, ty)
    return plate, boxes, (pw, ph)


def overlaps(plate, tile=2.):
    """Pairs of boxes (any filaments) that share volume. Boxes are bucketed by 2 mm XY tiles."""
    import numpy as np
    allb = [(t, b) for t, bs in plate.parts.items() for b in bs]
    arr = np.array([b for _, b in allb])
    buckets = defaultdict(list)
    for i, (x0, y0, _, x1, y1, _) in enumerate(arr):
        for tx in range(int(x0 // tile), int((x1 - 1e-9) // tile) + 1):
            for ty in range(int(y0 // tile), int((y1 - 1e-9) // tile) + 1):
                buckets[(tx, ty)].append(i)
    found = set()
    eps = 1e-6
    for ids in buckets.values():
        if len(ids) < 2:
            continue
        a = arr[ids]
        lo = np.maximum(a[:, None, :3], a[None, :, :3])
        hi = np.minimum(a[:, None, 3:], a[None, :, 3:])
        hit = np.all(hi - lo > eps, axis=2)
        np.fill_diagonal(hit, False)
        for i, j in zip(*np.nonzero(np.triu(hit))):
            found.add((ids[i], ids[j]))
    return [(allb[i], allb[j]) for i, j in sorted(found)]


def mesh(boxes):
    v, t = [], []
    for x0, y0, z0, x1, y1, z1 in boxes:
        o = len(v)
        v += [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
              (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        for a, b, c in ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
                        (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)):
            t.append((o + a, o + b, o + c))
    return v, t


# Characters XML 1.0 cannot hold: C0 controls other than tab, LF and CR, U+FFFE, U+FFFF and lone surrogates
# (XML_INVALID in app/src/opticalshift/threemf.ts; a Python str holds a surrogate only when it is lone).
XML_INVALID = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]')


def xml_attr(s):
    """Text for an XML attribute or element: characters XML cannot hold dropped, then &, <, > and " escaped."""
    return escape(XML_INVALID.sub('', s), {'"': '&quot;'})


# The prime tower. Saved at 15, 190 in the archived Kobra X slices (same tower settings), its first-layer brim covers
# X 7.7 to 52.3, Y 182.7 to 227.8 with 2 filament changes in a layer and X 7.2 to 52.8, Y 183.0 to 242.5 with 3
# [slicer]. Five filaments need at most 4 changes: about 15 mm deeper and 0.3 mm wider still, not yet seen in a slice.
# Saved at 12, 190 that is X 3.9 to 50.1, Y 182.7 to 257.5. A plate stays right of TOWER_RIGHT or in front of
# TOWER_FRONT, about 3 mm clear of it. bed.ts has the same numbers and the same rule.
TOWER_AT = (12, 190)
TOWER_RIGHT, TOWER_FRONT = 53., 179.5


def bed_size(settings):
    """(x, y) mm of the printable area in a slicer project's settings."""
    pts = [tuple(float(v) for v in p.split('x')) for p in settings['printable_area']]
    return (max(x for x, _ in pts) - min(x for x, _ in pts), max(y for _, y in pts) - min(y for _, y in pts))


def place(pw, ph, bed):
    """(x, y) of the plate's front left corner on the bed: centred when that clears the prime tower, else moved
    right or forward, whichever is the shorter way; None when the plate and the tower do not both fit."""
    bx, by = bed
    if pw > bx or ph > by:
        return None
    ox, oy = bx / 2 - pw / 2, by / 2 - ph / 2
    if ox >= TOWER_RIGHT or oy + ph <= TOWER_FRONT:
        return ox, oy
    moves = []
    if TOWER_RIGHT + pw <= bx:
        moves.append((TOWER_RIGHT - ox, TOWER_RIGHT, oy))
    if ph <= TOWER_FRONT:
        moves.append((oy + ph - TOWER_FRONT, ox, TOWER_FRONT - ph))
    return min(moves, key=lambda m: m[0])[1:] if moves else None


def write_3mf(plate, size, shell, out, title, names=NAMES, colours=None):
    """One object per used tool in plate.parts (tool t prints from slot t + 1). A tool with no geometry gets no
    object; its slot stays in the project settings, unused. colours: slot hex colours for the slicer (default: the
    shell's). Returns the plate's corner on the bed (place)."""
    pw, ph = size
    ps = json.loads((shell / 'Metadata/project_settings.config').read_text(encoding='utf-8'))
    at = place(pw, ph, bed_size(ps))
    if at is None:
        raise ValueError(f'a {pw:g} x {ph:g} mm plate and the prime tower do not both fit the bed')
    ox, oy = at
    title = xml_attr(title)
    names = {t: xml_attr(n) for t, n in names.items()}
    ns = ('xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
          'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
          'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"')
    objs, comp, cfg = [], [], []
    tools = [t for t in plate.parts if plate.parts[t]]
    if not tools:
        raise ValueError('the plate has no geometry')
    assembly = len(tools) + 1
    for oid, ch in enumerate(tools, 1):
        v, t = mesh(plate.parts[ch])
        vs = ''.join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in v)
        ts = ''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in t)
        objs.append(f'<object id="{oid}" type="model"><mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh></object>')
        comp.append(f'<component p:path="/3D/Objects/opticalshift.model" objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
        cfg.append(f'<part id="{oid}" subtype="normal_part"><metadata key="name" value="OpticalShift {names[ch]}"/>'
                   f'<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/><metadata key="source_file" value="opticalshift"/>'
                   f'<metadata key="source_object_id" value="0"/><metadata key="source_volume_id" value="{ch}"/>'
                   f'<metadata key="extruder" value="{ch + 1}"/></part>')
    sub = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {ns}>'
           f'<metadata name="BambuStudio:3mfVersion">1</metadata><resources>{"".join(objs)}</resources><build/></model>')
    top = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {ns}>'
           f'<metadata name="Application">BambuStudio-2.0.0.3</metadata><metadata name="BambuStudio:3mfVersion">1</metadata>'
           f'<metadata name="Title">{title}</metadata><resources><object id="{assembly}" type="model"><components>{"".join(comp)}</components>'
           f'</object></resources><build><item objectid="{assembly}" transform="1 0 0 0 1 0 0 0 1 {ox} {oy} 0" printable="1"/></build></model>')
    ms = (f'<?xml version="1.0" encoding="UTF-8"?><config><object id="{assembly}"><metadata key="name" value="{title}"/>'
          f'<metadata key="extruder" value="4"/>{"".join(cfg)}</object><plate><metadata key="plater_id" value="1"/>'
          '<metadata key="plater_name" value=""/><metadata key="locked" value="false"/>'
          f'<metadata key="filament_map_mode" value="Auto For Flush"/><metadata key="filament_maps" value="{" ".join(["1"] * len(plate.parts))}"/>'
          f'<model_instance><metadata key="object_id" value="{assembly}"/><metadata key="instance_id" value="0"/>'
          '<metadata key="identify_id" value="8"/></model_instance></plate><assemble></assemble></config>')
    ps.update({'initial_layer_print_height': '0.2', 'layer_height': '0.08', 'wall_generator': 'arachne', 'wall_loops': '2',
               'top_shell_layers': '4', 'bottom_shell_layers': '4', 'initial_layer_line_width': '0.42', 'seam_position': 'back',
               'enable_support': '0', 'outer_wall_speed': '35', 'inner_wall_speed': '60', 'gap_infill_speed': '30',
               'wipe_tower_x': [str(TOWER_AT[0])], 'wipe_tower_y': [str(TOWER_AT[1])]})
    if colours:
        n = len(ps.get('filament_colour', colours))
        if len(colours) != n:
            raise ValueError(f'{len(colours)} slot colours for a {n}-slot shell')
        ps['filament_colour'] = list(colours)
        if 'default_filament_colour' in ps:
            ps['default_filament_colour'] = list(colours)
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/Objects/opticalshift.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    root = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(shell / '[Content_Types].xml', '[Content_Types].xml')
        z.writestr('_rels/.rels', root)
        z.writestr('3D/3dmodel.model', top)
        z.writestr('3D/_rels/3dmodel.model.rels', rels)
        z.writestr('3D/Objects/opticalshift.model', sub)
        z.writestr('Metadata/model_settings.config', ms)
        z.writestr('Metadata/project_settings.config', json.dumps(ps, indent=1))
    return ox, oy


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('shell', type=Path)
    p.add_argument('plan', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--preview', type=Path, help='also write the simulated views as a PNG')
    p.add_argument('--title', default='OpticalShift image plate')
    a = p.parse_args(argv)
    plan = json.loads(a.plan.read_text())
    plate, boxes, size = build(plan)
    bad = overlaps(plate)
    if bad:
        raise SystemExit(f'{len(bad)} overlapping solid pairs, e.g. {bad[:3]}')
    ox, oy = write_3mf(plate, size, a.shell, a.out, a.title)
    pw, ph, rx, ry = layout(plan)
    g = plan['geometry']
    a.out.with_suffix('.layout.json').write_text(json.dumps({
        'PW': pw, 'PH': ph, 'ox': ox, 'oy': oy, 'base_mm': BASE, 'relief_origin': [rx, ry],
        'plan_sha256': __import__('hashlib').sha256(a.plan.read_bytes()).hexdigest()}))
    counts = {NAMES[t]: len(v) for t, v in plate.parts.items()}
    print(f"plate {pw:.1f} x {ph:.1f} mm, {g['n_ribs']} ribs x {g['n_rows']} rows, sides {g['sides']}, "
          f"{len(boxes)} relief boxes, parts {counts}")
    if a.preview:
        from preview import render
        render(plan, a.preview)
        print('preview', a.preview)


if __name__ == '__main__':
    main()
