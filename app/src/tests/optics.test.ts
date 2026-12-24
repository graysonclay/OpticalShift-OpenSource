// The open hex + TD model (optics.ts): the same properties scripts/colorshift/test_optics.py checks in the Python.
import { describe, expect, it } from "vitest";
import { de2000, labV, toHex, toLin } from "../opticalshift/color";
import { openOracle, opticsInfo, spoolFilaments } from "../opticalshift/oracle";
import { allStacks, BLACK, coefficients, Model, MODEL, nearest, onBlack, oracle, runStacks } from "../opticalshift/optics";
import { EXAMPLE_SPOOLS } from "../opticalshift/spools";

const filaments = spoolFilaments(EXAMPLE_SPOOLS);
const model = new Model(filaments);
const REQUEST = { floor_targets: ["#808080", "#d04070", "#f2f2f2"], cap_targets: ["#f2f2f2", "#303030"], cap_layers: 4, bead_layers: 5, behind: [0.0, 0.2], rib_layers: 36 };
const thick = (tool: number, n: number) => new Array<number>(n).fill(tool);

describe("the open layer model", () => {
  it("follows the documented formula", () => {
    const { k, s } = coefficients([0, 0.5, 1], 10);
    [0.21, 0.21 + 0.65, 0.21 + 1.3].forEach((v, c) => expect(s[c]).toBeCloseTo(v, 12));
    [0.96 ** 2 / 0.08, 0.48 ** 2 / 1.04, 0.015 ** 2 / 1.97].forEach((v, c) => expect(k[c] / s[c]).toBeCloseTo(v, 10));
    coefficients([0, 0.5, 1], 2.5).s.forEach((v, c) => expect(v).toBeCloseTo(2 * s[c], 12));
    expect(() => coefficients([0.5, 0.5, 0.5], 0)).toThrow(/TD must be positive/);
  });

  it("shows a filament's hex through a thick stack, and black with its surface shine", () => {
    filaments.forEach((f, t) => {
      const lin = model.predict(thick(t, 1000), [0, 0, 0]);
      if (t === BLACK) expect(lin[0]).toBeCloseTo(0.04 + 0.96 * toLin(f.hex)[0], 6);
      else expect(de2000(labV(lin), labV(toLin(f.hex))), f.name).toBeLessThan(3);
    });
  });

  it("is more opaque at a lower TD, for white too", () => {
    const m = new Model([2, 6].map((td) => ({ hex: "#ffffff", td })));
    expect(m.t[0][0]).toBeLessThan(m.t[1][0]);
  });

  it("conserves energy, and a lower TD is more opaque", () => {
    model.r.forEach((r, i) => r.forEach((v, c) => {
      expect(v).toBeGreaterThanOrEqual(0);
      expect(model.t[i][c]).toBeGreaterThanOrEqual(0);
      expect(v + model.t[i][c]).toBeLessThanOrEqual(1 + 1e-12);
    }));
    const clear = new Model([{ ...filaments[0], td: 20 }]);
    const dense = new Model([{ ...filaments[0], td: 1 }]);
    clear.t[0].forEach((v, c) => expect(v).toBeGreaterThan(dense.t[0][c]));
  });

  it("stays finite for extreme colours", () => {
    const m = new Model([{ hex: "#000000", td: 0.1 }, { hex: "#ffffff", td: 50 }, { hex: "#ffff00", td: 5 }]);
    for (const v of [...m.r.flat(), ...m.t.flat()]) expect(Number.isFinite(v)).toBe(true);
  });

  it("returns the backing for an empty stack", () => {
    expect(model.predict([], [0.2, 0.3, 0.4])).toEqual([0.2, 0.3, 0.4]);
  });
});

