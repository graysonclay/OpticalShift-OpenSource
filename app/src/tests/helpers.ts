// Shared helpers for the planner tests (Node only: they read the golden cases the Python planner wrote).
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { strFromU8, unzipSync, unzlibSync } from "fflate";
import type { Oracle, OracleRequest, OracleResponse } from "../opticalshift/oracle";
import type { PlanOptions } from "../opticalshift/planner";

const HERE = fileURLToPath(new URL(".", import.meta.url));
export const GOLDEN = resolve(HERE, "golden");
export const REPO = resolve(HERE, "../../..");
export const goldenPath = (...p: string[]) => resolve(GOLDEN, ...p);
export const repoPath = (...p: string[]) => resolve(REPO, ...p);
export const readJson = <T = any>(path: string): T => JSON.parse(readFileSync(path, "utf8")) as T;
export const exists = (path: string) => existsSync(path);

/** The golden cases (scripts/colorshift/make_app_golden.py). */
export const CASES = ["a-front-caps", "b-split-tilt", "c-other-spools-ends"] as const;

export type GoldenCase = {
  name: string;
  width_mm: number;
  top: string;
  tilt: string;
  tilt_right: string | null;
  spools: string | null;
  options: PlanOptions;
};

export function loadCase(dir: string) {
  const c = readJson<GoldenCase>(goldenPath(dir, "case.json"));
  const file = (name: string) => goldenPath(dir, name);
  return {
    ...c,
    dir,
    file,
    plan: () => readJson(file(`${c.name}.plan.json`)),
    targets: () => readJson(file(`${c.name}.targets.json`)),
    layout: () => readJson(file(`${c.name}.layout.json`)),
    requests: () => [readJson(file("oracle-request.json")), readJson(file("oracle-caps-request.json"))],
    responses: () => [readJson<OracleResponse>(file("oracle-response.json")), readJson<OracleResponse>(file("oracle-caps.json"))],
    pictures: () => ({
      front: readPng(goldenPath(c.top)),
      tilt: readPng(goldenPath(c.tilt)),
      tiltRight: c.tilt_right ? readPng(goldenPath(c.tilt_right)) : null
    })
  };
}

/** Mismatches between two JSON values: exact for strings, integers and structure; |a - b| <= tol for floats. */
export function diffJson(a: unknown, b: unknown, tol = 1e-9, path = "$", out: string[] = [], limit = 20): string[] {
  if (out.length >= limit) return out;
  if (typeof a === "number" && typeof b === "number") {
    const bothInt = Number.isInteger(a) && Number.isInteger(b);
    if (bothInt ? a !== b : !(Math.abs(a - b) <= tol)) out.push(`${path}: ${a} != ${b}`);
    return out;
  }
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) {
      out.push(`${path}: length ${a.length} != ${b.length}`);
      return out;
    }
    a.forEach((x, i) => diffJson(x, b[i], tol, `${path}[${i}]`, out, limit));
    return out;
  }
  if (a && b && typeof a === "object" && typeof b === "object") {
    const ka = Object.keys(a as object).sort();
    const kb = Object.keys(b as object).sort();
    if (ka.join("|") !== kb.join("|")) out.push(`${path}: keys ${ka.join(",")} != ${kb.join(",")}`);
    for (const k of ka) if (k in (b as object)) diffJson((a as any)[k], (b as any)[k], tol, `${path}.${k}`, out, limit);
    return out;
  }
  if (a !== b) out.push(`${path}: ${JSON.stringify(a)} != ${JSON.stringify(b)}`);
  return out;
}

/**
 * An oracle that answers from recorded replies. `responses` are the Python run's replies in call order; cap and
 * floor entries are looked up by hex in any of them, the walls and black come as recorded. Each request made is
 * kept in `requests`.
 */
