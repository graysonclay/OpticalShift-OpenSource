"""What an OpticalShift rib field looks like from any tilt angle. Every colour here is [sim].

The occlusion model follows Perroni-Scharf & Rusinkiewicz, "Constructing Printable Surfaces with
View-Dependent Appearance" (SIGGRAPH 2023, section 3), cut down to OpticalShift's ribs: an orthographic
view tilted by `theta` from straight down, across ribs that run along Y. Each rib is a box `w` wide and
`H` tall above the groove floor, on a `pitch` period, so the groove is `G = pitch - w` wide.

Seen from the left at theta (from the right is the mirror image), one period shows:
  - the cap top, projected width w cos(theta);
  - the rib's left face from its top down to depth d = min(H, G / tan(theta)), projected d sin(theta);
  - the floor of the groove to its left, the strip next to the face, G - H tan(theta) wide when that is
    positive, projected times cos(theta). Below atan(G / H) the floor starts to show; above it the
    floor is hidden. The three projected widths add up to pitch cos(theta) at every angle.
The view of the period is the linear-light mean of those parts, weighted by projected width.

A face is a column of 0.08 mm layers, top first: the cap's layers and the black under it (seen
side-on through the whole rib), then the wall layers. Each wall layer is a row of beads (near face,
optional core, far face) seen side-on; its colour comes from the optics provider (optics.py) for that bead
row. Not modelled: shadows, gloss, light scattered between neighbouring ribs, bead shape, and how the
cap top's colour changes with angle (a flat stack moves about 2 dE).
"""
import math

import numpy as np

D65 = np.array([0.95047, 1.0, 1.08883])
M = np.array([[0.4124564, 0.3575761, 0.1804375],
              [0.2126729, 0.7151522, 0.0721750],
              [0.0193339, 0.1191920, 0.9503041]])


def lab(lin):
    """Linear sRGB (..., 3) -> CIELAB D65."""
    xyz = np.asarray(lin, dtype=float) @ M.T / D65
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def de2000(lab1, lab2):
    """CIEDE2000 between broadcastable Lab arrays."""
    L1, a1, b1 = np.moveaxis(np.asarray(lab1, float), -1, 0)
    L2, a2, b2 = np.moveaxis(np.asarray(lab2, float), -1, 0)
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = .5 * (1 - np.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p, h2p = np.degrees(np.arctan2(b1, a1p)) % 360, np.degrees(np.arctan2(b2, a2p)) % 360
    dLp, dCp = L2 - L1, C2p - C1p
    dh = h2p - h1p
    dh = np.where(C1p * C2p == 0, 0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lpm, Cpm = (L1 + L2) / 2, (C1p + C2p) / 2
    hs = h1p + h2p
    hpm = np.where(C1p * C2p == 0, hs, np.where(np.abs(h1p - h2p) <= 180, hs / 2,
                                                np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2)))
    T = (1 - .17 * np.cos(np.radians(hpm - 30)) + .24 * np.cos(np.radians(2 * hpm))
         + .32 * np.cos(np.radians(3 * hpm + 6)) - .2 * np.cos(np.radians(4 * hpm - 63)))
    dth = 30 * np.exp(-((hpm - 275) / 25) ** 2)
    RC = 2 * np.sqrt(Cpm ** 7 / (Cpm ** 7 + 25 ** 7))
    SL = 1 + .015 * (Lpm - 50) ** 2 / np.sqrt(20 + (Lpm - 50) ** 2)
    SC, SH = 1 + .045 * Cpm, 1 + .015 * Cpm * T
    RT = -np.sin(np.radians(2 * dth)) * RC
    return np.sqrt((dLp / SL) ** 2 + (dCp / SC) ** 2 + (dHp / SH) ** 2 + RT * (dCp / SC) * (dHp / SH))


def to_lin(h):
    v = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)


def to_hex(lin):
    v = np.clip(np.asarray(lin, float), 0, 1)
    s = np.where(v <= .0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - .055)
    return '#%02x%02x%02x' % tuple(int(round(c * 255)) for c in s)


def parts(theta_deg, w, H, G):
    """(cap, face, floor) projected widths and the visible face depth d, for one period."""
    t = math.radians(abs(theta_deg))
    if t < 1e-9:
        return w, 0., G, 0.
    d = min(H, G / math.tan(t))
    f = max(0., G - H * math.tan(t))
    return w * math.cos(t), d * math.sin(t), f * math.cos(t), d


def face_mean(face, d, layer):
    """Mean colour of the top `d` mm of a face given top-first layer colours (N, 3)."""
    n = d / layer
    k = int(n)
    face = np.asarray(face)
    if k >= len(face):
        return face.mean(0)
    s = face[:k].sum(0) + (n - k) * face[k]
    return s / n


def strip_mean(cells, widths, length):
    """Mean of the first `length` mm of a row of cells (nearest the face first)."""
    acc, s = 0., np.zeros(3)
    for c, wd in zip(cells, widths):
        take = min(wd, length - acc)
        if take <= 0:
            break
        s += take * np.asarray(c)
        acc += take
    return s / acc if acc > 0 else None


def period_view(theta_deg, g, cap, face, floor_cells, floor_widths):
    """Linear colour of one period from `theta_deg` (0 = straight down; the sign is ignored: pass the face
    and floor strip for the side you look from). `floor_cells` start next to the face."""
    w, H, G = g['rib_w'], g['rib_layers'] * g['layer'], g['pitch'] - g['rib_w']
    pc, pf, pfl, d = parts(theta_deg, w, H, G)
    total = np.asarray(cap) * pc
    if pf > 0:
        total = total + face_mean(face, d, g['layer']) * pf
    if pfl > 0:
        length = pfl / math.cos(math.radians(theta_deg)) if theta_deg else G
        total = total + strip_mean(floor_cells, floor_widths, length) * pfl
    return total / (pc + pf + pfl)


def segments(theta_deg, g):
    """Projected (floor, face, cap) shares of one period, for drawing."""
    w, H, G = g['rib_w'], g['rib_layers'] * g['layer'], g['pitch'] - g['rib_w']
    pc, pf, pfl, _ = parts(theta_deg, w, H, G)
    s = pc + pf + pfl
    return pfl / s, pf / s, pc / s
