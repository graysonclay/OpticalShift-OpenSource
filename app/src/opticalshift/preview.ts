// Tilt preview: what the plate shows at any tilt (the rib model in ribsim.py, drawn per pixel). Pure functions; every
// picture this makes is [sim] (not modelled: shadows, gloss, light between ribs, bead shape, the cap's own
// angle shift; a [print] showed darker, stronger walls than this model).
//
// Frames:
//   'top'    lays each period out where it sits on the plate (cap p, the visible end of groove p, rib p+1's
//            face). Use it for near-vertical (front) views, so caps line up with the top image.
//   'period' groups each period as the planner does (groove left of rib p, rib p's face, cap p), so it lines up
//            with the tilt targets. Use it for side views.
// 'auto' picks 'top' below FRONT_FRAME_MAX_DEG and 'period' from there (a print is looked at from the front at
// about 0-16 degrees and from the sides at 35-55).
import type { Vec3 } from "./color";
import { faceMean, parts, stripMean } from "./geometry";
import type { PlanJson, PlanView } from "./planner";
import { roundHalfEven } from "./pyfloat";
import { face as faceColumn, type Optics } from "./walls";

export const FRONT_FRAME_MAX_DEG = 25;
export const MAX_TILT_DEG = 60;
export const PX = 10; // px per mm
export const FINE = 10; // sub-pixel steps

export type Frame = "top" | "period";
export type Side = "left" | "right";
export type Segment = [number, Vec3]; // width mm, linear colour

type Prepared = {
  g: PlanJson["geometry"];
  ribW: number;
  fc: number;
  fw: number;
  H: number;
  cap: Vec3[][];
  cells: Vec3[][][];
  faceL: Vec3[][][];
  faceR: Vec3[][][];
  base: Vec3;
};

const cache = new WeakMap<PlanJson, Prepared>();

function prepare(plan: PlanJson, view: PlanView): Prepared {
  const hit = cache.get(plan);
  if (hit) return hit;
  const g = plan.geometry;
  const panel = plan.panels[0];
  const ribW = panel.rib_w;
  const fc = g.floor_cells;
  const opt = { PL: view.PL, PR: view.PR, solid: view.solid } as unknown as Optics;
  const lin = (i: number) => plan.lin[i] as Vec3;
  const cap: Vec3[][] = [], cells: Vec3[][][] = [], faceL: Vec3[][][] = [], faceR: Vec3[][][] = [];
  for (let r = 0; r < g.n_rows; r += 1) {
    cap.push([]);
    cells.push([]);
    faceL.push([]);
    faceR.push([]);
    for (let p = 0; p < g.n_ribs; p += 1) {
      cap[r].push(lin(panel.cap[r][p]));
      cells[r].push(Array.from({ length: fc }, (_, c) => lin(panel.floor[r][p * fc + c])));
      const st = plan.stacks[panel.cap[r][p]];
      faceL[r].push(faceColumn(g, opt, st, panel.wall[r][p], "left"));
      faceR[r].push(faceColumn(g, opt, st, panel.wall[r][p], "right"));
    }
  }
  const prep: Prepared = {
    g,
    ribW,
    fc,
    fw: (g.pitch - ribW) / fc,
    H: g.rib_layers * g.layer,
    cap,
    cells,
    faceL,
    faceR,
    base: view.black_inf as Vec3
  };
  cache.set(plan, prep);
  return prep;
}

// 8-bit sRGB by threshold search: v is the largest code whose lower edge (v - 0.5) / 255 lies at or below the
// colour in sRGB, found in linear light so no pow() runs per pixel.
const SRGB_EDGES = (() => {
  const e = new Float64Array(256);
  for (let v = 1; v < 256; v += 1) {
    const s = (v - 0.5) / 255;
    e[v] = s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  }
  e[0] = -Infinity;
  return e;
})();

