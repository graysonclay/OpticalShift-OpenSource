// The OpticalShift planner in a worker: planning (seconds for a split tilt) and writing the 3MF stay off the UI thread.
import { planOpticalShift, writeOpticalShift3mf, type OpticalShiftPlan, type OpticalShiftResult } from "../opticalshift";
import { PictureStore, type PlannerPicture } from "./pictureStore";

export type { PlannerPicture };

export type PlannerWorkerRequest =
  | {
      type: "plan";
      id: number;
      front: PlannerPicture;
      tilt: PlannerPicture;
      tiltRight: PlannerPicture | null;
      /** The picture keys to keep after this plan; every other kept picture is dropped. */
      keep: number[];
      spools: unknown;
      widthMm: number;
    }
  | { type: "write"; id: number; plan: OpticalShiftPlan };

export type PlannerWorkerReply =
  | { type: "progress"; id: number; message: string }
  | { type: "planned"; id: number; result: OpticalShiftResult }
  | { type: "written"; id: number; bytes: Uint8Array }
  | { type: "error"; id: number; message: string };

const store = new PictureStore();
const post = (reply: PlannerWorkerReply, transfer: Transferable[] = []) => (self as unknown as Worker).postMessage(reply, transfer);

self.onmessage = (event: MessageEvent<PlannerWorkerRequest>) => {
  const request = event.data;
  try {
    if (request.type === "plan") {
      const front = store.resolve(request.front);
      const tilt = store.resolve(request.tilt);
      const tiltRight = request.tiltRight ? store.resolve(request.tiltRight) : null;
      store.keepOnly(request.keep);
      const result = planOpticalShift({
        front,
        tilt,
        tiltRight,
        spools: request.spools,
        widthMm: request.widthMm,
        options: { onProgress: (message) => post({ type: "progress", id: request.id, message }) }
      });
      post({ type: "planned", id: request.id, result });
    } else {
      const bytes = writeOpticalShift3mf(request.plan);
      post({ type: "written", id: request.id, bytes }, [bytes.buffer as ArrayBuffer]);
    }
  } catch (cause) {
    post({ type: "error", id: request.id, message: cause instanceof Error ? cause.message : String(cause) });
  }
};
