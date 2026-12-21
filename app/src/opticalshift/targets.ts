// Image targets (research/colorshift/image/prep_image.py): per-cell colour targets from the pictures.
//
// Ribs run front to back (Y). Straight down you see caps and groove floors: the TOP image, sampled once per cap and
// once per floor cell. Tilted, one period shows one rib wall plus its cap: the TILT image, sampled once per period.
// Colours are area means in linear light, written back as sRGB hex.
//
// Resampling matches Pillow 11.3 exactly: the image is centre-cropped to the plate's aspect, each channel goes
// through prep_image's float32 linear table, and is resized with Pillow's BOX filter (Resample.c: precompute_coeffs,
// a horizontal pass then a vertical pass, double accumulation, float32 storage). Inputs are decoded RGBA pixels
// (already EXIF-oriented and without colour management: in a browser use createImageBitmap with
// imageOrientation "from-image", colorSpaceConversion "none" and premultiplyAlpha "none"); transparent pixels are composited over white
// with Pillow's alpha_composite integer formula.
import { toHex } from "./color";
import { PREP_GEOMETRY } from "./geometry";
import { SRGB8_TO_LINEAR_F32 } from "./lut";
import { pyFloorDiv, roundHalfEven } from "./pyfloat";

export const PX_PER_MM = 10;

export type RgbaImage = { width: number; height: number; data: Uint8Array | Uint8ClampedArray };

export type TargetGeometry = {
  pitch: number;
  rib: number;
  rib_layers: number;
  cap_layers: number;
  k_under: number;
  layer: number;
  floor_layers: number;
  row_mm: number;
  floor_cells: number;
  n_ribs: number;
  n_rows: number;
  width_mm: number;
  height_mm: number;
  sides: number;
};

export type Targets = {
  floor: string[][];
  cap: string[][];
  tilt_left: string[][];
  tilt_right: string[][];
};

export type Prepared = { geometry: TargetGeometry; targets: Targets };

/** Pillow alpha_composite of the image over opaque white (identity for opaque pixels). */
export function compositeOverWhite(im: RgbaImage): Uint8Array {
  const n = im.width * im.height;
  const out = new Uint8Array(n * 3);
  const PRECISION_BITS = 7;
  const div255 = (a: number) => (((a >>> 8) + a) >>> 8);
  for (let i = 0; i < n; i += 1) {
    const r = im.data[4 * i], g = im.data[4 * i + 1], b = im.data[4 * i + 2], a = im.data[4 * i + 3];
    if (a === 0) {
      out[3 * i] = out[3 * i + 1] = out[3 * i + 2] = 255;
      continue;
    }
    const blend = 255 * (255 - a);
    const outa255 = a * 255 + blend;
    const coef1 = Math.floor((a * 255 * 255 * (1 << PRECISION_BITS)) / outa255);
    const coef2 = 255 * (1 << PRECISION_BITS) - coef1;
    const ch = (s: number) => div255(s * coef1 + 255 * coef2 + (0x80 << PRECISION_BITS)) >>> PRECISION_BITS;
    out[3 * i] = ch(r);
    out[3 * i + 1] = ch(g);
    out[3 * i + 2] = ch(b);
  }
  return out;
}

type Rgb8 = { width: number; height: number; rgb: Uint8Array };

/** Centre-crop to width/height = aspect (prep_image.cover). */
export function cover(im: Rgb8, aspect: number): Rgb8 {
  const { width: w, height: h } = im;
  let x0: number, y0: number, cw: number, ch: number;
  if (w / h > aspect) {
    const nw = roundHalfEven(h * aspect);
    x0 = Math.floor((w - nw) / 2);
    y0 = 0;
    cw = nw;
    ch = h;
  } else {
    const nh = roundHalfEven(w / aspect);
    x0 = 0;
    y0 = Math.floor((h - nh) / 2);
    cw = w;
    ch = nh;
  }
  const rgb = new Uint8Array(cw * ch * 3);
  for (let y = 0; y < ch; y += 1) {
    const sy = y + y0;
    for (let x = 0; x < cw; x += 1) {
      const sx = x + x0;
      // Pillow crops outside the image as black (only possible for a degenerate aspect)
      if (sx < 0 || sy < 0 || sx >= w || sy >= h) continue;
      const si = 3 * (sy * w + sx), di = 3 * (y * cw + x);
      rgb[di] = im.rgb[si];
      rgb[di + 1] = im.rgb[si + 1];
      rgb[di + 2] = im.rgb[si + 2];
    }
  }
  return { width: cw, height: ch, rgb };
}

type Coeffs = { ksize: number; bounds: Int32Array; kk: Float64Array };

