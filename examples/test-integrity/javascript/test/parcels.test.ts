// PARCEL-1. The expected counts are worked out by hand from the requirement.
import assert from "node:assert/strict";
import { parcelCount } from "../src/parcels.ts";

describe("PARCEL-1 parcelCount", () => {
  it("fits an exact multiple without an extra parcel", () => {
    assert.equal(parcelCount(500), 1);
    assert.equal(parcelCount(1500), 3);
  });

  it("sends nothing for an empty shipment", () => {
    assert.equal(parcelCount(0), 0);
  });

  it("opens another parcel for a single extra gram", () => {
    assert.equal(parcelCount(501), 2);
  });

  it("refuses a negative weight", () => {
    const refusal = { name: "RangeError", message: "weight must not be negative" };
    assert.throws(() => parcelCount(-1), refusal);
  });
});
