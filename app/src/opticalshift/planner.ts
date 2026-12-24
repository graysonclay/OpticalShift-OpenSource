// The OpticalShift image-plate planner: research/colorshift/view/make_image_plate.py (main, without files),
// for the default two-bead geometry. One picture straight down, a second when tilted (optionally a third on the
// right tilt), for a 5-slot spool set. Everything a plan predicts is [sim].
//
//   - floors and caps: stacks for the top image, on black, from the optics provider (oracle.ts). Floors
//     within 12 layers, caps within 4, on the fewest black layers that keep the wall from showing through any
//     planned cap by more than 4 dE00 (or kUnder black layers, with a warning when that is too few).
//   - walls: every rib layer is two 0.42 mm beads, searched so the 45-degree view lands nearest the tilt target
//     (walls.ts). Same tilt: one filament across the rib per layer; split tilt: left and right beads planned for
//     the left and right images.
//   - the tilt image's lightness is squeezed into what the walls reach, never stretched (tiltFit "none" turns it off), by default
//     the reach of the most common cap of the top-image-only plan; tiltRangeFrom "ends" takes one range after the
//     caps are chosen, from the caps over the tilt image's darkest and lightest cells (endsRange).
//   - caps: "front" (default) keeps the top colour unless the cap would be lighter than capMaxL over a darker
//     tilt colour, then takes the least blend that is not, and any blend toward the tilt colour within capFreeDe;
//     "tilt" picks each cap for both views by period; "top" plans caps for the top image only.
import { de2000, labToLin, labV, toHex, toLin, type Vec3 } from "./color";
import { GEOMETRY, parts, periodView, type PlanGeometry } from "./geometry";
import { opticsInfo, type Oracle, type OracleRequest, type OracleResponse, type OracleStack } from "./oracle";
import { npMean, npMedian, npPercentile, pyRepr, pyRound, roundHalfEven } from "./pyfloat";
import { checkSpools, EXAMPLE_SPOOLS, type SpoolSet } from "./spools";
import type { Prepared, Targets } from "./targets";
import { frontStripTooNarrow } from "./plate";
import { face, Optics, patternCost, planWall, reach } from "./walls";

export const BEHINDS = [0.0, 0.2, 0.4] as const;
export const ANGLES = [30, 45, 60] as const;
/** Bead pairs with one filament across the rib (same tilt). */
export const SOLID = [0, 6, 12, 18, 24] as const;
/** --caps front|tilt: cap = top colour blended this far toward the tilt colour. */
export const CAP_BLENDS = [0, 0.25, 0.5, 0.75, 1] as const;
/** Characters the front-strip font can draw (build_image_plate.FONT digits). */
export const LABELS = ["1", "2", "3", "4"] as const;
/** tiltRangeFrom "ends": the darkest / lightest cells by fit position. */
export const TILT_END = 0.02;

export type CapMode = "front" | "tilt" | "top";

export type PlanOptions = {
  /** Mark printed in the front strip (one of 1 2 3 4). Default "1". */
  label?: string;
  /** Reflectance seen through a rib behind its far face (0 = black). Default 0.2. */
  behind?: number;
  tiltFit?: "lightness" | "none";
  caps?: CapMode;
  /** --caps front: no cap lighter than this L* over a tilt colour more than 10 L* darker. Default 60. */
  capMaxL?: number;
  /** --caps front: blend toward the tilt colour while the cap costs at most this many dE00 more. Default 3. */
  capFreeDe?: number;
  /** --caps tilt: weight of the 45-degree error against the straight-down error. Default 1. */
  capTiltWeight?: number;
  /** --caps tilt: judge caps against the tilt image (default) or the fitted wall target. */
  capAim?: "image" | "fitted";
  /** Black layers under the caps (default: the fewest that hide the wall). */
  kUnder?: number;
  /** Fit the tilt image into this L* range instead of what the geometry reaches. */
  tiltRange?: [number, number];
  /**
   * Whose reach the tilt image is fitted into (--tilt-range-from). "common" (default): the most common cap of the
   * top-image-only plan, before the caps are re-chosen. "ends": after the caps are chosen, one range for the whole
   * image from the caps over its darkest and lightest cells (endsRange). Not with tiltRange or tiltFit "none".
   */
  tiltRangeFrom?: "common" | "ends";
  /** Most layers in a cap. Default 4. */
  capLayers?: number;
  /** Plate name, used in the title ("OpticalShift image plate NAME"). */
  name?: string;
  /** Recorded in the plan as `sources` (the Python records file names and sha256). */
  sources?: Record<string, { name: string; sha256: string }>;
  /** Called with progress messages (the Python prints them). */
  onProgress?: (message: string) => void;
};

