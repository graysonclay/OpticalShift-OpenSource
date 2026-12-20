// Geometry constants and the any-angle rib occlusion model (ribsim.py). Everything a view model says is [sim].
import type { Vec3 } from "./color";

/** make_view_test.GEOMETRY: the 5-slot plates' rib field. */
export const GEOMETRY = {
  pitch: 3.0,
  bead: 0.42,
  layer: 0.08,
  floor_layers: 12,
  rib_layers: 36,
  cap_layers: 4,
  k_under: 4,
  floor_cells: 3,
  row_mm: 1.0,
  n_ribs: 12,
  n_rows: 30,
  bead_layers: 5,
  design_angle: 45
} as const;

/** prep_image.GEOMETRY: the target grid's rib (0.84 mm, two beads, on a 3 mm pitch). */
export const PREP_GEOMETRY = {
  pitch: 3.0,
  rib: 0.84,
  rib_layers: 36,
  cap_layers: 4,
  k_under: 1,
  layer: 0.08,
  floor_layers: 12
} as const;

/** build_image_plate: layer step, black base, plate margin and front strip (mm). */
export const STEP = 0.08;
export const BASE = 0.44; // 0.20 first layer + 3 x 0.08, black
export const BASE_LAYERS = 4;
export const MARGIN = 4.0;
export const STRIP = 8.0;

/** Tools are slot - 1, with fixed roles (spools.py). */
export const TOOL = { cyan: 0, magenta: 1, yellow: 2, black: 3, white: 4 } as const;
export const BLACK = TOOL.black;
export const YELLOW = TOOL.yellow;
export const TOOLS = [0, 1, 2, 3, 4] as const;

/** The plan's geometry (make_image_plate.geometry plus k_under and sides). */
export type PlanGeometry = {
  pitch: number;
  bead: number;
  layer: number;
  floor_layers: number;
  rib_layers: number;
  cap_layers: number;
  k_under: number;
  floor_cells: number;
  row_mm: number;
  n_ribs: number;
  n_rows: number;
  bead_layers: number;
  design_angle: number;
  sides: number;
};

/** (cap, face, floor) projected widths and the visible face depth d of one period (ribsim.parts). */
export function parts(thetaDeg: number, w: number, H: number, G: number): [number, number, number, number] {
  const t = Math.abs(thetaDeg) * (Math.PI / 180);
  if (t < 1e-9) return [w, 0, G, 0];
  const d = Math.min(H, G / Math.tan(t));
  const f = Math.max(0, G - H * Math.tan(t));
  return [w * Math.cos(t), d * Math.sin(t), f * Math.cos(t), d];
}

/** Mean colour of the top d mm of a face, top-first layer colours (ribsim.face_mean). */
export function faceMean(face: readonly ArrayLike<number>[], d: number, layer: number): Vec3 {
  const n = d / layer;
  const k = Math.trunc(n);
  if (k >= face.length) {
    const s: Vec3 = [0, 0, 0];
    for (const c of face) {
      s[0] += c[0];
      s[1] += c[1];
      s[2] += c[2];
    }
    return [s[0] / face.length, s[1] / face.length, s[2] / face.length];
  }
  // face[:k].sum(0): numpy starts from the first row, not from zero (same result for finite values)
  const s: Vec3 = [0, 0, 0];
  for (let i = 0; i < k; i += 1) {
    s[0] += face[i][0];
    s[1] += face[i][1];
    s[2] += face[i][2];
  }
  const fr = n - k;
  return [(s[0] + fr * face[k][0]) / n, (s[1] + fr * face[k][1]) / n, (s[2] + fr * face[k][2]) / n];
}

/** Mean of the first `length` mm of a row of cells, nearest the face first (ribsim.strip_mean). */
export function stripMean(cells: readonly ArrayLike<number>[], widths: readonly number[], length: number): Vec3 | null {
  let acc = 0;
  const s: Vec3 = [0, 0, 0];
  for (let i = 0; i < Math.min(cells.length, widths.length); i += 1) {
    const take = Math.min(widths[i], length - acc);
    if (take <= 0) break;
    s[0] += take * cells[i][0];
    s[1] += take * cells[i][1];
    s[2] += take * cells[i][2];
    acc += take;
  }
  return acc > 0 ? [s[0] / acc, s[1] / acc, s[2] / acc] : null;
}

export type ViewGeometry = { rib_w: number; rib_layers: number; layer: number; pitch: number };

/** Linear colour of one period from thetaDeg (ribsim.period_view). floorCells start next to the face. */
export function periodView(
  thetaDeg: number,
  g: ViewGeometry,
  cap: ArrayLike<number>,
  face: readonly ArrayLike<number>[],
  floorCells: readonly ArrayLike<number>[],
  floorWidths: readonly number[]
): Vec3 {
  const w = g.rib_w;
  const H = g.rib_layers * g.layer;
  const G = g.pitch - g.rib_w;
  const [pc, pf, pfl, d] = parts(thetaDeg, w, H, G);
  let t: Vec3 = [cap[0] * pc, cap[1] * pc, cap[2] * pc];
  if (pf > 0) {
    const fm = faceMean(face, d, g.layer);
    t = [t[0] + fm[0] * pf, t[1] + fm[1] * pf, t[2] + fm[2] * pf];
  }
  if (pfl > 0) {
    const length = thetaDeg ? pfl / Math.cos(thetaDeg * (Math.PI / 180)) : G;
    const sm = stripMean(floorCells, floorWidths, length)!;
    t = [t[0] + sm[0] * pfl, t[1] + sm[1] * pfl, t[2] + sm[2] * pfl];
  }
  const tot = pc + pf + pfl;
  return [t[0] / tot, t[1] / tot, t[2] / tot];
}
