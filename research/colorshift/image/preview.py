"""Simulated views of an OpticalShift image plan, as one PNG. Every colour here is [sim].

Each column is one view: the target, then the model's prediction drawn at rib scale, then the same
prediction blurred to roughly what it looks like from about a metre away (Gaussian, 1.5 mm on the
print). The tilt views are drawn unforeshortened: each 3 mm period shows the cap top (its 45-degree
share) and then the averaged visible wall band. Shadows, gloss and groove darkening are not modelled,
so expect the real overhead view of the ribbed area to be darker than shown."""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

S = 8            # pixels per mm
BLUR_MM = 1.5


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def canvas(g):
    return Image.new('RGB', (round(g['width_mm'] * S), round(g['height_mm'] * S)), (0, 0, 0))


def rect(d, x0, y0, x1, y1, colour):
    d.rectangle([round(x0 * S), round(y0 * S), round(x1 * S) - 1, round(y1 * S) - 1], fill=rgb(colour))


def top_view(plan, cap_key='cap', floor_key='floor', grids=None):
    g = plan['geometry']
    grids = grids or plan['sim']
    im = canvas(g)
    d = ImageDraw.Draw(im)
    fw = (g['pitch'] - g['rib']) / g['floor_cells']
    for r in range(g['n_rows']):
        y0, y1 = r * g['row_mm'], (r + 1) * g['row_mm']
        for p in range(g['n_ribs']):
            x = p * g['pitch']
            rect(d, x, y0, x + g['rib'], y1, grids[cap_key][r][p])
            for c in range(g['floor_cells']):
                a = x + g['rib'] + c * fw
                rect(d, a, y0, a + fw, y1, grids[floor_key][r][p * g['floor_cells'] + c])
    return im


def tilt_view(plan, side, mirrored):
    """45-degree view from one side. From the left you see each rib's left face, cap first."""
    g = plan['geometry']
    im = canvas(g)
    d = ImageDraw.Draw(im)
    share = g['cap_share_at_45'] * g['pitch']
    for r in range(g['n_rows']):
        y0, y1 = r * g['row_mm'], (r + 1) * g['row_mm']
        for p in range(g['n_ribs']):
            x = p * g['pitch']
            cap, band = plan['sim']['cap'][r][p], plan['sim'][f'{side}_band'][r][p]
            if mirrored:   # from the right: the right face is seen, to the right of the cap
                rect(d, x, y0, x + share, y1, cap)
                rect(d, x + share, y0, x + g['pitch'], y1, band)
            else:
                rect(d, x, y0, x + g['pitch'] - share, y1, band)
                rect(d, x + g['pitch'] - share, y0, x + g['pitch'], y1, cap)
    return im


def per_period(plan, key):
    """A grid with one colour per period (tilt targets), drawn full period width."""
    g = plan['geometry']
    im = canvas(g)
    d = ImageDraw.Draw(im)
    for r, row in enumerate(key):
        for p, h in enumerate(row):
            rect(d, p * g['pitch'], r * g['row_mm'], (p + 1) * g['pitch'], (r + 1) * g['row_mm'], h)
    return im


def blur(im):
    return im.filter(ImageFilter.GaussianBlur(BLUR_MM * S))


def render(plan, out):
    g = plan['geometry']
    cols = [('top target', top_view(plan, grids=plan['targets'])),
            ('top, sim', top_view(plan))]
    sides = [('tilt_left', False)] + ([('tilt_right', True)] if g['sides'] == 2 else [])
    for side, mirrored in sides:
        label = 'left tilt' if side == 'tilt_left' else 'right tilt'
        if g['sides'] == 1:
            label = 'tilt (both sides)'
        cols.append((f'{label} target', per_period(plan, plan['targets'][side])))
        cols.append((f'{label}, sim', tilt_view(plan, side, mirrored)))
    w, h = cols[0][1].size
    pad, head = 12, 22
    sheet = Image.new('RGB', (len(cols) * (w + pad) + pad, 2 * (h + head) + 3 * pad), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(cols):
        x = pad + i * (w + pad)
        d.text((x, pad), name + ' (rib scale)', fill=(230, 230, 230))
        sheet.paste(im, (x, pad + head))
        d.text((x, 2 * pad + h + head), name + ' (about 1 m away)', fill=(230, 230, 230))
        sheet.paste(blur(im), (x, 2 * pad + h + 2 * head))
    sheet.save(out)
    return sheet


if __name__ == '__main__':
    import sys
    render(json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]))
