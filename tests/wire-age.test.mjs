import test from "node:test";
import assert from "node:assert/strict";
import {buildWire, WIRE_FEEDS} from "../worker/src/index.js";

// While a feed fails, its last headlines are kept for 15 minutes and never longer.
test("a failing feed drops its saved headlines after 15 minutes", async () => {
  globalThis.caches = {default: {match: async () => undefined, put: async () => {}}};
  globalThis.fetch = async () => new Response("", {status: 503});
  const kept = async minutes => {
    const row = {title: "Saudi Arabia and Iran hold talks in Riyadh", url: "https://example.org/a", source: WIRE_FEEDS[0][0],
      t: new Date(Date.now() - 20 * 60e3).toISOString()};
    const previous = {[WIRE_FEEDS[0][1]]: {at: Date.now() - minutes * 60e3, rows: [row]}};
    return (await buildWire(WIRE_FEEDS, {waitUntil() {}}, {previous, breaker: new Map()})).items.length;
  };
  assert.equal(await kept(14), 1);
  assert.equal(await kept(16), 0);
});
