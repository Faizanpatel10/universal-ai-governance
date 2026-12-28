/** DELIBERATELY BROKEN (test fixture): a partly filled last parcel is not counted. */
export const maxGrams = 500;

export function parcelCount(totalGrams: number): number {
  if (totalGrams < 0) {
    throw new RangeError("weight must not be negative");
  }
  let left: number = totalGrams;
  let parcels: number = 0;
  while (left >= maxGrams) {
    left -= maxGrams;
    parcels += 1;
  }
  return parcels;
}