export type Panel = {
  label: string;
  core: null;
  name: "split tilt" | "same tilt";
  rib_w: number;
  reach_lightness_45: [number, number];
  cap: number[][];
  floor: number[][];
  wall: number[][][][];
  fitted_tilt_targets: { left: string[][]; right: string[][] };
};

export type Stats = { mean: number; p50: number; p95: number };

/** The plan, field for field as make_image_plate.py writes NAME.plan.json. */
export type PlanJson = {
  title: string;
  evidence: "[sim]";
  optics: Record<string, unknown>;
  spools: SpoolSet;
  geometry: PlanGeometry;
  behind: number;
  tilt_fit: "lightness" | "none";
  caps: Record<string, unknown>;
  cap_through_black_dE00: Record<string, number>;
  panels: [Panel];
  stacks: number[][];
  lin: number[][];
  targets: Targets;
  sources: Record<string, { name: string; sha256: string }>;
  sim: Record<string, unknown>;
  tilt_range?: [number, number];
  tilt_range_from?: "ends";
};

/** What the tilt preview needs from the optics reply (the Python passes the whole reply). */
export type PlanView = { black_inf: number[]; PL: Vec3[]; PR: Vec3[]; solid: Vec3[] };

export type PlanResult = {
  plan: PlanJson;
  view: PlanView;
  warnings: string[];
  distinctWalls: number;
  /** The wall search's cost of any pattern at cell (r, p) under its chosen cap (for tests and diagnostics). */
  wallCost: (r: number, p: number, pattern: number[][]) => number;
  /** The rounded left and right Lab targets the wall search aimed cell (r, p) at. */
  wallTargets: (r: number, p: number) => [number[], number[]];
};

export class PlanError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "PlanError";
  }
}

/** Labs per cell, and the image's 1st and 99th percentile L*. */
function tiltLabs(grid: string[][]): { labs: Vec3[][]; a: number; b: number } {
  const labs = grid.map((row) => row.map((h) => labV(toLin(h))));
  const ls = Float64Array.from(labs.flatMap((row) => row.map((l) => l[0]))).sort();
  const a = ls[Math.trunc(0.01 * ls.length)];
  const b = ls[Math.min(ls.length - 1, Math.trunc(0.99 * ls.length))];
  return { labs, a, b };
}

/** L* position 0..1 between a and b. */
const position = (l: number, a: number, b: number): number => Math.min(1, Math.max(0, (l - a) / Math.max(b - a, 1e-6)));

/** Each cell's L* position 0..1 between the image's 1st and 99th percentile L*. */
export function tiltPosition(grid: string[][]): number[][] {
  const { labs, a, b } = tiltLabs(grid);
  return labs.map((row) => row.map((l) => position(l[0], a, b)));
}

/**
 * Target Labs per cell (make_image_plate.fit_tilt). "lightness" squeezes the image's 1st-99th percentile L* into
 * [lo + 1, hi - 1]. An image whose range is already narrower than that is never stretched: it keeps its own contrast
 * and moves only as far as it must, so a white tilt image is aimed at the lightest wall and a black one at the darkest.
 * A range under 2 L* wide has no room for the margin of 1 at each end: the margins meet in its middle instead of
 * crossing, which would turn light and dark round.
 */
