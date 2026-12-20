// Python/numpy float semantics the planner depends on, so the TypeScript port makes the same choices as the
// Python planner (research/colorshift/view/make_image_plate.py). JavaScript differs from Python in:
//   - round(): Python and numpy round half to even; Math.round rounds half up.
//   - round(x, n) / f"{x:.nf}": Python rounds the exact binary value, ties to even; toFixed() ties up.
//   - %: Python's result takes the divisor's sign; JavaScript's takes the dividend's.
//   - //: Python floor-divides floats exactly (via fmod); Math.floor(a / b) can be off by one.
//   - str(float): Python writes "80.0" and "1e-07"; JavaScript writes "80" and "1e-7".
//   - np.mean() of a 1-D array sums pairwise; a plain loop sums left to right.

/** Python round(x) / np.round(x): nearest integer, ties to even. */
export function roundHalfEven(x: number): number {
  const r = Math.round(x);
  if (r - x === 0.5 && r % 2 !== 0) return r - 1;
  return r;
}

/** The exact decimal digits of x rounded to nd places, ties to even (what Python's round and format do). */
export function pyFixed(x: number, nd: number): string {
  if (!Number.isFinite(x)) return String(x);
  if (Math.abs(x) >= 1e21) return String(x);
  const fixed = x.toFixed(nd);
  // only an exact tie (x * 10^nd ending in exactly .5) can round differently; anything far from .5 cannot be one
  const scaled = Math.abs(x) * 10 ** nd;
  if (Math.abs(scaled - Math.floor(scaled) - 0.5) > 1e-9 * Math.max(1, scaled) || !Number.isFinite(scaled)) return fixed;
  // toFixed rounds the exact value, ties away from zero; only an exact tie can differ from Python.
  const extra = Math.min(100, nd + 40);
  const exact = x.toFixed(extra);
  const dot = exact.indexOf(".");
  const tail = exact.slice(dot + 1 + nd);
  if (!/^50*$/.test(tail)) return fixed;
  // an exact tie: keep the even last digit, i.e. truncate when the truncated value's last digit is even
  const truncated = exact.slice(0, nd === 0 ? dot : dot + 1 + nd);
  const lastDigit = Number(truncated.replace(/[^0-9]/g, "").slice(-1));
  return lastDigit % 2 === 0 ? truncated : fixed;
}

/** Python round(x, nd) for a float. */
export function pyRound(x: number, nd: number): number {
  return Number(pyFixed(x, nd));
}

/** Python float % (sign of the divisor). */
export function pyMod(a: number, b: number): number {
  const m = a % b;
  return m !== 0 && (m < 0) !== (b < 0) ? m + b : m;
}

/** Python float // (CPython float_floor_div). */
export function pyFloorDiv(vx: number, wx: number): number {
  let mod = vx % wx;
  let div = (vx - mod) / wx;
  if (mod) {
    if ((wx < 0) !== (mod < 0)) {
      mod += wx;
      div -= 1;
    }
  }
  let floordiv: number;
  if (div) {
    floordiv = Math.floor(div);
    if (div - floordiv > 0.5) floordiv += 1;
  } else {
    floordiv = 0 * (vx / wx);
  }
  return floordiv;
}

/** Python repr(float) / str(float). */
export function pyRepr(x: number): string {
  if (Number.isNaN(x)) return "nan";
  if (x === Infinity) return "inf";
  if (x === -Infinity) return "-inf";
  if (Number.isInteger(x) && Math.abs(x) < 1e16) return (Object.is(x, -0) ? "-" : "") + Math.abs(x).toFixed(1);
  const s = String(x);
  const m = /^(-?[0-9.]+)e([+-])([0-9]+)$/.exec(s);
  if (m) return `${m[1]}e${m[2]}${m[3].padStart(2, "0")}`;
  return s;
}

