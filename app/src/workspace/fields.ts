// Small rules of the workspace screen, kept out of the component so the tests can run them without a browser.

/** The print widths the workspace accepts, mm. */
export const WIDTH_RANGE = { min: 40, max: 250 } as const;

/** A typed number (a comma counts as the decimal point) inside [min, max], or null when the text is not one. */
export function parseDecimalInRange(raw: string, min: number, max: number): number | null {
  const text = raw.trim().replace(",", ".");
  if (text === "") return null;
  const value = Number(text);
  return Number.isFinite(value) && value >= min && value <= max ? value : null;
}

export function widthFieldError(raw: string): string | null {
  return parseDecimalInRange(raw, WIDTH_RANGE.min, WIDTH_RANGE.max) === null ? `Enter a width from ${WIDTH_RANGE.min} to ${WIDTH_RANGE.max} mm.` : null;
}

export function tdFieldError(raw: string, range: { min: number; max: number }): string | null {
  return parseDecimalInRange(raw, range.min, range.max) === null ? `Enter a TD from ${range.min} to ${range.max}.` : null;
}

export type ExportState = {
  /** A plan is shown. */
  hasPlan: boolean;
  /** The inputs the shown plan was made from, and the inputs on screen now (compared by identity). */
  planInputs: unknown;
  currentInputs: unknown;
  planning: boolean;
  planError: string | null;
  exporting: boolean;
  connected: boolean;
  /** A width or TD field holds text that was not accepted. */
  fieldErrors: boolean;
};

/**
 * Export writes the plan that is shown, so it is offered only when that plan was made from the inputs on screen:
 * not while a change waits for its plan (the debounce), not while planning, and not after a plan failed.
 */
export function canExport(s: ExportState): boolean {
  return s.connected && s.hasPlan && s.planInputs === s.currentInputs && !s.planning && !s.planError && !s.exporting && !s.fieldErrors;
}
