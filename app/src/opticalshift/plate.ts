// Rib geometry of an image plate: research/colorshift/view/view_plate.py (columns, panel_cells, layout, build)
// with build_image_plate.py's box merge, font, overlap check and mesh. One panel, no wall tiles.
//
// Layers above the 0.44 mm black base, bottom to top:
//   - floor: 12 layers. Each groove cell is the planned stack for the top image, padded with black under it; under
//     the ribs it is black.
//   - ribs: 36 layers on the floor, at the left edge of each 3 mm period. A rib is two 0.42 mm beads (left face,
//     right face), each the dithered wall for its own tilt, then k_under black layers and the planned cap across
//     the whole rib.
// A yellow front strip carries the UP arrow, L / R and the panel label. Tool t prints from slot t + 1.
import { BASE, BLACK, MARGIN, STEP, STRIP, TOOLS, YELLOW } from "./geometry";
import type { PlanJson } from "./planner";

export const FONT: Record<string, string[]> = {
  U: ["101", "101", "101", "101", "111"],
  P: ["111", "101", "111", "100", "100"],
  L: ["100", "100", "100", "100", "111"],
  R: ["110", "101", "110", "101", "101"],
  "1": ["010", "110", "010", "010", "111"],
  "2": ["111", "001", "111", "100", "111"],
  "3": ["111", "001", "011", "001", "111"],
  "4": ["101", "101", "111", "001", "001"]
};

/** A closed axis-aligned box: [x0, y0, z0, x1, y1, z1] (mm). */
export type Box = [number, number, number, number, number, number];

export class Plate {
  readonly parts: Map<number, Box[]>;

  constructor(tools: readonly number[] = TOOLS) {
    this.parts = new Map(tools.map((t) => [t, []]));
  }

  box(tool: number, x: number, y: number, w: number, d: number, z: number, h: number): void {
    const list = this.parts.get(tool);
    if (!list) throw new Error(`tool ${tool} is not on this plate`);
    list.push([x, y, z, x + w, y + d, z + h]);
  }

  text(s: string, x: number, y: number, px = 0.84, tool: number = YELLOW, h = 0.24): number {
    for (const ch of s) {
      const glyph = FONT[ch];
      if (!glyph) throw new Error(`the front-strip font has no ${JSON.stringify(ch)}`);
      glyph.forEach((row, r) => {
        [...row].forEach((v, col) => {
          if (v === "1") this.box(tool, x + col * px, y + (4 - r) * px, px, px, BASE, h);
        });
      });
      x += 4 * px;
    }
    return x;
  }
}

type PlanGeom = PlanJson["geometry"];
type ColumnKind = ["rib", number, "left" | "right"] | ["floor", number, number];

/** X edges within the panel (mm from its left edge) and per column (kind, period, index) (view_plate.columns). */
export function columns(g: PlanGeom): [number[], ColumnKind[]] {
  const beads = ["left", "right"] as const;
  const ribW = g.bead * beads.length;
  const fw = (g.pitch - ribW) / g.floor_cells;
  const xs = [0];
  const kinds: ColumnKind[] = [];
  for (let p = 0; p < g.n_ribs; p += 1) {
    const x = p * g.pitch;
    beads.forEach((b, i) => {
      xs.push(x + (i + 1) * g.bead);
      kinds.push(["rib", p, b]);
    });
    for (let c = 0; c < g.floor_cells; c += 1) {
      xs.push(x + ribW + (c + 1) * fw);
      kinds.push(["floor", p, c]);
    }
  }
  return [xs, kinds];
}

/** Bottom-to-top tools of one face bead below the black under the cap (view_plate.wall_tools). */
function wallTools(plan: PlanJson, r: number, p: number, bead: "left" | "right"): number[] {
  const g = plan.geometry;
  const panel = plan.panels[0];
  const cap = plan.stacks[panel.cap[r][p]];
  const n = g.rib_layers - cap.length - g.k_under;
  const pat = panel.wall[r][p];
  const side = bead === "left" ? 0 : 1;
  const out: number[] = [];
  for (let j = 0; j < n; j += 1) out.push(pat[j % pat.length][side]);
  return out.reverse();
}

