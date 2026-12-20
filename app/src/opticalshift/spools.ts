// The spools a plate is planned for (research/colorshift/view/spools.py): one per channel, each a hex colour
// and a TD. Tool t prints from slot t + 1 and has a fixed role: 0 cyan, 1 magenta,
// 2 yellow, 3 black, 4 white. The planner relies on those roles (black under the caps and on the base, the yellow
// front strip). Users never print anything to calibrate.

import { pyRepr } from "./pyfloat";

export const CHANNELS = ["cyan", "magenta", "yellow", "black", "white"] as const;
export type Channel = (typeof CHANNELS)[number];
export const TD_RANGE: readonly [number, number] = [0.05, 20.0];

export type Spool = { name: string; hex: string; td: number };
export type SpoolSet = { name: string } & Record<Channel, Spool>;

/** The example set (research/colorshift/spools/example-5slot.json): round placeholder values, not measurements.
 *  Replace each hex and TD with your own spool's. */
export const EXAMPLE_SPOOLS: SpoolSet = {
  name: "Example 5-slot",
  cyan: { name: "Blue", hex: "#3A9AD9", td: 8.0 },
  magenta: { name: "Pink", hex: "#E8708A", td: 8.0 },
  yellow: { name: "Yellow", hex: "#F5D400", td: 8.0 },
  black: { name: "Black", hex: "#202020", td: 0.4 },
  white: { name: "White", hex: "#F4F4F4", td: 3.0 }
};

export class SpoolSetError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SpoolSetError";
  }
}

/** Python repr() of a value, for messages that match spools.py. */
function pyReprValue(v: unknown): string {
  if (v === undefined || v === null) return "None";
  if (typeof v === "string") return `'${v.replaceAll("\\", "\\\\").replaceAll("'", "\\'")}'`;
  if (typeof v === "boolean") return v ? "True" : "False";
  return String(v);
}

/** Python float(): numbers, and strings that parse as a float. */
function pyFloat(v: unknown): number | null {
  if (typeof v === "number") return v;
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "string") {
    const s = v.trim().replaceAll("_", "");
    if (/^[+-]?(\d+\.?\d*(e[+-]?\d+)?|\.\d+(e[+-]?\d+)?|inf(inity)?|nan)$/i.test(s)) {
      const low = s.toLowerCase().replace(/^[+]/, "");
      if (low.endsWith("inf") || low.endsWith("infinity")) return low.startsWith("-") ? -Infinity : Infinity;
      if (low.endsWith("nan")) return NaN;
      return Number(s);
    }
  }
  return null;
}

/** Python str() of a value used as a name. */
function pyStr(v: unknown): string {
  if (typeof v === "string") return v;
  if (typeof v === "boolean") return v ? "True" : "False";
  if (typeof v === "number") return pyRepr(v);
  return JSON.stringify(v);
}

/** Python `str(x or default)`: falsy values (empty, 0, null, false) take the default. */
function nameOr(v: unknown, fallback: string): string {
  if (v === undefined || v === null || v === "" || v === 0 || v === false) return fallback;
  if (Array.isArray(v) && v.length === 0) return fallback;
  return pyStr(v);
}

function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).toLowerCase();
}

/** A validated copy of a spool set (hex upper-cased), or a SpoolSetError naming what is wrong (spools.check). */
export function checkSpools(s: unknown): SpoolSet {
  if (typeof s !== "object" || s === null || Array.isArray(s)) {
    throw new SpoolSetError("a spool set is a JSON object with cyan, magenta, yellow, black and white");
  }
  const obj = s as Record<string, unknown>;
  const missing = CHANNELS.filter((c) => !(c in obj));
  if (missing.length) {
    throw new SpoolSetError(
      `the spool set has no ${missing.join(", ")}: OpticalShift needs all five channels ` +
        "(black lies under every cap and on the base; white is one of the wall and cap colours)"
    );
  }
  const out = { name: nameOr(obj.name, "Custom set") } as SpoolSet;
  for (const c of CHANNELS) {
    const sp = obj[c];
    if (typeof sp !== "object" || sp === null || Array.isArray(sp)) throw new SpoolSetError(`${c}: must be an object with hex and td`);
    const spr = sp as Record<string, unknown>;
    const hx = (spr.hex === undefined ? "" : pyStr(spr.hex)).trim();
    if (!/^#?[0-9A-Fa-f]{6}$/.test(hx)) throw new SpoolSetError(`${c}: hex must look like #RRGGBB, not ${pyReprValue(hx)}`);
    const td = pyFloat(spr.td);
    if (td === null) throw new SpoolSetError(`${c}: td must be a number, not ${pyReprValue(spr.td)}`);
    if (!(TD_RANGE[0] <= td && td <= TD_RANGE[1])) {
      throw new SpoolSetError(`${c}: td ${pyRepr(td)} is outside ${pyRepr(TD_RANGE[0])}-${pyRepr(TD_RANGE[1])}`);
    }
    out[c] = { name: nameOr(spr.name, capitalize(c)), hex: "#" + hx.replace(/^#+/, "").toUpperCase(), td };
  }
  return out;
}

/** {tool: slot name} for the 3MF (spools.names). */
export function spoolNames(s: SpoolSet): string[] {
  return CHANNELS.map((c) => s[c].name);
}

/** Slot hex colours, tool order (spools.colours). */
export function spoolColours(s: SpoolSet): string[] {
  return CHANNELS.map((c) => s[c].hex);
}

/** "Name #HEX TD 10.2" per tool (spools.labels; TD in Python's :g format). */
export function spoolLabels(s: SpoolSet): string[] {
  return CHANNELS.map((c) => `${s[c].name} ${s[c].hex} TD ${formatG(s[c].td)}`);
}

/** Python's format(x, "g") for the TD values the app accepts (6 significant digits). */
export function formatG(x: number): string {
  if (x === 0) return "0";
  const exp = Math.floor(Math.log10(Math.abs(x)));
  if (exp < -4 || exp >= 6) {
    const [m, e] = x.toExponential(5).split("e");
    const mant = m.replace(/\.?0+$/, "");
    const en = Number(e);
    return `${mant}e${en < 0 ? "-" : "+"}${String(Math.abs(en)).padStart(2, "0")}`;
  }
  return Number(x.toPrecision(6)).toString();
}
