// Parity with the golden cases (golden/, written by scripts/colorshift/make_app_golden.py from the Python planner
// on the open hex + TD model). For each case the app must: prepare the same targets from the same pictures; send
// the optics provider the same two requests; plan the same plan from the recorded replies (exact for indices and
// choices, |d| <= 1e-9 for floats); answer the requests the same way with its own copy of the model; and write a
// 3MF with the same files. Everything compared is [sim] or geometry.
import { describe, expect, it } from "vitest";
import { openOracle, spoolFilaments, type OracleResponse, type OracleStack } from "../opticalshift/oracle";
import { planFromTargets, type PlanResult } from "../opticalshift/planner";
import { checkSpools } from "../opticalshift/spools";
import { prepare } from "../opticalshift/targets";
import { writePlate3mf } from "../opticalshift/threemf";
import { CASES, diffJson, loadCase, readJson, replayOracle, sha256, unzip3mf } from "./helpers";

/** Walls equal, except where the left and right targets tie exactly and numpy's argsort kept the other of two
 * equal-cost walls; returns how many such ties differ. */
function compareWalls(res: PlanResult, want: number[][][][]): number {
  const got = res.plan.panels[0].wall;
  let ties = 0;
  want.forEach((row, r) =>
    row.forEach((w, q) => {
      if (JSON.stringify(got[r][q]) === JSON.stringify(w)) return;
      const [tl, tr] = res.wallTargets(r, q);
      expect(tl, `wall ${r},${q} differs where the targets do not tie`).toEqual(tr);
      expect(Math.abs(res.wallCost(r, q, got[r][q]) - res.wallCost(r, q, w)), `wall cost at ${r},${q}`).toBeLessThanOrEqual(1e-9);
      ties += 1;
    })
  );
  return ties;
}

/** Linear colours agree to the 6 places a reply carries (one unit in the last place for rounding at a tie). */
const LIN_TOL = 1.5e-6;

for (const key of CASES) {
  const c = loadCase(key);
  describe(`golden case ${key}`, () => {
    it("prepares the same targets from the pictures", () => {
      const want = c.targets();
      const p = c.pictures();
      const got = prepare(p.front, p.tilt, p.tiltRight, { widthMm: c.width_mm });
      expect(diffJson(got.geometry, want.geometry, 0)).toEqual([]);
      expect(diffJson(got.targets, want.targets, 0)).toEqual([]);
    });

    it("asks the same questions and plans the same plan from the recorded replies", () => {
      const plan = c.plan();
      const oracle = replayOracle(c.responses());
      const res = planFromTargets(c.targets(), oracle, plan.spools, { ...c.options, name: c.name, sources: plan.sources });
      const requests = c.requests();
      expect(oracle.requests).toHaveLength(2);
      oracle.requests.forEach((r, i) => {
        // the Python writes the spool set into each request as `filaments`; the app's oracle is built for its spools
        const { filaments, ...rest } = requests[i];
        expect(diffJson(r, rest, 0), `request ${i + 1}`).toEqual([]);
        expect(filaments).toEqual(spoolFilaments(checkSpools(plan.spools)));
      });
      const got = res.plan as unknown as Record<string, unknown>;
      expect(Object.keys(got).sort()).toEqual(Object.keys(plan).sort());
      for (const k of Object.keys(plan)) if (k !== "panels") expect(diffJson(got[k], plan[k]), k).toEqual([]);
      const gp = res.plan.panels[0] as unknown as Record<string, unknown>;
      const wp = plan.panels[0];
      for (const k of Object.keys(wp)) if (k !== "wall") expect(diffJson(gp[k], wp[k]), `panels[0].${k}`).toEqual([]);
      const ties = compareWalls(res, wp.wall);
      expect(ties).toBeLessThan(wp.wall.length * wp.wall[0].length * 0.01);
      // a black too translucent to hide the walls is a warning, not a refusal
      const through = plan.cap_through_black_dE00;
      expect(res.warnings.some((w) => w.startsWith("walls show through the caps"))).toBe(Object.values<number>(through).every((v) => v > 4));
    });

    it("answers the same requests the same way with the app's own model", () => {
      const live = openOracle(checkSpools(c.plan().spools));
      const requests = c.requests();
      c.responses().forEach((want, i) => {
        const got = live(requests[i]) as OracleResponse;
        const { floor: gf, cap: gc, ...gotRest } = got;
        const { floor: wf, cap: wc, ...wantRest } = want;
        expect(diffJson(gotRest, wantRest, LIN_TOL), `reply ${i + 1}`).toEqual([]);
        // every target gets the same stack; where two stacks tie within rounding, the colours still agree
        let other = 0;
        for (const [what, g, w] of [["floor", gf, wf], ["cap", gc, wc]] as [string, Record<string, OracleStack>, Record<string, OracleStack>][]) {
          expect(Object.keys(g).sort(), `${what} targets`).toEqual(Object.keys(w).sort());
          for (const h of Object.keys(w)) {
            if (JSON.stringify(g[h].stack) !== JSON.stringify(w[h].stack)) other += 1;
            else expect(diffJson(g[h].lin, w[h].lin, LIN_TOL), `${what} ${h}`).toEqual([]);
          }
        }
        expect(other, `reply ${i + 1}: targets given another stack`).toBe(0);
      });
    });

    it("writes a 3MF with the same files as the Python from the golden plan", () => {
      const out = writePlate3mf(c.plan());
      const want = readJson<{ files_sha256: Record<string, string> }>(c.file("threemf.json")).files_sha256;
      const got = unzip3mf(out.bytes);
      expect(Object.keys(got)).toEqual(Object.keys(want));
      for (const name of Object.keys(want)) expect(sha256(got[name]), name).toBe(want[name]);
      const layout = c.layout();
      expect([out.size[0], out.size[1], out.ox, out.oy]).toEqual([layout.PW, layout.PH, layout.ox, layout.oy]);
    });
  });
}
