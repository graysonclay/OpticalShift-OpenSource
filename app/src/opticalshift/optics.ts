// Open optics for OpticalShift plates: filament layer colours from a hex colour and a TD value.
// The same model as research/colorshift/view/optics.py (MODEL "open-km-td-v3.1"), function for function.
//
// Every colour this predicts is [sim]. The formula is textbook optics; five general constants are set from photos of
// printed swatches. No spool is measured or looked up, and photos of real prints are the only evidence that counts.
//
// A filament is a uniform layer that absorbs and scatters light (Kubelka-Munk two-flux theory). With h its hex colour
// in linear sRGB, per channel, and TD its "transmission distance" in mm:
//   - a thick piece reflects R_inf = SHINE + (1 - SHINE) h, at most R_MAX: the hex colour plus the light any plastic
//     surface returns. It fixes K/S = (1 - R_inf)^2 / (2 R_inf);
//   - scattering per mm:  S = (SCATTER + WHITE_SCATTER * min(h) + HUE_SCATTER * h) * (TD_REF / TD)^TD_POWER.  White
//     pigment scatters far more than dyes do.
// A layer d mm thick then has the closed-form reflectance r and transmittance t:
//     a = 1 + K/S,  b = sqrt(a^2 - 1),  x = b S d,
//     r = sinh x / (a sinh x + b cosh x),  t = b / (a sinh x + b cosh x).
// TD acts as a thickness: K and S both grow by (TD_REF / TD)^TD_POWER, so a higher TD is always more see-through.
// Layers stack with the Stokes adding rule: a layer (r, t) on a backing R reflects r + t^2 R / (1 - r R).
// Stacks are bottom-to-top tool indices, seen from the top, so the last tool is nearest the eye.
// Not modelled: the air/plastic surface (gloss, internal reflection), light travelling sideways, bead shape.
import { de2000, lab, toLin, type Vec3 } from "./color";
import type { OracleRequest, OracleResponse, OracleStack, OracleWalls } from "./oracle";
import { pyRepr, pyRound } from "./pyfloat";
import { formatG } from "./spools";

export const MODEL = "open-km-td-v3.1";
export const LAYER = 0.08; // mm per printed layer
// General constants, fitted to photos of printed swatches (OPTICS.md). The same for every filament.
const SHINE = 0.04; // light the surface returns whatever is under it
const R_MAX = 0.985; // keeps K/S above 0 for pure white
const SCATTER = 0.21; // per mm at TD_REF, any filament
const WHITE_SCATTER = 8; // per mm at TD_REF, added for a white one
const HUE_SCATTER = 1.3; // per mm at TD_REF, added in the channels a filament reflects
const TD_REF = 10; // mm
const TD_POWER = 0.5;
/** Tool index of the black filament in a 5-slot set (slot 4). */
export const BLACK = 3;
const TIE = 1e-9; // dE00: candidates this close to the best are the same colour, and the earlier one is taken
const ROUNDING = 1e-9; // dE00 squared: more than the rounding error of leastDe2000

export type Filament = { name?: string; hex: string; td: number };

/** Absorption and scattering, per channel and per mm, of a filament with linear hex colour `h` and TD `td` mm. */
export function coefficients(h: ArrayLike<number>, td: number): { k: Vec3; s: Vec3 } {
  if (!(td > 0)) throw new Error(`TD must be positive, got ${td}`);
  const k: Vec3 = [0, 0, 0];
  const s: Vec3 = [0, 0, 0];
  const scale = (TD_REF / td) ** TD_POWER;
  const white = WHITE_SCATTER * Math.min(h[0], h[1], h[2]);
  for (let c = 0; c < 3; c += 1) {
    const rInf = Math.min(SHINE + (1 - SHINE) * h[c], R_MAX);
    s[c] = (SCATTER + white + HUE_SCATTER * h[c]) * scale;
    k[c] = (s[c] * (1 - rInf) ** 2) / (2 * rInf);
  }
  return { k, s };
}

/** Reflectance and transmittance (per channel) of a Kubelka-Munk layer d mm thick. */
export function kmLayer(k: ArrayLike<number>, s: ArrayLike<number>, d: number): { r: Vec3; t: Vec3 } {
  const r: Vec3 = [0, 0, 0];
  const t: Vec3 = [0, 0, 0];
  for (let c = 0; c < 3; c += 1) {
    const a = 1 + k[c] / s[c];
    const b = Math.sqrt(a * a - 1);
    const x = b * s[c] * d;
    // the closed form divided through by cosh x, so a thick or very absorbing layer does not overflow
    const u = Math.tanh(x);
    const sech = (2 * Math.exp(-x)) / (1 + Math.exp(-2 * x));
    const den = a * u + b;
    r[c] = u / den;
    t[c] = (b * sech) / den;
  }
  return { r, t };
}

