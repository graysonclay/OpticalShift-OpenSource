// The OpticalShift workspace talks to the planner (src/opticalshift/) only through this file.
// Planning and 3MF writing run in a worker (a split-tilt plan takes several seconds); the tilt
// preview is a pure function and runs here, on every slider move.
// Only the light modules here: the planner and the optics model load in the worker, not on the UI thread.
import type { OpticalShiftPlan as PlannerPlan } from "../opticalshift";
import { renderTiltRgba } from "../opticalshift/preview";
import { CHANNELS, EXAMPLE_SPOOLS, TD_RANGE as PLANNER_TD_RANGE, type SpoolSet } from "../opticalshift/spools";
import type { PlannerWorkerReply, PlannerWorkerRequest } from "./plannerWorker";

export const SPOOL_CHANNELS = CHANNELS;
export type SpoolChannel = (typeof CHANNELS)[number];
export type { SpoolSet };

/** TD outside this range is refused (the planner's own check, spools.ts). */
export const TD_RANGE = { min: PLANNER_TD_RANGE[0], max: PLANNER_TD_RANGE[1] } as const;

/** The set the workspace opens with: placeholder values, to be replaced with the loaded spools' hex and TD. */
export const DEFAULT_SPOOLS: SpoolSet = EXAMPLE_SPOOLS;

/** What each slot is used for. Tool t prints from slot t + 1. */
export const SLOT_ROLES: Record<SpoolChannel, string> = {
  cyan: "Slot 1",
  magenta: "Slot 2",
  yellow: "Slot 3 · front strip",
  black: "Slot 4 · under caps and base",
  white: "Slot 5"
};

export type OpticalShiftInputs = {
  front: ImageData;
  tilt: ImageData;
  tiltRight?: ImageData;
  spools: SpoolSet;
  widthMm: number;
};

export type OpticalShiftStats = {
  widthMm: number;
  /** Along the ribs (the picture's height on the plate). */
  heightMm: number;
  layers: number;
  swaps: number;
  /** Minutes, when the planner can estimate it (it cannot: time depends on the slicer profile). */
  printMinutes?: number;
  /** Filament in the model itself, no purge or wipe tower. */
  grams?: number;
};

export type OpticalShiftPlan = {
  plan: PlannerPlan;
  warnings: string[];
  stats: OpticalShiftStats;
};

export type ViewSide = "left" | "right";

export interface OpticalShiftPlanner {
  plan(inputs: OpticalShiftInputs, onProgress?: (message: string) => void): Promise<OpticalShiftPlan>;
  /** The simulated look at angleDeg (0 = straight on) towards side, as RGBA. [sim] */
  render(plan: OpticalShiftPlan, angleDeg: number, side: ViewSide, width: number, height: number): ImageData;
  write3mf(plan: OpticalShiftPlan): Promise<Uint8Array>;
}

/** A spool set the planner accepts: every hex six digits, every TD inside TD_RANGE. */
export function spoolSetProblem(set: SpoolSet): string | null {
  for (const channel of SPOOL_CHANNELS) {
    const spool = set[channel];
    if (!/^#[0-9a-f]{6}$/i.test(spool.hex)) return `${spool.name}: enter a six-digit hex colour.`;
    if (!(spool.td >= TD_RANGE.min && spool.td <= TD_RANGE.max)) return `${spool.name}: TD must be between ${TD_RANGE.min} and ${TD_RANGE.max}.`;
  }
  return null;
}

/** One planner worker, started on first use. A new plan request cancels an unfinished one by restarting it. */
class WorkerPlanner implements OpticalShiftPlanner {
  private worker: Worker | null = null;
  private nextId = 1;
  private pending = new Map<number, { resolve: (reply: PlannerWorkerReply) => void; reject: (error: Error) => void; onProgress?: (message: string) => void }>();
  private planId: number | null = null;

  private start(): Worker {
    if (this.worker) return this.worker;
    const worker = new Worker(new URL("./plannerWorker.ts", import.meta.url), { type: "module" });
    worker.onmessage = (event: MessageEvent<PlannerWorkerReply>) => {
      const reply = event.data;
      const waiting = this.pending.get(reply.id);
      if (!waiting) return;
      if (reply.type === "progress") {
        waiting.onProgress?.(reply.message);
        return;
      }
      this.pending.delete(reply.id);
      if (reply.type === "error") waiting.reject(new Error(reply.message));
      else waiting.resolve(reply);
    };
    worker.onerror = (event) => this.stop(new Error(event.message || "The OpticalShift planner stopped unexpectedly."));
    this.worker = worker;
    return worker;
  }

  private stop(reason: Error) {
    this.worker?.terminate();
    this.worker = null;
    for (const waiting of this.pending.values()) waiting.reject(reason);
    this.pending.clear();
    this.planId = null;
  }

  private request(message: PlannerWorkerRequest, onProgress?: (message: string) => void, transfer: Transferable[] = []): Promise<PlannerWorkerReply> {
    const worker = this.start();
    return new Promise((resolve, reject) => {
      this.pending.set(message.id, { resolve, reject, onProgress });
      worker.postMessage(message, transfer);
    });
  }

  async plan(inputs: OpticalShiftInputs, onProgress?: (message: string) => void): Promise<OpticalShiftPlan> {
    // Planning is synchronous inside the worker, so an unfinished plan can only be stopped by restarting it.
    if (this.planId !== null) this.stop(new Error("superseded"));
    const id = this.nextId++;
    this.planId = id;
    const image = (data: ImageData) => ({ width: data.width, height: data.height, data: data.data });
    const reply = await this.request(
      { type: "plan", id, front: image(inputs.front), tilt: image(inputs.tilt), tiltRight: inputs.tiltRight ? image(inputs.tiltRight) : null, spools: inputs.spools, widthMm: inputs.widthMm },
      onProgress
    );
    if (this.planId === id) this.planId = null;
    if (reply.type !== "planned") throw new Error("The OpticalShift planner sent an unexpected reply.");
    const { plan, warnings, stats } = reply.result;
    return {
      plan,
      warnings,
      stats: { widthMm: stats.sizeMm[0], heightMm: stats.sizeMm[1], layers: stats.layers, swaps: stats.swaps, grams: stats.grams.model }
    };
  }

  render(plan: OpticalShiftPlan, angleDeg: number, side: ViewSide, width: number, height: number): ImageData {
    const signed = side === "right" ? -angleDeg : angleDeg;
    const rgba = renderTiltRgba(plan.plan.json, plan.plan.view, signed, width, height);
    return new ImageData(new Uint8ClampedArray(rgba), width, height);
  }

  async write3mf(plan: OpticalShiftPlan): Promise<Uint8Array> {
    const reply = await this.request({ type: "write", id: this.nextId++, plan: plan.plan });
    if (reply.type !== "written") throw new Error("The OpticalShift planner sent an unexpected reply.");
    return reply.bytes;
  }
}

let connected: OpticalShiftPlanner | null = typeof Worker === "function" ? new WorkerPlanner() : null;

/** Tests swap in their own planner here. */
export function connectOpticalShiftPlanner(planner: OpticalShiftPlanner | null): void {
  connected = planner;
}

export function opticalShiftPlanner(): OpticalShiftPlanner | null {
  return connected;
}
