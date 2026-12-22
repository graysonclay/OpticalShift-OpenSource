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
    const white = coefficients([1, 1, 1], 3);
    white.k.forEach((v) => expect(v).toBeCloseTo(0.001, 12));
    expect(white.s).toBeCloseTo(0.85 + 2.2, 12);
    const { k, s } = coefficients([0, 0.5, 1], 10);
    [1.05 * -Math.log(0.01) + 0.001, 1.05 * -Math.log(0.505) + 0.001, 0.001].forEach((v, c) => expect(k[c]).toBeCloseTo(v, 12));
    expect(s).toBeCloseTo(0.85, 12);
    expect((coefficients([0, 0.5, 1], 20).k[0] - 0.001) / (k[0] - 0.001)).toBeCloseTo(0.5 ** 0.24, 12);
    expect(() => coefficients([0.5, 0.5, 0.5], 0)).toThrow(/TD must be positive/);
  });

  // Not goals: these pin two known faults, so a change that makes them worse is noticed.
  it("known fault: a thick stack drifts from the filament's hex", () => {
    filaments.forEach((f, t) => {
      expect(de2000(labV(model.predict(thick(t, 1000), [0, 0, 0])), labV(toLin(f.hex))), f.name).toBeLessThan(16);
    });
  });

  it("known fault: TD does nothing for pure white", () => {
    const m = new Model([{ hex: "#ffffff", td: 2 }, { hex: "#ffffff", td: 6 }]);
    expect(m.t[0]).toEqual(m.t[1]);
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
      expect(nearest(model, stacks, back, [twin], 1).get(twin)!.stack).toEqual([1, 1]);
    }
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
