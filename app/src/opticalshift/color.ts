// Colour maths of the OpticalShift planner, ported from research/colorshift/view/ribsim.py (lab, de2000, to_lin,
// to_hex) and make_view_test.lab_to_lin. These are the planner's own formulas (D65, sRGB primaries), written so a
// plan is chosen exactly as the Python chooses it.
import { pyMod, roundHalfEven } from "./pyfloat";

export type Vec3 = [number, number, number];

export const D65: Vec3 = [0.95047, 1.0, 1.08883];
export const M: readonly Vec3[] = [
  [0.4124564, 0.3575761, 0.1804375],
  [0.2126729, 0.7151522, 0.072175],
  [0.0193339, 0.119192, 0.9503041]
];

const EPS = (6 / 29) ** 3;
const K1 = 3 * (6 / 29) ** 2;
const K2 = 4 / 29;
const P25_7 = 25 ** 7;
const DEG = 180 / Math.PI;
const RAD = Math.PI / 180;

function fLab(t: number): number {
  return t > EPS ? Math.cbrt(t) : t / K1 + K2;
}

/** Linear sRGB -> CIELAB (D65). */
export function lab(r: number, g: number, b: number): Vec3 {
  const x = (r * M[0][0] + g * M[0][1] + b * M[0][2]) / D65[0];
  const y = (r * M[1][0] + g * M[1][1] + b * M[1][2]) / D65[1];
  const z = (r * M[2][0] + g * M[2][1] + b * M[2][2]) / D65[2];
  const fx = fLab(x);
  const fy = fLab(y);
  const fz = fLab(z);
  return [116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)];
}

export function labV(v: ArrayLike<number>): Vec3 {
  return lab(v[0], v[1], v[2]);
}

/** CIEDE2000, as ribsim.de2000. */
export function de2000(lab1: ArrayLike<number>, lab2: ArrayLike<number>): number {
  const L1 = lab1[0], a1 = lab1[1], b1 = lab1[2];
  const L2 = lab2[0], a2 = lab2[1], b2 = lab2[2];
  const C1 = Math.hypot(a1, b1);
  const C2 = Math.hypot(a2, b2);
  const Cm = (C1 + C2) / 2;
  const Cm7 = Cm ** 7;
  const G = 0.5 * (1 - Math.sqrt(Cm7 / (Cm7 + P25_7)));
  const a1p = (1 + G) * a1;
  const a2p = (1 + G) * a2;
  const C1p = Math.hypot(a1p, b1);
  const C2p = Math.hypot(a2p, b2);
  const h1p = pyMod(Math.atan2(b1, a1p) * DEG, 360);
  const h2p = pyMod(Math.atan2(b2, a2p) * DEG, 360);
  const dLp = L2 - L1;
  const dCp = C2p - C1p;
  let dh = h2p - h1p;
  if (C1p * C2p === 0) dh = 0;
  else if (dh > 180) dh = dh - 360;
  else if (dh < -180) dh = dh + 360;
  const dHp = 2 * Math.sqrt(C1p * C2p) * Math.sin((dh / 2) * RAD);
  const Lpm = (L1 + L2) / 2;
  const Cpm = (C1p + C2p) / 2;
  const hs = h1p + h2p;
  let hpm: number;
  if (C1p * C2p === 0) hpm = hs;
  else if (Math.abs(h1p - h2p) <= 180) hpm = hs / 2;
  else if (hs < 360) hpm = (hs + 360) / 2;
  else hpm = (hs - 360) / 2;
  const T =
    1 -
    0.17 * Math.cos((hpm - 30) * RAD) +
    0.24 * Math.cos(2 * hpm * RAD) +
    0.32 * Math.cos((3 * hpm + 6) * RAD) -
    0.2 * Math.cos((4 * hpm - 63) * RAD);
  const q = (hpm - 275) / 25;
  const dth = 30 * Math.exp(-(q * q));
  const Cpm7 = Cpm ** 7;
  const RC = 2 * Math.sqrt(Cpm7 / (Cpm7 + P25_7));
  const l50 = Lpm - 50;
  const SL = 1 + (0.015 * (l50 * l50)) / Math.sqrt(20 + l50 * l50);
  const SC = 1 + 0.045 * Cpm;
  const SH = 1 + 0.015 * Cpm * T;
  const RT = -Math.sin(2 * dth * RAD) * RC;
  const tl = dLp / SL, tc = dCp / SC, th = dHp / SH;
  return Math.sqrt(tl * tl + tc * tc + th * th + RT * tc * th);
}