/** Pillow Resample.c precompute_coeffs with the box filter (support 0.5). */
function precomputeCoeffs(inSize: number, in0: number, in1: number, outSize: number): Coeffs {
  const support0 = 0.5;
  let filterscale = (in1 - in0) / outSize;
  const scale = filterscale;
  if (filterscale < 1.0) filterscale = 1.0;
  const support = support0 * filterscale;
  const ksize = Math.ceil(support) * 2 + 1;
  const bounds = new Int32Array(outSize * 2);
  const kk = new Float64Array(outSize * ksize);
  const box = (x: number) => (x > -0.5 && x <= 0.5 ? 1.0 : 0.0);
  for (let xx = 0; xx < outSize; xx += 1) {
    const center = in0 + (xx + 0.5) * scale;
    let ww = 0.0;
    const ss = 1.0 / filterscale;
    let xmin = Math.trunc(center - support + 0.5);
    if (xmin < 0) xmin = 0;
    let xmax = Math.trunc(center + support + 0.5);
    if (xmax > inSize) xmax = inSize;
    xmax -= xmin;
    const k = xx * ksize;
    for (let x = 0; x < xmax; x += 1) {
      const w = box((x + xmin - center + 0.5) * ss);
      kk[k + x] = w;
      ww += w;
    }
    for (let x = 0; x < xmax; x += 1) if (ww !== 0.0) kk[k + x] /= ww;
    bounds[2 * xx] = xmin;
    bounds[2 * xx + 1] = xmax;
  }
  return { ksize, bounds, kk };
}

/** Pillow Image.resize(size, BOX) of a mode "F" image (float32 pixels, row-major). */
export function resizeBoxF32(src: Float32Array, inW: number, inH: number, outW: number, outH: number): Float32Array {
  if (outW === inW && outH === inH) return Float32Array.from(src);
  const needH = outW !== inW;
  const needV = outH !== inH;
  const ch = precomputeCoeffs(inW, 0, inW, outW);
  const cv = precomputeCoeffs(inH, 0, inH, outH);
  const yFirst = cv.bounds[0];
  const yLast = cv.bounds[outH * 2 - 2] + cv.bounds[outH * 2 - 1];
  let img = src;
  let w = inW;
  let h = inH;
  const vb = Int32Array.from(cv.bounds);
  if (needH) {
    for (let i = 0; i < outH; i += 1) vb[2 * i] -= yFirst;
    const th = yLast - yFirst;
    const tmp = new Float32Array(outW * th);
    for (let yy = 0; yy < th; yy += 1) {
      const row = (yy + yFirst) * inW;
      for (let xx = 0; xx < outW; xx += 1) {
        const xmin = ch.bounds[2 * xx], xmax = ch.bounds[2 * xx + 1], k = xx * ch.ksize;
        let ss = 0.0;
        for (let x = 0; x < xmax; x += 1) ss += img[row + x + xmin] * ch.kk[k + x];
        tmp[yy * outW + xx] = ss;
      }
    }
    img = tmp;
    w = outW;
    h = th;
  }
  if (needV) {
    const out = new Float32Array(w * outH);
    for (let yy = 0; yy < outH; yy += 1) {
      const ymin = vb[2 * yy], ymax = vb[2 * yy + 1], k = yy * cv.ksize;
      for (let xx = 0; xx < w; xx += 1) {
        let ss = 0.0;
        for (let y = 0; y < ymax; y += 1) ss += img[(y + ymin) * w + xx] * cv.kk[k + y];
        out[yy * w + xx] = ss;
      }
    }
    return out;
  }
  void h;
  return img === src ? Float32Array.from(src) : img;
}

export type Raster = { width: number; height: number; channels: [Float32Array, Float32Array, Float32Array] };

/** Linear-light raster at PX_PER_MM, row 0 = the image top (prep_image.raster). */
export function raster(im: Rgb8, widthMm: number, heightMm: number): Raster {
  const W = roundHalfEven(widthMm * PX_PER_MM);
  const H = roundHalfEven(heightMm * PX_PER_MM);
  const n = im.width * im.height;
  const channels = [0, 1, 2].map((c) => {
    const f = new Float32Array(n);
    for (let i = 0; i < n; i += 1) f[i] = SRGB8_TO_LINEAR_F32[im.rgb[3 * i + c]];
    return resizeBoxF32(f, im.width, im.height, W, H);
  }) as [Float32Array, Float32Array, Float32Array];
  return { width: W, height: H, channels };
}

