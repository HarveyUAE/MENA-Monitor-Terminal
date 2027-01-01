import assert from "node:assert/strict";
import {setTimeout as sleep} from "node:timers/promises";

const {WORKER_URL, BUILD_REVISION, PAUSE_UNTIL} = process.env;
const SITE_ORIGIN = "https://harveyuae.github.io";

assert.ok(WORKER_URL, "WORKER_URL is required");
assert.ok(BUILD_REVISION, "BUILD_REVISION is required");

async function get(path) {
  const result = await fetch(new URL(path, WORKER_URL), {
    headers: {Origin: SITE_ORIGIN},
    signal: AbortSignal.timeout(12000),
  });
  assert.ok(result.ok, `${path} returned HTTP ${result.status}`);
  assert.equal(result.headers.get("access-control-allow-origin"), SITE_ORIGIN, `${path} CORS`);
  return result.json();
}

async function verifyDrill() {
  const result = await fetch(new URL("/health", WORKER_URL), {signal: AbortSignal.timeout(12000)});   // no Origin: as the checks ask
  const health = await result.json();
  assert.equal(result.status, 503, "/health during a drill");
  assert.deepEqual([health.paused, health.until, health.revision], [true, PAUSE_UNTIL, BUILD_REVISION]);
  await get("/health");   // pages are answered as ever
  await get("/wire");   // and readers keep the headlines
  console.log(`Paused until ${PAUSE_UNTIL}. It ends by itself then.`);
}

async function verify() {
  const health = await get("/health");
  assert.equal(health.ok, true, "Worker health");
  assert.equal(health.revision, BUILD_REVISION, "Live Worker revision");
  assert.equal(health.wire, true, "Worker advertises the live wire");
  const plain = await fetch(new URL("/health", WORKER_URL), {signal: AbortSignal.timeout(12000)});
  assert.equal(plain.status, 200, "no test of the backup is left running");

  const wire = await get("/wire");
  assert.equal(health.wireMode, "shared");
  assert.equal(wire.collection?.mode, "shared");
  assert.ok(wire.collection.sequence >= 1, "Shared snapshot committed");
  const age = Date.now() - Date.parse(wire.generatedAt);
  assert.ok(age >= -60000 && age <= 300000, "/wire generation timestamp is recent");
  assert.ok(wire.sources?.reachable > 0, "/wire reached at least one publisher");
  assert.ok(Array.isArray(wire.items), "/wire contains an items array");
  assert.equal(wire.count, wire.items.length, "/wire item count matches the items array");
  const history = await get("/wire/search?q=Iran");
  assert.equal(history.windowHours,168,"Headline history window");
  assert.ok(Array.isArray(history.items) && history.items.length <= 50,"Headline history response");
  assert.equal(history.count,history.items.length,"Headline history count");
  assert.ok(history.items.every(item => /iran/i.test(item.title)), "History matches the query");
  console.log(`Verified ${health.revision.slice(0, 12)}: ${wire.sources.reachable}/${wire.sources.configured} sources reachable, ${wire.count} headlines.`);
}

for (let attempt = 1; attempt <= 5; attempt++) {
  try {
    await (Date.parse(PAUSE_UNTIL) > Date.now() ? verifyDrill() : verify());
    break;
  } catch (error) {
    if (attempt === 5) throw error;
    console.log(`Worker check ${attempt}/5 failed: ${error.message}`);
    await sleep(5000);
  }
}
