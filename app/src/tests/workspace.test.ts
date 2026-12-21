// The workspace's own helpers: picture limits, hex entry, the spool and field checks the screen shows, when Export is
// offered, and the worker planner's bookkeeping (with a fake Worker: no browser, no planning).
import { describe, expect, it } from "vitest";
import { canExport, parseDecimalInRange, tdFieldError, widthFieldError, type ExportState } from "../workspace/fields";
import { normalizeHex } from "../workspace/HexColorInput";
import { imageAcceptList, imageFileProblem, imageSizeProblem, MAX_FILE_BYTES, MAX_PIXELS } from "../workspace/imageInput";
import {
  DEFAULT_SPOOLS,
  opticalShiftPlanner,
  previewAspect,
  spoolSetProblem,
  TD_RANGE,
  WorkerPlanner,
  type OpticalShiftInputs,
  type OpticalShiftPlan,
  type PlannerWorkerLike
} from "../workspace/planner";
import { PictureStore } from "../workspace/pictureStore";
import type { PlannerWorkerReply, PlannerWorkerRequest } from "../workspace/plannerWorker";

describe("picture input", () => {
  it("accepts PNG, JPEG and WebP by type or by extension", () => {
    expect(imageAcceptList().split(",")).toEqual(["image/png", ".png", "image/jpeg", ".jpg", ".jpeg", "image/webp", ".webp"]);
    expect(imageFileProblem({ name: "a.png", type: "image/png", size: 10 })).toBeNull();
    expect(imageFileProblem({ name: "PHOTO.JPG", type: "", size: 10 })).toBeNull();
    expect(imageFileProblem({ name: "a.gif", type: "image/gif", size: 10 })).toMatch(/PNG, JPEG or WebP/);
  });

  it("refuses empty and oversized files and pictures, with the size in the message", () => {
    expect(imageFileProblem({ name: "a.png", type: "image/png", size: 0 })).toMatch(/empty/);
    expect(imageFileProblem({ name: "a.png", type: "image/png", size: MAX_FILE_BYTES + 1 })).toMatch(/under 64 MB/);
    expect(imageSizeProblem(4000, 3000)).toBeNull();
    expect(imageSizeProblem(0, 10)).toMatch(/no pixels/);
    expect(imageSizeProblem(MAX_PIXELS, 2)).toMatch(/megapixels/);
  });
});

describe("spool entry", () => {
  it("passes on only complete six-digit hex colours, upper-cased with a hash", () => {
    expect(normalizeHex("3a9ad9")).toBe("#3A9AD9");
    expect(normalizeHex(" #F5d400 ")).toBe("#F5D400");
    for (const bad of ["", "#fff", "#12345g", "1234567"]) expect(normalizeHex(bad)).toBeNull();
  });

  it("names what is wrong with a spool set before any planning", () => {
    expect(spoolSetProblem(DEFAULT_SPOOLS)).toBeNull();
    expect(spoolSetProblem({ ...DEFAULT_SPOOLS, black: { ...DEFAULT_SPOOLS.black, td: TD_RANGE.max + 1 } })).toBe("Black: TD must be between 0.05 and 20.");
    expect(spoolSetProblem({ ...DEFAULT_SPOOLS, white: { ...DEFAULT_SPOOLS.white, hex: "#fff" } })).toBe("White: enter a six-digit hex colour.");
  });

  it("has no planner outside a browser (it needs a Worker), so the screen says so instead of failing", () => {
    expect(opticalShiftPlanner()).toBeNull();
  });
});

