// The workspace's own helpers: picture limits, hex entry and the spool check the screen shows.
import { describe, expect, it } from "vitest";
import { normalizeHex } from "../workspace/HexColorInput";
import { imageAcceptList, imageFileProblem, imageSizeProblem, MAX_FILE_BYTES, MAX_PIXELS } from "../workspace/imageInput";
import { DEFAULT_SPOOLS, opticalShiftPlanner, spoolSetProblem, TD_RANGE } from "../workspace/planner";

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
