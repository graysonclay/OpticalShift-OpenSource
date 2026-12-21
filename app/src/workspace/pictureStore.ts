// The pictures the planner worker keeps between plans, so a change of spools or width does not copy them again.
import type { RgbaImage } from "../opticalshift/targets";

/** A picture by key; its pixels come with the first request that uses it in this worker, and are kept there. */
export type PlannerPicture = { key: number; image?: RgbaImage };

/** Pictures kept between plans, by key. */
export class PictureStore {
  private pictures = new Map<number, RgbaImage>();

  resolve(picture: PlannerPicture): RgbaImage {
    if (picture.image) this.pictures.set(picture.key, picture.image);
    const image = this.pictures.get(picture.key);
    if (!image) throw new Error("The OpticalShift planner lost a picture; choose it again.");
    return image;
  }

  keepOnly(keys: number[]): void {
    for (const key of [...this.pictures.keys()]) if (!keys.includes(key)) this.pictures.delete(key);
  }

  get size(): number {
    return this.pictures.size;
  }
}