describe("the stack search", () => {
  const back = model.predict(thick(BLACK, 40), [0, 0, 0]);

  it("builds the candidates the Python builds", () => {
    expect(allStacks(5, 4)).toHaveLength(5 + 25 + 125 + 625);
    expect(allStacks(2, 2)).toEqual([[0], [1], [0, 0], [0, 1], [1, 0], [1, 1]]);
    const runs = runStacks(5, 12);
    expect(runs).toHaveLength(5 * 12 + 20 * 66 + 80 * 220);
    expect(new Set(runs.map((s) => s.join(","))).size).toBe(runs.length);
    expect(runs.every((s) => s.length >= 1 && s.length <= 12 && s.filter((t, i) => i > 0 && t !== s[i - 1]).length <= 2)).toBe(true);
    expect(runStacks(2, 2)).toEqual([[0], [0, 0], [1], [1, 1], [0, 1], [1, 0]]);
  });

  it("never starts a stack on black with black, unless it is black alone", () => {
    const kept = onBlack(allStacks(5, 4), BLACK);
    expect(kept).toContainEqual([BLACK]);
    expect(kept.every((s) => s.length === 1 || s[0] !== BLACK)).toBe(true);
    const a = model.predict([3, 3, 0, 1], back);
    const b = model.predict([0, 1], back);
    a.forEach((v, c) => expect(Math.abs(v - b[c])).toBeLessThan(1e-6)); // what was dropped is a colour a kept stack gives
  });

  it("finds a stack that matches a reachable colour, and resolves equal candidates to the earlier stack", () => {
    const want = toHex(model.predict([4, 4, 1, 1], back));
    const hit = nearest(model, allStacks(5, 4), back, [want]).get(want)!;
    expect(de2000(labV(hit.lin), labV(toLin(want)))).toBeLessThan(0.5);
    const twin = toHex(model.predict([1, 1], back));
    for (const stacks of [[[1, 1], [2], [1, 1]], [[2], [1, 1], [1, 1]]]) {
      expect(nearest(model, stacks, back, [twin]).get(twin)!.stack).toEqual([1, 1]);
    }
  });

  it("leaves no candidate closer than the one it picks", () => {
    // Saturated targets are where another colour distance ranks the candidates wrongly.
    const stacks = onBlack(runStacks(5, 12), BLACK);
    const labs = stacks.map((s) => labV(model.predict(s, back)));
    const targets = ["#2511a2", "#000000", "#ffffff", "#ff0000", "#00ff00", "#0000ff", "#c29682", "#7f00ff", "#0a5f38", "#e6daa6"];
    const got = nearest(model, stacks, back, targets);
    for (const h of targets) {
      const t = labV(toLin(h));
      const least = labs.reduce((m, l) => Math.min(m, de2000(l, t)), Infinity);
      expect(de2000(labV(got.get(h)!.lin), t), h).toBeLessThanOrEqual(least + 1e-9);
    }
    expect(de2000(labV(got.get("#2511a2")!.lin), labV(toLin("#2511a2")))).toBeLessThan(17);
  });
});

describe("the open oracle", () => {
  const reply = oracle(REQUEST, filaments);

  it("replies with every part the planner reads", () => {
    expect(Object.keys(reply.floor).sort()).toEqual([...REQUEST.floor_targets].sort());
    expect(Object.keys(reply.cap).sort()).toEqual([...REQUEST.cap_targets].sort());
    expect(Object.values(reply.cap).every((c) => c.stack.length <= REQUEST.cap_layers)).toBe(true);
    expect(Object.values(reply.floor).every((c) => c.stack.length <= 12)).toBe(true);
    expect(Object.keys(reply.walls)).toEqual(["0.0", "0.2"]);
    expect(Object.keys(reply.walls["0.2"].pair)).toHaveLength(3 * 25);
    expect(Object.keys(reply.walls["0.2"].solid)).toHaveLength(3 * 5);
    expect(Object.keys(reply.pure_top)).toEqual(["0", "1", "2", "3", "4"]);
    expect(reply.sequences_lin).toEqual([]);
    expect(opticsInfo(reply).model).toBe(MODEL);
    expect(opticsInfo({})).toEqual({ provider: "external" });
  });

  it("hides more of the wall with more black under the cap", () => {
    const through = [1, 2, 3, 4, 5].map((k) => reply.cap_through_black_dE00[String(k)]);
    expect(through).toEqual([...through].sort((a, b) => b - a));
  });

  it("predicts any sequence on black, and gives the same reply through openOracle", () => {
    const seq = oracle({ ...REQUEST, floor_targets: [], cap_targets: [], sequences: [[0, 0, 1], [3]] }, filaments);
    const back = model.predict(thick(BLACK, 40), [0, 0, 0]);
    expect(seq.sequences_lin).toHaveLength(2);
    seq.sequences_lin![0].forEach((v, c) => expect(v).toBeCloseTo(model.predict([0, 0, 1], back)[c], 6));
    expect(openOracle(EXAMPLE_SPOOLS)(REQUEST)).toEqual(reply);
  });
});
