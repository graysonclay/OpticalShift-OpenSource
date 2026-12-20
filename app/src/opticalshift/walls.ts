// Rib-wall model and search (research/colorshift/view/make_view_test.py: Optics, spread, reach, plan_wall, face).
// Dithering is allowed ONLY here, on OpticalShift rib walls. Everything this predicts is [sim].
import { de2000, lab, type Vec3 } from "./color";
import { BLACK, parts } from "./geometry";
import type { OracleResponse } from "./oracle";

export type WallGeometry = {
  pitch: number;
  layer: number;
  rib_layers: number;
  k_under: number;
  design_angle: number;
};

/** Side-on colours for one 'behind' value, two-bead ribs, no core (make_view_test.Optics). */
export class Optics {
  /** PL[i], i = 5 * left tool + right tool: the layer seen from the left (left bead near). */
  readonly PL: Vec3[];
  /** PR[i]: the same layer seen from the right. */
  readonly PR: Vec3[];
  readonly solid: Vec3[];

  constructor(oracle: Pick<OracleResponse, "walls">, behind: number, beads = 2) {
    const key = Object.keys(oracle.walls).find((k) => Math.abs(Number(k) - behind) < 1e-9);
    if (key === undefined) throw new Error(`the optics reply has no walls for behind ${behind}`);
    const w = oracle.walls[key];
    const c = -1;
    this.PL = [];
    this.PR = [];
    for (let a = 0; a < 5; a += 1) {
      for (let b = 0; b < 5; b += 1) {
        this.PL.push(w.pair[`${a}|${c}|${b}`] as Vec3);
        this.PR.push(w.pair[`${b}|${c}|${a}`] as Vec3);
      }
    }
    this.solid = [0, 1, 2, 3, 4].map((t) => w.solid[`${t}x${beads}`] as Vec3);
  }
}

/** Even interleave of counts over n layers, top layer first (make_view_test.spread). */
export function spread(counts: readonly number[], n: number): number[] {
  const used = new Array<number>(counts.length).fill(0);
  const out: number[] = [];
  for (let p = 0; p < n; p += 1) {
    let best = 0;
    let bestS = -Infinity;
    for (let i = 0; i < counts.length; i += 1) {
      const s = counts[i] > used[i] ? (counts[i] * (p + 1)) / n - used[i] : -Infinity;
      if (s > bestS) {
        bestS = s;
        best = i;
      }
    }
    used[best] += 1;
    out.push(best);
  }
  return out;
}

/** sum(opt.solid[t] for t in cap_stack) + k_under * opt.solid[BLACK], in Python's order. */
function topSum(opt: Optics, capStack: readonly number[], kUnder: number): Vec3 {
  let s: Vec3 = [0, 0, 0];
  for (const t of capStack) s = [s[0] + opt.solid[t][0], s[1] + opt.solid[t][1], s[2] + opt.solid[t][2]];
  const b = opt.solid[BLACK];
  return [s[0] + kUnder * b[0], s[1] + kUnder * b[1], s[2] + kUnder * b[2]];
}

/** (lowest, highest) L* of the 45-degree view over walls of one bead pair, for this cap (make_view_test.reach). */
export function reach(
  g: WallGeometry,
  ribW: number,
  opt: Optics,
  capStack: readonly number[],
  capLin: ArrayLike<number>,
  allowed: readonly number[] | null
): [number, number] {
  const G = g.pitch - ribW;
  const [pc, pf, , d] = parts(g.design_angle, ribW, g.rib_layers * g.layer, G);
  const band = d / g.layer;
  const topN = capStack.length + g.k_under;
  const sTop = topSum(opt, capStack, g.k_under);
  let lo = Infinity;
  let hi = -Infinity;
  for (const P of [opt.PL, opt.PR]) {
    const idx = allowed ?? P.map((_, i) => i);
    for (const i of idx) {
      const f = [0, 1, 2].map((k) => (sTop[k] + (band - topN) * P[i][k]) / band);
      const v = [0, 1, 2].map((k) => (pc * capLin[k] + pf * f[k]) / (pc + pf));
      const L = lab(v[0], v[1], v[2])[0];
      if (L < lo) lo = L;
      if (L > hi) hi = L;
    }
  }
  return [lo, hi];
}

