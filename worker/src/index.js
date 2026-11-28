// MENA Risk Terminal edge worker (Cloudflare Workers, no dependencies).
//
// Routes (all GET unless noted; every response carries CORS for ALLOWED_ORIGIN):
//   /health                       status and which optional features are configured
//   /adsb/mil                     military aircraft (adsb.lol), cached 30 s
//   /adsb/sqk/7500|7600|7700      emergency squawks, cached 30 s
//   /adsb/point/:lat/:lon/:nm     aircraft in a circle (nm <= 250), cached 60 s
//   /firms                        NASA FIRMS VIIRS fire detections over MENA, last 24 h, GeoJSON, cached 30 min
//   /outages                      Cloudflare Radar internet outages in MENA, last 7 days, cached 15 min
//   POST /ask                     Ask the desk: the page's grounded prompt answered by Gemini, streamed
// Cron: dispatches the repository's refresh workflows, because GitHub's own scheduler skips many runs.
//
// Secrets: GEMINI_API_KEY, GITHUB_TOKEN (fine-grained, Actions read/write on the repo),
//          FIRMS_MAP_KEY (optional), RADAR_TOKEN (optional, Cloudflare API token with Radar read).
// Vars:    ALLOWED_ORIGIN, GITHUB_REPO, GEMINI_MODEL, REFRESH_WORKFLOWS.

const MENA = ["AE","SA","QA","KW","OM","BH","EG","IQ","JO","IR","IL","PS","TR","LB","SD","YE","SY","LY","TN","DZ","MA"];
const FIRMS_BOX = "-18,12,63,42"; // west,south,east,north
const ASK_PREAMBLE = "You are a senior MENA geopolitics";
const ASK_MAX_CHARS = 60000;
const ASK_PER_MINUTE = 5;
const ASK_PER_DAY = 60;

export default {
  async fetch(request, env, ctx) {
    const origin = env.ALLOWED_ORIGIN || "https://harveyuae.github.io";
    const cors = {
      "Access-Control-Allow-Origin": origin,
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
          refresh: !!env.GITHUB_TOKEN}, cors, 0);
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
    ctx.waitUntil(dispatchRefresh(env));
  },
};

function json(data, cors, maxAge, status = 200) {
  return new Response(JSON.stringify(data), {status, headers: {...cors, "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": maxAge ? `public, max-age=${maxAge}` : "no-store"}});
}

// Edge cache keyed on a synthetic URL so different routes never collide.
async function cached(key, seconds, ctx, produce) {
  const cache = caches.default;
  const req = new Request("https://mena-cache.internal/" + key);
  const hit = await cache.match(req);
  if (hit) return hit.json();
  const data = await produce();
  ctx.waitUntil(cache.put(req, new Response(JSON.stringify(data), {headers: {"Cache-Control": `public, max-age=${seconds}`}})));
  return data;
}

async function upstream(url, init = {}) {
  const r = await fetch(url, {...init, headers: {"User-Agent": "mena-risk-terminal-worker/1.0", ...(init.headers || {})}});
  if (!r.ok) throw new Error(`${new URL(url).host} ${r.status}`);
  return r;
}

// ---------- aircraft ----------
async function adsb(path, cors, ctx) {
  let target, ttl = 30;
  let m;
  if (path === "/adsb/mil") target = "mil";
  else if ((m = path.match(/^\/adsb\/sqk\/(7500|7600|7700)$/))) target = "sqk/" + m[1];
  else if ((m = path.match(/^\/adsb\/point\/(-?\d{1,2}(?:\.\d+)?)\/(-?\d{1,3}(?:\.\d+)?)\/(\d{1,3})$/))) {
    const [lat, lon, nm] = [Number(m[1]), Number(m[2]), Math.min(250, Number(m[3]))];
    if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return json({error: "bad point"}, cors, 0, 400);
    target = `point/${lat}/${lon}/${nm}`; ttl = 60;
  } else return json({error: "not found"}, cors, 0, 404);
  const data = await cached("adsb/" + target, ttl, ctx, async () => (await upstream("https://api.adsb.lol/v2/" + target)).json());
  return json(data, cors, ttl);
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

async function ask(request, env, cors, origin) {
  if (!env.GEMINI_API_KEY) return json({error: "not configured"}, cors, 0, 501);
  // Browsers send Origin; this keeps casual use from other sites out (it is not a security boundary).
  if (request.headers.get("Origin") !== origin) return json({error: "forbidden"}, cors, 0, 403);
  let body;
  try { body = await request.json(); } catch { return json({error: "bad request"}, cors, 0, 400); }
  const prompt = typeof body?.prompt === "string" ? body.prompt : "";
  if (!prompt.startsWith(ASK_PREAMBLE) || prompt.length > ASK_MAX_CHARS) return json({error: "bad request"}, cors, 0, 400);
  if (await rateLimited(request)) return json({error: "rate_limited"}, cors, 0, 429);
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
export async function dispatchRefresh(env) {
  if (!env.GITHUB_TOKEN) return [];
  const repo = env.GITHUB_REPO || "HarveyUAE/MENA-Monitor-Terminal";
  const workflows = (env.REFRESH_WORKFLOWS || "refresh-headlines.yml,refresh-situation.yml").split(",").map(s => s.trim()).filter(Boolean);
  const results = [];
  for (const wf of workflows) {
    const r = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(wf)}/dispatches`, {
      method: "POST",
      headers: {Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "mena-risk-terminal-worker/1.0", "Content-Type": "application/json"},
      body: JSON.stringify({ref: "main"}),
    });
    results.push([wf, r.status]);
    if (r.status !== 204) console.log(`dispatch ${wf}: HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
  }
  return results;
}
