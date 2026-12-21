// OpticalShift: the image-plate planner as a self-contained module the app calls in a worker.
// Pure TypeScript: no Node APIs, no network. Colours come from an optics provider (oracle.ts): by default the
// open hex + TD model in optics.ts. Everything a plan or preview predicts is [sim]; nothing here claims print
// quality.
//
//   planOpticalShift({ front, tilt, tiltRight?, spools, widthMm, options }) -> { plan, warnings, stats }
//   writeOpticalShift3mf(plan) -> Uint8Array
//   renderTilt(plan, angleDeg, w, h) -> RGBA
import { checkBed } from "./bed";
import { BASE_LAYERS, BLACK } from "./geometry";
import { openOracle, type Oracle } from "./oracle";
import { buildPlate, type Plate } from "./plate";
import { planFromTargets, type PlanJson, type PlanOptions, type PlanView } from "./planner";
import { renderTiltRgba, type RenderOptions } from "./preview";
import { checkSpools, CHANNELS, EXAMPLE_SPOOLS } from "./spools";
import { prepare, type Prepared, type RgbaImage } from "./targets";
import { writePlate3mf } from "./threemf";

export { checkSpools, EXAMPLE_SPOOLS, SpoolSetError, CHANNELS, type SpoolSet, type Spool } from "./spools";
export { prepare as prepareTargets, type RgbaImage, type Prepared } from "./targets";
export { BED_MM, bedProblem, plannedPlateSize } from "./bed";
export { PlanError, type PlanOptions, type PlanJson, type PlanView, type CapMode } from "./planner";
export { openOracle, opticsInfo, spoolFilaments, type Oracle, type OracleRequest, type OracleResponse } from "./oracle";
export { plateImage, FRONT_FRAME_MAX_DEG, MAX_TILT_DEG, type RenderOptions, type Frame } from "./preview";

/** A plan the app can keep, post between workers (structured-clone safe) and hand back to the other calls. */
export type OpticalShiftPlan = {
  /** Field for field what make_image_plate.py writes as NAME.plan.json. */
  json: PlanJson;
  /** The side-on wall colours at plan.behind and the black floor, for the tilt preview. */
  view: PlanView;
};

export type OpticalShiftStats = {
  /** Plate width, depth and height, mm (base, floor and ribs; the front-strip marks are lower). */
  sizeMm: [number, number, number];
  /** Print layers: 0.20 first layer + 3 x 0.08 black base, then 0.08 floor and rib layers. */
  layers: number;
  /** Estimated filament swaps for a single-nozzle by-layer print, greedy order (the slicer may differ). */
  swaps: number;
  /** Filament in the model itself per slot and in total, g (PLA 1.24 g/cm3, solid; no purge, no wipe tower). */
  grams: { perSlot: number[]; model: number };
  /** Not estimated: print time depends on the slicer profile. */
  estTime?: undefined;
  /** Distinct wall patterns the search planned. */
  distinctWalls: number;
};

export type OpticalShiftInput = {
  /** Picture seen straight down (decoded RGBA, EXIF-oriented, no colour management). */
  front: RgbaImage;
  /** Picture seen tilted (both sides unless tiltRight is given). */
  tilt: RgbaImage;
  /** A different picture for the right tilt (split tilt). */
  tiltRight?: RgbaImage | null;
  /** Spool set: name, and {name, hex, td} for cyan, magenta, yellow, black, white. Default: the example set. */
  spools?: unknown;
  /** Print width across the ribs, mm (rounded down to whole 3 mm periods). Default 100. */
  widthMm?: number;
  options?: PlanOptions & { rowMm?: number; floorCells?: number; heightMm?: number };
  /** The optics provider; default: the open hex + TD model for these spools. Tests replay recorded replies. */
  oracle?: Oracle;
};

export type OpticalShiftResult = { plan: OpticalShiftPlan; warnings: string[]; stats: OpticalShiftStats };

const PLA_G_PER_MM3 = 1.24e-3;