describe("width and TD fields", () => {
  it("accept only numbers inside the range, with a comma or a point", () => {
    expect(parseDecimalInRange("120", 40, 250)).toBe(120);
    expect(parseDecimalInRange(" 62,5 ", 40, 250)).toBe(62.5);
    for (const bad of ["", " ", "abc", "300", "39.9", "1e9", "NaN", "Infinity", "12mm"]) expect(parseDecimalInRange(bad, 40, 250), bad).toBeNull();
  });

  it("name the range when the text is not accepted, and say nothing when it is", () => {
    expect(widthFieldError("300")).toBe("Enter a width from 40 to 250 mm.");
    expect(widthFieldError("")).toBe("Enter a width from 40 to 250 mm.");
    expect(widthFieldError("100")).toBeNull();
    expect(tdFieldError("thin", TD_RANGE)).toBe("Enter a TD from 0.05 to 20.");
    expect(tdFieldError("25", TD_RANGE)).toBe("Enter a TD from 0.05 to 20.");
    expect(tdFieldError("3,5", TD_RANGE)).toBeNull();
  });
});

describe("Export", () => {
  const inputs = {};
  const ok: ExportState = { hasPlan: true, planInputs: inputs, currentInputs: inputs, planning: false, planError: null, exporting: false, connected: true, fieldErrors: false };

  it("is offered for a finished plan of the inputs on screen", () => {
    expect(canExport(ok)).toBe(true);
  });

  it("is not offered while a change waits for its plan, while planning, after a failed plan, or with a rejected field", () => {
    expect(canExport({ ...ok, currentInputs: {} }), "debounce: the inputs changed, no new plan yet").toBe(false);
    expect(canExport({ ...ok, planning: true }), "planning").toBe(false);
    expect(canExport({ ...ok, planError: "The plate would be 257 x 348 mm, larger than the 260 x 260 mm bed." }), "plan error").toBe(false);
    expect(canExport({ ...ok, fieldErrors: true }), "field error").toBe(false);
    expect(canExport({ ...ok, hasPlan: false, planInputs: null }), "no plan").toBe(false);
    expect(canExport({ ...ok, exporting: true }), "already exporting").toBe(false);
    expect(canExport({ ...ok, connected: false }), "no planner").toBe(false);
  });
});

describe("simulated view", () => {
  it("takes its shape from the relief, not the plate's margins and front strip", () => {
    const plan = { plan: { json: { geometry: { n_ribs: 20, pitch: 3, n_rows: 30, row_mm: 1 } } } } as unknown as OpticalShiftPlan;
    // the relief is 60 x 30 mm; the whole plate (68 x 46 mm) would give 46 / 68
    expect(previewAspect(plan)).toBe(0.5);
  });
});

class FakeWorker implements PlannerWorkerLike {
  posted: PlannerWorkerRequest[] = [];
  terminated = false;
  onmessage: PlannerWorkerLike["onmessage"] = null;
  onerror: PlannerWorkerLike["onerror"] = null;
  postMessage(message: unknown) {
    this.posted.push(message as PlannerWorkerRequest);
  }
  terminate() {
    this.terminated = true;
  }
  reply(data: PlannerWorkerReply) {
    this.onmessage?.({ data } as MessageEvent<PlannerWorkerReply>);
  }
}

function fakePlanner() {
  const workers: FakeWorker[] = [];
  const planner = new WorkerPlanner(() => {
    const w = new FakeWorker();
    workers.push(w);
    return w;
  });
  return { planner, workers };
}

const image = (w: number, h: number) => ({ width: w, height: h, data: new Uint8ClampedArray(w * h * 4) }) as unknown as ImageData;
const front = image(4, 3);
const tilt = image(4, 3);
const inputs = (widthMm = 100): OpticalShiftInputs => ({ front, tilt, spools: DEFAULT_SPOOLS, widthMm });
const planned = (id: number): PlannerWorkerReply =>
  ({ type: "planned", id, result: { plan: { json: {}, view: {} }, warnings: [], stats: { sizeMm: [68, 46, 3.8], layers: 52, swaps: 60, grams: { perSlot: [], model: 5 } } } }) as unknown as PlannerWorkerReply;