/**
 * Top-first pattern of [left tool, right tool] layers whose 45-degree views land nearest tl and tr (Lab), and its
 * cost (make_view_test.plan_wall). Local search over layer counts from the five best uniform walls. Entries the
 * Python masks to infinity (banned bead pairs, moves from an empty count) are skipped rather than computed: the
 * same argmin in the same row-major order.
 */
export function planWall(
  g: WallGeometry,
  ribW: number,
  opt: Optics,
  capStack: readonly number[],
  capLin: ArrayLike<number>,
  tl: ArrayLike<number>,
  tr: ArrayLike<number>,
  allowed: readonly number[] | null
): [number[][], number] {
  const banned = new Array<boolean>(25).fill(true);
  for (const i of allowed ?? Array.from({ length: 25 }, (_, i) => i)) banned[i] = false;
  const allowedCols = banned.map((b, i) => (b ? -1 : i)).filter((i) => i >= 0);
  const G = g.pitch - ribW;
  const [pc, pf, , d] = parts(g.design_angle, ribW, g.rib_layers * g.layer, G);
  const band = d / g.layer;
  const topN = capStack.length + g.k_under;
  const n = roundHalfEvenInt(band) - topN;
  const sTop = topSum(opt, capStack, g.k_under);
  const scale = (band - topN) / n;
  const pcf = pc + pf;
  const c0 = pc * capLin[0], c1 = pc * capLin[1], c2 = pc * capLin[2];
  const PL = opt.PL, PR = opt.PR;

  const costOf = (l0: number, l1: number, l2: number, r0: number, r1: number, r2: number): number => {
    const vl0 = (c0 + pf * ((sTop[0] + scale * l0) / band)) / pcf;
    const vl1 = (c1 + pf * ((sTop[1] + scale * l1) / band)) / pcf;
    const vl2 = (c2 + pf * ((sTop[2] + scale * l2) / band)) / pcf;
    const vr0 = (c0 + pf * ((sTop[0] + scale * r0) / band)) / pcf;
    const vr1 = (c1 + pf * ((sTop[1] + scale * r1) / band)) / pcf;
    const vr2 = (c2 + pf * ((sTop[2] + scale * r2) / band)) / pcf;
    return de2000(lab(vl0, vl1, vl2), tl) + de2000(lab(vr0, vr1, vr2), tr);
  };

  const uni = new Array<number>(25);
  for (let i = 0; i < 25; i += 1) {
    uni[i] = banned[i] ? Infinity : costOf(n * PL[i][0], n * PL[i][1], n * PL[i][2], n * PR[i][0], n * PR[i][1], n * PR[i][2]);
  }
  // np.argsort(uni)[:5]. Exact ties (a wall and its mirror when tl == tr) go in index order: numpy's order for
  // them depends on its SIMD sort and so on the CPU, so the Python itself picks either mirror there.
  const starts = uni
    .map((v, i) => [v, i] as const)
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1]))
    .slice(0, 5)
    .map(([, i]) => i);
  let bestCounts: number[] | null = null;
  let bestCost = Infinity;
  for (const start of starts) {
    const c = new Array<number>(25).fill(0);
    c[start] = n;
    let cur = uni[start];
    for (let iter = 0; iter < 400; iter += 1) {
      // sl, sr = c @ PL, c @ PR
      // Summed in mirror pairs (i, its left/right swap), so a wall that is its own mirror gives sl == sr exactly,
      // as numpy's sums did: a left/right tie (tl == tr) is then an exact tie and goes to the lower index, as
      // np.argmin sends it. A plain index-order sum breaks such ties by rounding noise (a mirrored pattern).
      let sl0 = 0, sl1 = 0, sl2 = 0, sr0 = 0, sr1 = 0, sr2 = 0;
      for (const [i, m] of MIRROR_PAIRS) {
        const ci = c[i], cm = c[m];
        if (i === m) {
          sl0 += ci * PL[i][0];
          sl1 += ci * PL[i][1];
          sl2 += ci * PL[i][2];
          sr0 += ci * PR[i][0];
          sr1 += ci * PR[i][1];
          sr2 += ci * PR[i][2];
          continue;
        }
        sl0 += ci * PL[i][0] + cm * PL[m][0];
        sl1 += ci * PL[i][1] + cm * PL[m][1];
        sl2 += ci * PL[i][2] + cm * PL[m][2];
        sr0 += cm * PR[m][0] + ci * PR[i][0];
        sr1 += cm * PR[m][1] + ci * PR[i][1];
        sr2 += cm * PR[m][2] + ci * PR[i][2];
      }
      let bi = -1, bj = -1, bc = Infinity;
      for (let i = 0; i < 25; i += 1) {
        if (c[i] === 0) continue;
        for (const j of allowedCols) {
          const v = costOf(
            sl0 + (PL[j][0] - PL[i][0]),
            sl1 + (PL[j][1] - PL[i][1]),
            sl2 + (PL[j][2] - PL[i][2]),
            sr0 + (PR[j][0] - PR[i][0]),
            sr1 + (PR[j][1] - PR[i][1]),
            sr2 + (PR[j][2] - PR[i][2])
          );
          if (v < bc) {
            bc = v;
            bi = i;
            bj = j;
          }
        }
      }
      if (bi < 0 || bc >= cur - 1e-6) break;
      c[bi] -= 1;
      c[bj] += 1;
      cur = bc;
    }
    if (cur < bestCost) {
      bestCounts = c.slice();
      bestCost = cur;
    }
  }
  if (!bestCounts) throw new Error("wall search found no pattern");
  const order = spread(bestCounts, n);
  return [order.map((k) => [Math.floor(k / 5), k % 5]), bestCost];
}

