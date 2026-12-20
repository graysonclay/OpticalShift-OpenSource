#!/usr/bin/env python3
"""Write the reference cases that hold the app's planner (app/src/opticalshift, TypeScript) to this Python.

Each case is one run of research/colorshift/view/make_image_plate.py on the open hex + TD model, kept with
everything the app's tests replay: the pictures, the targets, both optics requests and replies, the plan, the
3MF's layout and a SHA-256 of every file inside the 3MF (the 3MF itself is large and is not kept). app/src/tests/golden.test.ts then checks that the app prepares the same targets, asks the
same questions, plans the same plan from the same replies, answers the questions the same way with its own copy
of the model (optics.ts), and writes a 3MF with the same files. scripts/colorshift/test_app_golden.py checks the
cases are complete and current.

The pictures are drawn here, so nothing in a case comes from outside this repository. Every colour is [sim].

Run it again whenever the planner, the targets or the model change (optics.MODEL names the model):

    python scripts/colorshift/make_app_golden.py            # all cases
    python scripts/colorshift/make_app_golden.py --only a-front-caps

usage: make_app_golden.py [--out DIR] [--only CASE ...] [--pictures-only]
"""
import argparse
import contextlib
import hashlib
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'research/colorshift/view'))
import make_image_plate as mi  # noqa: E402

GOLDEN = ROOT / 'app/src/tests/golden'
W, H = 240, 120                 # picture size, px (2:1)
WIDTH_MM = 60.                  # 20 ribs: small enough to keep the cases light, wide enough for the front strip
OTHER_SPOOLS = {'name': 'Other set', 'cyan': {'name': 'Cyan', 'hex': '#1090D0', 'td': 4.5},
                'magenta': {'name': 'Magenta', 'hex': '#B02060', 'td': 5.0},
                'yellow': {'name': 'Yellow', 'hex': '#F8D820', 'td': 6.0},
                'black': {'name': 'Black', 'hex': '#282828', 'td': 1.2},
                'white': {'name': 'White', 'hex': '#E4E0DC', 'td': 6.0}}
# name, tilt-right picture, spool file, planner arguments, and the same options as the app spells them
CASES = {
    'a-front-caps': {'name': 'Same-tilt', 'tilt_right': None, 'spools': None, 'args': ['--label', '1'],
                     'options': {'label': '1'}},
    'b-split-tilt': {'name': 'Split-tilt', 'tilt_right': 'tilt-right.png', 'spools': None,
                     'args': ['--label', '2', '--caps', 'tilt'], 'options': {'label': '2', 'caps': 'tilt'}},
    'c-other-spools-ends': {'name': 'Other-spools', 'tilt_right': None, 'spools': 'other-spools.json',
                            'args': ['--label', '3', '--tilt-range-from', 'ends'],
                            'options': {'label': '3', 'tiltRangeFrom': 'ends'}},
}
KEEP = ('{name}.targets.json', '{name}.plan.json', '{name}.layout.json', 'oracle-request.json',
        'oracle-response.json', 'oracle-caps-request.json', 'oracle-caps.json')
COMPACT = ('{name}.targets.json', 'oracle-request.json', 'oracle-response.json', 'oracle-caps-request.json',
           'oracle-caps.json')          # re-written without spaces; the plan stays byte for byte (the layout holds its hash)


def write(path, text):
    """Write text with LF line ends on every platform, so a case is the same bytes wherever it is made."""
    Path(path).write_bytes(text.encode('utf-8'))


def hsv(h, s, v):
    """HSV arrays (0..1) to an RGB array (..., 3), 0..1."""
    i = np.floor(h * 6).astype(int) % 6
    f = h * 6 - np.floor(h * 6)
    p, q, t = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
    return np.choose(i[..., None], [np.stack(c, -1) for c in ((v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v),
                                                              (v, p, q))])


