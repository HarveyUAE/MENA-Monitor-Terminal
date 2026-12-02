(() => {
  "use strict";
  // Live MENA map: one interactive map with toggleable layers, presets, a time window and a
  // synced event list. Map state lives in the URL (#map/<window>/<layers>/<lat>,<lon>,<zoom>).
  const D = window.MENA_MAP_DATA;
  const view = document.getElementById("mapWorkspace");
  if (!D || !view) return;

  const LIB = "https://cdnjs.cloudflare.com/ajax/libs/maplibre-gl/4.7.1/";
  const STYLE = {dark:"https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
                 light:"https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"};
  const USGS = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson";
  const EONET = "https://eonet.gsfc.nasa.gov/api/v3/events/geojson?status=open&days=10&bbox=-20,46,66,-2";
  const BOX = {w:-20, s:-2, e:66, n:46};
  // adsb.lol sends no CORS headers. With the edge worker configured (meta "mena-worker"), flight data,
  // fires and outages come from it; otherwise flights go through the public relay the wire already uses.
  const WORKER = (() => { try { const u = new URL(document.querySelector('meta[name="mena-worker"]')?.content || ""); return u.protocol === "https:" || /^(localhost|127\.0\.0\.1)$/.test(u.hostname) ? u.href.replace(/\/+$/, "") : ""; } catch { return ""; } })();
  const RELAY = "https://allorigins.hexlet.app/raw?cacheMaxAge=60&url=";
  const ISO_NAME = {AE:"UAE", SA:"Saudi Arabia", QA:"Qatar", KW:"Kuwait", OM:"Oman", BH:"Bahrain", EG:"Egypt", IQ:"Iraq", JO:"Jordan",
    IR:"Iran", IL:"Israel", PS:"Palestine", TR:"Turkey", LB:"Lebanon", SD:"Sudan", YE:"Yemen", SY:"Syria", LY:"Libya", TN:"Tunisia", DZ:"Algeria", MA:"Morocco"};
  const ADSB = "https://api.adsb.lol/v2/";
  // Centres of 250 nm sampling circles that together cover most MENA airspace.
  const HOME = {center:[26, 25], zoom:3.1};
  const WINDOWS = {"1h":1, "6h":6, "24h":24, "48h":48, "72h":72, "7d":168};
  const TAG_COLORS = {Conflict:"#ef5350", Shipping:"#29b6f6", Energy:"#ffa726", Sanctions:"#ab47bc", Regulation:"#26a69a", Diplomacy:"#66bb6a", Markets:"#ffd54f"};

  // id, group, label, color, kind. Wire layers are one per tag so each can be toggled.
  const LAYERS = [
    ["risk", "Intelligence", "Country risk score", "#e57373", "fill"],
    ["maritime", "Intelligence", "Maritime incidents", "#00e5ff", "point"],
    ...Object.entries(TAG_COLORS).map(([tag, color]) => ["w-" + tag.toLowerCase(), "Live wire", tag, color, "wire"]),
    ["outages", "Infrastructure", "Internet outages (Cloudflare Radar)", "#7c4dff", "point", "worker"],
    ["chokepoints", "Infrastructure", "Chokepoints", "#fdd835", "point"],
    ["energy", "Infrastructure", "Energy terminals", "#ff9800", "point"],
    ["pipelines", "Infrastructure", "Pipelines (approx.)", "#ff7043", "line"],
    ["cables", "Infrastructure", "Undersea cables", "#4dd0e1", "line"],
    ["bases", "Military", "Military bases", "#90a4ae", "point"],
    ["nuclear", "Military", "Nuclear sites", "#c6ff00", "point"],
    ["aircraft-mil", "Air", "Military aircraft (live)", "#b39ddb", "point"],
    ["aircraft-emg", "Air", "Emergency squawks (live)", "#ff1744", "point"],
    ["gps", "Air", "GPS interference (6 h)", "#ffea00", "fill"],
    ["quakes", "Natural", "Earthquakes M4.5+", "#f06292", "point"],
    ["natural", "Natural", "Fires, storms & dust (NASA)", "#ff8a65", "point"],
    ["fires", "Natural", "Satellite fire detections (NASA FIRMS, 24 h)", "#ff3d00", "point", "worker"],
  ];
  const WIRE = LAYERS.filter(l => l[4] === "wire").map(l => l[0]);
  const PRESETS = {
    default: ["risk", "maritime", ...WIRE, "chokepoints", "energy", "aircraft-emg", "outages", "quakes"],
    conflict: ["risk", "maritime", "w-conflict", "w-sanctions", "bases", "nuclear", "outages", "fires"],
    shipping: ["maritime", "w-shipping", "chokepoints", "energy", "pipelines", "cables", "gps"],
    energy: ["w-energy", "w-markets", "energy", "pipelines", "chokepoints", "fires"],
    military: ["maritime", "w-conflict", "bases", "nuclear", "chokepoints", "aircraft-mil", "aircraft-emg", "gps"],
    all: LAYERS.map(l => l[0]),
    minimal: ["risk", "maritime", "chokepoints"],
  };
  const PRESET_LABELS = {default:"Overview", conflict:"Conflict", shipping:"Shipping", energy:"Energy", military:"Military", all:"All", minimal:"Minimal"};

  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const safeUrl = raw => { try { const u = new URL(raw); return u.protocol === "https:" && !u.username ? u.href : ""; } catch { return ""; } };
  const coverageHref = item => item.event ? window.MenaBriefings.situationHref(item.event) :
    item.layer?.startsWith("w-") ? window.MenaBriefings.wireHref(item.url) : "";
  const timeFmt = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"});
  const ago = ms => { const m = Math.max(0, Math.round((Date.now() - ms) / 6e4)); return m < 60 ? `${m}m ago` : m < 2880 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)}d ago`; };
  const $ = id => document.getElementById(id);
  const isDark = () => {
    // A dark basemap reads best for a monitoring wall; use the light one only when the page is set to light.
    return document.documentElement.getAttribute("data-theme") !== "light";
  };
  const getJson = async (url, ms = 12000) => {
    const r = await fetch(url, {cache:"no-cache", credentials:"omit", signal:AbortSignal.timeout(ms)});
    if (!r.ok) throw Error(url + " " + r.status);
    return r.json();
  };
  const hash = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) | 0; return h; };
  // Spread items that share a place so they don't sit exactly on top of each other.
  const jitter = (pt, key, amount = 0.12) => [pt[0] + ((hash(key) % 1000) / 1000) * amount - amount / 2,
                                              pt[1] + ((hash(key + "y") % 1000) / 1000) * amount - amount / 2];

  // ---------- locating headlines ----------
  const firstCountry = D.places.findIndex(p => p[0] === "Iran");
  const matchers = D.places.map(([name, lon, lat, ...aliases], index) => {
    const latin = [name, ...aliases].filter(a => !/[؀-ۿ]/.test(a)).map(a => a.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const arabic = [name, ...aliases].filter(a => /[؀-ۿ]/.test(a));
    const re = latin.length ? new RegExp(`(?:^|[^\\p{L}])(?:${latin.join("|")})(?![\\p{L}])`, "iu") : null;
    return {name, pt:[lon, lat], country:index >= firstCountry, test: text => (re && re.test(text)) || arabic.some(a => text.includes(a))};
  });
  const locate = (text, theatre) => {
    const hit = matchers.find(m => m.test(text));
    if (hit) return {pt:hit.pt, where:hit.name, approx:hit.country};
    const t = D.theatres[theatre];
    return t ? {pt:t, where:"Theatre: " + theatre, approx:true} : null;
  };

  // ---------- state ----------
  const state = {window:"24h", layers:new Set(PRESETS.default), preset:"default", view:null};
  const data = {wire:[], maritime:[], quakes:[], natural:[], aircraft:[], outages:[], fires:null, gps:null, airAt:0, risk:null, cables:null, loaded:{}, errors:{}};
  const available = id => WORKER || LAYERS.find(l => l[0] === id)?.[5] !== "worker";
  let map, mapReady = false, loadingLib, initializingMap, refreshing, checked = false, refreshTimer, popup, saveTimer, styleDark;

  function readHash() {
    const parts = location.hash.slice(1).split("/");
    if (parts[0] !== "map") return false;
    if (WINDOWS[parts[1]]) state.window = parts[1];
    if (parts[2]) {
      if (PRESETS[parts[2]]) { state.preset = parts[2]; state.layers = new Set(PRESETS[parts[2]]); }
      else { const ids = parts[2].split(".").filter(id => LAYERS.some(l => l[0] === id)); if (ids.length) { state.layers = new Set(ids); state.preset = ""; } }
    }
    const v = (parts[3] || "").split(",").map(Number);
    if (v.length === 3 && v.every(Number.isFinite)) state.view = {center:[v[1], v[0]], zoom:v[2]};
    return true;
  }
  function saveHash() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      if (!fullMapActive()) return;
      const layers = state.preset || [...state.layers].join(".");
      const current = state.view || HOME;
      const c = mapReady ? map.getCenter() : {lat:current.center[1], lng:current.center[0]};
      const z = mapReady ? map.getZoom() : current.zoom;
      history.replaceState(history.state, "", `#map/${state.window}/${layers}/${c.lat.toFixed(2)},${c.lng.toFixed(2)},${z.toFixed(1)}`);
    }, 250);
  }
  const fullMapActive = () => location.hash.slice(1).split("/")[0] === "map";
  const compact = () => view.parentElement?.id === "overviewMapMount";
  const isActive = () => fullMapActive() || compact() && !$("overviewMapMount").closest(".view").hidden;
  const scopeViews = {
    all: {...HOME,preset:"default"},
    hormuz: {center:[56.3,26.3],zoom:5.5,preset:"shipping"},
    redsea: {center:[39.5,19],zoom:4.6,preset:"shipping"},
    sanctions: {center:[48,26],zoom:4.2,preset:"conflict"},
  };
  let watchScope = "all";
  let watchWindow = "24h";

  // ---------- data ----------
  function riskScores(desk) {
    const sc = desk?.cols?.scorecards?.[0]?.[1];
    const w = sc?.weights || {};
    const out = {};
    for (const c of sc?.countries || []) {
      const score = Object.entries(w).reduce((sum, [dim, weight]) => sum + (Number(c[dim]) || 0) * weight, 0);
      out[c.name === "UAE" ? "United Arab Emirates" : c.name] = {score:Math.round(score * 10) / 10, id:c.id, trend:c.trend, note:c.note, name:c.name, grade:c.evidenceGrade};
    }
    return out;
  }
  async function loadCore() {
    const [feed, situation, desk, geo, cables] = await Promise.allSettled([
      getJson("data/feed.json"), getJson("data/situation.json"), getJson("data/desk.json"),
      data.risk ? null : getJson("mena-geo.json"), data.cables ? null : getJson("data/layers/cables.geojson"),
    ]);
    if (feed.status === "fulfilled" && feed.value?.items) {
      data.wire = feed.value.items.flatMap(x => {
        if(!window.MenaEnglish.text(x.title))return [];
        const t = Date.parse(x.publishedAt || x.t);
        const loc = Number.isFinite(t) && locate(`${x.title} ${x.summary || ""}`, x.theatre);
        if (!loc || !TAG_COLORS[x.tag]) return [];
        return [{id:"w" + hash(x.url), layer:"w-" + x.tag.toLowerCase(), title:x.title, source:x.source, url:x.url, time:t,
                 tag:x.tag, grade:x.grade, label:x.label, where:loc.where, approx:loc.approx, pt:jitter(loc.pt, x.url, loc.approx ? 0.6 : 0.15)}];
      });
      data.loaded.wire = feed.value.lastSuccessfulCheck || feed.value.checkedAt;
    } else data.errors.wire = true;
    if (situation.status === "fulfilled" && situation.value?.events) {
      data.maritime = situation.value.events.flatMap(window.MenaEnglish.event).flatMap(ev => {
        const lead = ev.reports.find(r => r.id === ev.leadId) || ev.reports[0];
        const place = ev.title.split("·").pop();
        const loc = locate(place, "") || locate(ev.title, ev.scope === "sanctions" ? "gulf" : ev.scope);
        const t = Date.parse(ev.latestReportAt || ev.publishedAt);
        if (!loc || !Number.isFinite(t) || ev.scope === "sanctions") return [];
        return [{id:"m" + ev.id, layer:"maritime", title:ev.title, source:lead?.publisher, url:lead?.url, time:t,
                 tag:ev.status === "official" ? "Official record" : "Report", where:loc.where, approx:true,
                 status:ev.status, count:ev.reports.length, pt:jitter(loc.pt, ev.id, 0.35), event:ev.id}];
      });
      data.loaded.maritime = situation.value.checkedAt;
    } else data.errors.maritime = true;
    if (desk.status === "fulfilled") data.scores = riskScores(desk.value);
    if (geo.status === "fulfilled" && geo.value) data.geo = geo.value;
    if (cables.status === "fulfilled" && cables.value) data.cables = cables.value;
    if (data.geo && data.scores) {
      // The outline file has some empty or open rings; drop and close them so the map accepts every country.
      const clean = polys => polys.map(poly => poly.filter(r => Array.isArray(r) && r.length >= 3)
        .map(r => (r[0][0] === r.at(-1)[0] && r[0][1] === r.at(-1)[1]) ? r : [...r, r[0]]))
        .filter(poly => poly.length && poly[0].length >= 4);
      data.risk = {type:"FeatureCollection", features:data.geo.filter(c => data.scores[c.n]).map(c => ({
        type:"Feature", properties:{...data.scores[c.n], geoName:c.n}, geometry:{type:"MultiPolygon", coordinates:clean(c.p)}}))
        .filter(f => f.geometry.coordinates.length)};
    }
  }
  async function loadLive() {
    const [q, n] = await Promise.allSettled([getJson(USGS), getJson(EONET)]);
    if (q.status === "fulfilled") {
      data.quakes = (q.value.features || []).flatMap(f => {
        const [lon, lat] = f.geometry?.coordinates || [];
        if (!(lon >= BOX.w && lon <= BOX.e && lat >= BOX.s && lat <= BOX.n)) return [];
        return [{id:"q" + f.id, layer:"quakes", title:`M${f.properties.mag} · ${f.properties.place}`, source:"USGS",
                 url:f.properties.url, time:f.properties.time, tag:"Earthquake", mag:f.properties.mag, where:f.properties.place, pt:[lon, lat]}];
      });
      data.loaded.quakes = new Date().toISOString();
    } else data.errors.quakes = true;
    if (n.status === "fulfilled") {
      data.natural = (n.value.features || []).flatMap(f => {
        const g = f.geometry;
        const pt = g?.type === "Point" ? g.coordinates : g?.type === "Polygon" ? g.coordinates[0][0] : null;
        const t = Date.parse(f.properties?.date);
        if (!pt || !Number.isFinite(t)) return [];
        const cat = f.properties?.categories?.[0]?.title || "Natural event";
        return [{id:"n" + f.properties.id + t, layer:"natural", title:f.properties.title, source:"NASA EONET",
                 url:f.properties.sources?.[0]?.url || f.properties.link, time:t, tag:cat, where:cat, pt}];
      });
      data.loaded.natural = new Date().toISOString();
    } else data.errors.natural = true;
  }

  // ---------- air ----------
  const airOn = () => ["aircraft-mil", "aircraft-emg", "gps"].some(id => state.layers.has(id));
  const inBox = a => Number.isFinite(a.lat) && Number.isFinite(a.lon) && a.lon >= BOX.w && a.lon <= BOX.e && a.lat >= BOX.s && a.lat <= BOX.n;
  // A plain GET: cache options add a Cache-Control header, which triggers a preflight the relay refuses.
  const viaRelay = async path => {
    const r = await fetch(WORKER ? `${WORKER}/adsb/${path}` : RELAY + encodeURIComponent(ADSB + path), {credentials:"omit", signal:AbortSignal.timeout(15000)});
    if (!r.ok) throw Error("relay " + r.status);
    return r.json();
  };
  function aircraftItem(a, layer, now) {
    const call = (a.flight || "").trim() || a.r || a.hex;
    const seen = Number.isFinite(a.seen_pos) ? a.seen_pos : a.seen || 0;
    const alt = a.alt_baro === "ground" ? "on the ground" : Number.isFinite(a.alt_baro) ? `${Math.round(a.alt_baro).toLocaleString("en-GB")} ft` : "altitude unknown";
    const squawk = {"7500":"Hijack (7500)", "7600":"Radio failure (7600)", "7700":"General emergency (7700)"}[a.squawk];
    return {id:"a" + a.hex, layer, title:`${squawk ? squawk + " · " : ""}${call}${a.t ? " · " + a.t : ""}`, source:"adsb.lol", hex:a.hex,
            url:`https://globe.adsb.lol/?icao=${encodeURIComponent(a.hex)}`, time:now - seen * 1000, tag:squawk ? "Emergency" : "Military",
            where:alt + (Number.isFinite(a.gs) ? ` · ${Math.round(a.gs)} kt` : ""), reg:a.r || "", type:a.t || "", pt:[a.lon, a.lat],
            track:Number.isFinite(a.track) ? a.track : Number.isFinite(a.true_heading) ? a.true_heading : 0, live:true};
  }
  async function loadAir(force) {
    if (!airOn() || (!force && Date.now() - data.airAt < 4 * 60e3)) return;
    data.airAt = Date.now();
    // Aircraft and the GPS scan run side by side; each redraws the map as soon as it lands.
    await Promise.all([loadAircraft().then(render), loadGps().then(render)]);
  }
  async function loadAircraft() {
    const now = Date.now();
    const jobs = [];
    if (state.layers.has("aircraft-mil")) jobs.push(viaRelay("mil").then(d => ({kind:"mil", d})));
    if (state.layers.has("aircraft-emg")) for (const sq of ["7500", "7600", "7700"]) jobs.push(viaRelay("sqk/" + sq).then(d => ({kind:"emg", d})));
    const results = await Promise.allSettled(jobs);
    const planes = new Map();
    let ok = 0;
    for (const r of results) {
      if (r.status !== "fulfilled") continue;
      ok++;
      for (const a of r.value.d?.ac || []) {
        if (!inBox(a)) continue;
        const layer = r.value.kind === "emg" ? "aircraft-emg" : "aircraft-mil";
        if (layer === "aircraft-mil" && planes.has(a.hex)) continue;
        planes.set(a.hex, aircraftItem(a, layer, now));
      }
    }
    if (jobs.length) {
      if (ok) { data.aircraft = [...planes.values()]; data.loaded.air = new Date(now).toISOString(); delete data.errors.air; } else data.errors.air = true;
    } else data.aircraft = [];
  }
  // Fires and outages need keys, so they come only from the edge worker.
  async function loadWorkerLayers() {
    if (!WORKER) return;
    const [f, o] = await Promise.allSettled([
      state.layers.has("fires") ? getJson(WORKER + "/firms", 20000) : null,
      state.layers.has("outages") ? getJson(WORKER + "/outages", 20000) : null,
    ]);
    if (state.layers.has("fires")) {
      if (f.status === "fulfilled" && f.value?.features) { data.fires = f.value; data.loaded.fires = f.value.generatedAt; delete data.errors.fires; }
      else data.errors.fires = true;
    }
    if (state.layers.has("outages")) {
      if (o.status === "fulfilled" && Array.isArray(o.value?.items)) {
        data.outages = o.value.items.flatMap((x, i) => {
          const name = ISO_NAME[x.country], place = D.places.find(p => p[0] === name), t = Date.parse(x.start);
          if (!place || !Number.isFinite(t)) return [];
          const cause = String(x.cause || "Outage").toLowerCase().replace(/_/g, " ");
          return [{id:"o" + x.country + t + i, layer:"outages", title:`${name}: internet outage (${cause})`, source:"Cloudflare Radar",
                   url:x.url || "https://radar.cloudflare.com/outage-center", time:t, tag:"Outage", where:x.end ? "Ended " + timeFmt.format(Date.parse(x.end)) + " Dubai" : "Ongoing",
                   note:x.description, asns:x.asns, approx:true, pt:jitter([place[1], place[2]], x.country + t, 0.6)}];
        });
        data.loaded.outages = o.value.generatedAt; delete data.errors.outages;
      } else data.errors.outages = true;
    }
  }

  // GPS interference comes from data/layers/gps.json, built server-side by scripts/gps_scan.py:
  // area queries through the browser relay are too slow. Snapshots older than 12 hours are hidden.
  async function loadGps() {
    if (!state.layers.has("gps")) return;
    try {
      const g = await getJson("data/layers/gps.json");
      const made = Date.parse(g?.generatedAt);
      if (g?.version !== 1 || !Number.isFinite(made) || Date.now() - made > 12 * 3600e3) { data.gps = null; data.errors.gps = true; return; }
      data.gps = {type:"FeatureCollection", features:g.features || []};
      data.gpsAircraft = g.aircraft;
      data.gpsCoverage = `${g.areas} areas over ${g.windowHours} h`;
      data.loaded.gps = g.generatedAt;
      delete data.errors.gps;
    } catch { data.errors.gps = true; }
  }

  // ---------- features ----------
  const inWindow = item => Date.now() - item.time <= WINDOWS[state.window] * 3600e3;
  const point = (item, extra = {}) => ({type:"Feature", geometry:{type:"Point", coordinates:item.pt},
    properties:{id:item.id, title:item.title, color:extra.color || "#fff", layer:item.layer, ...extra}});
  const staticPoints = (rows, layer, color) => ({type:"FeatureCollection", features:rows.map(([name, lon, lat, note, link]) => ({
    type:"Feature", geometry:{type:"Point", coordinates:[lon, lat]}, properties:{id:layer + name, title:name, note, link:link || "", layer, color}}))});
  // Aircraft are current positions, so the time window does not apply to them.
  const allItems = () => [...data.wire, ...data.maritime, ...data.quakes, ...data.natural, ...data.aircraft, ...data.outages];
  const timed = () => allItems().filter(i => state.layers.has(i.layer) && (i.live || inWindow(i)));

  function sources() {
    const wire = data.wire.filter(i => state.layers.has(i.layer) && inWindow(i));
    const colorOf = id => LAYERS.find(l => l[0] === id)?.[3];
    return {
      wire:{type:"FeatureCollection", features:wire.map(i => point(i, {color:TAG_COLORS[i.tag]}))},
      maritime:{type:"FeatureCollection", features:state.layers.has("maritime") ? data.maritime.filter(inWindow).map(i => point(i, {color:i.status === "official" ? "#00e5ff" : "#80deea", official:i.status === "official"})) : []},
      quakes:{type:"FeatureCollection", features:state.layers.has("quakes") ? data.quakes.filter(inWindow).map(i => point(i, {color:colorOf("quakes"), mag:i.mag})) : []},
      natural:{type:"FeatureCollection", features:state.layers.has("natural") ? data.natural.filter(inWindow).map(i => point(i, {color:colorOf("natural")})) : []},
      aircraft:{type:"FeatureCollection", features:data.aircraft.filter(i => state.layers.has(i.layer)).map(i =>
        point(i, {color:i.layer === "aircraft-emg" ? "#ff1744" : "#b39ddb", track:i.track, emergency:i.layer === "aircraft-emg"}))},
      gps:state.layers.has("gps") && data.gps ? data.gps : {type:"FeatureCollection", features:[]},
      outages:{type:"FeatureCollection", features:state.layers.has("outages") ? data.outages.filter(i => !i.where.startsWith("Ended") || inWindow(i)).map(i => point(i, {color:"#7c4dff"})) : []},
      fires:state.layers.has("fires") && data.fires ? {type:"FeatureCollection", features:data.fires.features.map((f, i) => ({...f, properties:{...f.properties, id:"f" + i, layer:"fires", title:"Fire detection"}}))} : {type:"FeatureCollection", features:[]},
    };
  }

  // ---------- map ----------
  function loadLibrary() {
    if (window.maplibregl) return Promise.resolve();
    if (loadingLib) return loadingLib;
    loadingLib = new Promise((resolve, reject) => {
      const css = document.createElement("link");
      css.rel = "stylesheet"; css.href = LIB + "maplibre-gl.min.css";
      document.head.appendChild(css);
      const s = document.createElement("script");
      s.src = LIB + "maplibre-gl.min.js"; s.async = true;
      s.onload = resolve; s.onerror = () => { loadingLib = null; reject(Error("Map library unavailable")); };
      document.head.appendChild(s);
    });
    return loadingLib;
  }

  function addLayers() {
    const add = (id, src, layer) => { if (!map.getSource(id)) map.addSource(id, src); };
    add("risk", {type:"geojson", data:data.risk || {type:"FeatureCollection", features:[]}});
    map.addLayer({id:"risk-fill", type:"fill", source:"risk", paint:{
      "fill-color":["interpolate", ["linear"], ["get", "score"], 2, "#2e7d32", 4, "#c0ca33", 6, "#fb8c00", 8, "#e53935", 10, "#8e0000"],
      "fill-opacity":0.34}});
    map.addLayer({id:"risk-line", type:"line", source:"risk", paint:{"line-color":"#ffffff", "line-opacity":0.18, "line-width":0.6}});
    add("cables", {type:"geojson", data:data.cables || {type:"FeatureCollection", features:[]}});
    map.addLayer({id:"cables", type:"line", source:"cables", paint:{"line-color":"#4dd0e1", "line-opacity":0.45, "line-width":1}});
    add("pipelines", {type:"geojson", data:{type:"FeatureCollection", features:D.pipelines.map(([name, note, coords]) => ({
      type:"Feature", properties:{id:"p" + name, title:name, note, layer:"pipelines"}, geometry:{type:"LineString", coordinates:coords}}))}});
    map.addLayer({id:"pipelines", type:"line", source:"pipelines", paint:{"line-color":"#ff7043", "line-width":2.2, "line-dasharray":[2, 1.2], "line-opacity":0.85}});
    for (const [id, rows, color] of [["chokepoints", D.chokepoints, "#fdd835"], ["energy", D.energy, "#ff9800"], ["bases", D.bases, "#90a4ae"], ["nuclear", D.nuclear, "#c6ff00"]]) {
      add(id, {type:"geojson", data:staticPoints(rows, id, color)});
      map.addLayer({id, type:"circle", source:id, paint:{
        "circle-radius":id === "chokepoints" ? 8 : 5, "circle-color":id === "chokepoints" ? "rgba(253,216,53,0.15)" : color,
        "circle-stroke-color":color, "circle-stroke-width":id === "chokepoints" ? 2.5 : 1.2, "circle-opacity":0.9}});
    }
    add("gps", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"gps", type:"fill", source:"gps", paint:{
      "fill-color":["match", ["get", "level"], "high", "#ff1744", "#ffea00"], "fill-opacity":0.32,
      "fill-outline-color":["match", ["get", "level"], "high", "#ff1744", "#ffd600"]}});
    add("fires", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"fires", type:"circle", source:"fires", paint:{
      "circle-radius":["interpolate", ["linear"], ["get", "frp"], 0, 2, 50, 4, 300, 7], "circle-color":["interpolate", ["linear"], ["get", "frp"], 0, "#ffab00", 60, "#ff3d00", 300, "#d50000"],
      "circle-opacity":0.85, "circle-stroke-width":0}});
    add("outages", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"outages", type:"circle", source:"outages", paint:{"circle-radius":8, "circle-color":"rgba(124,77,255,0.35)", "circle-stroke-color":"#7c4dff", "circle-stroke-width":2}});
    add("quakes", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"quakes", type:"circle", source:"quakes", paint:{
      "circle-radius":["interpolate", ["linear"], ["get", "mag"], 4.5, 5, 7, 14], "circle-color":"rgba(240,98,146,0.25)",
      "circle-stroke-color":"#f06292", "circle-stroke-width":1.5}});
    add("natural", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"natural", type:"circle", source:"natural", paint:{"circle-radius":5, "circle-color":"#ff8a65", "circle-stroke-color":"#bf360c", "circle-stroke-width":1}});
    add("wire", {type:"geojson", data:{type:"FeatureCollection", features:[]}, cluster:true, clusterRadius:38, clusterMaxZoom:7});
    map.addLayer({id:"wire-clusters", type:"circle", source:"wire", filter:["has", "point_count"], paint:{
      "circle-color":"rgba(239,83,80,0.22)", "circle-stroke-color":"#ef5350", "circle-stroke-width":1.5,
      "circle-radius":["step", ["get", "point_count"], 13, 10, 17, 30, 22, 80, 28]}});
    map.addLayer({id:"wire-count", type:"symbol", source:"wire", filter:["has", "point_count"], layout:{
      "text-field":["get", "point_count_abbreviated"], "text-font":["Open Sans Bold"], "text-size":12, "text-allow-overlap":true},
      paint:{"text-color":isDark() ? "#ffffff" : "#5d0000"}});
    map.addLayer({id:"wire", type:"circle", source:"wire", filter:["!", ["has", "point_count"]], paint:{
      "circle-radius":5, "circle-color":["get", "color"], "circle-stroke-color":"#000", "circle-stroke-width":0.6, "circle-opacity":0.95}});
    add("maritime", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"maritime-halo", type:"circle", source:"maritime", paint:{"circle-radius":13, "circle-color":"rgba(0,229,255,0.12)", "circle-stroke-color":"rgba(0,229,255,0.5)", "circle-stroke-width":1}});
    map.addLayer({id:"maritime", type:"circle", source:"maritime", paint:{"circle-radius":6, "circle-color":["get", "color"], "circle-stroke-color":"#003b44", "circle-stroke-width":1.5}});
    if (!map.hasImage("plane")) map.addImage("plane", planeIcon(), {sdf:true});
    add("aircraft", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"aircraft", type:"symbol", source:"aircraft", layout:{
      "icon-image":"plane", "icon-rotate":["get", "track"], "icon-rotation-alignment":"map", "icon-allow-overlap":true,
      "icon-size":["case", ["get", "emergency"], 0.95, 0.7]},
      paint:{"icon-color":["get", "color"], "icon-halo-color":"#000000", "icon-halo-width":1}});
  }
  // A simple aircraft silhouette pointing north, drawn once and tinted per layer.
  function planeIcon() {
    const size = 32, c = document.createElement("canvas");
    c.width = c.height = size;
    const g = c.getContext("2d");
    g.fillStyle = "#fff";
    g.beginPath();
    for (const [x, y] of [[16,1],[19,11],[30,17],[30,20],[19,17],[18,26],[22,29],[22,31],[16,29.5],[10,31],[10,29],[14,26],[13,17],[2,20],[2,17],[13,11]]) g.lineTo(x, y);
    g.closePath(); g.fill();
    const img = g.getImageData(0, 0, size, size);
    return {width:size, height:size, data:img.data};
  }

  const CLICKABLE = ["aircraft", "maritime", "outages", "wire", "quakes", "natural", "fires", "chokepoints", "energy", "bases", "nuclear", "gps", "pipelines", "cables", "risk-fill"];
  function bindEvents() {
    for (const id of CLICKABLE) {
      map.on("mouseenter", id, () => { map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; });
    }
    map.on("click", e => {
      const hits = map.queryRenderedFeatures(e.point, {layers:CLICKABLE.filter(id => map.getLayer(id))});
      const cluster = map.queryRenderedFeatures(e.point, {layers:["wire-clusters"]})[0];
      if (cluster && !hits.some(h => h.layer.id !== "risk-fill")) {
        map.getSource("wire").getClusterExpansionZoom(cluster.properties.cluster_id).then(z => map.easeTo({center:cluster.geometry.coordinates, zoom:z + 0.3}));
        return;
      }
      const f = hits.find(h => !["risk-fill", "gps"].includes(h.layer.id)) || hits[0];
      if (f) showPopup(f, e.lngLat);
    });
    map.on("moveend", saveHash);
  }

  const itemById = id => allItems().find(i => i.id === id);
  function popupHtml(f) {
    const p = f.properties, layer = f.layer.id;
    if (layer === "risk-fill") {
      return `<b>${esc(p.name)}</b><div class="mp-score">Risk score <strong>${esc(p.score)}</strong>/10 · ${esc(p.trend || "")}</div>
        <p>${esc(p.note)}</p><a class="btn sm" href="#country/${esc(p.id)}">Open country scorecard</a>`;
    }
    if (layer === "gps") {
      return `<div class="mp-tag" style="--c:${p.level === "high" ? "#ff1744" : "#ffd600"}">GPS interference · ${p.level === "high" ? "high" : "medium"}</div>
        <b>${esc(p.bad)} of ${esc(p.total)} aircraft (${esc(p.ratio)}%) reported degraded GPS accuracy</b>
        <p>Measured from the position accuracy (NIC) that aircraft broadcast over ADS-B in this 1° square over the last ${esc(data.gpsCoverage?.split(" over ")[1] || "6 h")}. Above 10% usually indicates jamming or spoofing.</p>
        <div class="mp-meta">Source: adsb.lol · scan ${data.loaded.gps ? esc(timeFmt.format(Date.parse(data.loaded.gps))) + " Dubai" : ""}</div>`;
    }
    if (layer === "fires") {
      return `<div class="mp-tag" style="--c:#ff3d00">Satellite fire detection · ${esc(p.confidence)} confidence</div>
        <b>Fire radiative power ${esc(Math.round(p.frp))} MW</b>
        <div class="mp-meta">Detected ${esc(timeFmt.format(Date.parse(p.time)))} Dubai (${esc(p.daynight)} pass) · NASA FIRMS VIIRS</div>
        <p>Heat detected from orbit. In this region many persistent detections are gas flares or industrial sites rather than strikes or wildfires; check against reporting.</p>`;
    }
    const item = itemById(p.id);
    if (item?.layer === "outages") {
      return `<div class="mp-tag" style="--c:#7c4dff">Internet outage · Cloudflare Radar</div><b>${esc(item.title)}</b>
        <div class="mp-meta">Started ${esc(timeFmt.format(item.time))} Dubai · ${esc(item.where)}</div>
        ${item.note ? `<p>${esc(item.note)}</p>` : ""}${item.asns?.length ? `<div class="mp-meta">Networks: ${esc(item.asns.join(", "))}</div>` : ""}
        <div class="mp-acts"><a class="btn sm pri" href="${esc(safeUrl(item.url) || "https://radar.cloudflare.com/outage-center")}" target="_blank" rel="noopener">Details ↗</a></div>`;
    }
    if (item?.live) {
      return `<div class="mp-tag" style="--c:${esc(p.color)}">${esc(item.tag)} aircraft · live</div><b>${esc(item.title)}</b>
        <div class="mp-meta">${esc(item.where)}${item.reg ? " · " + esc(item.reg) : ""}${item.type ? " · " + esc(item.type) : ""}</div>
        <div class="mp-meta">Position ${esc(ago(item.time))} · ADS-B via adsb.lol. Many military aircraft do not broadcast, so this is a partial picture.</div>
        <div class="mp-acts"><a class="btn sm pri" href="${esc(item.url)}" target="_blank" rel="noopener">Track on adsb.lol ↗</a></div>`;
    }
    if (item) {
      const url = safeUrl(item.url);
      return `<div class="mp-tag" style="--c:${esc(p.color)}">${esc(item.tag)}${item.grade ? " · " + esc(item.grade) : ""}</div>
        <b>${esc(item.title)}</b>
        <div class="mp-meta">${esc(item.source || "")} · ${esc(timeFmt.format(item.time))} Dubai · ${esc(ago(item.time))}</div>
        <div class="mp-meta">${item.approx ? "Approximate position: " : "Located from: "}${esc(item.where)}</div>
        <div class="mp-acts">${url ? `<a class="btn sm pri" href="${esc(url)}" target="_blank" rel="noopener">Open source ↗</a>` : ""}
        ${coverageHref(item) ? `<a class="btn sm" href="${esc(coverageHref(item))}">Full coverage</a>` : ""}</div>`;
    }
    const kind = {chokepoints:"Chokepoint", energy:"Energy terminal", bases:"Military base", nuclear:"Nuclear site", pipelines:"Pipeline", cables:"Undersea cable"}[layer] || "";
    return `<div class="mp-tag">${esc(kind)}</div><b>${esc(p.title || p.name)}</b>${p.note ? `<p>${esc(p.note)}</p>` : ""}
      ${p.link ? `<a class="btn sm" href="#theatres/${esc(p.link)}">Open theatre context</a>` : ""}
      <div class="mp-meta">${layer === "cables" ? "Source: TeleGeography Submarine Cable Map (CC BY-NC-SA)" : "Approximate location from public sources"}</div>`;
  }
  function showPopup(f, at) {
    popup?.remove();
    popup = new maplibregl.Popup({maxWidth:"320px", className:"mp-popup", focusAfterOpen:false})
      .setLngLat(f.geometry.type === "Point" ? f.geometry.coordinates : at).setHTML(popupHtml(f)).addTo(map);
  }

  function fallbackMap() {
    const fallback = $("mapFallback");
    if (mapReady) { fallback.hidden = true; return; }
    fallback.hidden = false;
    if (!data.geo) {
      fallback.innerHTML = `<p class="empty">${checked ? "Regional map geometry is unavailable." : "Loading regional map…"}</p>`;
      return;
    }
    const width = 760, height = 410;
    const focus = state.view || HOME;
    const scale = 7.65 * Math.pow(2,focus.zoom - HOME.zoom);
    const project = ([lon,lat]) => [width/2+(lon-focus.center[0])*scale,height/2-(lat-focus.center[1])*scale];
    const inside = ([x,y]) => x >= 0 && y >= 0 && x <= width && y <= height;
    const points = (ring) => ring.map(pt=>project(pt).map(n=>n.toFixed(1)).join(",")).join("L");
    const countries = data.geo.map(country=>{
      const score = data.scores?.[country.n];
      const risk = score && state.layers.has("risk") ? Math.min(4,Math.floor(score.score/2)) : -1;
      const path = country.p.flatMap(poly=>poly.filter(ring=>ring.length>2).map(ring=>"M"+points(ring)+"Z")).join("");
      const shape = `<path d="${path}" class="fallback-land${risk >= 0 ? " risk-"+risk : ""}" fill-rule="evenodd"><title>${esc(country.n)}${risk>=0 ? " · risk "+score.score+"/10" : ""}</title></path>`;
      return score ? `<a href="#country/${esc(score.id)}" aria-label="${esc(country.n)} risk profile">${shape}</a>` : shape;
    }).join("");
    const grid = [];
    for (let lon=-20;lon<=70;lon+=10) {
      const [x] = project([lon,0]);
      if (x>0 && x<width) grid.push(`<path d="M${x} 0V${height}"/>`);
    }
    for (let lat=0;lat<=50;lat+=10) {
      const [,y] = project([0,lat]);
      if (y>0 && y<height) grid.push(`<path d="M0 ${y}H${width}"/>`);
    }
    const corridors = state.layers.has("chokepoints") ? D.chokepoints.map(([name,lon,lat,,theatre])=>{
      const loc = project([lon,lat]);
      if (!inside(loc)) return "";
      const [x,y] = loc;
      const label = name.replace(/^Strait of /,"");
      return `<a href="#theatres/${esc(theatre)}" aria-label="${esc(name)} context"><path class="fallback-choke" d="M${x} ${y-5}l5 5-5 5-5-5z"/><text x="${x+7}" y="${y-6}">${esc(label)}</text></a>`;
    }).join("") : "";
    const lineRows = [
      ["pipelines",D.pipelines.map(([name,,coords])=>({name,lines:[coords]}))],
      ["cables",(data.cables?.features || []).map(feature=>({
        name:feature.properties?.name || "Undersea cable",
        lines:feature.geometry.type==="LineString" ? [feature.geometry.coordinates] :
          feature.geometry.type==="MultiLineString" ? feature.geometry.coordinates : [],
      }))],
    ];
    const lineLayers = lineRows.filter(([layer])=>state.layers.has(layer)).flatMap(([layer,rows])=>
      rows.flatMap(row=>row.lines.map(line=>`<path class="fallback-${layer}" d="M${points(line)}"><title>${esc(row.name)}</title></path>`))).join("");
    const staticMarkers = [["energy",D.energy],["bases",D.bases],["nuclear",D.nuclear]]
      .filter(([layer])=>state.layers.has(layer)).flatMap(([layer,rows])=>rows.map(([name,lon,lat])=>{
        const loc = project([lon,lat]);
        return inside(loc) ? `<circle class="fallback-${layer}" cx="${loc[0]}" cy="${loc[1]}" r="3.7"><title>${esc(name)}</title></circle>` : "";
      })).join("");
    const gps = state.layers.has("gps") ? (data.gps?.features || []).map(feature=>
      feature.geometry.type==="Polygon" ? `<path class="fallback-gps ${feature.properties?.level==="high"?"high":""}" d="${feature.geometry.coordinates.map(ring=>"M"+points(ring)+"Z").join("")}"><title>Reported GPS interference · aggregate estimate</title></path>` : "").join("") : "";
    const fires = state.layers.has("fires") ? (data.fires?.features || []).slice(0,120).map(feature=>{
      if (feature.geometry.type!=="Point") return "";
      const loc = project(feature.geometry.coordinates);
      return inside(loc) ? `<circle class="fallback-fire" cx="${loc[0]}" cy="${loc[1]}" r="2.5"><title>Satellite fire detection</title></circle>` : "";
    }).join("") : "";
    const recent = timed().filter(item=>inside(project(item.pt))).sort((a,b)=>b.time-a.time).slice(0,45);
    const marks = recent.reverse().map(item=>{
      const [x,y] = project(item.pt);
      const coverage = coverageHref(item), url = coverage || safeUrl(item.url);
      const color = TAG_COLORS[item.tag] || LAYERS.find(layer=>layer[0]===item.layer)?.[3] || "#4fc3cf";
      const marker = `<circle cx="${x}" cy="${y}" r="${item.event?5:2.8}" fill="${color}"><title>${esc(item.title)} · ${esc(item.where || "approximate location")}</title></circle>`;
      return url ? `<a href="${esc(url)}"${coverage?"":' target="_blank" rel="noopener"'} aria-label="${esc(item.title)}">${marker}</a>` : marker;
    }).join("");
    fallback.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Clickable map of MENA risk and recent reports" preserveAspectRatio="xMidYMid slice"><g class="fallback-grid">${grid.join("")}</g>${countries}${gps}${lineLayers}${staticMarkers}${fires}${marks}${corridors}</svg><p class="fallback-map-note">Regional map · up to 45 recent items · approximate locations</p>`;
    $("mapHome").hidden = false;
  }

  function render() {
    renderControls();
    if (!compact()) renderList();
    if (!mapReady) fallbackMap();
    if (!map || !map.getSource("wire")) return;
    const s = sources();
    for (const [id, fc] of Object.entries(s)) map.getSource(id)?.setData(fc);
    if (data.risk) map.getSource("risk")?.setData(data.risk);
    if (data.cables) map.getSource("cables")?.setData(data.cables);
    const vis = (ids, on) => ids.forEach(id => map.getLayer(id) && map.setLayoutProperty(id, "visibility", on ? "visible" : "none"));
    vis(["risk-fill", "risk-line"], state.layers.has("risk"));
    for (const id of ["chokepoints", "energy", "bases", "nuclear", "pipelines", "cables"]) vis([id], state.layers.has(id));
  }

  // ---------- panels ----------
  function counts() {
    const c = {};
    for (const i of [...data.wire, ...data.maritime, ...data.quakes, ...data.natural]) if (inWindow(i)) c[i.layer] = (c[i.layer] || 0) + 1;
    c.chokepoints = D.chokepoints.length; c.energy = D.energy.length; c.bases = D.bases.length; c.nuclear = D.nuclear.length;
    c.pipelines = D.pipelines.length; c.cables = data.cables?.features?.length || 0; c.risk = data.risk?.features?.length || 0;
    for (const a of data.aircraft) c[a.layer] = (c[a.layer] || 0) + 1;
    c.outages = data.outages.length; c.fires = data.fires?.features?.length || 0;
    c.gps = data.gps?.features?.length || 0;
    return c;
  }
  function renderControls() {
    const c = counts();
    const groups = [...new Set(LAYERS.map(l => l[1]))];
    $("mapLayers").innerHTML = groups.map(g => `<fieldset><legend>${esc(g)}</legend>${LAYERS.filter(l => l[1] === g && available(l[0])).map(([id,, label, color]) =>
      `<label class="ml-row"><input type="checkbox" data-map-layer="${id}" ${state.layers.has(id) ? "checked" : ""}>
        <i style="--c:${color}"></i><span>${esc(label)}</span><small>${c[id] ?? 0}</small></label>`).join("")}</fieldset>`).join("") +
      `<div class="ml-legend"><span>Risk score</span><b></b><small>2</small><small>6</small><small>10</small></div>
       <div class="ml-legend ml-gps"><span>GPS interference (share of aircraft with degraded accuracy)</span><i style="--c:#ffea00"></i><small>2–10%</small><i style="--c:#ff1744"></i><small>over 10%</small></div>
       <p class="ml-note">Positions of wire stories come from place names in the headline; theatre-only stories are placed approximately. Static sites are approximate. Live air layers use public ADS-B data, refreshed every 5 minutes while the map is open.${data.gpsCoverage ? ` GPS layer: ${esc(data.gpsAircraft)} aircraft observations, ${esc(data.gpsCoverage)}.` : ""}</p>`;
    view.querySelectorAll("[data-map-window]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mapWindow === state.window)));
    view.querySelectorAll("[data-map-preset]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mapPreset === state.preset)));
    $("mapLayerCount").textContent = state.layers.size;
    $("mapStatus").textContent = eventStatus(timed().length);
    if (compact()) {
      const c = mapReady ? map.getCenter() : null;
      const current = state.view || HOME;
      const [lon,lat] = c ? [c.lng,c.lat] : current.center;
      const zoom = mapReady ? map.getZoom() : current.zoom;
      $("watchOpenMap").href = `#map/${state.window}/${state.preset || [...state.layers].join(".")}/${lat.toFixed(2)},${lon.toFixed(2)},${zoom.toFixed(1)}`;
    }
  }
  function eventStatus(total) {
    const enabled = [...state.layers];
    const feeds = [
      ["wire", "news wire", enabled.some(id => WIRE.includes(id)), 20],
      ["maritime", "maritime notices", state.layers.has("maritime"), 20],
      ["quakes", "earthquakes", state.layers.has("quakes"), 20],
      ["natural", "natural events", state.layers.has("natural"), 20],
      ["air", "aircraft", enabled.some(id => id.startsWith("aircraft-")), 20],
      ["outages", "outages", state.layers.has("outages") && WORKER, 60],
      ["fires", "satellite fires", state.layers.has("fires") && WORKER, 60],
      ["gps", "GPS coverage", state.layers.has("gps"), 720],
    ].filter(([, , active]) => active);
    const limited = feeds.flatMap(([id, label, , maxAge]) => {
      const updated = Date.parse(data.loaded[id]);
      const stale = Number.isFinite(updated) && Date.now() - updated > maxAge * 6e4;
      if (stale || data.errors[id] && Number.isFinite(updated)) return [label + " delayed"];
      if (data.errors[id] || checked && !Number.isFinite(updated)) return [label + " unavailable"];
      return [];
    });
    const hasEventLayers = enabled.some(id => WIRE.includes(id) || ["maritime","quakes","natural","aircraft-mil","aircraft-emg","outages"].includes(id));
    if (!hasEventLayers) return "No event-list layers selected";
    if (!total && (!checked || refreshing)) return "Checking event sources…";
    const count = total ? `${total} mapped ${total === 1 ? "item" : "items"} · ${state.window} view` :
      limited.length ? `No mapped items in available coverage · ${state.window} view` :
        `No mapped items for selected layers · ${state.window} view`;
    return count + (limited.length ? ` · ${limited.join(", ")}` : "");
  }
  function renderList() {
    // Emergencies first, then the newest reports; military aircraft follow the reports.
    const rank = i => i.layer === "aircraft-emg" ? 2 : i.layer === "aircraft-mil" ? 0 : 1;
    const items = timed().sort((a, b) => rank(b) - rank(a) || b.time - a.time).slice(0, 150);
    $("mapList").innerHTML = items.length ? items.map(i => {
      const color = TAG_COLORS[i.tag] || LAYERS.find(l => l[0] === i.layer)?.[3];
      const when = i.live ? "live" : ago(i.time);
      const label = `<i style="--c:${color}"></i><span class="mi-title">${esc(i.title)}</span>
        <span class="mi-meta">${esc(i.source || "")} · ${esc(when)} · ${esc(i.where || "")}</span>`;
      if (mapReady) return `<li><button type="button" data-map-item="${esc(i.id)}">${label}</button></li>`;
      const coverage = coverageHref(i), source = coverage || safeUrl(i.url);
      return source ? `<li><a class="map-list-source" href="${esc(source)}"${coverage ? "" : ' target="_blank" rel="noopener"'}>${label}</a></li>` :
        `<li><div class="map-list-source">${label}</div></li>`;
    }).join("") : `<li class="mute" style="padding:12px">${esc(eventStatus(0))}.</li>`;
  }

  function setLayers(ids, preset = "") {
    const airBefore = ["aircraft-mil", "aircraft-emg", "gps"].filter(id => state.layers.has(id));
    state.layers = new Set(ids); state.preset = preset;
    render(); saveHash();
    // Fetch live air data when an air layer is newly switched on.
    if (["aircraft-mil", "aircraft-emg", "gps"].some(id => state.layers.has(id) && !airBefore.includes(id))) loadAir(true).then(render);
    if (WORKER && ((state.layers.has("fires") && !data.fires) || (state.layers.has("outages") && !data.loaded.outages))) loadWorkerLayers().then(render);
  }
  view.addEventListener("change", e => {
    const box = e.target.closest("[data-map-layer]");
    if (!box) return;
    const next = new Set(state.layers);
    box.checked ? next.add(box.dataset.mapLayer) : next.delete(box.dataset.mapLayer);
    const preset = Object.keys(PRESETS).find(k => PRESETS[k].length === next.size && PRESETS[k].every(id => next.has(id))) || "";
    setLayers([...next], preset);
  });
  view.addEventListener("click", e => {
    const w = e.target.closest("[data-map-window]");
    if (w) { state.window = w.dataset.mapWindow; render(); saveHash(); return; }
    const p = e.target.closest("[data-map-preset]");
    if (p) { setLayers(PRESETS[p.dataset.mapPreset], p.dataset.mapPreset); return; }
    if (e.target.closest("#mapLayerToggle")) {
      $("mapLayerToggle").setAttribute("aria-expanded",String(view.classList.toggle("ml-open")));
      return;
    }
    if (e.target.closest("#mapHome")) {
      state.view = compact()?scopeViews[watchScope]:HOME;
      if (mapReady) map.flyTo({...state.view,duration:800}); else fallbackMap();
      saveHash();
      return;
    }
    if (e.target.closest("#mapRefresh")) { refresh(true); return; }
    const it = e.target.closest("[data-map-item]");
    if (it && map) {
      const item = itemById(it.dataset.mapItem);
      if (!item) return;
      map.flyTo({center:item.pt, zoom:Math.max(map.getZoom(), 5.5), duration:900});
      map.once("moveend", () => {
        const layer = item.layer.startsWith("w-") ? "wire" : item.live ? "aircraft" : item.layer;
        showPopup({layer:{id:layer}, properties:{id:item.id, color:TAG_COLORS[item.tag] || ""}, geometry:{type:"Point", coordinates:item.pt}});
      });
      if (matchMedia("(max-width: 900px)").matches) view.querySelector(".map-stage")?.scrollIntoView({behavior:"smooth"});
    }
  });

  function refresh(force) {
    if (refreshing) return refreshing;
    $("mapRefresh").setAttribute("aria-busy", "true");
    data.errors = {};
    refreshing = Promise.allSettled([
      loadCore().then(render), loadLive().then(render), loadAir(force).then(render), loadWorkerLayers().then(render),
    ]).finally(() => {
      checked = true;
      refreshing = null;
      $("mapRefresh").removeAttribute("aria-busy");
      render();
      if (force) document.dispatchEvent(new CustomEvent("map:refreshed"));
    });
    renderControls();
    if (!compact()) renderList();
    return refreshing;
  }

  async function initMap() {
    await loadLibrary();
    if (!isActive()) return;
    styleDark = isDark();
    map = new maplibregl.Map({container:"mapCanvas", style:styleDark ? STYLE.dark : STYLE.light,
      center:state.view?.center || HOME.center, zoom:state.view?.zoom ?? HOME.zoom, minZoom:2.5, maxZoom:12,
      cooperativeGestures:true,
      attributionControl:{compact:true, customAttribution:"Risk scores, wire and incidents: MENA Risk Terminal · USGS · NASA EONET"}});
    $("mapHome").hidden = false;
    map.addControl(new maplibregl.NavigationControl({showCompass:false}), "bottom-right");
    map.on("load", () => {
      addLayers();
      bindEvents();
      mapReady = true;
      $("mapFallback").hidden = true;
      $("mapCanvas").classList.add("map-ready");
      render();
    });
    map.on("moveend",()=>{if (compact()) renderControls();});
    new MutationObserver(() => {
      if (isDark() !== styleDark && map) {
        styleDark = isDark();
        map.setStyle(styleDark ? STYLE.dark : STYLE.light);
        map.once("styledata", () => { addLayers(); render(); });
      }
    }).observe(document.documentElement, {attributes:true, attributeFilter:["data-theme", "class"]});
  }
  function enter() {
    if (fullMapActive()) readHash();
    if (!refreshTimer) {
      refresh();
      refreshTimer = setInterval(() => { if (isActive() && !document.hidden) refresh(); }, 5 * 60e3);
    }
    if (map) {
      if (state.view) map.jumpTo(state.view);
      map.resize();
      render();
    } else if (!initializingMap) {
      initializingMap = initMap().catch(() => {
        fallbackMap();
      }).finally(() => { initializingMap = null; });
    }
  }
  function applyWatchFilter(recenter) {
    const target = scopeViews[watchScope] || scopeViews.all;
    state.window = watchWindow;
    if (recenter) {
      state.view = {center:target.center,zoom:target.zoom};
      setLayers(PRESETS[target.preset],target.preset);
      map?.jumpTo(state.view);
    } else render();
  }
  function route() {
    const next = fullMapActive() ? $("fullMapMount") :
      !$("overviewMapMount").closest(".view").hidden ? $("overviewMapMount") : null;
    if (!next) {
      clearInterval(refreshTimer);
      refreshTimer = null;
      popup?.remove();
      return;
    }
    if (view.parentElement !== next) {
      next.append(view);
      view.classList.remove("ml-open");
      $("mapLayerToggle").setAttribute("aria-expanded","false");
      popup?.remove();
      if (compact()) applyWatchFilter(true);
      else state.view = null;
    }
    enter();
  }
  // Commands for the Ctrl+K palette: presets, layers, time windows, places and live aircraft.
  function onMap(action, hashTail) {
    if (fullMapActive() && mapReady) { action(); return; }
    location.hash = "map" + (hashTail || "");
    if (!hashTail) setTimeout(action, 400);
  }
  function flyTo(pt, zoom) {
    onMap(() => map.flyTo({center:pt, zoom, duration:900}), `/${state.window}/${state.preset || [...state.layers].join(".")}/${pt[1]},${pt[0]},${zoom}`);
  }
  window.menaMapSig = () => `${data.aircraft.length}|${state.layers.size}|${state.window}`;
  window.menaMapCommands = () => [
    ...Object.entries(PRESET_LABELS).map(([k, label]) => ({g:"Map", t:`Map preset: ${label}`, s:`${PRESETS[k].length} layers`,
      run:() => onMap(() => setLayers(PRESETS[k], k), `/${state.window}/${k}`)})),
    ...LAYERS.filter(l => available(l[0])).map(([id,, label]) => ({g:"Map", t:`${state.layers.has(id) ? "Hide" : "Show"} layer: ${label}`, s:"Live map layer",
      run:() => onMap(() => { const n = new Set(state.layers); n.has(id) ? n.delete(id) : n.add(id); setLayers([...n]); })})),
    ...Object.keys(WINDOWS).map(w => ({g:"Map", t:`Map window: last ${w}`, s:"Show events from this period",
      run:() => onMap(() => { state.window = w; render(); saveHash(); })})),
    ...D.places.map(([name, lon, lat], i) => ({g:"Fly to", t:name, s:i >= firstCountry ? "Country on the live map" : "Place on the live map",
      run:() => flyTo([lon, lat], i >= firstCountry ? 5 : 7)})),
    ...data.aircraft.map(a => ({g:"Live aircraft", t:a.title, s:`${a.where}${a.reg ? " · " + a.reg : ""}`, run:() => flyTo(a.pt, 7)})),
  ];

  document.addEventListener("mena:view",route);
  document.addEventListener("mena:watch-filter",event=>{
    watchScope=event.detail.scope;
    watchWindow=event.detail.window;
    if (compact()) applyWatchFilter(event.detail.recenter);
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && isActive()) refresh(); });
})();