function plateStats(plan: PlanJson, plate: Plate, size: [number, number], cells: ReturnType<typeof buildPlate>["cells"], distinctWalls: number): OpticalShiftStats {
  const g = plan.geometry;
  const reliefLayers = g.floor_layers + g.rib_layers;
  // tools present in each print layer: the black base, then each relief layer (front-strip marks: 3 layers)
  const perLayer: Set<number>[] = [];
  for (let i = 0; i < BASE_LAYERS; i += 1) perLayer.push(new Set([BLACK]));
  for (let k = 0; k < reliefLayers; k += 1) perLayer.push(new Set());
  for (let i = 0; i < cells.tools.length; i += 1) {
    const t = cells.tools[i];
    if (t >= 0) perLayer[BASE_LAYERS + (i % cells.nLayers)].add(t);
  }
  for (let k = 0; k < 3; k += 1) perLayer[BASE_LAYERS + k].add(2);
  let swaps = 0;
  let cur: number = BLACK;
  perLayer.forEach((set, i) => {
    if (!set.size) return;
    swaps += set.size - (set.has(cur) ? 1 : 0);
    const next = perLayer[i + 1];
    const ends = [...set].filter((t) => t !== cur || set.size === 1);
    cur = ends.find((t) => next?.has(t)) ?? ends[ends.length - 1] ?? cur;
  });
  const perSlot = CHANNELS.map(() => 0);
  for (const [t, boxes] of plate.parts) {
    for (const [x0, y0, z0, x1, y1, z1] of boxes) perSlot[t] += (x1 - x0) * (y1 - y0) * (z1 - z0) * PLA_G_PER_MM3;
  }
  const round1 = (v: number) => Math.round(v * 10) / 10;
  const top = 0.44 + reliefLayers * g.layer;
  return {
    sizeMm: [size[0], size[1], Math.round(top * 1000) / 1000],
    layers: BASE_LAYERS + reliefLayers,
    swaps,
    grams: { perSlot: perSlot.map(round1), model: round1(perSlot.reduce((a, b) => a + b, 0)) },
    distinctWalls
  };
}

/** Targets, stacks, walls and the plan's [sim] scores for one picture pair (or trio) and spool set. */
export function planOpticalShift(input: OpticalShiftInput): OpticalShiftResult {
  const spools = checkSpools(input.spools ?? EXAMPLE_SPOOLS);
  const o = input.options ?? {};
  const widthMm = input.widthMm ?? 100;
  // Before any raster is allocated: a plate larger than the bed is refused with the widest width that fits.
  checkBed(widthMm, input.front.width / input.front.height, { heightMm: o.heightMm, rowMm: o.rowMm });
  const prep: Prepared = prepare(input.front, input.tilt, input.tiltRight ?? null, {
    widthMm,
    heightMm: o.heightMm,
    rowMm: o.rowMm,
    floorCells: o.floorCells
  });
  return planPrepared(prep, spools, o, input.oracle ?? openOracle(spools));
}

/** planOpticalShift from targets already prepared (the Python's NAME.targets.json). */
export function planPrepared(prep: Prepared, spools: unknown, options: PlanOptions = {}, oracle?: Oracle): OpticalShiftResult {
  const set = checkSpools(spools ?? EXAMPLE_SPOOLS);
  const res = planFromTargets(prep, oracle ?? openOracle(set), set, options);
  const { plate, size, cells } = buildPlate(res.plan);
  return { plan: { json: res.plan, view: res.view }, warnings: res.warnings, stats: plateStats(res.plan, plate, size, cells, res.distinctWalls) };
}

/** The plate as a 5-slot Kobra X 3MF (one object per used slot, slot names and colours from the spool set). */
export function writeOpticalShift3mf(plan: OpticalShiftPlan): Uint8Array {
  return writePlate3mf(plan.json).bytes;
}

/** RGBA preview of the relief at angleDeg (0 = straight down, up to 60; negative = from the right). [sim] */
export function renderTilt(plan: OpticalShiftPlan, angleDeg: number, w: number, h: number, options?: RenderOptions): Uint8ClampedArray {
  return renderTiltRgba(plan.json, plan.view, angleDeg, w, h, options);
}