def pictures():
    """{file name: PIL image}: a bright many-coloured front picture, a mark on a dark ground for the tilt, and a
    banded picture with a half-transparent patch for the right tilt."""
    y, x = np.mgrid[0:H, 0:W]
    u, v = (x - W / 2 + .5) / (H / 2), (y - H / 2 + .5) / (H / 2)
    r, ang = np.hypot(u, v), np.arctan2(v, u)

    petals = .5 + .5 * np.cos(6 * ang)
    flower = hsv((ang / (2 * np.pi) + .15 * r) % 1, np.clip(1.1 * r, 0, 1) * .9, .55 + .45 * petals * (1 - .4 * r))
    ground = hsv(np.full_like(r, .28), np.full_like(r, .18), .82 + .1 * v)
    front = np.where((r < .95)[..., None], flower, ground)
    front = np.where((r < .16)[..., None], np.array([1., .97, .8]), front)          # a white-hot centre: highlights

    tilt = np.empty((H, W, 3))
    tilt[:] = np.array([20, 20, 22]) / 255
    ring = np.abs(r - .62) < .11
    bar = (np.abs(u * .7071 + v * .7071) < .09) & (r < .5)
    dot = np.hypot(u - .95, v + .55) < .16
    tilt[ring] = np.array([240, 236, 228]) / 255
    tilt[bar] = np.array([240, 128, 32]) / 255
    tilt[dot] = np.array([48, 176, 208]) / 255

    bands = hsv(.5 + .16 * np.sin(v * 5 + u), np.full_like(r, .7), .35 + .5 * (y // 12 % 2) * (.6 + .4 * (x / W)))
    alpha = np.where((np.abs(u) < .45) & (np.abs(v) < .35), .5, 1.)                 # the patch shows half white
    right = np.dstack([bands, alpha])

    to8 = lambda a: np.clip(np.rint(a * 255), 0, 255).astype(np.uint8)              # noqa: E731
    return {'front.png': Image.fromarray(to8(front)), 'tilt.png': Image.fromarray(to8(tilt)),
            'tilt-right.png': Image.fromarray(to8(right))}


def write_inputs(out):
    d = out / 'inputs'
    d.mkdir(parents=True, exist_ok=True)
    for name, im in pictures().items():
        im.save(d / name, optimize=True)
    write(d / 'other-spools.json', json.dumps(OTHER_SPOOLS, indent=1) + '\n')
    return d


def run(out, key, quiet=True):
    c = CASES[key]
    inputs, d = out / 'inputs', out / key
    if d.exists():
        shutil.rmtree(d)
    argv = [str(d), c['name'], '--top', str(inputs / 'front.png'), '--tilt', str(inputs / 'tilt.png'),
            '--width-mm', str(WIDTH_MM), '--keep-oracle-io', *c['args']]
    if c['tilt_right']:
        argv += ['--tilt-right', str(inputs / c['tilt_right'])]
    if c['spools']:
        argv += ['--spools', str(inputs / c['spools'])]
    with contextlib.redirect_stdout(io.StringIO() if quiet else sys.stdout):
        mi.main(argv)
    with zipfile.ZipFile(d / f"{c['name']}.3mf") as z:
        threemf = {n: hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()}
    write(d / 'threemf.json', json.dumps({'files_sha256': threemf}, indent=1) + '\n')
    for k in COMPACT:
        f = d / k.format(name=c['name'])
        write(f, json.dumps(json.loads(f.read_text(encoding='utf-8')), separators=(',', ':')))
    keep = {k.format(name=c['name']) for k in KEEP} | {'threemf.json'}
    for f in d.iterdir():
        if f.name not in keep:
            f.unlink()
    missing = keep - {f.name for f in d.iterdir()}
    assert not missing, (key, missing)
    write(d / 'case.json', json.dumps({
        'name': c['name'], 'width_mm': WIDTH_MM, 'top': 'inputs/front.png', 'tilt': 'inputs/tilt.png',
        'tilt_right': c['tilt_right'] and f"inputs/{c['tilt_right']}",
        'spools': c['spools'] and f"inputs/{c['spools']}", 'options': c['options'],
        'command': 'python scripts/colorshift/make_app_golden.py --only ' + key}, indent=1) + '\n')
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', type=Path, default=GOLDEN)
    ap.add_argument('--only', nargs='+', choices=sorted(CASES))
    ap.add_argument('--pictures-only', action='store_true')
    a = ap.parse_args(argv)
    write_inputs(a.out)
    if a.pictures_only:
        return
    for key in a.only or CASES:
        d = run(a.out, key)
        plan = json.loads((d / f"{CASES[key]['name']}.plan.json").read_text(encoding='utf-8'))
        g = plan['geometry']
        print(f"{key}: {g['n_ribs']} x {g['n_rows']} cells, {len(plan['stacks'])} stacks, caps {plan['caps']['cells_by_blend']}, "
              f"{sum(f.stat().st_size for f in d.iterdir()) // 1024} KB")


if __name__ == '__main__':
    main()