export function fitTilt(grid: string[][], lo: number, hi: number, mode: "lightness" | "none"): Vec3[][] {
  const { labs, a, b } = tiltLabs(grid);
  if (mode === "none") return labs;
  const edge = Math.min(1, Math.max(hi - lo, 0) / 2);
  const move = Math.max(lo + edge - a, Math.min(hi - edge - b, 0));
  const fit =
    b - a >= hi - lo - 2 * edge
      ? (l: number) => lo + edge + position(l, a, b) * (hi - lo - 2 * edge)
      : (l: number) => Math.min(hi - edge, Math.max(lo + edge, l + move));
  return labs.map((row) => row.map((l) => [fit(l[0]), l[1], l[2]] as Vec3));
}

/**
 * tiltRangeFrom "ends" (make_image_plate.ends_range): one (lo, hi) for the whole tilt image, from the caps chosen
 * over it. lo is the median darkest-reachable L* of the caps over the darkest cells (fit position <= TILT_END in
 * any of `positions`, one grid per tilt image), hi the median lightest-reachable L* of those over the lightest
 * (>= 1 - TILT_END). The most common chosen cap's reach if an end has no cells or the range is too narrow.
 */
export function endsRange(positions: number[][][], picked: number[][], reachOf: (ci: number) => [number, number]): [number, number] {
  const dark: number[] = [];
  const light: number[] = [];
  for (const t of positions) {
    for (let r = 0; r < picked.length; r += 1) {
      for (let p = 0; p < picked[r].length; p += 1) {
        if (t[r][p] <= TILT_END) dark.push(reachOf(picked[r][p])[0]);
        if (t[r][p] >= 1 - TILT_END) light.push(reachOf(picked[r][p])[1]);
      }
    }
  }
  if (dark.length && light.length) {
    const lo = npMedian(dark), hi = npMedian(light);
    if (hi - lo > 2) return [lo, hi];
  }
  const counts = new Map<number, number>();
  for (const row of picked) for (const i of row) counts.set(i, (counts.get(i) ?? 0) + 1);
  let common = -1, commonN = -1;
  for (const [i, n] of counts) if (n > commonN) [common, commonN] = [i, n];
  return reachOf(common);
}

function bestCap(
  capLins: Vec3[],
  floorPart: Vec3,
  wantTop: Vec3,
  tiltImgs: Vec3[],
  capShareTop: number,
  shares45: [number, number],
  weight: number
): number {
  const [pc, pf] = shares45;
  const want = labV(wantTop);
  const score = (cap: Vec3) => {
    const top = de2000(labV([0, 1, 2].map((k) => capShareTop * cap[k] + floorPart[k])), want);
    let tilt = 0;
    for (const img of tiltImgs) {
      tilt += de2000(labV([0, 1, 2].map((k) => (pc * cap[k] + pf * img[k]) / (pc + pf))), labV(img));
    }
    return top + (weight * tilt) / tiltImgs.length;
  };
  let best = 0;
  let bestS = Infinity;
  capLins.forEach((c, i) => {
    const s = score(c);
    if (s < bestS) {
      bestS = s;
      best = i;
    }
  });
  return best;
}

function frontCap(capLins: Vec3[], wantCap: Vec3, tiltImgs: Vec3[], maxL: number, free: number): number {
  const caps = capLins.map((c) => labV(c));
  let logoLin: Vec3 = [0, 0, 0];
  for (const t of tiltImgs) logoLin = [logoLin[0] + t[0], logoLin[1] + t[1], logoLin[2] + t[2]];
  logoLin = [logoLin[0] / tiltImgs.length, logoLin[1] / tiltImgs.length, logoLin[2] / tiltImgs.length];
  const want = labV(wantCap);
  const logo = labV(logoLin);
  let ok = caps.map((c, i) => (c[0] <= Math.max(maxL, logo[0] + 10) ? i : -1)).filter((i) => i >= 0);
  if (!ok.length) ok = [caps.length - 1];
  const top = caps.map((c) => de2000(c, want));
  const near = ok.filter((i) => top[i] <= top[ok[0]] + free);
  let best = near[0];
  let bestD = Infinity;
  for (const i of near) {
    const d = de2000(caps[i], logo);
    if (d < bestD) {
      bestD = d;
      best = i;
    }
  }
  return best;
}

