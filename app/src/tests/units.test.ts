// Unit tests: spool-set validation (the same checks and messages as spools.py), XML escaping in the 3MF, the
// Python float semantics the port relies on, the front-strip width check, and that the app's copies of shared
// data match the Python tree's.
import { describe, expect, it } from "vitest";
import { frontStripTooNarrow, buildPlate, overlaps, Plate } from "../opticalshift/plate";
import { fitTilt, planFromTargets, PlanError } from "../opticalshift/planner";
import { npMean, npPairwiseSum, npPercentile, pyFixed, pyFloorDiv, pyJsonDumps, pyMod, pyRepr, pyRound, roundHalfEven } from "../opticalshift/pyfloat";
import shellSettings from "../opticalshift/shell/kobraX5slotProjectSettings.json";
import { checkSpools, EXAMPLE_SPOOLS, formatG, spoolLabels, SpoolSetError } from "../opticalshift/spools";
import { escapeXmlAttr, threeMfFiles } from "../opticalshift/threemf";
import { loadCase, readJson, replayOracle, repoPath } from "./helpers";

const P = EXAMPLE_SPOOLS;
const withSpool = (c: "cyan" | "magenta" | "yellow" | "black" | "white", patch: Record<string, unknown>) => {
  const s = JSON.parse(JSON.stringify(P));
  for (const [k, v] of Object.entries(patch)) {
    if (v === undefined) delete s[c][k];
    else s[c][k] = v;
  }
  return s;
};
const golden = loadCase("a-front-caps");

describe("spool sets (spools.py)", () => {
  const errors: [string, unknown, string][] = [
    ["not an object", [1, 2], "a spool set is a JSON object with cyan, magenta, yellow, black and white"],
    [
      "missing channels",
      { name: P.name, cyan: P.cyan, magenta: P.magenta, yellow: P.yellow },
      "the spool set has no black, white: OpticalShift needs all five channels (black lies under every cap and on the base; white is one of the wall and cap colours)"
    ],
    ["channel not an object", { ...P, cyan: "#3A9AD9" }, "cyan: must be an object with hex and td"],
    ["short hex", withSpool("magenta", { hex: "#12345" }), "magenta: hex must look like #RRGGBB, not '#12345'"],
    ["hex word", withSpool("magenta", { hex: "pink" }), "magenta: hex must look like #RRGGBB, not 'pink'"],
    ["td text", withSpool("yellow", { td: "thin" }), "yellow: td must be a number, not 'thin'"],
    ["td missing", withSpool("yellow", { td: undefined }), "yellow: td must be a number, not None"],
    ["td too big", withSpool("black", { td: 25 }), "black: td 25.0 is outside 0.05-20.0"],
    ["td too small", withSpool("white", { td: 0.01 }), "white: td 0.01 is outside 0.05-20.0"]
  ];
  for (const [name, input, message] of errors) {
    it(`rejects ${name} with the Python's message`, () => {
      expect(() => checkSpools(input)).toThrowError(new SpoolSetError(message));
    });
  }

  it("accepts the example set unchanged, and it is the Python tree's example file", () => {
    expect(checkSpools(P)).toEqual(P);
    const { note, ...file } = readJson(repoPath("research/colorshift/spools/example-5slot.json"));
    expect(typeof note).toBe("string");
    expect(checkSpools(file)).toEqual(P);
  });

  it("normalises like the Python: td text that is a number, lower-case hex without #, blank names", () => {
    expect(checkSpools(withSpool("cyan", { td: "3.5" })).cyan).toEqual({ name: "Blue", hex: "#3A9AD9", td: 3.5 });
    const ok = checkSpools({ ...withSpool("cyan", { hex: "3a9ad9", name: "" }), name: "" });
    expect(ok.name).toBe("Custom set");
    expect(ok.cyan).toEqual({ name: "Cyan", hex: "#3A9AD9", td: 8 });
  });

  it("labels slots as spools.labels does (TD in :g format)", () => {
    expect(spoolLabels(P)).toEqual(["Blue #3A9AD9 TD 8", "Pink #E8708A TD 8", "Yellow #F5D400 TD 8", "Black #202020 TD 0.4", "White #F4F4F4 TD 3"]);
    expect([formatG(20), formatG(0.05), formatG(1 / 3), formatG(1e-5)]).toEqual(["20", "0.05", "0.333333", "1e-05"]);
  });
});

