// scripts/connectivity.mjs: when a country counts as having far fewer networks reachable than usual. No network.
import test from "node:test";
import assert from "node:assert/strict";
import {COUNTRIES, build, country} from "../scripts/connectivity.mjs";

const HOUR = 36e5, now = Date.UTC(2026, 11, 25, 6), STEP = 1800, N = 28 * 48;
const from = now / 1000 - (N - 1) * STEP;
// 28 days at 1,000 networks; `last` replaces the end.
const series = (last = [], level = 1000) => ({from, step: STEP, values: [...Array(N - last.length).fill(level), ...last]});

test("half the networks gone for three hours is low, and says since when", () => {
  const row = country(series(Array(8).fill(400)), series([400], 500), null, now);
  assert.deepEqual([row.state, row.share, row.usual, row.announced, row.since], ["low", 40, 1000, 80, new Date(now - 7 * HOUR / 2).toISOString().replace(".000", "")]);
  assert.equal(country(series(Array(3).fill(100)), null, null, now).state, "normal", "an hour and a half is not enough");
  assert.equal(country(series([100, 100, 100, 950, 100, 100, 100]), null, null, now).state, "normal", "broken by a normal reading");
  assert.equal(country(series(Array(8).fill(600)), null, null, now).state, "normal", "a drop of 40%");
});

test("once low, one good reading or a missed answer does not end it", () => {
  const before = {state: "low", usual: 1000, since: "2026-12-24T00:00:00Z"};
  assert.deepEqual([country(series([100, 100, 100, 950]), null, before, now)].map(r => [r.state, r.since]), [["low", before.since]]);
  const missed = country(undefined, null, before, now);
  assert.deepEqual([missed, country(series(Array(8).fill(100)), null, missed, now).since], [{state: "unknown", usual: 1000, since: before.since}, before.since]);
  assert.equal(country(series([100, ...Array(8).fill(950)]), null, before, now).state, "normal");
});

test("a network that shrank for good is released after 30 days", () => {
  const before = {state: "low", usual: 1000, since: "2026-11-01T00:00:00Z"};
  assert.equal(country(series([], 400), null, before, now).state, "normal");
  assert.equal(country(series([], 400), null, {...before, since: "2026-12-10T00:00:00Z"}, now).state, "low");
});

test("a shutdown that leaves the routes announced still counts", () => {
  const row = country(series(Array(8).fill(20)), series([], 500), null, now);
  assert.deepEqual([row.state, row.share, row.announced], ["low", 2, 100]);
});

test("a long shutdown does not become the usual level", () => {
  const before = {state: "low", usual: 1000, since: "2026-11-01T00:00:00Z"};
  const row = country(series([], 150), null, before, now);
  assert.deepEqual([row.state, row.share, row.usual, row.since], ["low", 15, 1000, "2026-11-01T00:00:00Z"]);
  assert.equal(country(series([], 990), null, before, now).state, "normal");
});

test("a long shutdown is not ended by one better reading, and a second one soon after is caught", () => {
  const before = {state: "low", usual: 1000, since: "2026-11-15T00:00:00Z"};
  assert.equal(country(series([210], 150), null, before, now).state, "low");
  const back = country(series(Array(10).fill(980), 40), null, before, now);
  assert.deepEqual([back.state, back.usual, back.share], ["normal", 1000, 98]);
  const gap = country(undefined, null, back, now);
  for (const last of [back, gap]) assert.equal(country(series([...Array(144).fill(980), ...Array(8).fill(40)], 40), null, last, now).state, "low");
});

test("too few networks, no answer and an old answer are not called normal", () => {
  assert.equal(country(series([], 20), null, null, now).state, "too few");
  assert.equal(country(undefined, null, null, now).state, "unknown");
  assert.equal(country({from, step: STEP, values: Array(N).fill(null)}, null, null, now).state, "unknown");
  assert.equal(country(series(), null, null, now + 7 * HOUR).state, "unknown");
});

test("a blackout of weeks is read against the level before it", () => {
  const before = {state: "low", usual: 1000, since: "2026-12-05T00:00:00Z"};
  const row = country(series(Array(800).fill(0)), null, before, now);
  assert.deepEqual([row.state, row.share, row.usual], ["low", 0, 1000]);
  assert.equal(country(series([], 0), null, null, now).state, "unknown");
});

test("missing readings are not evidence of an outage", () => {
  assert.equal(country(series([100, null, null, null, null, null, 100]), null, null, now).state, "unknown");
  assert.equal(country(series([100, 100, 100, null, 100, 100, 100, 100]), null, null, now).state, "low", "one gap");
});

test("too few readings during an outage neither end it nor call it ongoing", () => {
  const before = {state: "low", usual: 1000, since: "2026-12-24T00:00:00Z"};
  const sparse = country(series([100, null, null, null, null, null, 1000]), null, before, now);
  assert.deepEqual(sparse, {state: "unknown", usual: 1000, since: before.since});
  assert.deepEqual([country(series(Array(8).fill(100)), null, sparse, now)].map(r => [r.state, r.since]), [["low", before.since]]);
  assert.equal(country(series(Array(8).fill(950)), null, sparse, now).state, "normal");
});

test("the routes can fail without losing the answer, the pings cannot", async () => {
  const get = bad => async (codes, source) => { if (source === bad) throw new Error("slow"); return new Map(codes.map(c => [c, series()])); };
  assert.equal((await build(null, now, get("bgp"))).countries.IR.state, "normal");
  await assert.rejects(build(null, now, get("ping-slash24")), /slow/);
});

test("an answer with few countries is refused, so the last file stays", async () => {
  const some = n => async (codes, source) => new Map(codes.slice(0, n).map(c => [c, series()]));
  assert.equal(Object.keys((await build(null, now, some(20))).countries).length, COUNTRIES.length);
  await assert.rejects(build(null, now, some(3)), /too few/);
});