function stats(values: ArrayLike<number>): Stats {
  const v = Float64Array.from(values).sort();
  return {
    mean: pyRound(npMean(v), 2),
    p50: pyRound(v[Math.floor(v.length / 2)], 2),
    p95: pyRound(v[Math.trunc(v.length * 0.95)], 2)
  };
}

const sum3 = (vs: readonly ArrayLike<number>[]): Vec3 => {
  let s: Vec3 = [0, 0, 0];
  for (const v of vs) s = [s[0] + v[0], s[1] + v[1], s[2] + v[2]];
  return s;
};

const sortedUnique = (xs: Iterable<string>) => [...new Set(xs)].sort();

/** Plan an image plate from prepared targets and an oracle (make_image_plate.main up to the plan and its sim). */
export function planFromTargets(prep: Prepared, oracleFn: Oracle, spoolsIn: unknown = EXAMPLE_SPOOLS, options: PlanOptions = {}): PlanResult {
  const spools = checkSpools(spoolsIn);
  const warnings: string[] = [];
  const progress = options.onProgress ?? (() => undefined);
  const label = options.label ?? "1";
  if (!LABELS.includes(label as (typeof LABELS)[number])) throw new PlanError(`label must be one of ${LABELS.join(" ")}, not ${JSON.stringify(label)}`);
  const behind = options.behind ?? 0.2;
  const tiltFitMode = options.tiltFit ?? "lightness";
  const capMode: CapMode = options.caps ?? "front";
  const capMaxL = options.capMaxL ?? 60;
  const capFreeDe = options.capFreeDe ?? 3;
  if (!(capFreeDe >= 0)) throw new PlanError(`capFreeDe must be 0 or more, not ${capFreeDe}`);
  const capTiltWeight = options.capTiltWeight ?? 1;
  const capAim = options.capAim ?? "image";
  const tiltRangeFrom = options.tiltRangeFrom ?? "common";
  if (tiltRangeFrom !== "common" && (options.tiltRange || tiltFitMode === "none")) {
    throw new PlanError(`tiltRangeFrom "${tiltRangeFrom}" needs the reach fit: not with tiltRange or tiltFit "none"`);
  }

  const pg = prep.geometry;
  const g: PlanGeometry = {
    ...GEOMETRY,
    n_ribs: pg.n_ribs,
    n_rows: pg.n_rows,
    floor_cells: pg.floor_cells,
    row_mm: pg.row_mm,
    pitch: pg.pitch,
    rib_layers: pg.rib_layers,
    sides: pg.sides
  };
  if (!(Math.abs(pg.rib - 2 * g.bead) < 1e-9 && pg.layer === g.layer)) throw new PlanError("targets were prepared for another rib");
  if (pg.floor_layers !== g.floor_layers) throw new PlanError("targets were prepared for another floor");
  g.cap_layers = options.capLayers ?? GEOMETRY.cap_layers;
  const minWidth = frontStripTooNarrow(g.n_ribs, g.pitch, label);
  if (minWidth !== null) {
    throw new PlanError(
      `${g.n_ribs * g.pitch} mm is too narrow for the front-strip marks (the label would overlap the UP arrow): ` +
        `make the plate at least ${minWidth} mm wide`
    );
  }
  const T = prep.targets;
  const split = g.sides === 2;
  const ribW = 2 * g.bead;
  const allowed: readonly number[] | null = split ? null : SOLID;

  const behinds = [...new Set([...BEHINDS, behind])].sort((a, b) => a - b);
  const req1: OracleRequest = {
    floor_targets: sortedUnique(T.floor.flat()),
    cap_targets: sortedUnique(T.cap.flat()),
    cap_layers: g.cap_layers,
    floor_layers: g.floor_layers,
    bead_layers: g.bead_layers,
    behind: behinds
  };
  progress(`optics: ${req1.floor_targets!.length} floor and ${req1.cap_targets!.length} cap colours`);
  const first = oracleFn(req1);
  const oracle: OracleResponse = { ...first, cap: { ...first.cap }, cap_through_black_dE00: { ...first.cap_through_black_dE00 } };

  const blackUnder = () => {
    const through = oracle.cap_through_black_dE00;
    const ok = Object.entries(through).filter(([, v]) => v <= 4).map(([k]) => Number(k));
    if (options.kUnder !== undefined) {
      g.k_under = options.kUnder;
      if (!ok.includes(options.kUnder)) {
        const v = through[String(options.kUnder)];
        const msg =
          `kUnder ${options.kUnder} lets the walls show through the caps by up to ` +
          `${v === undefined ? "?" : pyRepr(v)} dE00 (limit 4)`;
        if (!warnings.includes(msg)) warnings.push(msg);
      }
    } else if (!ok.length) {
      // no checked count hides the walls: take the most black checked and say so (the plan still builds)
      g.k_under = Math.max(...Object.keys(through).map(Number));
      const msg =
        `walls show through the caps by up to ${pyRepr(through[String(g.k_under)])} dE00 with ${g.k_under} black layers ` +
        "under them (limit 4) [sim]: a more opaque black (a lower TD) hides them";
      if (!warnings.includes(msg)) warnings.push(msg);
    } else {
      g.k_under = Math.min(...ok);
    }
    const G = g.pitch - ribW;
    const band = roundHalfEven(Math.min(g.rib_layers * g.layer, G) / g.layer);
    if (band - g.cap_layers - g.k_under < 1) {
      throw new PlanError(`no wall shows at 45 degrees: ${band} face layers seen, ${g.cap_layers} cap + ${g.k_under} black on top`);
    }
    progress(`black under the caps: ${g.k_under} layers`);
  };
  blackUnder();

  const stacks: number[][] = [];
  const lins: number[][] = [];
  const index = new Map<string, number>();
  const intern = (s: number[], lin: number[]) => {
    const key = s.join(",");
    let i = index.get(key);
    if (i === undefined) {
      i = stacks.length;
      index.set(key, i);
      stacks.push([...s]);
      lins.push(lin.map((v) => pyRound(v, 6)));
    }
    return i;
  };
  const capOf = (h: string): OracleStack => {
    const c = oracle.cap[h];
    if (!c) throw new PlanError(`the optics reply has no cap for ${h}`);
    return c;
  };
  const capIdx = T.cap.map((row) => row.map((h) => intern(capOf(h).stack, capOf(h).lin)));
  const floorIdx = T.floor.map((row) =>
    row.map((h) => {
      const f = oracle.floor[h];
      if (!f) throw new PlanError(`the optics reply has no floor for ${h}`);
      return intern(f.stack, f.lin);
    })
  );
  for (const row of floorIdx) for (const i of row) if (stacks[i].length > g.floor_layers) throw new PlanError("a floor stack is over budget");
  for (const row of capIdx) for (const i of row) if (stacks[i].length > g.cap_layers) throw new PlanError("a cap stack is over budget");

  const opt = new Optics(oracle, behind);
  const counts = new Map<number, number>();
  for (const row of capIdx) for (const i of row) counts.set(i, (counts.get(i) ?? 0) + 1);
  let common = -1;
  let commonN = -1;
  for (const [i, n] of counts) {
    if (n > commonN) {
      common = i;
      commonN = n;
    }
  }

  const fit = (): [number, number, { left: Vec3[][]; right: Vec3[][] }] => {
    const [lo, hi] = reach(g, ribW, opt, stacks[common], lins[common], allowed);
    const [flo, fhi] = options.tiltRange ?? [lo, hi];
    return [lo, hi, { left: fitTilt(T.tilt_left, flo, fhi, tiltFitMode), right: fitTilt(T.tilt_right, flo, fhi, tiltFitMode) }];
  };
  let [lo, hi, fitted] = fit();

  const fc = g.floor_cells;
  const fw = (g.pitch - ribW) / fc;
  const aim = (side: "left" | "right", r: number, p: number): Vec3 =>
    capAim === "fitted" ? labToLin(fitted[side][r][p]) : toLin(side === "left" ? T.tilt_left[r][p] : T.tilt_right[r][p]);

  const cands: [number, string][][][] = T.cap.map((row) => row.map((h) => [[0, h] as [number, string]]));
  if (capMode === "tilt" || capMode === "front") {
    for (let r = 0; r < g.n_rows; r += 1) {
      for (let p = 0; p < g.n_ribs; p += 1) {
        const top = toLin(T.cap[r][p]);
        const al = aim("left", r, p), ar = aim("right", r, p);
        const tilt = [(al[0] + ar[0]) / 2, (al[1] + ar[1]) / 2, (al[2] + ar[2]) / 2];
        for (const t of CAP_BLENDS) {
          if (t > 0) cands[r][p].push([t, toHex([0, 1, 2].map((k) => (1 - t) * top[k] + t * tilt[k]))]);
        }
      }
    }
    const have = new Set(Object.keys(oracle.cap));
    const fresh = sortedUnique(cands.flat(2).map(([, h]) => h)).filter((h) => !have.has(h));
    const more = oracleFn({
      floor_targets: [],
      cap_targets: fresh,
      cap_layers: g.cap_layers,
      floor_layers: g.floor_layers,
      bead_layers: g.bead_layers,
      behind: behinds
    });
    Object.assign(oracle.cap, more.cap);
    for (const k of Object.keys(oracle.cap_through_black_dE00)) {
      oracle.cap_through_black_dE00[k] = Math.max(oracle.cap_through_black_dE00[k], more.cap_through_black_dE00[k]);
    }
    const kBefore = g.k_under;
    blackUnder();
    if (g.k_under !== kBefore) [lo, hi, fitted] = fit();
    progress(`cap candidates: ${fresh.length} more cap colours planned`);
  }

  const topPeriod = (capLin: ArrayLike<number> | 0, r: number, p: number): Vec3 => {
    const cells = sum3(Array.from({ length: fc }, (_, c) => lins[floorIdx[r][p * fc + c]]));
    return [0, 1, 2].map((k) => ((capLin === 0 ? 0 : ribW * capLin[k]) + fw * cells[k]) / g.pitch) as Vec3;
  };
  const shares = parts(g.design_angle, ribW, g.rib_layers * g.layer, g.pitch - ribW).slice(0, 2) as [number, number];

  // choose(): pick each cell's cap, then plan its wall
  const picks: [number, number][][] = [];
  for (let r = 0; r < g.n_rows; r += 1) {
    const prow: [number, number][] = [];
    for (let p = 0; p < g.n_ribs; p += 1) {
      let k = 0;
      if (cands[r][p].length > 1) {
        const seen = cands[r][p].map(([, h]) => capOf(h).lin as Vec3);
        const tilts = [aim("left", r, p), aim("right", r, p)];
        if (capMode === "front") {
          k = frontCap(seen, toLin(T.cap[r][p]), tilts, capMaxL, capFreeDe);
        } else {
          const capT = toLin(T.cap[r][p]);
          const fl = sum3(Array.from({ length: fc }, (_, c) => toLin(T.floor[r][p * fc + c])));
          const want = [0, 1, 2].map((q) => (ribW * capT[q] + fw * fl[q]) / g.pitch) as Vec3;
          k = bestCap(seen, topPeriod(0, r, p), want, tilts, ribW / g.pitch, shares, capTiltWeight);
        }
      }
      const [t, h] = cands[r][p][k];
      prow.push([t, intern(capOf(h).stack, capOf(h).lin)]);
    }
    picks.push(prow);
  }
  if (tiltRangeFrom === "ends") {
    const reachOfCap = new Map<number, [number, number]>();
    const reachOf = (ci: number) => {
      let v = reachOfCap.get(ci);
      if (!v) reachOfCap.set(ci, (v = reach(g, ribW, opt, stacks[ci], lins[ci], allowed)));
      return v;
    };
    [lo, hi] = endsRange([tiltPosition(T.tilt_left), tiltPosition(T.tilt_right)], picks.map((row) => row.map(([, ci]) => ci)), reachOf);
    fitted = { left: fitTilt(T.tilt_left, lo, hi, tiltFitMode), right: fitTilt(T.tilt_right, lo, hi, tiltFitMode) };
    progress(`tilt range from ends: L* ${lo.toFixed(1)}-${hi.toFixed(1)}`);
  }
  const cache = new Map<string, [number[][], number]>();
  const walls: number[][][][] = [];
  const costs: number[] = [];
  const chosen = new Map<number, number>();
  for (let r = 0; r < g.n_rows; r += 1) {
    const wrow: number[][][] = [];
    for (let p = 0; p < g.n_ribs; p += 1) {
      const [t, ci] = picks[r][p];
      const tl = fitted.left[r][p], tr = fitted.right[r][p];
      const rtl = tl.map(roundHalfEven), rtr = tr.map(roundHalfEven);
      const key = [ci, ...rtl, ...rtr].join(",");
      let hit = cache.get(key);
      if (!hit) {
        hit = planWall(g, ribW, opt, stacks[ci], lins[ci], rtl, rtr, allowed);
        cache.set(key, hit);
      }
      capIdx[r][p] = ci;
      chosen.set(t, (chosen.get(t) ?? 0) + 1);
      wrow.push(hit[0]);
      costs.push(hit[1]);
    }
    walls.push(wrow);
    if (r % 10 === 9) progress(`walls: row ${r + 1}/${g.n_rows}, ${cache.size} distinct`);
  }

  // drop stacks no cell uses (cap candidates that lost), keeping first-use order
  const used = [...new Set([...capIdx.flat(), ...floorIdx.flat()])].sort((a, b) => a - b);
  const remap = new Map(used.map((old, i) => [old, i]));
  const keptStacks = used.map((i) => stacks[i]);
  const keptLins = used.map((i) => lins[i]);
  const capR = capIdx.map((row) => row.map((i) => remap.get(i)!));
  const floorR = floorIdx.map((row) => row.map((i) => remap.get(i)!));

  const panel: Panel = {
    label,
    core: null,
    name: split ? "split tilt" : "same tilt",
    rib_w: ribW,
    reach_lightness_45: [pyRound(lo, 1), pyRound(hi, 1)],
    cap: capR,
    floor: floorR,
    wall: walls,
    fitted_tilt_targets: {
      left: fitted.left.map((row) => row.map((v) => toHex(labToLin(v)))),
      right: fitted.right.map((row) => row.map((v) => toHex(labToLin(v))))
    }
  };
  const blendKey = (t: number) => (t === 0 ? "0.0" : String(t));
  const caps: Record<string, unknown> = { mode: capMode };
  if (capMode === "tilt") caps.tilt_weight = capTiltWeight;
  if (capMode === "front") {
    caps.max_l = capMaxL;
    caps.free_dE00 = capFreeDe;
  }
  caps.blends = capMode !== "top" ? [...CAP_BLENDS] : [0];
  caps.cells_by_blend = Object.fromEntries([...chosen.entries()].sort((a, b) => a[0] - b[0]).map(([t, n]) => [blendKey(t), n]));

  const plan: PlanJson = {
    title: `OpticalShift image plate ${options.name ?? "OpticalShift"}`,
    evidence: "[sim]",
    optics: opticsInfo(oracle),
    spools,
    geometry: g,
    behind,
    tilt_fit: tiltFitMode,
    caps,
    cap_through_black_dE00: oracle.cap_through_black_dE00,
    panels: [panel],
    stacks: keptStacks,
    lin: keptLins,
    targets: T,
    sources: options.sources ?? {},
    sim: {}
  };

  // ---- simulation ----
  const lin = (i: number) => keptLins[i];
  const topErr: number[] = [];
  for (let r = 0; r < g.n_rows; r += 1) {
    for (let c = 0; c < T.floor[0].length; c += 1) topErr.push(de2000(labV(lin(floorR[r][c])), labV(toLin(T.floor[r][c]))));
  }
  const topPer: number[] = [];
  for (let r = 0; r < g.n_rows; r += 1) {
    for (let p = 0; p < g.n_ribs; p += 1) {
      const capT = toLin(T.cap[r][p]);
      const fl = sum3(Array.from({ length: fc }, (_, c) => toLin(T.floor[r][p * fc + c])));
      const want = labV([0, 1, 2].map((q) => (ribW * capT[q] + fw * fl[q]) / g.pitch));
      const cells = sum3(Array.from({ length: fc }, (_, c) => lin(floorR[r][p * fc + c])));
      const capL = lin(capR[r][p]);
      const seen = [0, 1, 2].map((q) => (ribW * capL[q] + fw * cells[q]) / g.pitch);
      topPer.push(de2000(labV(seen), want));
    }
  }
  const capLs = T.cap.flatMap((row) => row.map((h) => labV(toLin(h))[0]));
  const p90 = npPercentile(capLs, 90);
  const bright = capLs.map((l) => l >= p90);
  const sim: Record<string, unknown> = {
    top_floor_cells_dE00: stats(topErr),
    top_period_dE00: stats(topPer),
    tilt_vs_fitted_target_dE00: {} as Record<string, Record<string, Stats>>,
    tilt_45_on_brightest_tenth_of_caps_dE00: {} as Record<string, Record<string, Stats>>,
    wall_search_cost_dE00_left_plus_right: stats(costs)
  };
  const viewG = { rib_w: ribW, rib_layers: g.rib_layers, layer: g.layer, pitch: g.pitch };
  for (const b of behinds) {
    const o = new Optics(oracle, b);
    for (const side of ["left", "right"] as const) {
      for (const angle of ANGLES) {
        const err: number[] = [];
        for (let r = 0; r < g.n_rows; r += 1) {
          for (let p = 0; p < g.n_ribs; p += 1) {
            const v = panelView(g, viewG, keptStacks, keptLins, panel, o, oracle.black_inf, angle, side, r, p);
            err.push(de2000(labV(v), fitted[side][r][p]));
          }
        }
        const key = pyRepr(b);
        const tv = sim.tilt_vs_fitted_target_dE00 as Record<string, Record<string, Stats>>;
        (tv[key] ??= {})[`${side} ${angle}`] = stats(err);
        if (angle === 45) {
          const bt = sim.tilt_45_on_brightest_tenth_of_caps_dE00 as Record<string, Record<string, Stats>>;
          (bt[key] ??= {})[side] = stats(err.filter((_, i) => bright[i]));
        }
      }
    }
  }
  plan.sim = sim;
  if (options.tiltRange) plan.tilt_range = options.tiltRange;
  if (tiltRangeFrom !== "common") plan.tilt_range_from = tiltRangeFrom;
  return {
    plan,
    view: { black_inf: oracle.black_inf, PL: opt.PL, PR: opt.PR, solid: opt.solid },
    warnings,
    distinctWalls: cache.size,
    wallTargets: (r, p) => [fitted.left[r][p].map(roundHalfEven), fitted.right[r][p].map(roundHalfEven)],
    wallCost: (r, p, pattern) => {
      const ci = capR[r][p];
      return patternCost(g, ribW, opt, keptStacks[ci], keptLins[ci], pattern, fitted.left[r][p].map(roundHalfEven), fitted.right[r][p].map(roundHalfEven));
    }
  };
}

/** One period of make_view_test.panel_views (angle > 0). */
function panelView(
  g: PlanGeometry,
  viewG: { rib_w: number; rib_layers: number; layer: number; pitch: number },
  stacks: number[][],
  lins: number[][],
  panel: Panel,
  opt: Optics,
  blackInf: number[],
  angle: number,
  side: "left" | "right",
  r: number,
  p: number
): Vec3 {
  const fc = g.floor_cells;
  const fw = (g.pitch - viewG.rib_w) / fc;
  const capI = panel.cap[r][p];
  const capLin = lins[capI];
  const f = face(g, opt, stacks[capI], panel.wall[r][p], side);
  let strip: number[][];
  if (side === "left") {
    strip = p > 0 ? Array.from({ length: fc }, (_, i) => lins[panel.floor[r][(p - 1) * fc + (fc - 1 - i)]]) : Array(fc).fill(blackInf);
  } else {
    strip = Array.from({ length: fc }, (_, c) => lins[panel.floor[r][p * fc + c]]);
  }
  return periodView(angle, viewG, capLin, f, strip, Array(fc).fill(fw));
}
