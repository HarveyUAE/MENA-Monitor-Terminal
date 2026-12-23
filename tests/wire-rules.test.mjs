import test from "node:test";
import assert from "node:assert/strict";
import { classifyTheatre, wireNoise } from "../worker/src/index.js";

// The same rule as classify_theatre in scripts/fetch_feeds.py.
test("UKMTO notices are filed by the place they name", () => {
  const place = where => classifyTheatre(`UKMTO #260 · Attack · ${where}`, "");
  assert.deepEqual(["Southern Red Sea", "Gulf of Aden", "Gulf of Oman", "Northern Arabian Gulf"].map(place),
    ["redsea", "redsea", "hormuz", "hormuz"]);
  assert.equal(classifyTheatre("Ship attacked, UKMTO says", ""), "hormuz");
});

test("a match report is not a strike", () => {
  assert.equal(wireNoise("Football: Ronaldo strikes as Al Nassr win Saudi Super Cup"), true);
  assert.equal(wireNoise("Football: 12 killed in stampede outside Baghdad stadium"), false);
});