describe("3MF names and settings", () => {
  it("escapes names and titles like xml.sax.saxutils.escape with quotes, and drops characters XML cannot hold", () => {
    expect(escapeXmlAttr(`Tom & Jerry's <"Blue">`)).toBe("Tom &amp; Jerry's &lt;&quot;Blue&quot;&gt;");
    expect(escapeXmlAttr("Bell\u0007 Blue\uFFFF")).toBe("Bell Blue");
    expect(escapeXmlAttr("Café 🎨")).toBe("Café 🎨");
  });

  it("writes escaped spool names into the parts and the spool colours into the slots", () => {
    const plan = golden.plan();
    plan.title = 'OpticalShift "A & B"';
    plan.spools = checkSpools({ ...withSpool("cyan", { name: 'Sky <"Blue"> & Co', hex: "#1188ff" }), name: "Mine" });
    const { plate, size } = buildPlate(plan);
    const { files } = threeMfFiles(plate, size, plan);
    expect(files["Metadata/model_settings.config"]).toContain('value="OpticalShift Sky &lt;&quot;Blue&quot;&gt; &amp; Co"');
    expect(files["3D/3dmodel.model"]).toContain('<metadata name="Title">OpticalShift &quot;A &amp; B&quot;</metadata>');
    const ps = JSON.parse(files["Metadata/project_settings.config"]);
    expect(ps.filament_colour).toEqual(["#1188FF", "#E8708A", "#F5D400", "#202020", "#F4F4F4"]);
    expect(ps.default_filament_colour).toEqual(ps.filament_colour);
    expect(ps.sparse_infill_density).toBe("100%");
  });

  it("refuses a plate whose tools do not fit the 5-slot shell", () => {
    const plate = new Plate([0, 1, 2, 3, 4, 5]);
    plate.box(5, 0, 0, 1, 1, 0, 1);
    expect(() => threeMfFiles(plate, [10, 10], golden.plan())).toThrow(/tool 5 has no slot name/);
  });

  it("carries the same Kobra X shell as the Python tree", () => {
    expect(shellSettings).toEqual(readJson(repoPath("research/colorshift/source-settings-5slot/Metadata/project_settings.config")));
  });
});

describe("Python float semantics", () => {
  it("rounds half to even like Python", () => {
    expect([0.5, 1.5, 2.5, -0.5, -1.5, 2.4999999].map(roundHalfEven)).toEqual([0, 2, 2, -0, -2, 2]);
    expect([pyRound(0.125, 2), pyRound(0.375, 2), pyRound(2.675, 2), pyRound(1.005, 2)]).toEqual([0.12, 0.38, 2.67, 1]);
    expect([pyFixed(0.03125, 4), pyFixed(0.09375, 4), pyFixed(130.00005, 4)]).toEqual(["0.0312", "0.0938", "130.0000"]);
  });

  it("floor-divides, takes modulo and prints floats like Python", () => {
    expect([pyFloorDiv(1, 0.1), pyFloorDiv(100, 3), pyFloorDiv(47.5, 3), pyFloorDiv(-7, 2)]).toEqual([9, 33, 15, -4]);
    expect([pyMod(-30, 360), pyMod(390, 360)]).toEqual([330, 30]);
    expect([pyRepr(80), pyRepr(0.2), pyRepr(1e-7), pyRepr(-0)]).toEqual(["80.0", "0.2", "1e-07", "-0.0"]);
    expect(pyJsonDumps({ a: ["x", "é"], b: [], c: {} }, 1)).toBe('{\n "a": [\n  "x",\n  "\\u00e9"\n ],\n "b": [],\n "c": {}\n}');
  });

  it("sums and takes percentiles like numpy", () => {
    const v = Array.from({ length: 1000 }, (_, i) => 0.1 * ((i * 7919) % 1000) + 1e-3);
    let seq = 0;
    for (const x of v) seq += x;
    expect(npPairwiseSum(v)).toBeCloseTo(seq, 9);
    expect(npMean([1, 2, 3, 4])).toBe(2.5);
    expect(npPercentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90)).toBeCloseTo(9.1, 12);
  });
});

