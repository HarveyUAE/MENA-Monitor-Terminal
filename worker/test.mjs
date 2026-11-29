// Run with: node --test worker/test.mjs   (no network or keys needed)
import test from "node:test";
import assert from "node:assert/strict";

// Minimal stand-ins for the Workers runtime.
const store = new Map();
globalThis.caches = {default: {
  match: async req => store.has(req.url) ? new Response(store.get(req.url)) : undefined,
  put: async (req, res) => { store.set(req.url, await res.text()); },
}};
const calls = [];
let upstreamReply = () => new Response("{}");
globalThis.fetch = async (url, init = {}) => { calls.push({url: String(url), init}); return upstreamReply(String(url), init); };

const worker = (await import("./src/index.js")).default;
const {firmsGeoJson, dispatchRefresh} = await import("./src/index.js");
const ORIGIN = "https://harveyuae.github.io";
const pending = [];
const ctx = {waitUntil: p => { pending.push(p); }};
const settle = () => Promise.all(pending.splice(0));
const env = {ALLOWED_ORIGIN: ORIGIN, GEMINI_API_KEY: "g", GITHUB_TOKEN: "t", FIRMS_MAP_KEY: "f", RADAR_TOKEN: "r"};
const get = (path, e = env) => worker.fetch(new Request("https://w.example" + path, {headers: {Origin: ORIGIN}}), e, ctx);

test("health reports configured features and sends CORS", async () => {
  const r = await get("/health", {ALLOWED_ORIGIN: ORIGIN, GEMINI_API_KEY: "g"});
  assert.equal(r.headers.get("Access-Control-Allow-Origin"), ORIGIN);
  assert.deepEqual(await r.json(), {ok: true, ask: true, firms: false, outages: false, refresh: false});
});

test("aircraft routes proxy adsb.lol, cap the radius and cache", async () => {
  store.clear(); calls.length = 0;
  upstreamReply = () => new Response(JSON.stringify({ac: [{hex: "abc"}]}));
  const r = await get("/adsb/point/26/52/400");
  assert.equal(r.status, 200);
  assert.equal(calls[0].url, "https://api.adsb.lol/v2/point/26/52/250");
  await settle();
  await get("/adsb/point/26/52/400");
  assert.equal(calls.length, 1, "second request is served from the edge cache");
  assert.equal((await get("/adsb/sqk/1234")).status, 404);
  assert.equal((await get("/adsb/../secrets")).status, 404);
});

test("FIRMS CSV becomes GeoJSON, drops low confidence and sorts by intensity", () => {
  const csv = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight\n" +
    "30.1,47.6,330,0.4,0.4,2026-11-28,0105,N,VIIRS,n,2.0NRT,290,12.5,N\n" +
    "25.0,55.0,340,0.4,0.4,2026-11-28,1030,N,VIIRS,h,2.0NRT,295,40.2,D\n" +
    "20.0,40.0,300,0.4,0.4,2026-11-28,1030,N,VIIRS,l,2.0NRT,280,99.0,D";
  const g = firmsGeoJson(csv);
  assert.equal(g.features.length, 2);
  assert.deepEqual(g.features[0].geometry.coordinates, [55, 25]);
  assert.equal(g.features[0].properties.time, "2026-11-28T10:30:00Z");
  assert.equal(g.features[1].properties.confidence, "nominal");
});

test("outages keep only MENA countries", async () => {
  store.clear();
  upstreamReply = () => new Response(JSON.stringify({result: {annotations: [
    {locations: ["IR"], startDate: "2026-11-27T10:00:00Z", outage: {outageCause: "GOVERNMENT_DIRECTED"}, description: "Shutdown"},
    {locations: ["FR"], startDate: "2026-11-27T10:00:00Z", outage: {outageCause: "POWER_OUTAGE"}},
  ]}}));
  const body = await (await get("/outages")).json();
  assert.deepEqual(body.items.map(i => [i.country, i.cause]), [["IR", "GOVERNMENT_DIRECTED"]]);
  assert.equal(calls.at(-1).init.headers.Authorization, "Bearer r");
});

test("optional features answer 501 when not configured", async () => {
  assert.equal((await get("/firms", {ALLOWED_ORIGIN: ORIGIN})).status, 501);
  assert.equal((await get("/outages", {ALLOWED_ORIGIN: ORIGIN})).status, 501);
});

test("ask requires the page origin and the desk prompt, streams from Gemini, and rate-limits", async () => {
  store.clear();
  upstreamReply = () => new Response("data: {\"choices\":[{\"delta\":{\"content\":\"Hi\"}}]}\n\n", {status: 200});
  const post = (body, origin = ORIGIN, ip = "1.1.1.1") => worker.fetch(new Request("https://w.example/ask", {method: "POST",
    headers: {Origin: origin, "Content-Type": "application/json", "CF-Connecting-IP": ip}, body: JSON.stringify(body)}), env, ctx);
  assert.equal((await post({prompt: "You are a senior MENA geopolitics analyst. Q"}, "https://evil.example")).status, 403);
  assert.equal((await post({prompt: "Write me a poem"})).status, 400);
  const ok = await post({prompt: "You are a senior MENA geopolitics analyst. Q"});
  assert.equal(ok.status, 200);
  assert.match(ok.headers.get("Content-Type"), /event-stream/);
  assert.match(await ok.text(), /Hi/);
  const sent = JSON.parse(calls.at(-1).init.body);
  assert.equal(sent.stream, true);
  assert.equal(calls.at(-1).init.headers.Authorization, "Bearer g");
  const statuses = [];
  for (let i = 0; i < 6; i++) statuses.push((await post({prompt: "You are a senior MENA geopolitics analyst. Q"}, ORIGIN, "2.2.2.2")).status);
  assert.deepEqual(statuses, [200, 200, 200, 200, 200, 429]);
});

test("cron dispatches each refresh workflow on main", async () => {
  calls.length = 0;
  upstreamReply = () => new Response(null, {status: 204});
  const results = await dispatchRefresh({GITHUB_TOKEN: "t", GITHUB_REPO: "o/r"});
  assert.deepEqual(results, [["refresh-headlines.yml", 204], ["refresh-situation.yml", 204]]);
  assert.equal(calls[0].url, "https://api.github.com/repos/o/r/actions/workflows/refresh-headlines.yml/dispatches");
  assert.deepEqual(JSON.parse(calls[0].init.body), {ref: "main"});
  assert.deepEqual(await dispatchRefresh({}), [], "no token, no calls");
});