/** Cell tools as a dense array [col][row][layer] (view_plate.panel_cells; row 0 is the far edge). */
export function panelCells(plan: PlanJson): { nCols: number; nRows: number; nLayers: number; tools: Int8Array } {
  const g = plan.geometry;
  const panel = plan.panels[0];
  const [, kinds] = columns(g);
  const fl = g.floor_layers, ku = g.k_under;
  const nLayers = fl + g.rib_layers;
  const tools = new Int8Array(kinds.length * g.n_rows * nLayers).fill(-1);
  for (let r = 0; r < g.n_rows; r += 1) {
    kinds.forEach((kind, col) => {
      let ts: number[];
      if (kind[0] === "floor") {
        const s = plan.stacks[panel.floor[r][kind[1] * g.floor_cells + kind[2]]];
        if (s.length > fl) throw new Error(`floor stack of ${s.length} layers`);
        ts = [...Array(fl - s.length).fill(BLACK), ...s];
      } else {
        const cap = plan.stacks[panel.cap[r][kind[1]]];
        const rib = [...wallTools(plan, r, kind[1], kind[2]), ...Array(ku).fill(BLACK), ...cap];
        if (rib.length !== g.rib_layers) throw new Error(`rib of ${rib.length} layers, not ${g.rib_layers}`);
        ts = [...Array(fl).fill(BLACK), ...rib];
      }
      ts.forEach((t, k) => {
        tools[(col * g.n_rows + r) * nLayers + k] = t;
      });
    });
  }
  return { nCols: kinds.length, nRows: g.n_rows, nLayers, tools };
}

/** Half-open runs of consecutive sorted ints (build_image_plate.runs). */
function runs(values: readonly number[]): [number, number][] {
  const out: [number, number][] = [];
  for (const v of values) {
    const last = out[out.length - 1];
    if (last && v === last[1]) last[1] = v + 1;
    else out.push([v, v + 1]);
  }
  return out;
}

export type MergedBox = [number, number, number, number, number, number, number]; // tool, c0, c1, r0, r1, k0, k1

/** Greedy box merge (build_image_plate.merge): layers of a cell, then rows, then columns; sorted. */
export function merge(cells: ReturnType<typeof panelCells>): MergedBox[] {
  const { nCols, nRows, nLayers, tools } = cells;
  const zruns = new Map<string, number[]>();
  for (let c = 0; c < nCols; c += 1) {
    for (let r = 0; r < nRows; r += 1) {
      const base = (c * nRows + r) * nLayers;
      const byTool = new Map<number, number[]>();
      for (let k = 0; k < nLayers; k += 1) {
        const t = tools[base + k];
        if (t < 0) continue;
        let ks = byTool.get(t);
        if (!ks) byTool.set(t, (ks = []));
        ks.push(k);
      }
      for (const [t, ks] of byTool) {
        for (const [k0, k1] of runs(ks)) {
          const key = `${c},${k0},${k1},${t}`;
          let rows = zruns.get(key);
          if (!rows) zruns.set(key, (rows = []));
          rows.push(r);
        }
      }
    }
  }
  const rowruns = new Map<string, number[]>();
  for (const [key, rows] of zruns) {
    const [c, k0, k1, t] = key.split(",").map(Number);
    for (const [r0, r1] of runs([...rows].sort((a, b) => a - b))) {
      const k = `${r0},${r1},${k0},${k1},${t}`;
      let cols = rowruns.get(k);
      if (!cols) rowruns.set(k, (cols = []));
      cols.push(c);
    }
  }
  const boxes: MergedBox[] = [];
  for (const [key, cols] of rowruns) {
    const [r0, r1, k0, k1, t] = key.split(",").map(Number);
    for (const [c0, c1] of runs([...cols].sort((a, b) => a - b))) boxes.push([t, c0, c1, r0, r1, k0, k1]);
  }
  boxes.sort((a, b) => {
    for (let i = 0; i < 7; i += 1) if (a[i] !== b[i]) return a[i] - b[i];
    return 0;
  });
  return boxes;
}

/** Plate width and depth for a relief of nRibs x nRows (view_plate.layout, no wall tiles). */
export function plateSize(nRibs: number, pitch: number, nRows: number, rowMm: number, panels = 1): { pw: number; ph: number } {
  const pwPanel = nRibs * pitch;
  const GAP = 6.0;
  const pw = 2 * MARGIN + panels * pwPanel + (panels - 1) * GAP;
  const ph = 2 * MARGIN + STRIP + nRows * rowMm;
  return { pw, ph };
}

/** Plate size and the panel's relief origin (view_plate.layout, one panel, no wall tiles). */
export function layout(plan: PlanJson): { pw: number; ph: number; origin: [number, number] } {
  const g = plan.geometry;
  const { pw, ph } = plateSize(g.n_ribs, g.pitch, g.n_rows, g.row_mm, plan.panels.length);
  const yPanels = MARGIN + STRIP;
  return { pw, ph, origin: [MARGIN, yPanels] };
}