/** Per-layer r and t of each filament. */
export class Model {
  readonly r: Vec3[] = [];
  readonly t: Vec3[] = [];

  constructor(
    readonly filaments: readonly Filament[],
    readonly layer = LAYER
  ) {
    for (const f of filaments) {
      const { k, s } = coefficients(toLin(f.hex), Number(f.td));
      const { r, t } = kmLayer(k, s, layer);
      this.r.push(r);
      this.t.push(t);
    }
  }

  /** Linear colour of a bottom-to-top stack of tool indices on a backing reflectance. */
  predict(stack: ArrayLike<number>, backing: ArrayLike<number>): Vec3 {
    const R: Vec3 = [backing[0], backing[1], backing[2]];
    for (let i = 0; i < stack.length; i += 1) {
      const r = this.r[stack[i]];
      const t = this.t[stack[i]];
      for (let c = 0; c < 3; c += 1) R[c] = r[c] + (t[c] * t[c] * R[c]) / (1 - r[c] * R[c]);
    }
    return R;
  }
}

// ---- stack search ----
/** Every sequence of 1..maxLayers tools, shortest first (used for caps: 5 tools x 4 layers is 780 stacks). */
export function allStacks(nTools: number, maxLayers: number): number[][] {
  const out: number[][] = [];
  for (let n = 1; n <= maxLayers; n += 1) {
    const s = new Array<number>(n).fill(0);
    for (;;) {
      out.push([...s]);
      let i = n - 1;
      while (i >= 0 && s[i] === nTools - 1) {
        s[i] = 0;
        i -= 1;
      }
      if (i < 0) break;
      s[i] += 1;
    }
  }
  return out;
}

function product(n: number, repeat: number): number[][] {
  let out: number[][] = [[]];
  for (let i = 0; i < repeat; i += 1) out = out.flatMap((p) => Array.from({ length: n }, (_, t) => [...p, t]));
  return out;
}

function combinations(n: number, k: number): number[][] {
  // k-subsets of 1..n in lexicographic order (itertools.combinations(range(1, n + 1), k))
  const out: number[][] = [];
  const pick = (start: number, cur: number[]) => {
    if (cur.length === k) {
      out.push([...cur]);
      return;
    }
    for (let v = start; v <= n; v += 1) {
      cur.push(v);
      pick(v + 1, cur);
      cur.pop();
    }
  };
  pick(1, []);
  return out;
}

/** Stacks of up to maxRuns runs of one tool each, 1..maxLayers layers in all (used for floors). */
export function runStacks(nTools: number, maxLayers: number, maxRuns = 3): number[][] {
  const out: number[][] = [];
  for (let k = 1; k <= maxRuns; k += 1) {
    const cuts = combinations(maxLayers, k);
    for (const tools of product(nTools, k)) {
      if (tools.some((t, i) => i > 0 && t === tools[i - 1])) continue;
      for (const cut of cuts) {
        const stack: number[] = [];
        for (let i = 0; i < k; i += 1) {
          const n = i === 0 ? cut[0] : cut[i] - cut[i - 1];
          for (let j = 0; j < n; j += 1) stack.push(tools[i]);
        }
        out.push(stack);
      }
    }
  }
  return out;
}

/** Candidates for a stack that lies on opaque black: black layers at its bottom change nothing, so every stack
 *  that starts with black goes, except black alone. One stack per colour keeps the choice the same everywhere. */
export function onBlack(stacks: readonly number[][], black: number): number[][] {
  return stacks.filter((s) => s[0] !== black || s.length === 1);
}

const P25_7 = 25 ** 7;
const BLUE_X = 0.0871557427; // the direction of hue 275
const BLUE_Y = -0.9961946981;

/**
 * A bound dE00 is never below, squared: far cheaper than dE00, because it needs no hue angle. The lightness and chroma
 * parts are dE00's own. The hue part takes the most its divisor can be (T is at most 1.93). The rotation term takes
 * away at most r (C^2 + H^2), with r = RC / 2 * the most its sine can be at the mean hue: next to nothing outside the
 * blues. (The sine is sin(60 exp(-((hue - 275) / 25)^2)); the steps are 35, 50 and 75 degrees from hue 275, rounded up.)
 * `C` and `tC` are the chromas of the two colours. Stops at the lightness part when that alone is above `limit`.
 */