/** Mean over the millimetre rectangle [x0,x1) x [y0,y1), y from the image top (prep_image.cell_mean). */
export function cellMean(lin: Raster, x0: number, x1: number, y0: number, y1: number): [number, number, number] {
  const a0 = roundHalfEven(x0 * PX_PER_MM);
  const b0 = Math.max(roundHalfEven(x1 * PX_PER_MM), a0 + 1);
  const c0 = roundHalfEven(y0 * PX_PER_MM);
  const d0 = Math.max(roundHalfEven(y1 * PX_PER_MM), c0 + 1);
  const a = Math.min(a0, lin.width), b = Math.min(b0, lin.width);
  const c = Math.min(c0, lin.height), d = Math.min(d0, lin.height);
  const s = [0, 0, 0];
  for (let y = c; y < d; y += 1) {
    for (let x = a; x < b; x += 1) {
      const i = y * lin.width + x;
      s[0] += lin.channels[0][i];
      s[1] += lin.channels[1][i];
      s[2] += lin.channels[2][i];
    }
  }
  const count = Math.max(0, b - a) * Math.max(0, d - c);
  return [s[0] / count, s[1] / count, s[2] / count];
}

type Column = [number, number, "cap" | "floor", number, number];

function columns(g: TargetGeometry): Column[] {
  const out: Column[] = [];
  const fw = (g.pitch - g.rib) / g.floor_cells;
  for (let p = 0; p < g.n_ribs; p += 1) {
    const x = p * g.pitch;
    out.push([x, x + g.rib, "cap", p, 0]);
    for (let c = 0; c < g.floor_cells; c += 1) {
      const a = x + g.rib + c * fw;
      out.push([a, a + fw, "floor", p, c]);
    }
  }
  return out;
}

export type PrepareOptions = { widthMm?: number; heightMm?: number; rowMm?: number; floorCells?: number };

export type TargetGrid = { nRibs: number; nRows: number; widthMm: number; heightMm: number };

/**
 * The relief's ribs and rows for a print width and the front picture's aspect (width / height), as prepare()
 * sets them: whole rib periods across, and the height from the picture (or options.heightMm) in whole rows.
 * Cheap: no pixels are read, so a plate's size can be checked before any raster is allocated.
 */
export function targetGrid(widthMm: number, aspectSrc: number, options: { heightMm?: number; rowMm?: number } = {}): TargetGrid {
  const pitch = PREP_GEOMETRY.pitch;
  const rowMm = options.rowMm ?? 1;
  const nRibs = Math.trunc(pyFloorDiv(widthMm, pitch));
  const width = nRibs * pitch;
  const heightMm = options.heightMm ?? width / aspectSrc;
  const nRows = Math.max(1, Math.trunc(roundHalfEven(heightMm / rowMm)));
  return { nRibs, nRows, widthMm: width, heightMm: nRows * rowMm };
}

/** Per-cell targets for the top and tilt pictures (prep_image.prepare with prep_image.load's compositing). */
export function prepare(top: RgbaImage, tilt: RgbaImage, tiltRight?: RgbaImage | null, options: PrepareOptions = {}): Prepared {
  const widthMm = options.widthMm ?? 100;
  const rowMm = options.rowMm ?? 1;
  const floorCells = options.floorCells ?? 3;
  const g = { ...PREP_GEOMETRY, row_mm: rowMm, floor_cells: floorCells } as TargetGeometry;
  const grid = targetGrid(widthMm, top.width / top.height, options);
  g.n_ribs = grid.nRibs;
  if (g.n_ribs < 1) throw new RangeError(`width ${widthMm} mm is narrower than one ${g.pitch} mm rib period`);
  const width = grid.widthMm;
  g.n_rows = grid.nRows;
  const height = grid.heightMm;
  g.width_mm = width;
  g.height_mm = height;
  g.sides = tiltRight ? 2 : 1;
  const aspect = width / height;
  const rgb = (im: RgbaImage): Rgb8 => ({ width: im.width, height: im.height, rgb: compositeOverWhite(im) });
  const topLin = raster(cover(rgb(top), aspect), width, height);
  const tiltLins = [tilt, tiltRight].filter((im): im is RgbaImage => !!im).map((im) => raster(cover(rgb(im), aspect), width, height));
  const cols = columns(g);
  const floor: string[][] = [];
  const cap: string[][] = [];
  const tiltGrids: string[][][] = tiltLins.map(() => []);
  for (let r = 0; r < g.n_rows; r += 1) {
    const y0 = r * rowMm, y1 = (r + 1) * rowMm;
    const frow: string[] = [], crow: string[] = [];
    for (const [x0, x1, kind] of cols) (kind === "cap" ? crow : frow).push(toHex(cellMean(topLin, x0, x1, y0, y1)));
    floor.push(frow);
    cap.push(crow);
    tiltLins.forEach((lin, i) => {
      const row: string[] = [];
      for (let p = 0; p < g.n_ribs; p += 1) row.push(toHex(cellMean(lin, p * g.pitch, (p + 1) * g.pitch, y0, y1)));
      tiltGrids[i].push(row);
    });
  }
  return {
    geometry: g,
    targets: { floor, cap, tilt_left: tiltGrids[0], tilt_right: tiltGrids.length > 1 ? tiltGrids[1] : tiltGrids[0] }
  };
}