/** The plate's boxes per tool (view_plate.build). */
export function buildPlate(plan: PlanJson): { plate: Plate; nBoxes: number; size: [number, number]; cells: ReturnType<typeof panelCells> } {
  const { pw, ph, origin } = layout(plan);
  const plate = new Plate(TOOLS);
  plate.box(BLACK, 0, 0, pw, ph, 0, BASE);
  const g = plan.geometry;
  const [xs] = columns(g);
  const [x0, y0] = origin;
  const n = g.n_rows;
  const cells = panelCells(plan);
  const boxes = merge(cells);
  for (const [t, c0, c1, r0, r1, k0, k1] of boxes) {
    const ya = y0 + (n - r1) * g.row_mm, yb = y0 + (n - r0) * g.row_mm;
    plate.box(t, x0 + xs[c0], ya, xs[c1] - xs[c0], yb - ya, BASE + k0 * STEP, (k1 - k0) * STEP);
  }
  addMarks(plate, pw, x0, plan.panels[0].label);
  return { plate, nBoxes: boxes.length, size: [pw, ph], cells };
}

/** The front strip: panel label, UP arrow, L and R (view_plate.build). */
function addMarks(plate: Plate, pw: number, x0: number, label: string): void {
  plate.text(label, x0 + 8, MARGIN - 1);
  const cx = pw / 2, ty = MARGIN - 1;
  plate.box(YELLOW, cx - 0.63, ty, 1.26, 4.2, BASE, 0.24);
  [2.52, 1.68, 0.84].forEach((hw, j) => plate.box(YELLOW, cx - hw / 2, ty + 4.2 + j * 0.42, hw, 0.42, BASE, 0.24));
  plate.text("L", MARGIN, ty);
  plate.text("R", pw - MARGIN - 2.52, ty);
}

function marksOverlap(nRibs: number, pitch: number, label: string): boolean {
  const pw = 2 * MARGIN + nRibs * pitch;
  const plate = new Plate(TOOLS);
  addMarks(plate, pw, MARGIN, label);
  return overlaps(plate).length > 0;
}

/**
 * The narrowest relief (whole periods) whose front-strip marks do not collide, or null when nRibs is wide
 * enough. The Python finds the collision only when it writes the 3MF ("overlapping solid pairs"); the app checks
 * before planning.
 */
export function frontStripTooNarrow(nRibs: number, pitch: number, label: string): number | null {
  if (!marksOverlap(nRibs, pitch, label)) return null;
  let n = nRibs + 1;
  while (marksOverlap(n, pitch, label) && n < 1000) n += 1;
  return n * pitch;
}

/** Pairs of boxes (any tools) that share volume (build_image_plate.overlaps); 2 mm XY buckets. */
export function overlaps(plate: Plate, tile = 2.0): [number, number][] {
  const all: Box[] = [];
  // One at a time: all.push(...bs) runs out of call stack when one tool has very many boxes (a big split-tilt plate).
  for (const bs of plate.parts.values()) for (const b of bs) all.push(b);
  const buckets = new Map<string, number[]>();
  all.forEach(([x0, y0, , x1, y1], i) => {
    for (let tx = Math.floor(x0 / tile); tx <= Math.floor((x1 - 1e-9) / tile); tx += 1) {
      for (let ty = Math.floor(y0 / tile); ty <= Math.floor((y1 - 1e-9) / tile); ty += 1) {
        const k = `${tx},${ty}`;
        let b = buckets.get(k);
        if (!b) buckets.set(k, (b = []));
        b.push(i);
      }
    }
  });
  const eps = 1e-6;
  const found = new Set<string>();
  for (const ids of buckets.values()) {
    for (let a = 0; a < ids.length; a += 1) {
      for (let b = a + 1; b < ids.length; b += 1) {
        const A = all[ids[a]], B = all[ids[b]];
        let hit = true;
        for (let d = 0; d < 3 && hit; d += 1) hit = Math.min(A[d + 3], B[d + 3]) - Math.max(A[d], B[d]) > eps;
        if (hit) found.add(`${Math.min(ids[a], ids[b])},${Math.max(ids[a], ids[b])}`);
      }
    }
  }
  return [...found].map((k) => k.split(",").map(Number) as [number, number]).sort((p, q) => p[0] - q[0] || p[1] - q[1]);
}

/** Vertices and triangles of closed prisms (build_image_plate.mesh). */
export function mesh(boxes: readonly Box[]): { v: Float64Array; t: Uint32Array } {
  const v = new Float64Array(boxes.length * 24);
  const t = new Uint32Array(boxes.length * 36);
  const TRI = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6, 3, 0, 4, 3, 4, 7];
  boxes.forEach(([x0, y0, z0, x1, y1, z1], b) => {
    const pts = [x0, y0, z0, x1, y0, z0, x1, y1, z0, x0, y1, z0, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1];
    v.set(pts, b * 24);
    for (let i = 0; i < 36; i += 1) t[b * 36 + i] = b * 8 + TRI[i];
  });
  return { v, t };
}