describe("plate checks", () => {
  it("checks a plate with more boxes than fit on the call stack", () => {
    const plate = new Plate();
    // Far more than a call can take as arguments. The first box overlaps the last one, and nothing else does.
    const n = 300_000;
    for (let i = 0; i < n; i += 1) plate.box(0, 2 * (i % 600), 2 * Math.floor(i / 600), 1, 1, 0, 1);
    plate.box(1, 0.5, 0.5, 1, 1, 0, 1);
    expect(overlaps(plate)).toEqual([[0, n]]);
  });

  it("finds the narrowest plate whose front-strip marks do not overlap", () => {
    expect(frontStripTooNarrow(7, 3, "1")).toBe(24);
    expect(frontStripTooNarrow(8, 3, "1")).toBeNull();
    expect(frontStripTooNarrow(33, 3, "4")).toBeNull();
  });

  it("refuses a too-narrow plate and an unknown label before asking for any colour", () => {
    const t = golden.targets();
    const narrow = { ...t, geometry: { ...t.geometry, n_ribs: 7 } };
    const oracle = replayOracle(golden.responses());
    expect(() => planFromTargets(narrow, oracle, P)).toThrowError(
      new PlanError("21 mm is too narrow for the front-strip marks (the label would overlap the UP arrow): make the plate at least 24 mm wide")
    );
    expect(() => planFromTargets(t, oracle, P, { label: "7" })).toThrow(/label must be one of 1 2 3 4/);
    expect(() => planFromTargets(t, oracle, P, { capFreeDe: -1 })).toThrow(/capFreeDe must be 0 or more/);
    expect(oracle.requests).toHaveLength(0);
  });
});

describe("tilt lightness fit (test_view_plate's cases)", () => {
  const fit = (...row: string[]) => fitTilt([row], 40, 78, "lightness")[0].map((lab) => lab[0]);
  const flat = (hex: string, n = 4): string[] => Array(n).fill(hex);

  it("never stretches a picture that already fits the walls' range", () => {
    for (const l of fit(...flat("#ffffff"))) expect(l).toBeCloseTo(77, 6);
    for (const l of fit(...flat("#000000"))) expect(l).toBeCloseTo(41, 6);
    for (const l of fit(...flat("#848484"))) expect(l).toBeCloseTo(55.1, 1);
    const marked = fit(...flat("#ffffff", 300), "#000000");
    expect(marked[0]).toBeCloseTo(77, 6);
    expect(marked[300]).toBeCloseTo(41, 6);
    const [light, dark] = fit("#f5f5f5", "#f4f4f4");
    expect(light).toBeLessThanOrEqual(77);
    expect(light).toBeGreaterThan(dark);
    expect(dark).toBeGreaterThan(76.5);
  });

  it("squeezes a picture with more contrast than the walls reach", () => {
    const [black, grey, white] = fit("#000000", "#808080", "#ffffff");
    expect(black).toBeCloseTo(41, 6);
    expect(grey).toBeCloseTo(41 + 36 * 0.53585, 2);
    expect(white).toBeCloseTo(77, 6);
  });

  it("never turns light and dark round, however little the walls reach", () => {
    for (const hi of [40, 40.5, 41, 41.9, 42, 43]) {
      for (const row of [["#000000", "#808080", "#ffffff"], ["#f5f5f5", "#f7f7f7", "#f9f9f9"]]) {
        const [a, b, c] = fitTilt([row], 40, hi, "lightness")[0].map((lab) => lab[0]);
        expect(a).toBeGreaterThanOrEqual(40);
        expect(b).toBeGreaterThanOrEqual(a);
        expect(c).toBeGreaterThanOrEqual(b);
        expect(c).toBeLessThanOrEqual(hi);
      }
    }
  });
});
