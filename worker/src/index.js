// MENA Risk Terminal edge worker (Cloudflare Workers, no dependencies).
//
// Routes (all GET unless noted; every response carries CORS for ALLOWED_ORIGIN):
//   /health                       status, which optional features are configured, and the last cron dispatch result
//   /adsb/mil                     military aircraft (adsb.lol), cached 30 s
//   /adsb/sqk/7500|7600|7700      emergency squawks, cached 30 s
//   /adsb/point/:lat/:lon/:nm     aircraft in a circle; lat/lon rounded to 0.1 degree, nm to 50 (50..250), cached 5 min
//   /firms                        NASA FIRMS VIIRS fire detections over MENA, last 24 h, GeoJSON, cached 30 min
//   /outages                      Cloudflare Radar internet outages in MENA, last 7 days, cached 15 min
//   /wire                         live MENA headlines from ~30 fast feeds, refreshed at most every 2.5 min
//   POST /ask                     Ask the desk: the page's grounded prompt answered by Gemini, streamed
// Cron: dispatches the repository's refresh workflows, because GitHub's own scheduler skips many runs.
//
// Secrets: GEMINI_API_KEY, GITHUB_TOKEN (fine-grained, Actions read/write on the repo),
//          FIRMS_MAP_KEY (optional), RADAR_TOKEN (optional, Cloudflare API token with Radar read),
//          TURNSTILE_SECRET (optional, off when unset), MENA_HELD_NEWS_URLS (optional JSON array of held URLs).
// Bindings (all optional): ASK_LIMIT (rate-limit binding), ASK_KV (KV namespace for a shared daily cap).
// Vars:    ALLOWED_ORIGIN, GITHUB_REPO, GEMINI_MODEL, REFRESH_WORKFLOWS, ASK_DAILY_CAP.

const MENA = ["AE","SA","QA","KW","OM","BH","EG","IQ","JO","IR","IL","PS","TR","LB","SD","YE","SY","LY","TN","DZ","MA"];
const FIRMS_BOX = "-18,12,63,42"; // west,south,east,north
const DEV_ORIGIN = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/;
const ADSB_GOOD_TTL = 7200; // seconds a last good aircraft copy is kept (the map shows its age)
const ADSB_TTL = {mil: 180, emg: 600, point: 300}; // seconds a fresh copy is served without calling adsb.lol (500 requests/day per address)
const ADSB_REST_MS = 60000; // after an upstream 429 a target rests this long
const adsbRest = new Map(); // target -> epoch ms until which upstream is not called (per isolate)
export const resetAdsbBreaker = () => adsbRest.clear();
const ADSB_PROBES = ["mil", "emg", "sqk/7500", "sqk/7600", "sqk/7700"];
const ASK_PREAMBLE = "You are a senior MENA geopolitics";
const ASK_MAX_CHARS = 60000;
const ASK_PER_MINUTE = 3;
const ASK_PER_DAY = 20;
const ASK_GLOBAL_PER_DAY = 300; // overridden by the ASK_DAILY_CAP variable
const POINT_MISSES_PER_HOUR = 30; // distinct /adsb/point upstream calls this data centre will make per hour

export default {
  async fetch(request, env, ctx) {
    const origin = env.ALLOWED_ORIGIN || "https://harveyuae.github.io";
    // Development convenience: GET routes also answer localhost pages. /ask and everything else stay locked.
    const reqOrigin = request.headers.get("Origin") || "";
    const devGet = DEV_ORIGIN.test(reqOrigin) && (request.method === "GET" ||
      (request.method === "OPTIONS" && request.headers.get("Access-Control-Request-Method") === "GET"));
    const cors = {
      "Access-Control-Allow-Origin": devGet ? reqOrigin : origin,
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Access-Control-Max-Age": "86400",
      "Vary": "Origin",
    };
    if (request.method === "OPTIONS") return new Response(null, {status: 204, headers: cors});
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";
    try {
      if (path === "/health") {
        return json({ok: true, ask: !!env.GEMINI_API_KEY, firms: !!env.FIRMS_MAP_KEY, outages: !!env.RADAR_TOKEN,
          adsb: true, adsbLastGoodAgeS: await adsbLastGoodAgeS(), refresh: !!env.GITHUB_TOKEN, lastDispatch: await cacheGet("last-dispatch").catch(() => null), wire: true, ...(env.BUILD_REVISION && {revision: env.BUILD_REVISION})}, cors, 0);
      }
      if (path === "/wire" && request.method === "GET") {
        let data = await wire(ctx);
        try { data = applyHolds(data, env); }
        catch { return json({error: "holds misconfigured"}, cors, 0, 503); }
        const available = data.sources.reachable > 0;
        return json(data, cors, available ? 60 : 0, available ? 200 : 503);
      }
      if (path.startsWith("/adsb/") && request.method === "GET") return await adsb(path, cors, ctx);
      if (path === "/firms" && request.method === "GET") return await firms(env, cors, ctx);
      if (path === "/outages" && request.method === "GET") return await outages(env, cors, ctx);
      if (path === "/ask" && request.method === "POST") return await ask(request, env, cors, origin);
      return json({error: "not found"}, cors, 0, 404);
    } catch (error) {
      return json({error: "upstream unavailable", detail: String(error?.message || error).slice(0, 200)}, cors, 0, 502);
    }
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(dispatchRefresh(env, new Date(event.scheduledTime)));
  },
};

function json(data, cors, maxAge, status = 200) {
  return new Response(JSON.stringify(data), {status, headers: {...cors, "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": maxAge ? `public, max-age=${maxAge}` : "no-store"}});
}

// Edge cache keyed on a synthetic URL so different routes never collide.
async function cached(key, seconds, ctx, produce, shouldCache = () => true) {
  const cache = caches.default;
  const req = new Request("https://mena-cache.internal/" + key);
  const hit = await cache.match(req);
  if (hit) return hit.json();
  const data = await produce();
  if (shouldCache(data)) {
    ctx.waitUntil(cache.put(req, new Response(JSON.stringify(data), {headers: {"Cache-Control": `public, max-age=${seconds}`}})));
  }
  return data;
}

async function upstream(url, init = {}) {
  const r = await fetch(url, {...init, headers: {"User-Agent": "mena-risk-terminal-worker/1.0", ...(init.headers || {})}});
  if (!r.ok) throw Object.assign(new Error(`${new URL(url).host} ${r.status}`), {status: r.status});
  return r;
}

