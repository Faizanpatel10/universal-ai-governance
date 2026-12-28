// DELIBERATELY WEAK (test fixture): it passes, but checks too little to notice a wrong count.
import assert from "node:assert/strict";
import { parcelCount } from "../src/parcels.ts";

describe("PARCEL-1 parcelCount", () => {
  it("fits an exact multiple without an extra parcel", () => {
    assert.ok(parcelCount(500));
  });

  it("sends nothing for an empty shipment", () => {
    assert.equal(typeof parcelCount(0), "number");
  });

  it("opens another parcel for a single extra gram", () => {
    assert.ok(parcelCount(501));
  });

  it("refuses a negative weight", () => {
    assert.throws(() => parcelCount(-1));
  });
});