export function replayOracle(responses: OracleResponse[]): Oracle & { requests: OracleRequest[] } {
  const requests: OracleRequest[] = [];
  const fn = ((req: OracleRequest) => {
    const src = responses[Math.min(requests.length, responses.length - 1)];
    requests.push(req);
    const pick = (table: Record<string, any>, keys: string[] | undefined, what: "floor" | "cap") =>
      Object.fromEntries(
        (keys ?? []).map((h) => {
          const hit = table[h] ?? responses.map((r) => r[what][h]).find(Boolean);
          if (!hit) throw new Error(`the recorded replies have no ${what} for ${h}`);
          return [h, hit];
        })
      );
    return { ...src, floor: pick(src.floor, req.floor_targets, "floor"), cap: pick(src.cap, req.cap_targets, "cap") } as OracleResponse;
  }) as Oracle & { requests: OracleRequest[] };
  fn.requests = requests;
  return fn;
}

/** Files of a 3MF, as text. */
export function unzip3mf(bytes: Uint8Array): Record<string, string> {
  const files = unzipSync(bytes);
  return Object.fromEntries(Object.entries(files).map(([k, v]) => [k, strFromU8(v)]));
}

/** Minimal PNG decoder for the test pictures: 8-bit gray, gray+alpha, RGB or RGBA, not interlaced -> RGBA. */
export function decodePng(bytes: Uint8Array): { width: number; height: number; data: Uint8Array } {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let pos = 8;
  let width = 0, height = 0, colorType = 0, depth = 0, interlace = 0;
  const idat: Uint8Array[] = [];
  while (pos < bytes.length) {
    const len = view.getUint32(pos);
    const type = String.fromCharCode(...bytes.subarray(pos + 4, pos + 8));
    const body = bytes.subarray(pos + 8, pos + 8 + len);
    if (type === "IHDR") {
      width = view.getUint32(pos + 8);
      height = view.getUint32(pos + 12);
      depth = body[8];
      colorType = body[9];
      interlace = body[12];
    } else if (type === "IDAT") idat.push(body);
    else if (type === "IEND") break;
    pos += 12 + len;
  }
  const channels = { 0: 1, 2: 3, 4: 2, 6: 4 }[colorType as 0 | 2 | 4 | 6];
  if (depth !== 8 || !channels || interlace) throw new Error(`unsupported PNG: depth ${depth}, colour type ${colorType}, interlace ${interlace}`);
  const all = new Uint8Array(idat.reduce((n, b) => n + b.length, 0));
  let o = 0;
  for (const b of idat) {
    all.set(b, o);
    o += b.length;
  }
  const raw = unzlibSync(all);
  const stride = width * channels;
  const px = new Uint8Array(stride * height);
  for (let y = 0; y < height; y += 1) {
    const f = raw[y * (stride + 1)];
    const src = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1));
    for (let x = 0; x < stride; x += 1) {
      const a = x >= channels ? px[y * stride + x - channels] : 0;
      const b = y > 0 ? px[(y - 1) * stride + x] : 0;
      const c = x >= channels && y > 0 ? px[(y - 1) * stride + x - channels] : 0;
      let v = src[x];
      if (f === 1) v += a;
      else if (f === 2) v += b;
      else if (f === 3) v += (a + b) >> 1;
      else if (f === 4) {
        const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
        v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
      }
      px[y * stride + x] = v & 255;
    }
  }
  const data = new Uint8Array(width * height * 4);
  for (let i = 0; i < width * height; i += 1) {
    const s = px.subarray(i * channels, (i + 1) * channels);
    const [r, g, b, al] = channels === 1 ? [s[0], s[0], s[0], 255] : channels === 2 ? [s[0], s[0], s[0], s[1]] : channels === 3 ? [s[0], s[1], s[2], 255] : [s[0], s[1], s[2], s[3]];
    data.set([r, g, b, al], i * 4);
  }
  return { width, height, data };
}

export const readPng = (path: string) => decodePng(new Uint8Array(readFileSync(path)));

export const sha256 = (s: string | Uint8Array) => createHash("sha256").update(s).digest("hex");