// ---------- aircraft ----------
async function adsb(path, cors, ctx) {
  let target, ttl = ADSB_TTL.point;
  let m;
  if (path === "/adsb/mil") { target = "mil"; ttl = ADSB_TTL.mil; }
  else if (path === "/adsb/emg") { target = "emg"; ttl = ADSB_TTL.emg; }
  else if ((m = path.match(/^\/adsb\/sqk\/(7500|7600|7700)$/))) { target = "sqk/" + m[1]; ttl = ADSB_TTL.emg; }
  else if ((m = path.match(/^\/adsb\/point\/(-?\d{1,3}(?:\.\d+)?)\/(-?\d{1,3}(?:\.\d+)?)\/(\d{1,3})$/))) {
    // Quantise so arbitrary decimals cannot bypass the cache or multiply upstream calls.
    const [lat, lon, nm] = pointTarget(Number(m[1]), Number(m[2]), Number(m[3]));
    target = `point/${lat}/${lon}/${nm}`;
  } else return json({error: "not found"}, cors, 0, 404);
  const fresh = await cacheGet("adsb/" + target);
  if (fresh) return json(fresh, cors, ttl);
  const good = await cacheGet("adsbgood/" + target);
  const stale = () => json({...good.data, stale: true, fetchedAt: good.fetchedAt}, cors, 0);
  if ((adsbRest.get(target) || 0) > Date.now()) {
    if (good) return stale();
    return json({error: "upstream resting", detail: "adsb.lol rate limited"}, cors, 0, 502);
  }
  if (target.startsWith("point/") && await pointBudgetSpent()) {
    if (good) return stale();
    return json({error: "rate_limited"}, cors, 0, 429);
  }
  try {
    const data = target === "emg" ? await adsbEmergencies() : await (await upstream("https://api.adsb.lol/v2/" + target)).json();
    ctx.waitUntil(cachePut("adsb/" + target, data, ttl));
    ctx.waitUntil(cachePut("adsbgood/" + target, {fetchedAt: new Date().toISOString(), data}, ADSB_GOOD_TTL));
    return json(data, cors, ttl);
  } catch (error) {
    if (error?.status === 429) adsbRest.set(target, Date.now() + ADSB_REST_MS);
    if (good) return stale();
    throw error;
  }
}

export function pointTarget(lat, lon, nm) {
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const tenth = v => (Math.round(v * 10) / 10).toFixed(1);
  return [tenth(clamp(lat, -90, 90)), tenth(clamp(lon, -180, 180)), clamp(Math.round(nm / 50) * 50, 50, 250)];
}

// Best-effort cap on distinct point lookups that reach adsb.lol (about 500 requests a day per address).
async function pointBudgetSpent() {
  const key = "ptbudget/" + Math.floor(Date.now() / 3600000);
  try {
    const used = Number(await cacheGet(key)) || 0;
    if (used >= POINT_MISSES_PER_HOUR) return true;
    await cachePut(key, used + 1, 3600);
  } catch { /* cache unavailable: the 5 minute cache and last good copy still apply */ }
  return false;
}

// One combined emergency feed: the three squawk codes are fetched one after another and merged, so the
// browser makes a single call and the worker can cache the whole set. Partial results are kept; all three failing throws.
async function adsbEmergencies() {
  const ac = [];
  let ok = 0, failure = null;
  for (const code of ["7500", "7600", "7700"]) {
    try { ac.push(...((await (await upstream("https://api.adsb.lol/v2/sqk/" + code)).json()).ac || [])); ok++; }
    catch (error) { failure = failure || error; if (error?.status === 429) break; }
  }
  if (!ok) throw failure;
  return {ac, partial: ok < 3};
}

async function cacheGet(key) {
  const hit = await caches.default.match(new Request("https://mena-cache.internal/" + key));
  return hit ? hit.json() : null;
}
function cachePut(key, data, seconds) {
  return caches.default.put(new Request("https://mena-cache.internal/" + key),
    new Response(JSON.stringify(data), {headers: {"Cache-Control": `public, max-age=${seconds}`}}));
}

// Age in seconds of the newest last-good aircraft copy, or null when none is held.
async function adsbLastGoodAgeS() {
  let best = null;
  for (const t of ADSB_PROBES) {
    const good = await cacheGet("adsbgood/" + t).catch(() => null);
    const age = good?.fetchedAt ? Math.max(0, Math.round((Date.now() - Date.parse(good.fetchedAt)) / 1000)) : null;
    if (age !== null && (best === null || age < best)) best = age;
  }
  return best;
}

// ---------- NASA FIRMS ----------
async function firms(env, cors, ctx) {
  if (!env.FIRMS_MAP_KEY) return json({error: "not configured"}, cors, 0, 501);
  const data = await cached("firms", 1800, ctx, async () => {
    const url = `https://firms.modaps.eosdis.nasa.gov/api/area/csv/${encodeURIComponent(env.FIRMS_MAP_KEY)}/VIIRS_SNPP_NRT/${FIRMS_BOX}/1`;
    const text = await (await upstream(url)).text();
    return firmsGeoJson(text);
  });
  return json(data, cors, 600);
}

export function firmsGeoJson(csv) {
  const lines = csv.trim().split(/\r?\n/);
  const head = (lines.shift() || "").split(",");
  const col = name => head.indexOf(name);
  const [iLat, iLon, iDate, iTime, iConf, iFrp, iDn] = ["latitude", "longitude", "acq_date", "acq_time", "confidence", "frp", "daynight"].map(col);
  if (iLat < 0 || iLon < 0) throw new Error("FIRMS response was not CSV");
  const rows = lines.map(l => l.split(",")).filter(r => r.length >= head.length && r[iConf] !== "l");
  // Keep the strongest detections so a busy day stays light for the browser.
  rows.sort((a, b) => Number(b[iFrp]) - Number(a[iFrp]));
  const features = rows.slice(0, 1500).map(r => {
    const t = r[iTime].padStart(4, "0");
    return {type: "Feature", geometry: {type: "Point", coordinates: [Number(r[iLon]), Number(r[iLat])]},
      properties: {time: `${r[iDate]}T${t.slice(0, 2)}:${t.slice(2)}:00Z`, frp: Number(r[iFrp]) || 0,
        confidence: r[iConf] === "h" ? "high" : "nominal", daynight: r[iDn] === "D" ? "day" : "night"}};
  });
  return {type: "FeatureCollection", source: "NASA FIRMS VIIRS S-NPP NRT", generatedAt: new Date().toISOString(),
    total: rows.length, features};
}