function toSrgb8(linear: number): number {
  let lo = 0, hi = 255;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (SRGB_EDGES[mid] <= linear) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

const mul = (c: ArrayLike<number>, s: number): Vec3 => [s * c[0], s * c[1], s * c[2]];

/** One plate row as segments left to right ('right' mirrors it). */
function rowSegments(P: Prepared, r: number, angle: number, frame: Frame, side: Side, shade: number): Segment[] {
  const { g, ribW, fc, fw, H } = P;
  const G = g.pitch - ribW;
  const out: Segment[] = [];
  const widths = Array<number>(fc).fill(fw);
  for (let p = 0; p < g.n_ribs; p += 1) {
    const cap = P.cap[r][p];
    const cells = P.cells[r][p].map((c) => mul(c, shade));
    if (angle === 0) {
      out.push([ribW, cap]);
      for (const c of cells) out.push([fw, c]);
      continue;
    }
    const [pc, pf, pfl, d] = parts(angle, ribW, H, G);
    const s = g.pitch / (pc + pf + pfl);
    const len = pfl / Math.cos(angle * (Math.PI / 180));
    if (side === "right") {
      out.push([pc * s, cap]);
      out.push([pf * s, mul(faceMean(P.faceR[r][p], d, g.layer), shade)]);
      if (pfl > 0) out.push([pfl * s, stripMean(cells, widths, len)!]);
      continue;
    }
    if (frame === "top") {
      const q = Math.min(p + 1, g.n_ribs - 1);
      out.push([pc * s, cap]);
      if (pfl > 0) out.push([pfl * s, stripMean([...cells].reverse(), widths, len)!]);
      out.push([pf * s, mul(faceMean(P.faceL[r][q], d, g.layer), shade)]);
      continue;
    }
    if (pfl > 0) {
      const strip =
        p > 0
          ? Array.from({ length: fc }, (_, i) => mul(P.cells[r][p - 1][fc - 1 - i], shade))
          : Array.from({ length: fc }, () => mul(P.base, shade));
      out.push([pfl * s, stripMean(strip, widths, len)!]);
    }
    out.push([pf * s, mul(faceMean(P.faceL[r][p], d, g.layer), shade)]);
    out.push([pc * s, cap]);
  }
  return out;
}

function frameFor(angle: number, frame: Frame | "auto"): Frame {
  return frame === "auto" ? (angle < FRONT_FRAME_MAX_DEG ? "top" : "period") : frame;
}

/**
 * The plate at PX px/mm with FINE sub-pixel steps, as linear RGB (row-major, 3 per pixel), seen
 * from the left at `angle` (0 = straight down). The exact Python picture, for parity tests.
 */
export function plateImage(
  plan: PlanJson,
  view: PlanView,
  angle: number,
  frame: Frame = "period",
  shade = 1
): { width: number; height: number; lin: Float64Array } {
  const P = prepare(plan, view);
  const g = P.g;
  const W = roundHalfEven(g.n_ribs * g.pitch * PX);
  const Hh = roundHalfEven(g.n_rows * g.row_mm * PX);
  const img = new Float64Array(W * Hh * 3);
  const line = new Float64Array(W * FINE * 3);
  for (let r = 0; r < g.n_rows; r += 1) {
    line.fill(0);
    let x = 0;
    for (const [wmm, col] of rowSegments(P, r, angle, frame, "left", shade)) {
      const a = Math.max(0, roundHalfEven(x * PX * FINE));
      const b = Math.min(W * FINE, roundHalfEven((x + wmm) * PX * FINE));
      for (let i = a; i < b; i += 1) {
        line[3 * i] = col[0];
        line[3 * i + 1] = col[1];
        line[3 * i + 2] = col[2];
      }
      x += wmm;
    }
    const y0 = roundHalfEven(r * g.row_mm * PX), y1 = Math.min(Hh, roundHalfEven((r + 1) * g.row_mm * PX));
    for (let px = 0; px < W; px += 1) {
      const m = [0, 0, 0];
      for (let f = 0; f < FINE; f += 1) for (let k = 0; k < 3; k += 1) m[k] += line[3 * (px * FINE + f) + k];
      for (let y = y0; y < y1; y += 1) for (let k = 0; k < 3; k += 1) img[3 * (y * W + px) + k] = m[k] / FINE;
    }
  }
  return { width: W, height: Hh, lin: img };
}

export type RenderOptions = { frame?: Frame | "auto"; shade?: number };

/**
 * The plate's relief at `angleDeg` tilt as RGBA (w x h, stretched to the relief's full width and length).
 * 0 = straight down; positive = tilted toward the left face (the Python's view), negative = from the right
 * (mirror of the left view; the Python draws only the left). Colours are area means in linear light over each
 * output pixel (exact segment coverage, not plate_image's sub-pixel steps), then sRGB.
 */
export function renderTiltRgba(plan: PlanJson, view: PlanView, angleDeg: number, w: number, h: number, options: RenderOptions = {}): Uint8ClampedArray {
  if (!(w >= 1 && h >= 1)) throw new RangeError("the preview needs at least one pixel");
  w = Math.round(w);
  h = Math.round(h);
  const side: Side = angleDeg < 0 ? "right" : "left";
  const angle = Math.min(MAX_TILT_DEG, Math.abs(angleDeg));
  const frame = frameFor(angle, options.frame ?? "auto");
  const shade = options.shade ?? 1;
  const P = prepare(plan, view);
  const g = P.g;
  const Wmm = g.n_ribs * g.pitch;
  const Hmm = g.n_rows * g.row_mm;
  const pxMm = w / Wmm;
  // each plate row as w linear pixels: exact coverage of its segments
  const rows: Float64Array[] = [];
  for (let r = 0; r < g.n_rows; r += 1) {
    const acc = new Float64Array(w * 3);
    let x = 0;
    for (const [wmm, col] of rowSegments(P, r, angle, frame, side, shade)) {
      let a = x * pxMm;
      const b = Math.min(w, (x + wmm) * pxMm);
      x += wmm;
      while (a < b) {
        const i = Math.floor(a);
        const e = Math.min(b, i + 1);
        const cov = e - a;
        acc[3 * i] += cov * col[0];
        acc[3 * i + 1] += cov * col[1];
        acc[3 * i + 2] += cov * col[2];
        a = e;
      }
    }
    rows.push(acc);
  }
  const out = new Uint8ClampedArray(w * h * 4);
  const rowPx = h / Hmm; // output px per mm along the ribs
  const acc = new Float64Array(w * 3);
  for (let y = 0; y < h; y += 1) {
    acc.fill(0);
    const y0 = y / rowPx, y1 = (y + 1) / rowPx; // mm
    let total = 0;
    for (let r = Math.max(0, Math.floor(y0 / g.row_mm)); r < g.n_rows && r * g.row_mm < y1; r += 1) {
      const cov = Math.min(y1, (r + 1) * g.row_mm) - Math.max(y0, r * g.row_mm);
      if (cov <= 0) continue;
      total += cov;
      const row = rows[r];
      for (let i = 0; i < acc.length; i += 1) acc[i] += cov * row[i];
    }
    for (let px = 0; px < w; px += 1) {
      const o = 4 * (y * w + px);
      for (let k = 0; k < 3; k += 1) out[o + k] = toSrgb8(total > 0 ? acc[3 * px + k] / total : 0);
      out[o + 3] = 255;
    }
  }
  return out;
}
