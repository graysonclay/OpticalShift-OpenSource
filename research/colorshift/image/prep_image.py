#!/usr/bin/env python3
"""OpticalShift image plate, step 1: turn images into per-cell colour targets.

The print is a field of ribs running front to back (along Y). Looking straight down you see the
rib caps and the groove floors: that is the TOP image. Tilting the print about 45 degrees to the
left or right hides the floors and shows the rib walls: that is the TILT image. With --tilt-right
the right-hand walls get their own image, so the two tilts differ.

Cells (X runs across the ribs, image row 0 is the far edge, UP pointing away):
  - every rib period is `pitch` wide: a rib `rib` wide at its left edge, then the groove floor split
    into `floor_cells` equal cells. The top image is sampled once per cap and once per floor cell.
  - the tilt images are sampled once per rib period, because at 45 degrees one period shows one rib
    wall (plus the cap top), whatever lies in its groove.
  - every row is `row_mm` long.

Colours are area means in linear light, written back as sRGB hex. Usage:
  python prep_image.py --top A.png --tilt B.png [--tilt-right C.png] --out targets.json
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

GEOMETRY = {          # 0.84 mm rib (two beads) on a 3 mm pitch
    'pitch': 3.0, 'rib': 0.84, 'rib_layers': 36, 'cap_layers': 4, 'k_under': 1, 'layer': 0.08,
    'floor_layers': 12,
}
PX_PER_MM = 10


def to_linear(v):
    v = np.asarray(v, dtype=np.float64) / 255
    return np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)


def to_hex(lin):
    lin = np.clip(lin, 0, 1)
    s = np.where(lin <= .0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - .055)
    r, g, b = (int(round(c * 255)) for c in s)
    return f'#{r:02x}{g:02x}{b:02x}'


HIGH_BIT = {'I;16': 65535, 'I;16B': 65535, 'I;16L': 65535, 'I': 65535, 'F': 1.}   # mode: value of full white


def load(path, background=(255, 255, 255)):
    """EXIF-oriented RGB; transparent pixels are composited over `background` (see to_rgb)."""
    return to_rgb(ImageOps.exif_transpose(Image.open(path)), background)


def to_rgb(im, background=(255, 255, 255)):
    """RGB with transparent pixels (RGBA, LA, P, PA) composited over `background`.
    High-bit-depth grey (a 16-bit PNG opens as I;16; I and F also occur) is scaled to 8 bits, not clipped: the
    integer modes run 0..65535 and F 0..1, so mid grey stays mid grey."""
    if im.mode in HIGH_BIT:
        v = np.asarray(im, dtype=np.float64) * (255 / HIGH_BIT[im.mode])
        im = Image.fromarray(np.clip(np.rint(np.nan_to_num(v)), 0, 255).astype(np.uint8))
    if im.mode in ('RGBA', 'LA', 'P', 'PA'):
        im = im.convert('RGBA')
        flat = Image.new('RGBA', im.size, background + (255,))
        im = Image.alpha_composite(flat, im)
    return im.convert('RGB')


def cover(im, aspect):
    """Centre-crop `im` to width/height = aspect."""
    w, h = im.size
    if w / h > aspect:
        nw = round(h * aspect)
        return im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    nh = round(w / aspect)
    return im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))


def raster(im, width_mm, height_mm):
    """Linear-light array, PX_PER_MM pixels per millimetre, row 0 = image top (the far edge)."""
    size = (round(width_mm * PX_PER_MM), round(height_mm * PX_PER_MM))
    # Average in linear light, not on sRGB codes. One channel at a time through a 256-entry table, as float32,
    # so a 24-megapixel photo needs about 100 MB at once rather than several float64 copies of the whole image.
    lut = to_linear(np.arange(256)).astype(np.float32)
    rgb = im.convert('RGB')
    return np.stack([np.asarray(Image.fromarray(lut[np.asarray(rgb.getchannel(c))], mode='F').resize(size, Image.BOX),
                                dtype=np.float64) for c in range(3)], axis=-1)


def cell_mean(lin, x0, x1, y0, y1):
    """Mean over the millimetre rectangle [x0,x1) x [y0,y1), y measured from the image top."""
    a, b = int(round(x0 * PX_PER_MM)), max(int(round(x1 * PX_PER_MM)), int(round(x0 * PX_PER_MM)) + 1)
    c, d = int(round(y0 * PX_PER_MM)), max(int(round(y1 * PX_PER_MM)), int(round(y0 * PX_PER_MM)) + 1)
    return lin[c:d, a:b].reshape(-1, 3).mean(axis=0)


def columns(g):
    """(x0, x1, kind, period, index) for every column of one row, left to right."""
    out = []
    fw = (g['pitch'] - g['rib']) / g['floor_cells']
    for p in range(g['n_ribs']):
        x = p * g['pitch']
        out.append((x, x + g['rib'], 'cap', p, 0))
        for c in range(g['floor_cells']):
            a = x + g['rib'] + c * fw
            out.append((a, a + fw, 'floor', p, c))
    return out


def prepare(top, tilt, tilt_right=None, width_mm=100., height_mm=None, row_mm=1., floor_cells=3, **geometry):
    """`geometry` overrides GEOMETRY (pitch, rib, rib_layers ...), e.g. for a spacing sweep."""
    g = dict(GEOMETRY, **geometry, row_mm=row_mm, floor_cells=floor_cells)
    g['n_ribs'] = int(width_mm // g['pitch'])
    if g['n_ribs'] < 1:
        raise ValueError(f"width {width_mm} mm is narrower than one {g['pitch']} mm rib period")
    width = g['n_ribs'] * g['pitch']
    aspect_src = top.size[0] / top.size[1]
    if height_mm is None:
        height_mm = width / aspect_src
    g['n_rows'] = max(1, int(round(height_mm / row_mm)))
    height = g['n_rows'] * row_mm
    g['width_mm'], g['height_mm'] = width, height
    g['sides'] = 2 if tilt_right is not None else 1
    aspect = width / height
    top_lin = raster(cover(top, aspect), width, height)
    tilt_lins = [raster(cover(im, aspect), width, height) for im in (tilt, tilt_right) if im is not None]
    cols = columns(g)
    floor, cap = [], []
    tilt_grids = [[] for _ in tilt_lins]
    for r in range(g['n_rows']):
        y0, y1 = r * row_mm, (r + 1) * row_mm
        frow, crow = [], []
        for x0, x1, kind, _, _ in cols:
            (crow if kind == 'cap' else frow).append(to_hex(cell_mean(top_lin, x0, x1, y0, y1)))
        floor.append(frow)
        cap.append(crow)
        for grid, lin in zip(tilt_grids, tilt_lins):
            grid.append([to_hex(cell_mean(lin, p * g['pitch'], (p + 1) * g['pitch'], y0, y1))
                         for p in range(g['n_ribs'])])
    out = {'geometry': g, 'targets': {'floor': floor, 'cap': cap, 'tilt_left': tilt_grids[0],
                                      'tilt_right': tilt_grids[1] if len(tilt_grids) > 1 else tilt_grids[0]}}
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--top', required=True, type=Path, help='image seen straight down')
    p.add_argument('--tilt', required=True, type=Path, help='image seen tilted (left, and right too unless --tilt-right)')
    p.add_argument('--tilt-right', type=Path, help='a different image for the right-hand tilt')
    p.add_argument('--width-mm', type=float, default=100., help='print width across the ribs (rounded down to whole ribs)')
    p.add_argument('--height-mm', type=float, help='print length along the ribs (default: keep the top image aspect)')
    p.add_argument('--row-mm', type=float, default=1., help='cell length along the ribs')
    p.add_argument('--floor-cells', type=int, default=3, help='top-image cells across each groove floor')
    p.add_argument('--out', required=True, type=Path)
    a = p.parse_args(argv)
    spec = prepare(load(a.top), load(a.tilt), load(a.tilt_right) if a.tilt_right else None,
                   a.width_mm, a.height_mm, a.row_mm, a.floor_cells)
    spec['sources'] = {k: {'name': v.name, 'sha256': hashlib.sha256(v.read_bytes()).hexdigest()}
                       for k, v in (('top', a.top), ('tilt', a.tilt), ('tilt_right', a.tilt_right)) if v}
    a.out.write_text(json.dumps(spec))
    g = spec['geometry']
    print(f"{g['n_ribs']} ribs x {g['n_rows']} rows, {g['width_mm']:.1f} x {g['height_mm']:.1f} mm, sides {g['sides']}")


if __name__ == '__main__':
    main()