function leastDe2000(L: number, a: number, b: number, C: number, tL: number, ta: number, tb: number, tC: number, limit = Infinity): number {
  const mid = (L + tL) / 2 - 50;
  const mid2 = mid * mid;
  const light = (tL - L) / (1 + (0.015 * mid2) / Math.sqrt(20 + mid2));
  const light2 = light * light;
  if (light2 > limit) return light2;
  const cm = (C + tC) / 2;
  const cm3 = cm * cm * cm;
  const c7 = cm3 * cm3 * cm;
  const g = 1.5 - 0.5 * Math.sqrt(c7 / (c7 + P25_7));
  const c1 = Math.sqrt(g * a * (g * a) + b * b);
  const c2 = Math.sqrt(g * ta * (g * ta) + tb * tb);
  const dc2 = (c2 - c1) * (c2 - c1);
  const da = g * (ta - a);
  const db = tb - b;
  const dh2 = Math.max(da * da + db * db - dc2, 0);
  const mean = (c1 + c2) / 2;
  const m3 = mean * mean * mean;
  const m7 = m3 * m3 * mean;
  const x = g * (a * c2 + ta * c1); // (x, y) points along the mean hue
  const y = b * c2 + tb * c1;
  const size = Math.sqrt(x * x + y * y);
  const blue = x * BLUE_X + y * BLUE_Y;
  let turn = 0.8661;
  if (size > 1e-3 * c1 * c2) {
    // opposite hues have no clear mean
    if (blue < size * 0.25881) turn = 0.0002;
    else if (blue < size * 0.64278) turn = 0.0193;
    else if (blue < size * 0.81915) turn = 0.1475;
  }
  const r = turn * Math.sqrt(m7 / (m7 + P25_7));
  const sc = 1 + 0.045 * mean;
  const sh = 1 + 0.015 * 1.93 * mean;
  return light2 + (1 - r) * (dc2 / (sc * sc) + dh2 / (sh * sh));
}

/**
 * For each target hex: the stack whose prediction is nearest in dE00, over every candidate. Candidates within TIE of
 * the best resolve to the earlier stack.
 *
 * A candidate whose leastDe2000 is already above the best dE00 so far cannot win, so it is skipped before the full
 * formula runs, and one too far off in lightness before that (S_L is below 1.76): the result is the same as scoring
 * them all.
 */
export function nearest(model: Model, stacks: readonly number[][], backing: ArrayLike<number>, targets: readonly string[]): Map<string, { stack: number[]; lin: Vec3 }> {
  const n = stacks.length;
  const lins: Vec3[] = stacks.map((s) => model.predict(s, backing));
  const all = lins.map((v) => lab(v[0], v[1], v[2]));
  const order = all.map((_, i) => i).sort((i, j) => all[i][0] - all[j][0]);
  const labs = order.map((i) => all[i]);
  const [Ls, as, bs] = [0, 1, 2].map((c) => Float64Array.from(labs, (v) => v[c]));
  const Cs = Float64Array.from(labs, (v) => Math.sqrt(v[1] * v[1] + v[2] * v[2]));
  const out = new Map<string, { stack: number[]; lin: Vec3 }>();
  for (const h of targets) {
    const tl = toLin(h);
    const t = lab(tl[0], tl[1], tl[2]);
    const tC = Math.sqrt(t[1] * t[1] + t[2] * t[2]);
    let mid = 0; // the first candidate at least as light as the target
    for (let end = n; mid < end; ) {
      const m = (mid + end) >> 1;
      if (Ls[m] < t[0]) mid = m + 1;
      else end = m;
    }
    let first = 0; // near enough to rule most of the others out
    let firstDist = Infinity;
    const look = (i: number) => {
      const dL = t[0] - Ls[i];
      if (dL * dL >= firstDist) return false;
      const da = t[1] - as[i];
      const db = t[2] - bs[i];
      const d = dL * dL + da * da + db * db;
      if (d < firstDist) {
        firstDist = d;
        first = i;
      }
      return true;
    };
    for (let i = mid; i < n && look(i); i += 1);
    for (let i = mid - 1; i >= 0 && look(i); i -= 1);

    let least = de2000(labs[first], t);
    let limit = (least + TIE) ** 2 + ROUNDING;
    const scored: [number, number][] = [];
    const score = (i: number) => {
      if (Math.abs(t[0] - Ls[i]) > 1.76 * (least + TIE)) return false;
      if (leastDe2000(Ls[i], as[i], bs[i], Cs[i], t[0], t[1], t[2], tC, limit) > limit) return true;
      const de = de2000(labs[i], t);
      scored.push([order[i], de]);
      if (de < least) {
        least = de;
        limit = (least + TIE) ** 2 + ROUNDING;
      }
      return true;
    };
    for (let i = mid; i < n && score(i); i += 1);
    for (let i = mid - 1; i >= 0 && score(i); i -= 1);
    let best = n;
    for (const [i, de] of scored) if (de <= least + TIE && i < best) best = i;
    out.set(h, { stack: [...stacks[best]], lin: lins[best] });
  }
  return out;
}

