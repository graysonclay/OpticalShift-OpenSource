// The bed-size check: a plate must fit the printer's bed before any pixels are read.
//
// The plate's size follows from the print width and the front picture's aspect alone (targets.targetGrid for the
// relief, plate.plateSize for the margins and the front strip), so a portrait or very tall picture is refused here,
// with the widest width that does fit, instead of allocating a raster metres long and exporting a plate larger than
// the bed. The bed is the printable area of the Kobra X 5-slot shell the 3MF is written with. A plate fits when
// there is room for it and for the prime tower (placePlate; the Python has the same rule and message).
import { PREP_GEOMETRY } from "./geometry";
import { plateSize } from "./plate";
import { PlanError } from "./planner";
import shellSettings from "./shell/kobraX5slotProjectSettings.json";
import { targetGrid } from "./targets";

/** The narrowest width the app offers, mm; the suggested width is never below it. */
export const MIN_WIDTH_MM = 40;

/** Width and depth of the shell's printable_area, mm (its "XxY" corners). */
export function bedSizeMm(settings: { printable_area?: unknown } = shellSettings): [number, number] {
  const area = settings.printable_area;
  if (!Array.isArray(area) || !area.length) throw new Error("the printer settings have no printable_area");
  const pts = area.map((p) => String(p).split("x").map(Number));
  if (pts.some((p) => p.length !== 2 || !p.every(Number.isFinite))) throw new Error(`the printable_area ${JSON.stringify(area)} is not a list of XxY points`);
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)];
}

export const BED_MM: [number, number] = bedSizeMm();

// The prime tower. Saved at 15, 190 in the archived Kobra X slices (same tower settings), its first-layer brim covers
// X 7.7 to 52.3, Y 182.7 to 227.8 with 2 filament changes in a layer and X 7.2 to 52.8, Y 183.0 to 242.5 with 3
// [slicer]. Five filaments need at most 4 changes: about 15 mm deeper and 0.3 mm wider still, not yet seen in a slice.
// Saved at 12, 190 that is X 3.9 to 50.1, Y 182.7 to 257.5. A plate stays right of TOWER_RIGHT or in front of
// TOWER_FRONT, about 3 mm clear of it. build_image_plate.py has the same numbers and the same rule.
export const TOWER_AT: [number, number] = [12, 190];
const TOWER_RIGHT = 53, TOWER_FRONT = 179.5;

/**
 * The plate's front left corner on the bed: centred when that clears the prime tower, else moved right or forward,
 * whichever is the shorter way; null when the plate and the tower do not both fit (build_image_plate.place).
 */
export function placePlate(pw: number, ph: number, bed: [number, number] = BED_MM): [number, number] | null {
  const [bx, by] = bed;
  if (pw > bx || ph > by) return null;
  const ox = bx / 2 - pw / 2, oy = by / 2 - ph / 2;
  if (ox >= TOWER_RIGHT || oy + ph <= TOWER_FRONT) return [ox, oy];
  const right = TOWER_RIGHT + pw <= bx ? TOWER_RIGHT - ox : Infinity;
  const forward = ph <= TOWER_FRONT ? oy + ph - TOWER_FRONT : Infinity;
  if (right === Infinity && forward === Infinity) return null;
  return right <= forward ? [TOWER_RIGHT, oy] : [ox, TOWER_FRONT - ph];
}

export type BedOptions = { heightMm?: number; rowMm?: number; bed?: [number, number] };

/** The plate's width and depth (mm) for this print width and front-picture aspect (width / height). */
export function plannedPlateSize(widthMm: number, aspect: number, options: BedOptions = {}): { pw: number; ph: number } {
  const grid = targetGrid(widthMm, aspect, options);
  return plateSize(grid.nRibs, PREP_GEOMETRY.pitch, grid.nRows, options.rowMm ?? 1);
}

/**
 * At most one decimal, without a trailing ".0" (260 -> "260", 52.5 -> "52.5"). toFixed rounds the exact value half
 * up (0.25 -> "0.3"), as make_image_plate.mm does with Decimal and ROUND_HALF_UP, so both say the same size.
 */
export function formatMm(v: number): string {
  const s = v.toFixed(1);
  return s.endsWith(".0") ? s.slice(0, -2) : s;
}

/** Why a plate of this width and aspect does not fit the bed with the prime tower, or null when it fits. */
export function bedProblem(widthMm: number, aspect: number, options: BedOptions = {}): string | null {
  const [bx, by] = options.bed ?? BED_MM;
  const fits = (w: number) => {
    const { pw, ph } = plannedPlateSize(w, aspect, options);
    return placePlate(pw, ph, [bx, by]) !== null;
  };
  if (fits(widthMm)) return null;
  const { pw, ph } = plannedPlateSize(widthMm, aspect, options);
  const bed = `${formatMm(bx)} x ${formatMm(by)} mm bed`;
  const why = pw > bx || ph > by ? `larger than the ${bed}` : `which leaves no room for the prime tower on the ${bed}`;
  for (let w = Math.floor(widthMm); w >= MIN_WIDTH_MM; w -= 1) {
    if (fits(w)) {
      return `The plate would be ${formatMm(pw)} x ${formatMm(ph)} mm, ${why}. Use a width of ${w} mm or less for this picture.`;
    }
  }
  // make_image_plate.bed_problem says the same, word for word.
  return "This picture is too tall for the bed at any width.";
}

/** Throws a PlanError with bedProblem's message when the plate would not fit the bed. */
export function checkBed(widthMm: number, aspect: number, options: BedOptions = {}): void {
  const problem = bedProblem(widthMm, aspect, options);
  if (problem) throw new PlanError(problem);
}
