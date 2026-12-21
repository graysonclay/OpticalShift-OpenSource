// The bed-size check: a plate larger than the Kobra X bed is refused before any raster is allocated, with the
// widest width that fits. Geometry only, no colours.
import { describe, expect, it } from "vitest";
import { BED_MM, bedProblem, bedSizeMm, formatMm, placePlate, plannedPlateSize, TOWER_AT } from "../opticalshift/bed";
import { planOpticalShift } from "../opticalshift/index";
import { PlanError } from "../opticalshift/planner";
import shellSettings from "../opticalshift/shell/kobraX5slotProjectSettings.json";
import type { RgbaImage } from "../opticalshift/targets";
import { CASES, loadCase } from "./helpers";

/** A flat grey picture of w x h pixels: only its aspect matters to the check. */
const picture = (w: number, h: number): RgbaImage => ({ width: w, height: h, data: new Uint8Array(w * h * 4).fill(128) });

const plan = (front: RgbaImage, widthMm: number) => () => planOpticalShift({ front, tilt: front, widthMm });

describe("bed size", () => {
  it("reads the bed from the 5-slot shell's printable_area", () => {
    expect((shellSettings as { printable_area: string[] }).printable_area).toEqual(["0x0", "260x0", "260x260", "0x260"]);
    expect(BED_MM).toEqual([260, 260]);
    expect(bedSizeMm({ printable_area: ["10x5", "210x5", "210x255", "10x255"] })).toEqual([200, 250]);
    expect(() => bedSizeMm({ printable_area: ["260 by 260"] })).toThrow(/XxY/);
  });

  it("sizes the plate as the planner lays it out (the golden cases)", () => {
    for (const name of CASES) {
      const c = loadCase(name);
      const { front } = c.pictures();
      const { pw, ph } = plannedPlateSize(c.width_mm, front.width / front.height);
      expect([pw, ph], name).toEqual([c.layout().PW, c.layout().PH]);
      expect(bedProblem(c.width_mm, front.width / front.height), name).toBeNull();
    }
  });

  it("refuses a portrait picture too wide for the bed and names the widest width that fits", () => {
    // 3:4 at 250 mm: 83 ribs (249 mm) by 332 rows; 61 ribs (183 mm) by 244 rows is the largest that fits.
    const message = "The plate would be 257 x 348 mm, larger than the 260 x 260 mm bed. Use a width of 185 mm or less for this picture.";
    expect(bedProblem(250, 3 / 4)).toBe(message);
    expect(plan(picture(300, 400), 250)).toThrowError(new PlanError(message));
    expect(bedProblem(185, 3 / 4)).toBeNull();
    expect(bedProblem(186, 3 / 4)).not.toBeNull();
  });

  it("refuses a square picture at the widest width, and a plate exactly the bed's size fits", () => {
    expect(bedProblem(250, 1)).toBe("The plate would be 257 x 265 mm, larger than the 260 x 260 mm bed. Use a width of 200 mm or less for this picture.");
    expect(plannedPlateSize(200, 1)).toEqual({ pw: 206, ph: 214 });
    expect(bedProblem(200, 1)).toBeNull();
    expect(bedProblem(245, 1, { bed: [251, 258.5] })).toBe(
      "The plate would be 251 x 259 mm, larger than the 251 x 258.5 mm bed. Use a width of 191 mm or less for this picture."
    );
    // 84 ribs: 260 mm across, the bed's width exactly
    expect(plannedPlateSize(254, 4).pw).toBe(260);
    expect(bedProblem(254, 4)).toBeNull();
    expect(bedProblem(254, 4, { bed: [259.9, 260] })).not.toBeNull();
  });

  it("leaves room for the prime tower (test_view_plate's cases)", () => {
    expect(bedProblem(212, 1)).toBe(
      "The plate would be 218 x 226 mm, which leaves no room for the prime tower on the 260 x 260 mm bed. Use a width of 200 mm or less for this picture."
    );
    // the brim's outline in the archived slices' G-code (tower saved at 15, 190), grown for a fourth filament change
    const [towerRight, towerFront] = [52.85 + 0.3 + TOWER_AT[0] - 15, 182.69 + TOWER_AT[1] - 190];
    for (let pw = 20; pw <= 262; pw += 3) {
      for (let ph = 20; ph <= 262; ph += 3) {
        const at = placePlate(pw, ph);
        if (!at) expect((pw > 207 && ph > 179.5) || Math.max(pw, ph) > 260, `${pw} x ${ph}`).toBe(true);
        else {
          expect(at[0] >= 0 && at[1] >= 0 && at[0] + pw <= 260 && at[1] + ph <= 260, `${pw} x ${ph} on the bed`).toBe(true);
          expect(at[0] > towerRight + 2.5 || at[1] + ph < towerFront - 2.5, `${pw} x ${ph} clears the tower`).toBe(true);
        }
      }
    }
    expect(placePlate(107, 82)).toEqual([76.5, 89]);
    expect(placePlate(173, 181)).toEqual([53, 39.5]);
    expect(placePlate(257, 140)).toEqual([1.5, 39.5]);
  });

  it("refuses a 1:10 picture at any width, quickly and without allocating its raster", () => {
    // At 100 mm the raster would be 990 x 9900 px per channel; the check runs before it.
    const message = "This picture is too tall for the bed at any width.";
    const t0 = performance.now();
    expect(plan(picture(10, 100), 100)).toThrowError(new PlanError(message));
    expect(performance.now() - t0, "ms").toBeLessThan(1000);
    expect(bedProblem(40, 1 / 10)).toBe(message);
  });

  it("checks a wide plate's width too", () => {
    expect(bedProblem(250, 4)).toBeNull();
    expect(bedProblem(256, 4)).toBe("The plate would be 263 x 80 mm, larger than the 260 x 260 mm bed. Use a width of 254 mm or less for this picture.");
  });

  it("says what make_image_plate.py says for the same picture (test_view_plate's bed cases)", () => {
    expect(bedProblem(100, 1 / 3)).toBe("The plate would be 107 x 313 mm, larger than the 260 x 260 mm bed. Use a width of 83 mm or less for this picture.");
    expect(plannedPlateSize(83, 1 / 3)).toEqual({ pw: 89, ph: 259 });
    expect(plannedPlateSize(84, 1 / 3)).toEqual({ pw: 92, ph: 268 });
    expect(bedProblem(300, 4)).toBe("The plate would be 308 x 91 mm, larger than the 260 x 260 mm bed. Use a width of 254 mm or less for this picture.");
    expect(bedProblem(100, 1 / 3, { rowMm: 0.8 })).toBe(
      "The plate would be 107 x 312.8 mm, larger than the 260 x 260 mm bed. Use a width of 83 mm or less for this picture."
    );
    expect(bedProblem(252, 4)).toBeNull();
  });

  it("writes sizes with at most one decimal, rounding half up as make_image_plate.mm does", () => {
    expect(formatMm(260)).toBe("260");
    expect(formatMm(52.5)).toBe("52.5");
    expect(formatMm(1006.04)).toBe("1006");
    expect(formatMm(0.25)).toBe("0.3");
    expect(formatMm(313.75)).toBe("313.8");
    expect(formatMm(1.04)).toBe("1");
  });
});