// ---- the oracle ----
const lin6 = (v: ArrayLike<number>): number[] => [pyRound(v[0], 6), pyRound(v[1], 6), pyRound(v[2], 6)];
const repeat = (tool: number, n: number): number[] => new Array<number>(n).fill(tool);

/** Candidate stacks depend only on the tool count and the layer budget, so they are built once. */
const stackCache = new Map<string, number[][]>();
function candidates(kind: "floor" | "cap", nTools: number, layers: number, black: number): number[][] {
  const key = `${kind}|${nTools}|${layers}|${black}`;
  let s = stackCache.get(key);
  if (!s) {
    s = onBlack(kind === "floor" ? runStacks(nTools, layers) : allStacks(nTools, layers), black);
    stackCache.set(key, s);
  }
  return s;
}

/** Answer a planner's oracle request with the open model (optics.oracle in the Python). */
export function oracle(request: OracleRequest, filaments: readonly Filament[], model: Model = new Model(filaments)): OracleResponse {
  const nTools = filaments.length;
  const black = request.black_tool ?? BLACK;
  const blackInf = model.predict(repeat(black, 40), [0, 0, 0]);
  const seenOnBlack = (s: readonly number[]) => model.predict(s, blackInf);
  const pick = (stacks: number[][], targets: readonly string[] | undefined) => {
    const res: Record<string, OracleStack> = {};
    for (const [h, v] of nearest(model, stacks, blackInf, targets ?? [])) res[h] = { stack: v.stack, lin: lin6(v.lin) };
    return res;
  };
  const floor = pick(candidates("floor", nTools, request.floor_layers || 12, black), request.floor_targets);
  const cap = pick(candidates("cap", nTools, request.cap_layers, black), request.cap_targets);

  // How much of the wall shows through k black layers under a cap: the worst dE00 of a cap on k black layers
  // over a 30-layer wall of each filament, against the same cap on opaque black, over the planned caps.
  const through: Record<string, number> = {};
  const capStacks = [...new Set(Object.values(cap).map((c) => c.stack.join(",")))].map((s) => s.split(",").map(Number));
  const labOf = (v: Vec3) => lab(v[0], v[1], v[2]);
  const refs = capStacks.map((s) => labOf(seenOnBlack(s)));
  for (let k = 1; k <= 5; k += 1) {
    let worst = 0;
    capStacks.forEach((s, i) => {
      for (let t = 0; t < nTools; t += 1) {
        const v = labOf(seenOnBlack([...repeat(t, 30), ...repeat(black, k), ...s]));
        worst = Math.max(worst, de2000(v, refs[i]));
      }
    });
    through[String(k)] = pyRound(worst, 3);
  }

  // Wall layers seen side-on: a rib layer is a row of beads, far bead at the backing end and the near bead at
  // the eye: [far x n, core x n, near x n] on a grey `behind`. Cores: none (-1), black, and the last tool
  // (white in a 5-slot set).
  const n = request.bead_layers;
  const walls: Record<string, OracleWalls> = {};
  for (const behind of request.behind) {
    const p = (tools: readonly number[]) => lin6(model.predict(tools, [behind, behind, behind]));
    const pair: Record<string, number[]> = {};
    for (const core of [-1, black, nTools - 1]) {
      for (let far = 0; far < nTools; far += 1) {
        for (let near = 0; near < nTools; near += 1) {
          pair[`${near}|${core}|${far}`] = p([...repeat(far, n), ...(core >= 0 ? repeat(core, n) : []), ...repeat(near, n)]);
        }
      }
    }
    const solid: Record<string, number[]> = {};
    for (const beads of [1, 2, 3]) for (let t = 0; t < nTools; t += 1) solid[`${t}x${beads}`] = p(repeat(t, n * beads));
    walls[pyRepr(behind)] = { pair, solid };
  }

  const pureTop: Record<string, number[]> = {};
  if (request.rib_layers) for (let t = 0; t < nTools; t += 1) pureTop[String(t)] = lin6(seenOnBlack(repeat(t, request.rib_layers)));
  // Any tool sequences (bottom first), seen from the top on black: e.g. a rib's whole column.
  const sequencesLin = (request.sequences ?? []).map((s) => lin6(seenOnBlack(s)));

  return {
    evidence: "[sim]",
    pure_top: pureTop,
    sequences_lin: sequencesLin,
    optics: {
      model: MODEL,
      layer_mm: LAYER,
      viewing: "top",
      tools: filaments.map((f, i) => `${f.name ?? i} ${f.hex} TD ${formatG(Number(f.td))}`)
    },
    black_inf: lin6(blackInf),
    bead_layers: n,
    cap_layers: request.cap_layers,
    cap_through_black_dE00: through,
    floor,
    cap,
    walls
  };
}