// ---------- Cloudflare Radar ----------
async function outages(env, cors, ctx) {
  if (!env.RADAR_TOKEN) return json({error: "not configured"}, cors, 0, 501);
  const data = await cached("outages", 900, ctx, async () => {
    const r = await upstream("https://api.cloudflare.com/client/v4/radar/annotations/outages?dateRange=7d&limit=100&format=json",
      {headers: {Authorization: `Bearer ${env.RADAR_TOKEN}`}});
    const body = await r.json();
    const items = (body?.result?.annotations || []).flatMap(a => {
      const where = (a.locations || []).filter(l => MENA.includes(l));
      if (!where.length) return [];
      return where.map(code => ({country: code, start: a.startDate, end: a.endDate || null,
        cause: a.outage?.outageCause || "", type: a.outage?.outageType || "", scope: a.scope || "",
        description: String(a.description || "").slice(0, 400), url: a.linkedUrl || "",
        asns: (a.asnsDetails || []).map(x => x.name).filter(Boolean).slice(0, 4)}));
    });
    return {source: "Cloudflare Radar outage center", generatedAt: new Date().toISOString(), items};
  });
  return json(data, cors, 300);
}

// ---------- Ask the desk ----------
async function rateLimited(request) {
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const now = Date.now();
  const cache = caches.default;
  const checks = [[`m/${ip}/${Math.floor(now / 60000)}`, ASK_PER_MINUTE, 60], [`d/${ip}/${Math.floor(now / 86400000)}`, ASK_PER_DAY, 86400]];
  for (const [key, limit, ttl] of checks) {
    const req = new Request("https://mena-ratelimit.internal/" + key);
    const hit = await cache.match(req);
    const count = hit ? Number(await hit.text()) : 0;
    if (count >= limit) return true;
    await cache.put(req, new Response(String(count + 1), {headers: {"Cache-Control": `public, max-age=${ttl}`}}));
  }
  return false;
}

// Optional Cloudflare Turnstile check, on only when TURNSTILE_SECRET is set. Fails closed when on.
async function turnstileFailed(request, env, token) {
  if (!env.TURNSTILE_SECRET) return false;
  if (typeof token !== "string" || !token || token.length > 2048) return true;
  try {
    const form = new URLSearchParams({secret: env.TURNSTILE_SECRET, response: token});
    const ip = request.headers.get("CF-Connecting-IP");
    if (ip) form.set("remoteip", ip);
    const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {method: "POST", body: form, signal: AbortSignal.timeout(4000)});
    return !(r.ok && (await r.json()).success === true);
  } catch { return true; }
}

// Global daily cap across all visitors. Exact enough with an ASK_KV namespace bound (KV is eventually
// consistent, so still soft); without it the count lives in this data centre's edge cache.
async function globalDailyCapHit(env) {
  const cap = Number(env.ASK_DAILY_CAP) || ASK_GLOBAL_PER_DAY;
  const day = new Date().toISOString().slice(0, 10);
  if (env.ASK_KV) {
    try {
      const used = Number(await env.ASK_KV.get("ask:" + day)) || 0;
      if (used >= cap) return true;
      await env.ASK_KV.put("ask:" + day, String(used + 1), {expirationTtl: 172800});
      return false;
    } catch { /* fall back to the edge cache counter */ }
  }
  try {
    const key = "askcap/" + day;
    const used = Number(await cacheGet(key)) || 0;
    if (used >= cap) return true;
    await cachePut(key, used + 1, 86400);
  } catch { /* no counter available: the per-visitor limits still apply */ }
  return false;
}

async function ask(request, env, cors, origin) {
  if (!env.GEMINI_API_KEY) return json({error: "not configured"}, cors, 0, 501);
  // Browsers send Origin; this keeps casual use from other sites out (it is not a security boundary).
  if (request.headers.get("Origin") !== origin) return json({error: "forbidden"}, cors, 0, 403);
  let body;
  try { body = await request.json(); } catch { return json({error: "bad request"}, cors, 0, 400); }
  const prompt = typeof body?.prompt === "string" ? body.prompt : "";
  if (!prompt.startsWith(ASK_PREAMBLE) || prompt.length > ASK_MAX_CHARS) return json({error: "bad request"}, cors, 0, 400);
  if (await turnstileFailed(request, env, body?.turnstile)) return json({error: "forbidden"}, cors, 0, 403);
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  if (env.ASK_LIMIT) {
    try { if (!(await env.ASK_LIMIT.limit({key: "ask:" + ip})).success) return json({error: "rate_limited"}, cors, 0, 429); }
    catch { /* binding unavailable: the cache limiter below still applies */ }
  }
  if (await rateLimited(request)) return json({error: "rate_limited"}, cors, 0, 429);
  if (await globalDailyCapHit(env)) return json({error: "rate_limited"}, cors, 0, 429);
  const model = env.GEMINI_MODEL || "gemini-flash-latest";
  const r = await fetch("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", {
    method: "POST",
    headers: {"Content-Type": "application/json", Authorization: `Bearer ${env.GEMINI_API_KEY}`},
    body: JSON.stringify({model, stream: true, temperature: 0.3, max_tokens: 6000,
      messages: [{role: "user", content: prompt}]}),
  });
  if (!r.ok || !r.body) return json({error: "model unavailable", status: r.status}, cors, 0, 502);
  // Pass the model's server-sent events straight through to the page.
  return new Response(r.body, {headers: {...cors, "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-store", "X-Model": model}});
}