function channelToLin(v: number): number {
  return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
}

/** "#rrggbb" -> linear sRGB. */
export function toLin(hex: string): Vec3 {
  return [
    channelToLin(parseInt(hex.slice(1, 3), 16) / 255),
    channelToLin(parseInt(hex.slice(3, 5), 16) / 255),
    channelToLin(parseInt(hex.slice(5, 7), 16) / 255)
  ];
}

/** Linear sRGB -> sRGB 0..1 (unclipped input is clipped first). */
export function linToSrgb(v: number): number {
  const c = Math.min(1, Math.max(0, v));
  return c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055;
}

/** Linear sRGB -> "#rrggbb" (lower case, as ribsim.to_hex). */
export function toHex(lin: ArrayLike<number>): string {
  let out = "#";
  for (let i = 0; i < 3; i += 1) out += roundHalfEven(linToSrgb(lin[i]) * 255).toString(16).padStart(2, "0");
  return out;
}

/** 8-bit sRGB of a linear colour (round half to even, as ribsim/numpy). */
export function srgb8(v: number): number {
  return roundHalfEven(255 * linToSrgb(v));
}

/** Solve M x = y (3x3) by Gaussian elimination with partial pivoting (as LAPACK dgesv does for this M). */
function solveM(y: Vec3): Vec3 {
  const a = M.map((row) => [...row]);
  const b = [...y];
  for (let k = 0; k < 3; k += 1) {
    let p = k;
    for (let i = k + 1; i < 3; i += 1) if (Math.abs(a[i][k]) > Math.abs(a[p][k])) p = i;
    if (p !== k) {
      [a[k], a[p]] = [a[p], a[k]];
      [b[k], b[p]] = [b[p], b[k]];
    }
    for (let i = k + 1; i < 3; i += 1) {
      const f = a[i][k] / a[k][k];
      for (let j = k; j < 3; j += 1) a[i][j] -= f * a[k][j];
      b[i] -= f * b[k];
    }
  }
  const x: Vec3 = [0, 0, 0];
  for (let i = 2; i >= 0; i -= 1) {
    let s = b[i];
    for (let j = i + 1; j < 3; j += 1) s -= a[i][j] * x[j];
    x[i] = s / a[i][i];
  }
  return x;
}

/** CIELAB -> linear sRGB, clipped to 0..1 (make_view_test.lab_to_lin). */
export function labToLin(l: ArrayLike<number>): Vec3 {
  const fy = (l[0] + 16) / 116;
  const f = [fy + l[1] / 500, fy, fy - l[2] / 200];
  const xyz = f.map((v, i) => (v > 6 / 29 ? v ** 3 : 3 * (6 / 29) ** 2 * (v - 4 / 29)) * D65[i]) as Vec3;
  return solveM(xyz).map((v) => Math.min(1, Math.max(0, v))) as Vec3;
}

export function add3(a: ArrayLike<number>, b: ArrayLike<number>): Vec3 {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}

export function scale3(a: ArrayLike<number>, s: number): Vec3 {
  return [a[0] * s, a[1] * s, a[2] * s];
}

export function div3(a: ArrayLike<number>, s: number): Vec3 {
  return [a[0] / s, a[1] / s, a[2] / s];
}