/** Bead-pair indices i = 5a + b with their mirror 5b + a, each unordered pair once. */
const MIRROR_PAIRS: [number, number][] = [];
for (let a = 0; a < 5; a += 1) for (let b = a; b < 5; b += 1) MIRROR_PAIRS.push([5 * a + b, 5 * b + a]);

/** The search cost (left + right dE00 at the design angle) of a given top-first pattern, as planWall scores it. */
export function patternCost(
  g: WallGeometry,
  ribW: number,
  opt: Optics,
  capStack: readonly number[],
  capLin: ArrayLike<number>,
  pattern: readonly (readonly number[])[],
  tl: ArrayLike<number>,
  tr: ArrayLike<number>
): number {
  const G = g.pitch - ribW;
  const [pc, pf, , d] = parts(g.design_angle, ribW, g.rib_layers * g.layer, G);
  const band = d / g.layer;
  const topN = capStack.length + g.k_under;
  const n = roundHalfEvenInt(band) - topN;
  const sTop = topSum(opt, capStack, g.k_under);
  const scale = (band - topN) / n;
  const sl = [0, 0, 0], sr = [0, 0, 0];
  for (const [a, b] of pattern) for (let k = 0; k < 3; k += 1) {
    sl[k] += opt.PL[5 * a + b][k];
    sr[k] += opt.PR[5 * a + b][k];
  }
  const view = (s: number[]) => [0, 1, 2].map((k) => (pc * capLin[k] + pf * ((sTop[k] + scale * s[k]) / band)) / (pc + pf));
  const vl = view(sl), vr = view(sr);
  return de2000(lab(vl[0], vl[1], vl[2]), tl) + de2000(lab(vr[0], vr[1], vr[2]), tr);
}

function roundHalfEvenInt(x: number): number {
  const r = Math.round(x);
  return r - x === 0.5 && r % 2 !== 0 ? r - 1 : r;
}

/** Top-first linear colours of one face of a rib (make_view_test.face). */
export function face(
  g: { rib_layers: number; k_under: number },
  opt: Optics,
  capStack: readonly number[],
  pattern: readonly (readonly number[])[],
  side: "left" | "right"
): Vec3[] {
  const P = side === "left" ? opt.PL : opt.PR;
  const cols: Vec3[] = [];
  for (let i = capStack.length - 1; i >= 0; i -= 1) cols.push(opt.solid[capStack[i]]);
  for (let i = 0; i < g.k_under; i += 1) cols.push(opt.solid[BLACK]);
  const wallN = g.rib_layers - capStack.length - g.k_under;
  for (let j = 0; j < wallN; j += 1) {
    const pr = pattern[j % pattern.length];
    cols.push(P[5 * pr[0] + pr[1]]);
  }
  return cols;
}