// ---------- scheduled refresh ----------
export async function dispatchRefresh(env, scheduledAt) {
  if (!env.GITHUB_TOKEN) return [];
  const repo = env.GITHUB_REPO || "HarveyUAE/MENA-Monitor-Terminal";
  const workflows = (env.REFRESH_WORKFLOWS || "refresh-headlines.yml,refresh-situation.yml").split(",").map(s => s.trim()).filter(Boolean);
  const hour = scheduledAt?.getUTCHours();
  const minute = scheduledAt?.getUTCMinutes();
  if (minute === 0 && hour % 2 === 0) workflows.push("refresh-research.yml");
  if (minute === 15 && hour % 6 === 0) workflows.push("refresh-calendar.yml");
  if (minute === 30 && (hour === 9 || hour === 16)) workflows.push("refresh-commodities.yml");
  const results = [];
  for (const wf of new Set(workflows)) {
    try {
      const r = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(wf)}/dispatches`, {
        method: "POST",
        headers: {Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "mena-risk-terminal-worker/1.0", "Content-Type": "application/json"},
        body: JSON.stringify({ref: "main"}),
      });
      results.push([wf, r.status]);
      if (r.status !== 204) console.log(`dispatch ${wf}: HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
    } catch (error) {
      results.push([wf, 0]);
      console.log(`dispatch ${wf}: ${String(error.message).slice(0, 160)}`);
    }
  }
  // Booleans and timestamps only, shown on /health so an expired token is visible.
  const failed = results.filter(([, status]) => status !== 204).length;
  try { await cachePut("last-dispatch", {at: new Date().toISOString(), ok: failed === 0, failed, total: results.length}, 86400); }
  catch { /* best effort */ }
  return results;
}

// ---------- operator news holds ----------
// Mirrors scripts/fetch_feeds.py (canonical_url, moderation_url, news_url_allowed) so a held URL is
// hidden from the live wire as well. MENA_HELD_NEWS_URLS is the same JSON array of https URLs.
export function canonicalUrl(value) {
  try {
    const u = new URL(value);
    if (u.protocol !== "https:" || !u.hostname || u.username || u.password) return "";
    const kept = [...u.searchParams].filter(([k]) => !/^(utm_|at_)/i.test(k));
    const query = new URLSearchParams(kept).toString();
    return "https://" + u.host + u.pathname + (query ? "?" + query : "");
  } catch { return ""; }
}
function moderationUrl(value) {
  const key = canonicalUrl(value);
  let fragment = "";
  if (key) { try { fragment = new URL(value).hash.slice(1); } catch { /* keep empty */ } }
  return fragment ? key + "#" + fragment : key;
}
export function heldUrls(env) {
  const raw = env?.MENA_HELD_NEWS_URLS;
  if (!raw) return new Set();
  const values = JSON.parse(raw);
  if (!Array.isArray(values) || !values.every(v => typeof v === "string" && moderationUrl(v))) throw new Error("Invalid MENA_HELD_NEWS_URLS");
  return new Set(values.map(moderationUrl));
}
export function applyHolds(data, env) {
  const holds = heldUrls(env);
  if (!holds.size) return data;
  const items = data.items.filter(item => {
    const key = moderationUrl(item.url);
    return !holds.has(key) && !holds.has(key.split("#", 1)[0]);
  });
  return {...data, items, count: Math.min(items.length, 250)};
}

