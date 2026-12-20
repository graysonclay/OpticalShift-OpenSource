// What a plate plan asks of an optics provider, and the open provider the app uses.
//
// The planner holds no colour model. It sends one or two requests per plate (the stacks for the top image's
// colours, and the side-on colours of every rib-wall layer) and plans everything from the replies. The format is
// research/colorshift/OPTICS.md; the open model that answers it here is optics.ts.
//
// The relief is viewed from the TOP (never peeled), so stacks are top-viewed:
//   floors and caps: on the black under them (black seen through 40 layers, i.e. opaque);
//   rib walls:       a wall layer is seen side-on, through the rib's width: a horizontal stack of beads (near
//                    face, optional core, far face), each about `bead_layers` layers thick, with `behind`
//                    showing through.
// Tool indices are slot - 1: 0 cyan, 1 magenta, 2 yellow, 3 black, 4 white. Everything a reply holds is [sim].
import { Model, oracle, type Filament } from "./optics";
import { CHANNELS, type SpoolSet } from "./spools";

export type OracleRequest = {
  floor_targets?: string[];
  cap_targets?: string[];
  cap_layers: number;
  floor_layers?: number;
  bead_layers: number;
  behind: number[];
  sequences?: number[][];
  rib_layers?: number;
  /** Tool index of the black filament (default 3). */
  black_tool?: number;
};

export type OracleStack = { stack: number[]; lin: number[] };

export type OracleWalls = { pair: Record<string, number[]>; solid: Record<string, number[]> };

export type OracleResponse = {
  evidence: "[sim]";
  pure_top: Record<string, number[]>;
  sequences_lin?: number[][];
  /** The provider's own description of itself; copied into the plan. */
  optics?: Record<string, unknown>;
  black_inf: number[];
  bead_layers: number;
  cap_layers: number;
  cap_through_black_dE00: Record<string, number>;
  floor: Record<string, OracleStack>;
  cap: Record<string, OracleStack>;
  walls: Record<string, OracleWalls>;
};

/** The planner's view of a provider: one request in, one reply out (tests replay recorded replies). */
export type Oracle = (request: OracleRequest) => OracleResponse;

/** A spool set as an optics request's `filaments`: [{name, hex, td}] in slot order. */
export function spoolFilaments(spools: SpoolSet): Filament[] {
  return CHANNELS.map((c) => ({ ...spools[c] }));
}

/** The open hex + TD model for one spool set. The layer model is built once and reused. */
export function openOracle(spools: SpoolSet): Oracle {
  const filaments = spoolFilaments(spools);
  let model: Model | null = null;
  return (request) => {
    model ??= new Model(filaments);
    return oracle(request, filaments, model);
  };
}

/** What made a reply (the open model, or a provider's own description). */
export function opticsInfo(reply: Pick<OracleResponse, "optics">): Record<string, unknown> {
  return reply.optics ?? { provider: "external" };
}
