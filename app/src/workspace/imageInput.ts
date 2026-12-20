// Picture files the workspace accepts, with limits that keep a huge file from freezing the page.

const TYPES: Record<string, string[]> = {
  "image/png": [".png"],
  "image/jpeg": [".jpg", ".jpeg"],
  "image/webp": [".webp"]
};

export const MAX_FILE_BYTES = 64 * 1024 * 1024;
export const MAX_PIXELS = 64_000_000;

/** The `accept` attribute for a picture file input. */
export function imageAcceptList(): string {
  return Object.entries(TYPES)
    .flatMap(([type, extensions]) => [type, ...extensions])
    .join(",");
}

/** A reason this file cannot be used as a picture, or null. Checked before the file is decoded. */
export function imageFileProblem(file: { name: string; type: string; size: number }): string | null {
  const extension = file.name.toLowerCase().match(/\.[^./\\]+$/)?.[0] ?? "";
  const known = file.type in TYPES || Object.values(TYPES).some((extensions) => extensions.includes(extension));
  if (!known) return "Use a PNG, JPEG or WebP picture.";
  if (file.size > MAX_FILE_BYTES) return `This file is ${(file.size / 1024 / 1024).toFixed(0)} MB. Use a picture under ${MAX_FILE_BYTES / 1024 / 1024} MB.`;
  if (file.size === 0) return "This file is empty.";
  return null;
}

/** A reason a decoded picture of this size cannot be used, or null. */
export function imageSizeProblem(width: number, height: number): string | null {
  if (!(width > 0 && height > 0)) return "This picture has no pixels.";
  if (width * height > MAX_PIXELS) return `This picture is ${((width * height) / 1e6).toFixed(0)} megapixels. Use one under ${MAX_PIXELS / 1e6}.`;
  return null;
}

/** Decode a picture file, refusing files and pictures over the limits with a message for the user. */
export async function decodeImageFile(file: File, decode: (file: File) => Promise<ImageBitmap>): Promise<ImageBitmap> {
  const problem = imageFileProblem(file);
  if (problem) throw new Error(problem);
  let bitmap: ImageBitmap;
  try {
    bitmap = await decode(file);
  } catch {
    throw new Error("This picture could not be read.");
  }
  const sizeProblem = imageSizeProblem(bitmap.width, bitmap.height);
  if (sizeProblem) {
    bitmap.close();
    throw new Error(sizeProblem);
  }
  return bitmap;
}