// ---------- live wire ----------
// The GitHub job builds the full, graded wire every 15 minutes. This route fills the gap between runs:
// it reads the fastest feeds directly (kept under the free plan's 50 outbound requests per call),
// applies the same regional and materiality filters, and is cached for 150 seconds.
const G = "https://news.google.com/rss/search?hl=en-US&gl=US&ceid=US:en&q=";
export const WIRE_FEEDS = [
  ["BBC News", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", "global", "B2"],
  ["Bloomberg", "https://feeds.bloomberg.com/politics/news.rss", "global", "B2", "Bloomberg Politics"],
  ["Bloomberg", "https://feeds.bloomberg.com/markets/news.rss", "global", "B2", "Bloomberg Markets"],
  ["France 24", "https://www.france24.com/en/middle-east/rss", "global", "B2"],
  ["Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", "regional", "B3"],
  ["Al-Monitor", "https://www.al-monitor.com/rss", "regional", "B3"],
  ["The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/news/mena/?outputType=xml", "regional", "B3"],
  ["Gulf News", "https://gulfnews.com/feed", "regional", "B3"],
  ["Arab News", "https://www.arabnews.com/rss.xml", "regional", "B3"],
  ["Amwaj.media", "https://amwaj.media/rss", "regional", "B3"],
  ["The New Arab", "https://www.newarab.com/rss", "regional", "C3"],
  ["AGBI", "https://www.agbi.com/feed/", "business", "B3"],
  ["gCaptain", "https://gcaptain.com/feed/", "business", "B3"],
  ["Maritime Executive", "https://maritime-executive.com/articles.rss", "business", "B3"],
  ["Middle East Eye", "https://www.middleeasteye.net/rss", "partisan", "C3"],
  ["Iran International", "https://www.iranintl.com/en/feed", "partisan", "C3"],
  ["UN News", "https://news.un.org/feed/subscribe/en/news/region/middle-east/feed/rss.xml", "official", "A2"],
  // Verified English, publisher-operated analysis feeds.  Keep these aligned with
  // scripts/fetch_feeds.py so the live wire does not lose the scheduled wire's coverage.
  ["ECFR", "https://ecfr.eu/feed/", "analysis", "B3"],
  ["Stimson Center", "https://www.stimson.org/feed/", "analysis", "B3"],
  ["World Politics Review", "https://www.worldpoliticsreview.com/feed/", "analysis", "B3"],
  ["Geopolitical Monitor", "https://www.geopoliticalmonitor.com/feed/", "analysis", "C3"],
  ["Responsible Statecraft", "https://responsiblestatecraft.org/feeds/feed.rss", "analysis", "C3"],
  ["War on the Rocks", "https://warontherocks.com/feed/", "analysis", "C3"],
  ["The Diplomat", "https://thediplomat.com/feed/", "analysis", "C3"],
  ...[
    ["Reuters", "site:reuters.com+(Iran+OR+Hormuz+OR+Houthi+OR+Gulf+OR+Saudi+OR+UAE+OR+Qatar+OR+Israel+OR+Iraq+OR+Lebanon)+when:6h"],
    ["AP News", "site:apnews.com+(Iran+OR+Hormuz+OR+Houthi+OR+Saudi+OR+UAE+OR+Israel+OR+Gaza+OR+Lebanon)+when:6h"],
    ["Asharq Al-Awsat and Arab News", "(site:english.aawsat.com+OR+site:arabnews.com)+when:6h"],
    ["Khaleej Times, Zawya and Al Arabiya", "(site:khaleejtimes.com+OR+site:zawya.com+OR+site:english.alarabiya.net)+when:6h"],
    ["Sanctions", "(sanctions+OR+sanctioned+OR+designated+OR+OFAC+OR+OFSI)+(Iran+OR+Houthi+OR+Hezbollah+OR+IRGC+OR+Hamas+OR+Syria+OR+Iraq+OR+UAE+OR+Dubai)+when:6h"],
    ["Trade and investment", "(%22trade+agreement%22+OR+tariffs+OR+%22foreign+direct+investment%22+OR+%22capital+controls%22+OR+%22foreign+ownership%22)+(GCC+OR+UAE+OR+Saudi+OR+Qatar+OR+Egypt+OR+Turkey+OR+Morocco+OR+Algeria+OR+Iraq+OR+Jordan)+when:1d"],
    ["Shipping", "(UKMTO+OR+%22Red+Sea%22+OR+Hormuz+OR+%22Bab+el-Mandeb%22)+(vessel+OR+tanker+OR+ship+OR+shipping+OR+attack)+when:6h"],
    ["Energy", "(OPEC%2B+OR+Aramco+OR+ADNOC+OR+QatarEnergy+OR+Brent)+when:6h"],
    ["Levant", "(Lebanon+OR+Syria+OR+Hezbollah+OR+Gaza+OR+%22West+Bank%22)+when:3h"],
    ["Sudan, Libya, Iraq and Yemen", "(Sudan+OR+Libya+OR+Iraq+OR+Yemen)+(attack+OR+killed+OR+talks+OR+ceasefire+OR+oil)+when:6h"],
    ["Gulf markets", "(Tadawul+OR+%22Gulf+stocks%22+OR+sukuk+OR+PIF+OR+Mubadala+OR+ADIA+OR+%22Qatar+Investment+Authority%22)+when:1d"],
  ].map(([topic, query]) => ["GN", G + query, "aggregator", null, `${topic} via Google News`]),
];
const TRUSTED = new Set(["Reuters", "AP News", "Associated Press", "AFP", "Bloomberg", "Financial Times", "The Wall Street Journal",
  "The New York Times", "The Washington Post", "The Guardian", "BBC", "BBC News", "CNN", "Politico", "Axios", "Al Jazeera English",
  "Al-Monitor", "Asharq Al-Awsat", "ASHARQ AL-AWSAT English", "Arab News", "The National", "Gulf News", "Khaleej Times", "Zawya",
  "Al Arabiya English", "Saudi Gazette", "The Peninsula", "Kuwait Times", "Jordan Times", "L'Orient Today", "Rudaw", "The New Arab",
  "Middle East Eye", "Iran International", "IranWire", "Ahram Online", "Hurriyet Daily News", "Daily Sabah", "Anadolu Agency",
  "Libya Herald", "Sudan Tribune", "Radio Dabanga", "Enab Baladi", "The Arab Weekly", "The Times of Israel", "Times of Israel",
  "Haaretz", "Ynetnews", "The Jerusalem Post", "The Defense Post", "Breaking Defense", "Lloyd's List", "TradeWinds", "Splash247",
  "gCaptain", "S&P Global", "Argus Media", "MEES", "AGBI", "Arabian Business", "Semafor", "UN News",
  "ECFR", "Stimson Center", "World Politics Review", "Geopolitical Monitor", "Responsible Statecraft", "War on the Rocks", "The Diplomat",
  "U.S. Department of the Treasury", "Treasury", "OFAC", "OFSI"]);
const OFFICIAL_WIRE = new Set(["UN News", "U.S. Department of the Treasury", "Treasury", "OFAC", "OFSI"]);
const RELIABLE = {"Reuters": "B3", "AP News": "B3", "Associated Press": "B3", "Bloomberg": "B3", "Financial Times": "B3",
  "Asharq Al-Awsat": "B3", "ASHARQ AL-AWSAT English": "B3", "Arab News": "B3", "The National": "B3", "Al-Monitor": "B3",
  "Khaleej Times": "B3", "Zawya": "B3", "The Times of Israel": "B3", "The Guardian": "B3", "The Washington Post": "B3",
  "ECFR": "B3", "Stimson Center": "B3", "World Politics Review": "B3", "Geopolitical Monitor": "C3",
  "Responsible Statecraft": "C3", "War on the Rocks": "C3", "The Diplomat": "C3",
  "UN News": "A2", "U.S. Department of the Treasury": "A1", "Treasury": "A1", "OFAC": "A1", "OFSI": "A1"};
const ALIAS = {"Associated Press": "AP News", "ASHARQ AL-AWSAT English": "Asharq Al-Awsat", "Times of Israel": "The Times of Israel",
  "Al Jazeera": "Al Jazeera English", "Bloomberg.com": "Bloomberg", "Treasury (.gov)": "U.S. Department of the Treasury",
  "Home (.gov)": "U.S. Department of the Treasury", "Office of Foreign Assets Control": "OFAC",
  "Office of Financial Sanctions Implementation": "OFSI"};
const REGION = /\b(Iran\w*|Tehran|Hormuz|Houthi\w*|Yemen\w*|Red Sea|Saudi\w*|Riyadh|Aramco|UAE|Emirat\w*|Dubai|Abu Dhabi|ADNOC|Qatar\w*|Doha|Kuwait\w*|Oman\w*|Bahrain\w*|Gulf|GCC|Egypt\w*|Cairo|Suez|Israel\w*|Gaza|West Bank|Palestin\w*|Leban\w*|Hezbollah|Syria\w*|Iraq\w*|Baghdad|Kurd\w*|Turkey|Turkish|Libya\w*|Sudan\w*|Jordan\w*|OPEC|Brent|LNG|PIF|Tadawul|sukuk|Morocc\w*|Algeri\w*|Tunisi\w*|Somali\w*|Ethiopia\w*|Djibouti|Middle East|Mideast|CENTCOM|UKMTO|DFSA|FSRA|ADGM|DIFC|CBUAE|SAMA|QFCRA|Mubadala|ADIA|ADQ|QIA)\b/i;
const MATERIAL = /\b(strike\w*|attack\w*|missile\w*|drone\w*|kill\w*|war\b|military|clash\w*|troops|bomb\w*|raid\w*|nuclear|IRGC|Hamas|RSF|IDF|ceasefire|truce|talks|summit|negotiat\w*|envoy|mediat\w*|diplomat\w*|minister\w*|president|king|crown prince|parliament|election\w*|sanction\w*|OFAC|blockade|tariff\w*|embargo|Treasury|designat\w*|tanker\w*|shipping|vessel\w*|freight|port\b|ports\b|maritime|Hormuz|Suez|oil\b|gas\b|LNG|refiner\w*|OPEC\+?|crude|Brent|pipeline\w*|stock\w*|bond\w*|sukuk|IPO\w*|bank\w*|econom\w*|GDP|inflation|currency|reserves|deficit|debt|rating\w*|IMF|invest\w*|fund\w*|market\w*|budget|deal\w*|billion|export\w*|trade|security|intelligence|spy|cyber|arrest\w*|court|smuggl\w*|protest\w*|refugee\w*|aid|famine|regulat\w*|AML|laundering|terrorist financing|FATF|compliance|enforcement|penalt\w*|fined|fines|licen[cs]\w*|fraud|bribery|corruption)\b/i;
const GENERIC_HEADLINE = /^(?:(?:morning|evening|daily|midday|news) (?:briefing|recap|roundup)|welcome|good morning|good evening|closing summary|latest updates)[.!]?$/i;
const NOISE = /boat show|air ?show|award|festival|fashion|recipe|football|soccer|cricket|tennis|golf|basketball|Formula 1|\bF1\b|Grand Prix|concert|film|movie|cinema|luxury|villa|restaurant|Black Friday|\bsale\b|discount|wedding|horoscope|weather|lifestyle|celebrity|lottery|yacht/i;
// No generated translations: the terminal only presents English-source headlines.
const NON_ENGLISH_SCRIPT = /[\u0400-\u052f\u0590-\u05ff\u0600-\u06ff\u0700-\u074f\u0780-\u07bf\u3040-\u30ff\u3400-\u9fff\ua000-\ua4cf\uac00-\ud7af]/;
// Match the editorial gate in scripts/fetch_feeds.py for fast-feed candidates.
const FINANCIAL_SUPERVISOR = /\b(?:DFSA|FSRA|QFCRA|CBUAE|SAMA|Dubai Financial Services Authority|Financial Services Regulatory Authority|Qatar Financial Centre Regulatory Authority|Capital Markets? Authority|Securities and Commodities Authority|Central Bank of (?:the UAE|Bahrain|Qatar)|Saudi Central Bank|Qatar Central Bank|UAE Central Bank)\b/i;
const SUPERVISORY_ACTION = /\b(?:fin(?:e|es|ed)|penalt(?:y|ies)|censur\w*|enforcement|licen[cs]\w*|authori[sz]\w*|consult\w*|rulebook|guidance|sandbox|supervis\w*|prudential|compliance|warning|audit\w*|sanction\w*|revok\w*|suspend\w*)\b/i;
const ROUTINE_COMPLIANCE = /\b(?:AML|CFT|KYC|anti[- ]money laundering|money laundering|terrorist financing|know your customer|FATF|MENAFATF|financial crime|compliance (?:officers?|failures?|requirements?|updates?)|capital requirements?|jurisdiction clause|investment fraud|Ponzi scheme\w*)\b/i;
const DISCIPLINARY_ACTION = /\b(?:fin(?:e|es|ed)|penalt(?:y|ies)|censur\w*|enforcement action|revok\w*|suspend\w*)\b/i;
const ECONOMIC_STATECRAFT = /\b(?:OFAC|OFSI|(?:US|U\.S\.|UK|U\.K\.|UN|EU)\s+(?:economic\s+)?sanctions|export controls?|asset freez\w*|shadow (?:fleet|banking)|sanctions evasion)\b/i;
const STRATEGIC_ECONOMICS = /\b(?:capital (?:controls?|flows?)|cross[- ]border (?:capital|payments?|settlement|investment|trade)|foreign (?:direct investment|ownership|investment access)|market access|trade agreement|interest rates?|(?:policy|benchmark|key) rates?|free zones?.{0,85}(?:mainland|onshore)|(?:DIFC|ADGM|financial firms).{0,85}(?:operate|business|settle).{0,45}(?:mainland|onshore|dirham))\b/i;

function editorialKeep(title, source) {
  const supervisorySource = FINANCIAL_SUPERVISOR.test(source);
  const supervisoryTitle = FINANCIAL_SUPERVISOR.test(title) || /\b(?:ADGM|DIFC)\b/i.test(title);
  if ((supervisorySource || supervisoryTitle) && DISCIPLINARY_ACTION.test(title)) return false;
  if (ECONOMIC_STATECRAFT.test(title)) return true;
  if (ROUTINE_COMPLIANCE.test(title) || ROUTINE_COMPLIANCE.test(source)) return false;
  if (STRATEGIC_ECONOMICS.test(title)) return true;
  return !(supervisorySource || (supervisoryTitle && SUPERVISORY_ACTION.test(title)));
}
const THEATRES = [["hormuz", /\b(Hormuz|UKMTO|Fujairah|Ras Laffan)\b/gi], ["redsea", /\b(Houthi\w*|Red Sea|Bab el-Mandeb|Yemen\w*|Sanaa|Aden|Suez)\b/gi],
  ["opec", /\b(OPEC\+?|Brent|oil price|crude price)\b/gi], ["iran", /\b(Iran\w*|Tehran|IRGC|Khamenei|nuclear)\b/gi],
  ["levant", /\b(Israel\w*|Gaza|West Bank|Netanyahu|IDF|Jordan\w*|Hamas|Palestin\w*)\b/gi], ["lebanon", /\b(Leban\w*|Hezbollah|Beirut|UNIFIL)\b/gi],
  ["syria", /\b(Syria\w*|Damascus|Aleppo|Idlib)\b/gi], ["iraq", /\b(Iraq\w*|Baghdad|Kurd\w*|Erbil|Basra)\b/gi],
  ["sudan", /\b(Sudan\w*|Khartoum|RSF|Darfur|El Fasher)\b/gi], ["turkey", /\b(Turkey|Turkish|T[uü]rkiye|Erdogan|Ankara)\b/gi],
  ["horn", /\b(Somali\w*|Ethiopia\w*|Eritrea\w*|Djibouti)\b/gi], ["libya", /\b(Libya\w*|Tripoli|Benghazi|Haftar)\b/gi],
  ["nile", /\b(Egypt\w*|Cairo|Nile|GERD)\b/gi], ["maghreb", /\b(Morocc\w*|Algeri\w*|Tunisi\w*|Western Sahara)\b/gi],
  ["gulf", /\b(Saudi\w*|Riyadh|Aramco|PIF|UAE|Emirat\w*|Dubai|Abu Dhabi|ADNOC|Qatar\w*|Doha|Kuwait\w*|Oman\w*|Bahrain\w*|GCC|Gulf|DFSA|DIFC|ADGM)\b/gi]];
const TAGS = [["Conflict", /\b(strike\w*|attack\w*|missile\w*|drone\w*|kill\w*|war\b|military|clash\w*|troops|bomb\w*|raid\w*|IDF|IRGC|intercept\w*|shelling|navy|armed|hostage\w*)\b/gi],
  ["Shipping", /\b(tanker\w*|shipping|vessel\w*|freight|port\b|ports\b|ships?\b|maritime|container\w*|rerout\w*|convoy)\b/gi],
  ["Sanctions", /\b(sanction\w*|OFAC|OFSI|blockade|Treasury|designat\w*|embargo|export control\w*|blacklist\w*|asset freeze|shadow bank\w*|illicit financ\w*|general licen[cs]e)\b/gi],
  ["Energy", /\b(oil\b|gas\b|LNG|refiner\w*|OPEC\+?|crude|Brent|Aramco|ADNOC|pipeline\w*|energy|petrochemical\w*|barrels)\b/gi],
  ["Markets", /\b(stock\w*|bond\w*|sukuk|IPO\w*|bank\w*|econom\w*|GDP|inflation|currency|reserves|deficit|debt|rating\w*|IMF|invest\w*|fund\w*|PIF|Mubadala|ADIA|QIA|Tadawul|market\w*|budget|deal\w*|billion|capital controls?|trade agreement|tariffs?|foreign ownership|financial free zones?|interest rates?)\b/gi],
  ["Diplomacy", /\b(talks|ceasefire|minister\w*|summit|negotiat\w*|envoy|mediat\w*|truce|diplomat\w*|embassy|ambassador|treaty|UN\b|United Nations|election\w*|parliament|court)\b/gi]];

const WIRE_CACHE_SECONDS = 150;
const GOOGLE_CACHE_SECONDS = 900;
const GOOGLE_CACHE_URL = "https://mena-cache.internal/wire-google-last-good";
const FULL_WIRE_URL = "https://harveyuae.github.io/MENA-Monitor-Terminal/data/feed.json";
const WIRE_CONNECTIONS = 6;
const WIRE_DEADLINE_MS = 9500;
const FEED_DEADLINE_MS = 3500;
const wireState = {at: 0, data: null, pending: null, breaker: new Map()};

function decode(s) {
  return String(s || "").replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1").replace(/<[^>]+>/g, " ")
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
    .replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(Number(n))).replace(/&#x([0-9a-f]+);/gi, (_, n) => String.fromCodePoint(parseInt(n, 16)))
    .replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();
}

export function parseFeed(xml) {
  const out = [];
  for (const m of String(xml).matchAll(/<(item|entry)\b[\s\S]*?<\/\1>/gi)) {
    const block = m[0];
    const field = name => { const r = block.match(new RegExp(`<${name}\\b[^>]*>([\\s\\S]*?)</${name}>`, "i")); return r ? decode(r[1]) : ""; };
    let link = field("link");
    if (!link) { const h = block.match(/<link\b[^>]*href="([^"]+)"/i); link = h ? h[1].replace(/&amp;/g, "&") : ""; }
    out.push({title: field("title"), link, date: field("pubDate") || field("published") || field("updated") || field("dc:date"),
      source: field("source"), desc: field("description") || field("summary")});
  }
  return out;
}

function classify(title, rules, fallback) {
  let best = fallback, score = 0;
  for (const [name, rx] of rules) { const n = (title.match(rx) || []).length; if (n > score) { best = name; score = n; } }
  return best;
}

export function wireItems(feed, entries, now = Date.now()) {
  const [name, url, label = "aggregator", grade = null] = feed;
  const open = name === "GN" && !url.includes("site:");
  const rows = [];
  for (const e of entries.slice(0, 60)) {
    const t = Date.parse(e.date);
    if (!t || t > now + 5 * 60e3 || now - t > 24 * 36e5 || !/^https:\/\//.test(e.link)) continue;
    let title = e.title.slice(0, 300), source = name, gr = grade, lab = label;
    if (name === "GN") {
      const raw = e.source || (title.includes(" - ") ? title.split(" - ").pop() : "");
      if (raw && title.endsWith(" - " + raw)) title = title.slice(0, -(raw.length + 3));
      const base = ALIAS[raw] || raw;
      if (!base || (open && !TRUSTED.has(base))) continue;
      source = base + " (via Google News)"; gr = RELIABLE[base] || "C3"; lab = OFFICIAL_WIRE.has(base) ? "official" : "aggregator";
    }
    const text = title + " " + e.desc;
    if (!title || NON_ENGLISH_SCRIPT.test(title) || GENERIC_HEADLINE.test(title.trim()) || NOISE.test(title) || !editorialKeep(title, source) || !REGION.test(text)
      || (!MATERIAL.test(text) && !STRATEGIC_ECONOMICS.test(title))) continue;
    const tag = classify(title, TAGS, "Diplomacy");
    rows.push({t: new Date(t).toISOString(), publishedAt: new Date(t).toISOString(), title, source, label: lab, grade: gr || "C3",
      url: e.link, theatre: classify(title, THEATRES, "gulf"), tag, weight: tag === "Conflict" && /^[AB]/.test(gr || "") ? 2 : 1,
      summary: name === "GN" ? "" : decode(e.desc).slice(0, 300), alsoReportedBy: [], auto: true, edge: true});
  }
  return rows;
}

async function readFeed(feed, deadline) {
  if (deadline.aborted) return {skipped: true, failure: "Refresh deadline"};
  const key = feed[1];
  const b = wireState.breaker.get(key);
  if (b && b.until > Date.now()) return {skipped: true, failure: b.failure, retryAt: new Date(b.until).toISOString()};
  let failure;
  try {
    const r = await fetch(feed[1], {headers: {"User-Agent": "Mozilla/5.0 (compatible; MENARiskTerminal/1.0)", Accept: "application/rss+xml, application/xml, text/xml"},
      signal: AbortSignal.any([deadline, AbortSignal.timeout(FEED_DEADLINE_MS)])});
    if (!r.ok) {
      failure = "HTTP " + r.status;
      await r.body?.cancel();
      throw new Error(failure);
    }
    const xml = await r.text();
    // A publisher challenge or error page can return 200 and must not count as reachable RSS.
    const root = xml.trimStart().replace(/^(?:<\?[\s\S]*?\?>\s*|<!--[\s\S]*?-->\s*)*/, "");
    if (!/^(?:<!doctype\s+(?:rss|feed|rdf:rdf)\b[^>]*>\s*)?<(?:rss|feed|rdf:rdf)(?=[\s>])/i.test(root)) {
      failure = "Invalid RSS or Atom response";
      throw new Error(failure);
    }
    const rows = wireItems(feed, parseFeed(xml));
    wireState.breaker.delete(key);
    return {rows};
  } catch (error) {
    if (deadline.aborted) return {failure: failure || "Refresh deadline"};
    failure ||= error?.name === "TimeoutError" ? "Feed timed out" : "Feed request failed";
    // Rest a failing feed for 5, 10, 20 ... up to 60 minutes.
    const fails = (b?.fails || 0) + 1;
    const until = Date.now() + Math.min(5 * 2 ** (fails - 1), 60) * 60e3;
    wireState.breaker.set(key, {fails, until, failure});
    return {failure, retryAt: new Date(until).toISOString()};
  }
}

async function reuseGoogleFeeds(feeds, results, ctx) {
  const google = results.flatMap((result, index) => feeds[index][0] === "GN" ? [[feeds[index][1], result]] : []);
  if (!google.length) return;
  const key = new Request(GOOGLE_CACHE_URL);
  const cached = google.some(([, result]) => !result.rows) ? await caches.default.match(key) : undefined;
  const previous = cached ? await cached.json() : {};
  const now = Date.now();
  const snapshot = {};
  for (const [url, result] of google) {
    if (result.rows) {
      snapshot[url] = {at: now, rows: result.rows};
      continue;
    }
    const saved = previous[url];
    if (saved && now - saved.at < GOOGLE_CACHE_SECONDS * 1000) {
      snapshot[url] = saved;
      result.cachedRows = saved.rows.filter(item => now - Date.parse(item.publishedAt) <= 24 * 36e5);
      if (result.cachedRows.length) result.cachedAt = new Date(saved.at).toISOString();
    }
  }
  if (google.some(([, result]) => result.rows)) {
    ctx.waitUntil(caches.default.put(key, new Response(JSON.stringify(snapshot), {
      headers: {"Cache-Control": `public, max-age=${GOOGLE_CACHE_SECONDS}`},
    })));
  }
}

async function fullWireGoogleHeadlines(now = Date.now()) {
  try {
    const response = await fetch(FULL_WIRE_URL, {signal: AbortSignal.timeout(1500)});
    if (!response.ok) {
      await response.body?.cancel();
      return null;
    }
    const feed = await response.json();
    const age = now - Date.parse(feed.lastSuccessfulCheck);
    if (!(age >= -60e3 && age <= 30 * 60e3) || !Array.isArray(feed.items)) return null;
    const rows = feed.items.filter(item => {
      const match = item.source?.match(/^(.+) \(via Google News\)$/);
      const base = match && (ALIAS[match[1]] || match[1]);
      const publishedAge = now - Date.parse(item.publishedAt || item.t);
      return base && TRUSTED.has(base) && typeof item.title === "string" && item.title &&
        publishedAge >= -5 * 60e3 && publishedAge <= 24 * 36e5 &&
        /^https:\/\/news\.google\.com\//.test(item.url);
    }).slice(0, 60);
    return rows.length ? {rows, collectedAt: feed.lastSuccessfulCheck} : null;
  } catch {
    return null;
  }
}

export async function buildWire(feeds = WIRE_FEEDS, ctx) {
  const deadline = AbortSignal.timeout(WIRE_DEADLINE_MS);
  const results = new Array(feeds.length);
  let nextFeed = 0;
  const readQueue = async () => {
    while (nextFeed < feeds.length) {
      const index = nextFeed++;
      results[index] = await readFeed(feeds[index], deadline);
    }
  };
  await Promise.all(Array.from({length: Math.min(WIRE_CONNECTIONS, feeds.length)}, readQueue));
  if (ctx) await reuseGoogleFeeds(feeds, results, ctx);
  const missingGoogle = ctx && results.some((r, i) => feeds[i][0] === "GN" && r.failure) &&
    !results.some((r, i) => feeds[i][0] === "GN" && (r.rows?.length || r.cachedAt));
  const backup = missingGoogle ? await fullWireGoogleHeadlines() : null;
  const seen = new Set(), items = [];
  for (const rows of [...results.map(r => r.rows || r.cachedRows || []), backup?.rows || []]) for (const x of rows) {
    const k = x.url.split("#")[0] + "|" + x.title.toLowerCase();
    if (seen.has(k)) continue;
    seen.add(k); items.push(x);
  }
  items.sort((a, b) => b.t.localeCompare(a.t));
  const failures = results.flatMap((result, index) => {
    if (!result.failure) return [];
    const [name, url, , , displayName] = feeds[index];
    const source = name === "GN" ? `Google News: ${new URL(url).searchParams.get("q")}` : name;
    return [{source, url, ...(displayName && {displayName}),
      reason: result.failure, attempted: !result.skipped,
      ...(result.retryAt && {retryAt: result.retryAt}), ...(result.cachedAt && {cachedAt: result.cachedAt})}];
  });
  return {generatedAt: new Date().toISOString(), sources: {configured: feeds.length,
    attempted: results.filter(r => !r.skipped).length, reachable: results.filter(r => r.rows).length,
    cached: results.filter(r => r.cachedAt).length, fullWireBackup: backup?.rows.length || 0,
    ...(backup && {fullWireBackupAt: backup.collectedAt}), failures},
    count: Math.min(items.length, 250), items: items.slice(0, 250)};
}

async function wire(ctx) {
  if (wireState.data && Date.now() - wireState.at < WIRE_CACHE_SECONDS * 1000) return wireState.data;
  if (!wireState.pending) {
    wireState.pending = cached("wire-v7", WIRE_CACHE_SECONDS, ctx, () => buildWire(WIRE_FEEDS, ctx), data => data.sources.reachable > 0).then(data => {
      if (data.sources.reachable) {
        wireState.data = data;
        wireState.at = Date.parse(data.generatedAt) || Date.now();
      }
      return data;
    }).finally(() => { wireState.pending = null; });
  }
  return wireState.pending;
}