/** numpy's pairwise sum of a contiguous float64 vector (np.add.reduce, as np.mean and np.sum use it). */
export function npPairwiseSum(a: ArrayLike<number>, start = 0, n = a.length): number {
  if (n < 8) {
    let res = 0;
    for (let i = 0; i < n; i += 1) res += a[start + i];
    return res;
  }
  if (n <= 128) {
    const r = [a[start], a[start + 1], a[start + 2], a[start + 3], a[start + 4], a[start + 5], a[start + 6], a[start + 7]];
    let i = 8;
    for (; i < n - (n % 8); i += 8) {
      r[0] += a[start + i];
      r[1] += a[start + i + 1];
      r[2] += a[start + i + 2];
      r[3] += a[start + i + 3];
      r[4] += a[start + i + 4];
      r[5] += a[start + i + 5];
      r[6] += a[start + i + 6];
      r[7] += a[start + i + 7];
    }
    let res = (r[0] + r[1] + (r[2] + r[3])) + (r[4] + r[5] + (r[6] + r[7]));
    for (; i < n; i += 1) res += a[start + i];
    return res;
  }
  let n2 = Math.floor(n / 2);
  n2 -= n2 % 8;
  return npPairwiseSum(a, start, n2) + npPairwiseSum(a, start + n2, n - n2);
}

/** np.mean of a 1-D float64 vector. */
export function npMean(a: ArrayLike<number>): number {
  return npPairwiseSum(a) / a.length;
}

/** np.median of a 1-D float64 vector: the middle value, or the mean of the two middle values. */
export function npMedian(values: ArrayLike<number>): number {
  const v = Float64Array.from(values).sort();
  const n = v.length;
  return n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2;
}

/** np.percentile(a, q) with the default linear method (numpy 2.0 _lerp). */
export function npPercentile(values: ArrayLike<number>, q: number): number {
  const v = Float64Array.from(values).sort();
  const n = v.length;
  const quantile = q / 100;
  const virtual = (n - 1) * quantile;
  let prev = Math.floor(virtual);
  if (prev >= n - 1) return v[n - 1];
  if (prev < 0) prev = 0;
  const gamma = virtual - prev;
  const a = v[prev];
  const b = v[prev + 1];
  const diff = b - a;
  return gamma >= 0.5 ? b - diff * (1 - gamma) : a + diff * gamma;
}

/** Python json.dumps(value, indent=indent) with the default ensure_ascii and separators. */
export function pyJsonDumps(value: unknown, indent?: number): string {
  const str = (s: string) =>
    '"' +
    s.replace(/[\\"\u0000-\u001f\u007f-￿]/g, (c) => {
      switch (c) {
        case '"': return '\\"';
        case "\\": return "\\\\";
        case "\n": return "\\n";
        case "\r": return "\\r";
        case "\t": return "\\t";
        case "\b": return "\\b";
        case "\f": return "\\f";
        default: return "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0");
      }
    }) +
    '"';
  const walk = (v: unknown, depth: number): string => {
    if (v === null || v === undefined) return "null";
    if (typeof v === "boolean") return v ? "true" : "false";
    if (typeof v === "number") return Number.isInteger(v) && !Object.is(v, -0) ? String(v) : pyRepr(v);
    if (typeof v === "string") return str(v);
    const nl = indent === undefined ? "" : "\n" + " ".repeat(indent * (depth + 1));
    const close = indent === undefined ? "" : "\n" + " ".repeat(indent * depth);
    const sep = indent === undefined ? ", " : ",";
    if (Array.isArray(v)) {
      if (v.length === 0) return "[]";
      return "[" + v.map((x) => nl + walk(x, depth + 1)).join(sep) + close + "]";
    }
    const entries = Object.entries(v as Record<string, unknown>);
    if (entries.length === 0) return "{}";
    return "{" + entries.map(([k, x]) => nl + str(k) + ": " + walk(x, depth + 1)).join(sep) + close + "}";
  };
  return walk(value, 0);
}

