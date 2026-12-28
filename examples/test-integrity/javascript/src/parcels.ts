/** How many parcels a shipment needs. See requirements.json, PARCEL-1. */
export const maxGrams = 500;

export function parcelCount(totalGrams: number): number {
  if (totalGrams < 0) {
    throw new RangeError("weight must not be negative");
  }
  let left: number = totalGrams;
  let parcels: number = 0;
  while (left > 0) {
    left -= maxGrams;
    parcels += 1;
  }
  return parcels;
}