const lastId = (w: FakeWorker) => w.posted[w.posted.length - 1].id;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("worker planner", () => {
  it("forgets a failed plan, so the next plan does not restart the worker", async () => {
    const { planner, workers } = fakePlanner();
    const first = planner.plan(inputs());
    workers[0].reply({ type: "error", id: lastId(workers[0]), message: "The plate would be too big." });
    await expect(first).rejects.toThrow("The plate would be too big.");
    const second = planner.plan(inputs(90));
    expect(workers).toHaveLength(1);
    expect(workers[0].terminated).toBe(false);
    workers[0].reply(planned(lastId(workers[0])));
    await expect(second).resolves.toMatchObject({ stats: { widthMm: 68, heightMm: 46 } });
  });

  it("restarts the worker only for a plan still running, and keeps a 3MF export waiting there", async () => {
    const { planner, workers } = fakePlanner();
    const done = planner.plan(inputs());
    workers[0].reply(planned(lastId(workers[0])));
    await done;
    const running = planner.plan(inputs(90));
    const runningId = lastId(workers[0]);
    const exported = planner.write3mf({ plan: { json: {}, view: {} } } as unknown as OpticalShiftPlan);
    const writeId = lastId(workers[0]);
    let exportFailed: unknown = null;
    exported.catch((e) => { exportFailed = e; });

    const next = planner.plan(inputs(80));
    await expect(running).rejects.toThrow("superseded");
    expect(workers[0].terminated).toBe(true);
    expect(workers).toHaveLength(2);
    // the export went to the new worker before the new plan
    expect(workers[1].posted.map((m) => m.type)).toEqual(["write", "plan"]);
    expect(workers[1].posted[0].id).toBe(writeId);
    // a late reply from the stopped worker is ignored
    workers[0].reply(planned(runningId));
    const bytes = new Uint8Array([1, 2, 3]);
    workers[1].reply({ type: "written", id: writeId, bytes });
    await expect(exported).resolves.toBe(bytes);
    workers[1].reply(planned(lastId(workers[1])));
    await expect(next).resolves.toBeTruthy();
    await tick();
    expect(exportFailed).toBeNull();
  });

  it("sends each picture's pixels to a worker once", async () => {
    const { planner, workers } = fakePlanner();
    const a = planner.plan(inputs());
    const m1 = workers[0].posted[0] as Extract<PlannerWorkerRequest, { type: "plan" }>;
    expect(m1.front.image?.data).toBe(front.data);
    expect(m1.tilt.image?.data).toBe(tilt.data);
    expect(m1.keep).toEqual([m1.front.key, m1.tilt.key]);
    workers[0].reply(planned(m1.id));
    await a;
    const b = planner.plan(inputs(90));
    const m2 = workers[0].posted[1] as Extract<PlannerWorkerRequest, { type: "plan" }>;
    expect(m2.front).toEqual({ key: m1.front.key });
    expect(m2.tilt).toEqual({ key: m1.tilt.key });
    // superseded: the new worker holds no pictures, so they are sent again
    const c = planner.plan(inputs(80));
    await expect(b).rejects.toThrow("superseded");
    const m3 = workers[1].posted[0] as Extract<PlannerWorkerRequest, { type: "plan" }>;
    expect(m3.front.image?.data).toBe(front.data);
    // a new picture is sent; the old one is dropped from the keep list
    workers[1].reply(planned(m3.id));
    await c;
    const other = image(3, 4);
    const d = planner.plan({ ...inputs(), front: other });
    const m4 = workers[1].posted[1] as Extract<PlannerWorkerRequest, { type: "plan" }>;
    expect(m4.front.image?.data).toBe(other.data);
    expect(m4.tilt).toEqual({ key: m1.tilt.key });
    expect(m4.keep).toEqual([m4.front.key, m1.tilt.key]);
    workers[1].reply(planned(m4.id));
    await d;
  });

  it("keeps pictures in the worker by key and drops the ones a plan no longer uses", () => {
    const store = new PictureStore();
    const px = { width: 1, height: 1, data: new Uint8Array(4) };
    expect(store.resolve({ key: 1, image: px })).toBe(px);
    expect(store.resolve({ key: 1 })).toBe(px);
    store.resolve({ key: 2, image: px });
    store.keepOnly([2]);
    expect(store.size).toBe(1);
    expect(() => store.resolve({ key: 1 })).toThrow(/lost a picture/);
  });
});
