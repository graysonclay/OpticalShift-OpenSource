// End to end through the public API with the app's own model: pictures in, plan, preview and 3MF out. The plan is
// the one the Python planner made for the same pictures (golden case a); the preview and the worker-facing calls
// are exercised as the workspace uses them. Everything compared is [sim] or geometry.
import { describe, expect, it } from "vitest";
import { srgb8 } from "../opticalshift/color";
import { planOpticalShift, plateImage, renderTilt, writeOpticalShift3mf } from "../opticalshift/index";
import { EXAMPLE_SPOOLS } from "../opticalshift/spools";
import { diffJson, loadCase, readJson, sha256, unzip3mf } from "./helpers";

const c = loadCase("a-front-caps");

describe("OpticalShift end to end on the open model", () => {
  const p = c.pictures();
  const want = c.plan();
  const res = planOpticalShift({ front: p.front, tilt: p.tilt, spools: EXAMPLE_SPOOLS, widthMm: c.width_mm, options: { ...c.options, name: c.name, sources: want.sources } });

  it("plans the pictures as the Python planner does", () => {
    const plan = res.plan.json as unknown as Record<string, any>;
    expect(res.warnings).toEqual([]);
    for (const k of ["title", "evidence", "optics", "spools", "geometry", "behind", "tilt_fit", "caps", "targets", "sources", "stacks"]) {
      expect(diffJson(plan[k], want[k]), k).toEqual([]);
    }
    expect(plan.panels[0].cap).toEqual(want.panels[0].cap);
    expect(plan.panels[0].floor).toEqual(want.panels[0].floor);
    expect(diffJson(plan.lin, want.lin, 1.5e-6)).toEqual([]);
    expect(diffJson(plan.sim, want.sim, 0.05), "sim scores, to their 2 printed places").toEqual([]);
  });

  it("reports the plate's size, layers, swaps and filament", () => {
    const g = want.geometry;
    expect(res.stats.sizeMm.slice(0, 2)).toEqual([c.layout().PW, c.layout().PH]);
    expect(res.stats.layers).toBe(4 + g.floor_layers + g.rib_layers);
    expect(res.stats.swaps).toBeGreaterThan(g.rib_layers);
    expect(res.stats.grams.model).toBeGreaterThan(1);
    expect(res.stats.grams.perSlot).toHaveLength(5);
  });

  it("writes the same 3MF twice, and the files the Python writes for that plan", () => {
    const bytes = writeOpticalShift3mf(res.plan);
    expect(sha256(writeOpticalShift3mf(res.plan))).toBe(sha256(bytes));
    const files = unzip3mf(bytes);
    const golden = readJson<{ files_sha256: Record<string, string> }>(c.file("threemf.json")).files_sha256;
    expect(Object.keys(files)).toEqual(Object.keys(golden));
    for (const name of ["[Content_Types].xml", "_rels/.rels", "3D/_rels/3dmodel.model.rels", "3D/3dmodel.model", "Metadata/project_settings.config"]) {
      expect(sha256(files[name]), name).toBe(golden[name]);
    }
  });

  it("draws the tilt preview for the slider: right size, opaque, quick, and close to the exact picture at 45 degrees", () => {
    const im = plateImage(res.plan.json, res.plan.view, 45, "period");
    const px = renderTilt(res.plan, 45, im.width, im.height);
    expect(px.length).toBe(im.width * im.height * 4);
    let sum = 0;
    for (let i = 0; i < im.width * im.height; i += 1) {
      expect(px[4 * i + 3]).toBe(255);
      for (let k = 0; k < 3; k += 1) sum += Math.abs(px[4 * i + k] - srgb8(im.lin[3 * i + k]));
    }
    expect(sum / (im.width * im.height * 3), "mean 8-bit difference").toBeLessThan(1);
    const t0 = performance.now();
    for (let a = -60; a <= 60; a += 5) expect(renderTilt(res.plan, a, 600, 300).length).toBe(600 * 300 * 4);
    expect((performance.now() - t0) / 25, "ms per frame").toBeLessThan(1000);
  });

  it("shows the two tilt pictures from the two sides of a split plate", () => {
    const b = loadCase("b-split-tilt");
    const bp = b.pictures();
    const split = planOpticalShift({ front: bp.front, tilt: bp.tilt, tiltRight: bp.tiltRight, spools: EXAMPLE_SPOOLS, widthMm: b.width_mm, options: { ...b.options, name: b.name } });
    const left = renderTilt(split.plan, 45, 300, 150);
    const right = renderTilt(split.plan, -45, 300, 150);
    let differ = 0;
    for (let i = 0; i < left.length; i += 4) if (Math.abs(left[i] - right[i]) + Math.abs(left[i + 1] - right[i + 1]) + Math.abs(left[i + 2] - right[i + 2]) > 24) differ += 1;
    expect(differ / (left.length / 4), "share of pixels that differ between the sides").toBeGreaterThan(0.2);
  });
});
