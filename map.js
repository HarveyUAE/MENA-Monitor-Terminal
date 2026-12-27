(() => {
  "use strict";
  // Live MENA map: one interactive map with toggleable layers, presets, a time window and a
  // synced event list. Map state lives in the URL (#map/<window>/<layers>/<lat>,<lon>,<zoom>).
  const D = window.MENA_MAP_DATA;
  const {countries, countryNames, isMaterial, isStrongSource} = window.MenaWireContext;
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const durationFor = ms => reducedMotion.matches ? 0 : ms;
  const view = document.getElementById("mapWorkspace");
  if (!D || !view) return;

  // MapLibre GL JS 5.24.1, vendored unmodified from the npm package (see vendor/maplibre-gl/README.txt): same origin, no CDN.
  const LIB = "vendor/maplibre-gl/";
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
  // HOME is only the centre/zoom used to draw the static SVG fallback; the live map always fits MENA_BOUNDS.
  const HOME = {center:[26, 25], zoom:3.1};
  const MENA_BOUNDS = [[-17.5, 12], [63.5, 42]];
  // The Today card opens on the Gulf-weighted frame (Levant, Egypt and the Red Sea to Oman and Iran) so the UAE and Oman are not cropped.
  // The whole region stays one step away: Explore map opens the full map, whose Reset and "Whole region" jump use MENA_BOUNDS.
  const TODAY_BOUNDS = [[24, 10], [63.5, 40]], TODAY_BOUNDS_NARROW = [[31, 11], [61, 35]];
  // The large map beside Today's lead on wide screens: Suez to Hormuz, Bab el-Mandeb to the Caspian.
  const TODAY_BOUNDS_WIDE = [[30, 11], [62, 36]];
  const wideToday = () => matchMedia("(min-width: 1024px)").matches;
  const todayBounds = () => matchMedia("(max-width: 599px)").matches ? TODAY_BOUNDS_NARROW : matchMedia("(min-width: 1024px)").matches ? TODAY_BOUNDS_WIDE : TODAY_BOUNDS;
  // Region quick-jumps: [key, label, bounds].
  const REGIONS = [
    ["region", "Whole region", MENA_BOUNDS], ["gulf", "Gulf", [[46, 22], [60, 31]]], ["hormuz", "Hormuz", [[51, 23.5], [60, 28]]],
    ["redsea", "Red Sea and Bab el-Mandeb", [[32, 11], [45, 30.5]]], ["levant", "Levant", [[33, 29.3], [42, 37.5]]],
    ["iran", "Iran", [[43, 24], [64, 40]]], ["iraq", "Iraq", [[38, 28], [50, 38]]], ["nile", "Egypt, Sudan and the Horn", [[22, -1], [53, 32]]],
    ["libya", "Libya and the Maghreb", [[-14, 20], [26, 38]]],
  ];
  const WINDOWS = {"1h":1, "6h":6, "24h":24, "48h":48, "72h":72, "7d":168};
  // Topic colours follow the site palette (reading.css: petrol, brick, ochre, sage, brass) at mid tones that read on
  // both the light and the dark basemap. index.html #todayMapKey repeats them; scripts/test_site_palette.py keeps them in step.
  const TAG_COLORS = {Conflict:"#b5462c", Shipping:"#2b7c87", Energy:"#c98a2b", Sanctions:"#7b5592", Regulation:"#3f7f74", Diplomacy:"#55805f", Politics:"#55805f", Negotiations:"#55805f", Humanitarian:"#8a6e5a", Other:"#8b918d", Markets:"#a99038"};
  const MARITIME_COLOR = "#0e5f6a", MARITIME_UNOFFICIAL = "#7fb8bd", CHOKEPOINT_COLOR = "#d9a648";

  // id, group, label, color, kind. Wire layers are one per tag so each can be toggled.
  const LAYERS = [
    ["risk", "Intelligence", "Country risk score", "#e57373", "fill"],
    ["maritime", "Intelligence", "Maritime incidents", MARITIME_COLOR, "point"],
    // Regulation is excluded from the wire feed (see README), so it gets no layer of its own.
    // "Diplomacy" is the old default topic; its reports now draw on the Politics layer.
    ...Object.entries(TAG_COLORS).filter(([tag]) => tag !== "Regulation" && tag !== "Diplomacy").map(([tag, color]) => ["w-" + tag.toLowerCase(), "Live wire", window.MenaTopicLabel?.(tag) || tag, color, "wire"]),
    ["outages", "Infrastructure", "Internet outages", "#7c4dff", "point", ""],
    ["chokepoints", "Infrastructure", "Chokepoints", CHOKEPOINT_COLOR, "point"],
    ["energy", "Infrastructure", "Energy terminals", "#ff9800", "point"],
    ["pipelines", "Infrastructure", "Pipelines (approx.)", "#ff7043", "line"],
    ["cables", "Infrastructure", "Undersea cables", "#4dd0e1", "line"],
    ["bases", "Military", "Military bases", "#90a4ae", "point"],
    ["nuclear", "Military", "Nuclear sites", "#c6ff00", "point"],
    ["aircraft-mil", "Air", "Military aircraft (live)", "#b39ddb", "point"],
    ["aircraft-emg", "Air", "Emergency squawks (live)", "#ff1744", "point"],
    ["gps", "Air", "GPS interference (6 h)", "#ffea00", "fill"],
    ["quakes", "Natural", "Earthquakes M4.5+ (7 d)", "#f06292", "point"],
    ["natural", "Natural", "Fires, storms & dust (NASA, 7 d)", "#ff8a65", "point"],
    ["fires", "Natural", "Satellite fire detections (NASA FIRMS, 24 h)", "#ff3d00", "point", "worker"],
  ];
  // One-line source/meaning for each layer, shown from the (i) button next to it.
  const LAYER_INFO = {
    risk:"Shades each country by its overall 1–10 risk score from the MENA scorecards.",
    maritime:"Warnings and incident reports from UKMTO and other maritime authorities.",
    outages:"Countries where fewer than half of the usual networks have answered from outside for three hours (IODA, Georgia Tech). A shutdown, a power cut and conflict damage look the same. Short cuts, such as those on exam days, are not shown. Yemen has too few measured networks.",
    chokepoints:"Hormuz, Bab el-Mandeb, Suez and other maritime chokepoints with current status.",
    energy:"Oil and LNG terminals and refineries (approximate positions).",
    pipelines:"Major oil and gas pipelines; routes are approximate.",
    cables:"Subsea telecom cables landing in the region.",
    bases:"Known military bases; positions are approximate.",
    nuclear:"Nuclear power and research sites.",
    "aircraft-mil":"Military aircraft seen on public ADS-B, refreshed every 5 minutes while the map is open.",
    "aircraft-emg":"Aircraft squawking 7500, 7600 or 7700 (hijack, radio failure, emergency).",
    gps:"Share of aircraft reporting degraded GPS accuracy over the last 6 hours, a jamming indicator.",
    quakes:"USGS earthquakes of magnitude 4.5 and above in the last 7 days.",
    natural:"NASA EONET fires, storms and dust events from the last 7 days.",
    fires:"NASA FIRMS satellite fire detections from the last 24 hours."
  };
  const WIRE = LAYERS.filter(l => l[4] === "wire").map(l => l[0]);
  // Natural-hazard feeds are weekly, so the 1h..72h time window does not apply to them.
  const NATURAL = new Set(["quakes", "natural"]);
  const DAY7 = 168 * 3600e3;
  const HIGHLIGHT_WINDOW = 6 * 3600e3;
  const DEVELOPMENT_LIMIT = 36;
  const HIGHLIGHT_COLOR = "#38bdf8";
  const PRESETS = {
    sanctions: ["w-sanctions", "chokepoints"],
    economy: ["w-markets", "w-energy", "w-shipping", "pipelines", "chokepoints"],
    default: ["maritime", ...WIRE, "chokepoints"],
    // Today's card: the developments over countries shaded by their risk score, so hot spots read at a glance.
    overview: ["risk", "maritime", ...WIRE, "chokepoints"],
    risk: ["risk", "chokepoints"],
    conflict: ["risk", "maritime", "w-conflict", "w-sanctions", "bases", "nuclear", "outages", "fires"],
    shipping: ["maritime", "w-shipping", "chokepoints", "energy", "pipelines", "cables", "gps"],
    energy: ["w-energy", "w-markets", "energy", "pipelines", "chokepoints", "fires"],
    military: ["maritime", "w-conflict", "bases", "nuclear", "chokepoints", "aircraft-mil", "aircraft-emg", "gps"],
    all: LAYERS.map(l => l[0]),
    minimal: ["risk", "maritime", "chokepoints"],
  };
  const PRESET_LABELS = {default:"Developments", overview:"Developments and risk", risk:"Country risk", conflict:"Conflict", shipping:"Shipping", energy:"Energy", military:"Military", all:"All", minimal:"Minimal"};

  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const safeUrl = raw => { try { const u = new URL(raw); return u.protocol === "https:" && !u.username && !u.password ? u.href : ""; } catch { return ""; } };
  const coverageHref = item => item.event ? window.MenaBriefings.situationHref(item.event) :
    item.layer?.startsWith("w-") ? window.MenaBriefings.wireHref(item.url) : "";
  const timeFmt = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"});
  const ago = ms => { const m = Math.max(0, Math.round((Date.now() - ms) / 6e4)); return m < 60 ? `${m}m ago` : m < 2880 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)}d ago`; };
  const $ = id => document.getElementById(id);
  // Auto is "light dark": follow the OS. Explicit "light" is light; "dark" and Terminal (dark) are dark.
  const osDark = window.matchMedia ? matchMedia("(prefers-color-scheme: dark)") : null;
  const isDark = () => {
    const c = document.querySelector('meta[name="color-scheme"]')?.content;
    return c === "light dark" ? !!osDark?.matches : c !== "light";
  };
  const getJson = async (url, ms = 12000) => {
    if (url.startsWith("data/") || url==="mena-geo.json") return window.MenaTerminalFlow.json(url,true);
    const r = await fetch(url, {cache:"no-cache", credentials:"omit", signal:AbortSignal.timeout(ms)});
    if (!r.ok) throw Error(url + " " + r.status);
    return r.json();
  };
  const hash = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) | 0; return h >>> 0; };
  // Spread items that share a place so they don't sit exactly on top of each other.
  // "26.40N 56.53E" in the label also keeps two incidents in the same sea apart.
  const officialPlace = (publisher, [lon, lat]) => ({pt:[lon, lat], exact:true, approx:false,
    where:`Position given by ${publisher}: ${Math.abs(lat).toFixed(2)}${lat < 0 ? "S" : "N"} ${Math.abs(lon).toFixed(2)}${lon < 0 ? "W" : "E"}`});
  const validPoint = p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite) && Math.abs(p[0]) <= 180 && Math.abs(p[1]) <= 90;
  const jitter = (pt, key, amount = 0.12) => [pt[0] + ((hash(key) % 1000) / 1000) * amount - amount / 2,
                                              pt[1] + ((hash(key + "y") % 1000) / 1000) * amount - amount / 2];

  // ---------- locating headlines ----------
  const firstCountry = D.places.findIndex(p => p[0] === "Iran");
  const matchers = D.places.map(([name, lon, lat, ...aliases], index) => {
    const latin = [name, ...aliases].filter(a => !/[؀-ۿ]/.test(a)).map(a => a.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const arabic = [name, ...aliases].filter(a => /[؀-ۿ]/.test(a));
    const re = latin.length ? new RegExp(`(?:^|[^\\p{L}])(?:${latin.join("|")})(?![\\p{L}])`, "iu") : null;
    // A plain search first: the pattern is about ten times slower, and most places are not in most headlines.
    const plain = [name, ...aliases].map(a => a.toLowerCase());
    return {name, pt:[lon, lat], country:index >= firstCountry,
      test: (text, low) => plain.some(a => low.includes(a)) && ((re && re.test(text)) || arabic.some(a => text.includes(a)))};
  });
  const placed = new Map();   // the same headlines come back with every refresh
  const placeIn = text => {
    if (!placed.has(text)) {
      if (placed.size > 6000) placed.clear();
      const low = text.toLowerCase();
      placed.set(text, matchers.find(m => m.test(text, low)));
    }
    return placed.get(text);
  };
  const locate = (text, theatre) => {
    const hit = placeIn(String(text));
    if (hit) return {pt:hit.pt, where:hit.name, approx:hit.country};
    const t = D.theatres[theatre];
    return t ? {pt:t, where:"Theatre: " + theatre, approx:true} : null;
  };

  // ---------- state ----------
  const state = {globe:(() => { try { return localStorage.getItem("menaMapGlobe") === "1"; } catch { return false; } })(), window:"24h", layers:new Set(PRESETS.default), preset:"default", view:null, inView:false};
  // Which worker features are configured, from WORKER/health (null until known; null/failed hides the worker layers).
  let features = null, healthPromise = null;
  let fitTarget = MENA_BOUNDS, userMoved = false, airLoading = false, restoredLayers = false;
  const STORE_KEY = "menaWatchMap";
  const data = {wire:[], maritime:[], quakes:[], natural:[], aircraft:[], outages:[], fires:null, gps:null, airAt:0, risk:null, cables:null, loaded:{}, errors:{}};
  const available = id => {
    if (LAYERS.find(l => l[0] === id)?.[5] !== "worker") return true;
    return !!(WORKER && features && features[id === "fires" ? "firms" : id] === true);
  };
  const presetIds = k => PRESETS[k].filter(available);
  state.layers = new Set(presetIds("default"));
  const pruneLayers = () => { for (const id of [...state.layers]) if (!available(id)) state.layers.delete(id); };
  let map, mapReady = false, loadingLib, initializingMap, refreshing, checked = false, refreshTimer, popup, saveTimer, knownHash, styleDark;
  let popupOpener = null, popupSuppressReturn = false, resizeObs, moveTimer;
  let mapUnavailable = false, returnToItem = null;
  let shownHighlights = new Map();
  // Worker /health is fetched once per session; it says which keyed layers (FIRMS, Cloudflare Radar) are configured.
  function ensureHealth() {
    if (!WORKER) return Promise.resolve(null);
    healthPromise ||= fetch(WORKER + "/health", {credentials:"omit", signal:AbortSignal.timeout(8000)})
      .then(r => r.ok ? r.json() : Promise.reject(Error("health " + r.status)))
      .then(h => ({firms:h?.firms === true, outages:h?.outages === true, adsb:h?.adsb !== false}))
      .catch(() => ({firms:false, outages:false, adsb:true}))
      .then(f => { features = f; if (state.preset && PRESETS[state.preset]) state.layers = new Set(presetIds(state.preset)); else pruneLayers(); return f; });
    return healthPromise;
  }
  // Same-origin JSON: the shared loader (index.html) de-duplicates downloads; fall back to a direct fetch.
  const siteJson = async path => {
    try { const r = await window.menaSiteJson?.(path, {maxAgeMs:60e3}); if (r != null) return r; } catch {}
    return getJson(path);
  };

  function readHash() {
    // #map/24h/shipping/26.3,56.3,5.5?event=<eventId>: the part after "?" names the story the map was opened from.
    const [path, query = ""] = location.hash.slice(1).split("?");
    const parts = path.split("/");
    if (parts[0] !== "map") return false;
    knownHash = location.hash;
    state.focusEvent = new URLSearchParams(query).get("event") || null;
    state.window = Object.hasOwn(WINDOWS, parts[1]) ? parts[1] : "24h";
    state.view = null;
    const layerSpec = parts[2];
    const ids = (layerSpec || "").split(".").filter(id => LAYERS.some(layer => layer[0] === id));
    if (layerSpec === "none" || ids.length) {
      state.preset = "";
      state.layers = new Set(ids.filter(available));
    } else {
      state.preset = Object.hasOwn(PRESETS, layerSpec) ? layerSpec : "default";
      state.layers = new Set(presetIds(state.preset));
    }
    const v = (parts[3] || "").split(",").map(x => x.trim() === "" ? NaN : Number(x));
    if (v.length === 3 && v.every(Number.isFinite) && Math.abs(v[0]) <= 85 && Math.abs(v[1]) <= 180 && v[2] >= 0 && v[2] <= 18) state.view = {center:[v[1], v[0]], zoom:v[2]};
    return true;
  }
  function mapHash() {
    const layers = state.preset || [...state.layers].join(".") || "none";
    const current = state.view || (compact() ? compactView() : HOME);
    const {lat, lng} = mapReady ? map.getCenter() : {lat:current.center[1], lng:current.center[0]};
    const zoom = mapReady ? map.getZoom() : current.zoom;
    return `#map/${state.window}/${layers}/${lat.toFixed(2)},${lng.toFixed(2)},${zoom.toFixed(1)}`;
  }
  function writeHash() {
    clearTimeout(saveTimer);
    // A link the map has not read yet (its hashchange is still queued) must not lose its ?event= to a late save.
    if (!fullMapActive() || location.hash !== knownHash) return;
    window.MenaTerminalFlow.replaceCurrent(mapHash());
    knownHash = location.hash;
  }
  function saveHash() {
    clearTimeout(saveTimer);
    if (fullMapActive()) saveTimer = setTimeout(writeHash, 250);
  }
  const fullMapActive = () => location.hash.slice(1).split("?")[0].split("/")[0] === "map";
  const compact = () => view.parentElement?.id === "overviewMapMount";
  const isActive = () => fullMapActive() || compact() && !$("overviewMapMount").closest(".view").hidden;
  const scopeViews = {
    all: {center:[44, 25], get zoom() { return wideToday() ? 4.45 : 3.9; }, get bounds() { return todayBounds(); }, preset:"overview"},
    hormuz: {center:[56.3,26.3],zoom:5.5,bounds:[[51,23.5],[60,28]],preset:"shipping"},
    redsea: {center:[39.5,21],zoom:4.3,bounds:[[32,11],[45,30.5]],preset:"shipping"},
    sanctions: {center:[48,26],zoom:4.0,bounds:[[34,12],[63,40]],preset:"conflict"},
  };
  let watchScope = "all";
  let watchWindow = "24h";
  const phone = () => compact() && matchMedia("(max-width: 839px) and (pointer: coarse)").matches;
  const compactView = () => scopeViews[watchScope] || scopeViews.all;

  // ---------- watchlist (menaWatchlist.v1, written by the watchlist module) ----------
  const WATCH_KEY = "menaWatchlist.v1";
  let watch = {countries:new Set(), keywords:[]};
  function readWatch(detail) {
    let w = detail;
    if (!w) { try { w = JSON.parse(localStorage.getItem(WATCH_KEY) || "null"); } catch { w = null; } }
    const list = v => Array.isArray(v) ? v : [];
    watch = {countries:new Set(list(w?.countries).map(c => String(c).toUpperCase())),
             keywords:list(w?.keywords).map(k => String(k).trim().toLowerCase()).filter(k => k.length > 1)};
  }
  const hasWatch = () => watch.countries.size > 0 || watch.keywords.length > 0;
  const watchedNames = () => [...watch.countries].map(c => ISO_NAME[c]).filter(Boolean);
  const wordHit = (text, term) => new RegExp("(^|[^a-z0-9])" + term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "([^a-z0-9]|$)", "i").test(text);
  function watchHit(i) {
    if (!hasWatch()) return false;
    const text = `${i.title || ""} ${i.where || ""}`;
    return watchedNames().some(n => wordHit(text, n)) || watch.keywords.some(k => wordHit(text, k));
  }
  function applyWatch(detail) {
    readWatch(detail);
    for (const f of data.risk?.features || []) f.properties.watch = watch.countries.has(f.properties.id) ? 1 : 0;
    if (map && mapReady) render(); else if (data.geo) fallbackMap();
    legendSig = "";
  }
  readWatch();

  // ---------- data ----------
  // The same five risk colours as every table (--lv1..5 in reading.css). The map library needs plain colours, so read them from the page.
  const bandColors=()=>{
    const probe=document.createElement("i");probe.hidden=true;document.body.append(probe);
    const colors=[1,2,3,4,5].map(n=>{probe.style.color=`var(--lv${n})`;return getComputedStyle(probe).color});
    probe.remove();return colors;
  };
  function riskLegend(){
    const entries=MenaCountryRisk.ceilings.map((max,i)=>{
      const min=i?(MenaCountryRisk.ceilings[i-1]+.1).toFixed(1):"1";
      return `<li><i class="fl" style="--c:var(--lv${i+1})"></i>${MenaCountryRisk.label(max)} · ${min}–${max}</li>`;
    });
    return `<div class="ml-legend"><span>Country risk / 10</span></div><ul>${entries.join("")}</ul>`;
  }
  function riskScores(release) {
    const out = {};
    for (const c of release.countries) {
      const score = MenaCountryRisk.score(release,c);
      const move = MenaCountryRisk.change(release,c);
      const trend = move ? (move.delta > 0 ? "+" : "") + move.delta.toFixed(1) + " since " + move.since : "No prior assessment";
      out[c.name === "UAE" ? "United Arab Emirates" : c.name] = {score, band:MenaCountryRisk.band(score), id:c.id, trend, note:c.note, name:c.name, grade:c.evidenceGrade,
        ...Object.fromEntries(MenaCountryRisk.dimensions(release).map(k=>[k,c[k]])), asOf:release.asOf || ""};
    }
    return out;
  }
  function incidentGroups(feed, groups, ranked) {
    const matches = new Map(), peers = new Map();
    const age = Date.now() - Date.parse(feed.lastSuccessfulCheck || feed.checkedAt);
    if (!Array.isArray(feed.incidentLinks) || feed.curatedOnly || feed.coverage?.servedStale ||
        ["stale", "unavailable"].includes(feed.coverage?.state) || !(age >= -60000 && age <= 3600000))
      return {matches, peers};

    // Resolve the supplied event keys only against eligible reports in this edition.
    // Durable IDs can span several keys. Never infer an edge via an alias or a title.
    const byEvent = new Map();
    for (const [id, rows] of groups) {
      for (const {report} of rows) {
        const key = report.eventKey;
        if (!key) continue;
        // The collector compares ranked leads, or the first row for an unranked event.
        if (!byEvent.has(key) || ranked.get(key)?.title === report.title)
          byEvent.set(key, {id, report});
      }
    }
    for (const link of feed.incidentLinks) {
      if (!Array.isArray(link?.keys) || !link.keys.every(k => byEvent.has(k)) ||
          typeof link.reason !== "string" || !link.reason.trim()) continue;
      const keys = [...new Set(link.keys)];
      const ids = [...new Set(keys.map(k => byEvent.get(k).id))];
      if (ids.length < 2) continue;
      if (link.kind === "matched") {
        // A+B and B+C do not establish A+C. Only merge a complete, disjoint set.
        if (ids.some(id => matches.has(id))) continue;
        for (const id of ids) matches.set(id, link);
        groups.set(ids[0], ids.flatMap(id => groups.get(id)));
        for (const id of ids.slice(1)) groups.delete(id);
      } else if (link.kind === "possible") {
        for (const key of keys) {
          const related = peers.get(key) || [];
          for (const other of keys) if (other !== key)
            related.push({link, report:byEvent.get(other).report});
          peers.set(key, related);
        }
      }
    }
    return {matches, peers};
  }
  // Placing two thousand reports takes half a second on a slow phone, so the work stops for taps and scrolling as it goes.
  let workSince = 0;
  const breathe = () => {
    if (document.hidden || performance.now() - workSince < 40) return null;
    return new Promise(done => setTimeout(() => { workSince = performance.now(); done(); }));
  };
  // The wire carries the same UKMTO notices without their positions, under the same record key.
  const noticeKey = url => /[?#](?:incident=)?([0-9a-f-]{36})$/i.exec(url || "")?.[1]?.toLowerCase();
  const noticeNumber = title => /^UKMTO (#?[\d-]+) · /.exec(title || "")?.[1] || "";
  function noticePositions(situation) {
    const out = new Map();
    for (const event of Array.isArray(situation?.events) ? situation.events : [])
      for (const r of event.reports || []) if (r.source === "ukmto" && validPoint(r.position) && noticeKey(r.url)) out.set(noticeKey(r.url), r.position);
    return out;
  }
  async function groupWire(feed, positions = new Map()) {
    workSince = performance.now();
    const {items:reports, events} = feed;
    const {headlineKey, sameHeadline} = window.MenaWireClusters;
    const ranked = new Map((Array.isArray(events) ? events : []).map(e => [e.key, e]));
    const groups = new Map();
    for (let report of reports) {
      const pause = breathe(); if (pause) await pause;
      if (report.tag === "Diplomacy" || !report.tag) report = {...report, tag: report.tag ? "Politics" : "Other"};
      if (window.MenaEnglish.sportsFeature?.(report.title) || !window.MenaEnglish.text(report.title) || !TAG_COLORS[report.tag] || !safeUrl(report.url)) continue;
      const time = Date.parse(report.publishedAt || report.t);
      if (!Number.isFinite(time)) continue;
      const key = ranked.get(report.eventKey)?.eventId || report.eventId || report.eventKey || report.story || report.url;
      const group = groups.get(key) || [];
      group.push({report, time});
      groups.set(key, group);
    }
    // Compare published leads at the same place against a fixed anchor. This
    // folds repeated headlines without chaining matches beyond a day or
    // assigning a report to a different event on its evidence page.
    const sortRank = report => report.label === "official" ? 2 : Number(isStrongSource(report));
    const order = (a, b) => sortRank(b.report) - sortRank(a.report) || b.time - a.time;
    const {matches, peers} = incidentGroups(feed, groups, ranked);
    const mapped = [];
    for (const [key, group] of groups) {
      const pause = breathe(); if (pause) await pause;
      // A group can hold two incidents. The position used is that of the notice shown, or of the only one the news can mean.
      const numbers = new Set(group.map(row => noticeNumber(row.report.title)).filter(Boolean));
      const shown = noticeNumber([...group].sort(order)[0].report.title) || (numbers.size === 1 ? [...numbers][0] : "");
      const notice = shown && group.filter(row => noticeNumber(row.report.title) === shown && positions.has(noticeKey(row.report.url))).sort((a, b) => b.time - a.time)[0];
      for (const row of group.sort(order)) {
        const {report} = row;
        const loc = notice ? officialPlace("UKMTO", positions.get(noticeKey(notice.report.url))) : locate(report.title, "") || locate(report.summary || "", report.theatre);
        if (!loc) continue;
        mapped.push({key, group, lead:row, loc});
        break;
      }
    }
    const pins = [], byHeadline = new Map();
    // Start with the newest lead so even three staggered copies cannot
    // bridge a gap of more than 24 hours between the first and last.
    for (const {key, group, lead, loc} of mapped.sort((a,b) => b.lead.time - a.lead.time)) {
      const pause = breathe(); if (pause) await pause;
      const title = headlineKey(lead.report);
      const candidates = byHeadline.get(title) || [];
      const match = matches.get(key);
      const linked = !!match || group.some(row => peers.has(row.report.eventKey));
      let pin = title && candidates.find(p => !(p.linked && linked) &&
        (p.loc.where === loc.where || noticeNumber(p.anchor.title) && noticeNumber(p.anchor.title) === noticeNumber(lead.report.title)) && sameHeadline(p.anchor, lead.report));
      if (!pin) {
        pin = {anchor:lead.report, lead, loc, key, rows:[], ids:new Set()};
        pins.push(pin);
        if (title) {
          candidates.push(pin);
          byHeadline.set(title, candidates);
        }
      } else if (order(lead, pin.lead) < 0) {
        pin.lead = lead;
      }
      if (match) pin.match = match;
      if (linked) pin.linked = true;
      for (const row of group) {
        const {report} = row;
        const event = ranked.get(report.eventKey);
        for (const id of [key, event?.eventId, report.eventKey, report.eventId, report.url,
                          ...(Array.isArray(event?.aliases) ? event.aliases : [])]) {
          if (id) pin.ids.add(id);
        }
        pin.rows.push(row);
      }
    }
    const placed = [];
    for (const {key, rows, ids, loc, lead, match} of pins) {
      const pause = breathe(); if (pause) await pause;
      placed.push(finish({key, rows, ids, loc, lead, match}));
    }
    return placed;
    function finish({key, rows, ids, loc, lead, match}) {
      const possible = new Map();
      for (const {report} of rows) {
        for (const peer of peers.get(report.eventKey) || []) {
          const {url, eventKey} = peer.report;
          if (!ids.has(eventKey) && !ids.has(url)) possible.set(url, peer);
        }
      }
      // A publisher URL repeated by two snapshots is still a single report.
      const unique = new Map();
      for (const row of rows.sort(order)) {
        const url = window.MenaBriefings.wireHref(row.report.url) || row.report.url;
        if (!unique.has(url)) unique.set(url, row);
      }
      const group = [...unique.values()];
      const {report, time} = lead;
      const materialTimes = group.filter(({report}) => report.label === "official" ||
        isStrongSource(report) && (report.why || isMaterial(report))).map(row => row.time);
      return {
        id:"w" + hash(key), layer:"w-" + report.tag.toLowerCase(), title:report.title,
        source:report.source, url:report.url, time:Math.max(...group.map(row => row.time)),
        arrived:Math.min(...group.map(({report,time}) =>
          Date.parse(report.storyFirstSeenAt || report.firstSeenAt) || time)),
        publishedAt:time, tag:report.tag, grade:report.grade, severity:Math.max(...group.map(row => Number(row.report.severity) || 0)),
        where:loc.where, approx:loc.approx, pt:loc.exact ? loc.pt : jitter(loc.pt, key, loc.approx ? 0.6 : 0.15),
        reports:group.length, theatre:report.theatre, eventIds:ids, originals:group, match, possible:[...possible.values()],
        materialAt:Math.max(0, ...materialTimes),
        firstMaterialAt:Math.min(...materialTimes),
        countries:[...new Set(group.flatMap(({report:row}) => countries(row)))],
      };
    }
  }
  async function loadCore() {
    const [feed, situation, desk, geo, cables] = await Promise.allSettled([
      siteJson("data/feed.json"), siteJson("data/situation.json"), siteJson("data/desk.json"),
      data.geo ? null : siteJson("mena-geo.json"), data.cables ? null : siteJson("data/layers/cables.geojson"),
    ]);
    if (feed.status === "fulfilled" && Array.isArray(feed.value?.items)) {
      const previous = new Set(data.wire.map(i => i.id));
      data.wire = await groupWire(feed.value, noticePositions(situation.value));
      const now = Date.now();
      // Allow for publication delay between collection and the next snapshot.
      const since = Math.max(now - 30 * 60e3, Date.parse(data.loaded.wire) || now - 5 * 60e3);
      for (const item of visibleWire()) {
        const age = now - item.arrived;
        if (!previous.has(item.id) && age >= 0 && item.arrived > since && isActive() && !document.hidden)
          arrivals.set(item.id, now + 6000);
      }
      data.loaded.wire = feed.value.lastSuccessfulCheck || feed.value.checkedAt;
    } else data.errors.wire = true;
    if (situation.status === "fulfilled" && Array.isArray(situation.value?.events)) {
      data.maritime = situation.value.events.flatMap(window.MenaEnglish.event).flatMap(ev => {
        const lead = ev.reports.find(r => r.id === ev.leadId) || ev.reports[0];
        const place = ev.title.split("·").pop();
        const named = locate(place, "") || locate(ev.title, ev.scope === "sanctions" ? "gulf" : ev.scope);
        const t = Date.parse(ev.latestReportAt || ev.publishedAt);
        // UKMTO gives the position in its own feed. Without one, the sea's name gives only a rough place.
        const exact = [...ev.reports].filter(r => r.kind === "official" && validPoint(r.position)).sort((a, b) => Date.parse(b.publishedAt) - Date.parse(a.publishedAt))[0];
        const loc = exact ? officialPlace(exact.publisher, exact.position) : named;
        if (!loc || !Number.isFinite(t) || ev.scope === "sanctions") return [];
        return [{id:"m" + ev.id, layer:"maritime", title:ev.title, source:lead?.publisher, url:lead?.url, time:t,
                 tag:ev.status === "official" ? "Official record" : "Report", where:loc.where, approx:!exact,
                 status:ev.status, reports:ev.reports.length, pt:exact ? loc.pt : jitter(loc.pt, ev.id, 0.35), event:ev.id,
                 countries:[...new Set(ev.reports.flatMap(countries))],
                 materialAt:ev.status === "official" ? Date.parse(ev.materialReportAt || ev.publishedAt) : 0}];
      });
      data.loaded.maritime = situation.value.checkedAt;
    } else data.errors.maritime = true;
    // A successful refresh replaces the entire layer, even when no usable scores remain.
    // A failed request may retain the previously dated snapshot with a warning.
    if (desk.status === "fulfilled" && desk.value != null) {
      const cards = desk.value?.cols?.scorecards;
      const latest = Array.isArray(cards) && cards.find(row => row?.[0] === "latest")?.[1];
      const release = MenaCountryRisk.validRelease(latest);
      const next = release ? riskScores(release) : null;
      if (popup?.getElement()?.querySelector(".mp-score") && JSON.stringify(next) !== JSON.stringify(data.scores)) popup.remove();
      data.scores = next;
      data.scoresAsOf = release?.asOf || "";
      if (!release) data.errors.risk = true;
      data.risk = {type:"FeatureCollection", features:[]};
    } else data.errors.risk = true;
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
      for (const f of data.risk.features) f.properties.watch = watch.countries.has(f.properties.id) ? 1 : 0;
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
    const r = await fetch(WORKER ? `${WORKER}/adsb/${path}` : RELAY + encodeURIComponent(ADSB + path), {credentials:"omit", signal:AbortSignal.timeout(10000)});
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
    airLoading = true;
    try { await Promise.all([loadAircraft().then(render), loadGps().then(render)]); }
    finally { airLoading = false; render(); }
  }
  async function loadAircraft() {
    const now = Date.now();
    // Military runs first; the three squawk routes follow one after another so the worker/relay is not hit in bursts (429s).
    const jobs = [];
    if (state.layers.has("aircraft-mil")) jobs.push(["mil", "mil"]);
    // The worker merges the three squawk codes into one cached call; the public relay has no such route.
    if (state.layers.has("aircraft-emg")) {
      if (WORKER) jobs.push(["emg", "emg"]);
      else for (const sq of ["7500", "7600", "7700"]) jobs.push(["emg", "sqk/" + sq]);
    }
    const results = [];
    const kinds = {};
    for (const [kind, path] of jobs) {
      const k = kinds[kind] || (kinds[kind] = {jobs:0, ok:0, partial:false, staleMs:0});
      k.jobs++;
      try {
        const d = await viaRelay(path);
        k.ok++;
        if (d?.partial === true) k.partial = true;
        if (d?.stale === true) { const at = Date.parse(d.fetchedAt); k.staleMs = Math.max(k.staleMs, Number.isFinite(at) ? Date.now() - at : 60e3); }
        results.push({status:"fulfilled", value:{kind, d}});
      } catch (reason) { results.push({status:"rejected", reason}); }
    }
    // Each aircraft layer reports its own outcome, so a failed squawk feed is not hidden behind a working military feed.
    for (const k of Object.values(kinds)) if (k.ok && k.ok < k.jobs) k.partial = true;
    data.airKinds = kinds;
    const planes = new Map();
    let ok = 0, staleMs = 0;
    for (const r of results) {
      if (r.status !== "fulfilled") continue;
      ok++;
      if (r.value.d?.stale === true) { const at = Date.parse(r.value.d.fetchedAt); staleMs = Math.max(staleMs, Number.isFinite(at) ? Date.now() - at : 60e3); }
      for (const a of r.value.d?.ac || []) {
        if (!inBox(a)) continue;
        const layer = r.value.kind === "emg" ? "aircraft-emg" : "aircraft-mil";
        if (layer === "aircraft-mil" && planes.has(a.hex)) continue;
        planes.set(a.hex, aircraftItem(a, layer, r.value.d?.stale === true && Number.isFinite(Date.parse(r.value.d.fetchedAt)) ? Date.parse(r.value.d.fetchedAt) : now));
      }
    }
    if (jobs.length) {
      if (ok) {
        data.aircraft = [...planes.values()]; data.loaded.air = new Date(now).toISOString(); delete data.errors.air;
        data.airStaleMs = staleMs || 0;
      } else data.errors.air = true;
    } else data.aircraft = [];
  }
  // Fires need a key, so they come only from the edge worker. Outages come from data/connectivity.json (scripts/connectivity.mjs), and from
  // the worker too when it has a Cloudflare Radar key.
  const radarItems = body => body.items.flatMap((x, i) => {
    const name = ISO_NAME[x.country], place = D.places.find(p => p[0] === name), t = Date.parse(x.start);
    if (!place || !Number.isFinite(t)) return [];
    const cause = String(x.cause || "Outage").toLowerCase().replace(/_/g, " ");
    return [{id:"o" + x.country + t + i, layer:"outages", title:`${name}: internet outage (${cause})`, source:"Cloudflare Radar",
             url:x.url || "https://radar.cloudflare.com/outage-center", time:t, tag:"Outage", where:x.end ? "Ended " + timeFmt.format(Date.parse(x.end)) + " Dubai" : "Ongoing",
             note:x.description, asns:x.asns, approx:true, pt:jitter([place[1], place[2]], x.country + t, 0.6)}];
  });
  const iodaItems = body => Object.entries(body.countries).flatMap(([code, x]) => {
    const name = ISO_NAME[code], place = D.places.find(p => p[0] === name), t = Date.parse(x.since);
    if (x.state !== "low" || !place || !Number.isFinite(t) || !Number.isFinite(x.share)) return [];
    return [{id:"oi" + code, layer:"outages", title:`${name}: ${x.share}% of its usual networks reachable`, source:"IODA, Georgia Tech", url:"https://ioda.inetintel.cc.gatech.edu/country/" + code,
             time:t, tag:"Outage", where:"Ongoing at " + timeFmt.format(Date.parse(x.at)) + " Dubai", approx:true, pt:jitter([place[1], place[2]], code, 0.6),
             note:"Measured from outside. A shutdown, a power cut and damage look the same." + (Number.isFinite(x.announced) ? ` ${x.announced}% are still announced to the rest of the internet.` : "")}];
  });
  async function loadWorkerLayers() {
    if (WORKER) await ensureHealth();
    const wanted = state.layers.has("outages"), radar = wanted && WORKER && features?.outages === true;
    const [f, o, i] = await Promise.allSettled([
      WORKER && state.layers.has("fires") && available("fires") ? getJson(WORKER + "/firms", 20000) : null,
      radar ? getJson(WORKER + "/outages", 20000) : null,
      wanted ? siteJson("data/connectivity.json") : null,
    ]);
    if (WORKER && state.layers.has("fires") && available("fires")) {
      if (f.status === "fulfilled" && f.value?.features) { data.fires = f.value; data.loaded.fires = f.value.generatedAt; delete data.errors.fires; }
      else data.errors.fires = true;
    }
    if (wanted) {
      const ioda = i.status === "fulfilled" && i.value?.version === 1 && Date.now() - Date.parse(i.value.generatedAt) < 6 * 36e5 ? i.value : null;
      const seen = o.status === "fulfilled" && Array.isArray(o.value?.items) ? o.value : null;
      data.unmeasured = ioda ? Object.values(ioda.countries).filter(x => x.state === "unknown").length : 0;
      data.outages = [...(ioda ? iodaItems(ioda) : []), ...(seen ? radarItems(seen) : [])];
      if (ioda || seen) { data.loaded.outages = ioda?.generatedAt || seen.generatedAt; delete data.errors.outages; }
      else data.errors.outages = true;
    }
  }

  // GPS interference comes from data/layers/gps.json, built server-side by scripts/gps_scan.py:
  // area queries through the browser relay are too slow. Snapshots older than 12 hours are hidden.
  async function loadGps() {
    if (!state.layers.has("gps")) return;
    try {
      const g = await siteJson("data/layers/gps.json");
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
  Object.assign(PRESET_LABELS, { sanctions:"Sanctions reporting", economy:"Trade and markets" });
  // Replay dated events only. Risk shading and infrastructure are current context.
  let replayHours = 0, replayTimer;
  const replay = document.createElement("details");
  replay.className = "map-replay";
  replay.innerHTML = `<summary>Event replay</summary>
    <label>Hours ago <input type="range" min="0" max="168" value="0" dir="rtl"></label>
    <output>Now</output> <button class="btn sm" type="button">Play</button>
    <button class="btn sm" type="button">Live</button>
    <p>Replays available dated reports only. Locations may be approximate. Risk, infrastructure and live layers stay current.</p>`;
  const slider = replay.querySelector("input"), [play, live] = replay.querySelectorAll("button");
  $("mapActivity").before(replay);
  function stopReplay() {
    clearInterval(replayTimer); replayTimer = null; play.textContent = "Play";
  }
  function seek(hours) {
    replayHours = hours;
    slider.value = hours;
    replay.querySelector("output").textContent = hours ? hours + " h ago" : "Now";
    replay.querySelector("summary").textContent = hours ? "Event replay · " + hours + " h ago" : "Event replay";
    if (!hours) stopReplay();
    render();
  }
  slider.oninput = () => { stopReplay(); seek(+slider.value); };
  live.onclick = () => seek(0);
  play.onclick = () => {
    if (replayTimer) return stopReplay();
    if (!replayHours) seek(+slider.max);
    play.textContent = "Pause";
    replayTimer = setInterval(() => {
      if (compact() || !view.getClientRects().length || document.hidden) return stopReplay();
      seek(replayHours - 1);
    }, 1200);
  };
  const inWindow = item => {
    const age = Date.now() - item.time;
    if (replayHours && !compact() && age < replayHours * 3600e3) return false;
    return age >= -5 * 60e3 && age <= (NATURAL.has(item.layer) ? DAY7 : WINDOWS[state.window] * 3600e3);
  };
  const point = (item, extra = {}) => ({type:"Feature", geometry:{type:"Point", coordinates:item.pt},
    properties:{id:item.id, title:item.title, color:extra.color || "#fff", layer:item.layer, tag:item.tag, ...extra}});
  const staticPoints = (rows, layer, color) => ({type:"FeatureCollection", features:rows.map(([name, lon, lat, note, link]) => ({
    type:"Feature", geometry:{type:"Point", coordinates:[lon, lat]}, properties:{id:layer + name, title:name, note, link:link || "", layer, color}}))});
  // Aircraft are current positions, so the time window does not apply to them.
  const allItems = () => [...data.wire, ...data.maritime, ...data.quakes, ...data.natural, ...data.aircraft, ...data.outages];
  /** Today's headlines that have a place, in the order and with the numbers of the list beside the map. */
  function storyPins() {
    return (window.menaTodayStories || []).flatMap((story, i) => {
      const item = data.wire.find(entry => entry.eventIds?.has(story.id));
      // Only a named town, port or site, or an official position, earns a pin. A headline that just names a country
      // ("Gulf markets fall on Iran risks") does not say where anything happened.
      return item?.pt && !item.approx ? [{...story, n:i + 1, item, pt:item.pt}] : [];
    });
  }
  /** Pins in the same place stand side by side. Returns each with its point on the drawing. */
  function spreadPins(project, gap) {
    const placed = [];
    for (const pin of storyPins()) {
      const [x, y] = project(pin.pt);
      let shift = 0;
      for (let hit; (hit = placed.find(p => Math.abs(p.x + p.shift - x - shift) < gap - .5 && Math.abs(p.y - y) < gap));) shift = hit.x + hit.shift + gap - x;   // just clear, no further
      placed.push({...pin, x, y, shift});
    }
    return placed;
  }
  const storyMarkers = new Map();
  function syncStories() {
    const pins = mapReady && compact() ? spreadPins(pt => { const {x, y} = map.project(pt); return [x, y]; }, 30) : [];
    for (const [id, marker] of storyMarkers) if (!pins.some(pin => pin.id === id)) { marker.remove(); storyMarkers.delete(id); }
    for (const pin of pins) {
      let marker = storyMarkers.get(pin.id);
      if (!marker) {
        const tag = document.createElement("a");
        tag.className = "map-story";
        tag.tabIndex = -1;   // the headline beside the map is the same link
        tag.addEventListener("click", event => event.stopPropagation());
        marker = new maplibregl.Marker({element:tag}).setLngLat(pin.pt).addTo(map);
        tag.removeAttribute("role");   // MapLibre calls every marker a button; this one is a link
        storyMarkers.set(pin.id, marker);
      }
      const tag = marker.getElement();
      tag.textContent = pin.n; tag.href = pin.href; tag.dataset.story = pin.id;
      tag.title = `${pin.title} · ${pin.item.where || "approximate location"}`;
      tag.setAttribute("aria-label", `Story ${pin.n}: ${pin.title}`);
      marker.setLngLat(pin.pt).setOffset([pin.shift, 0]);
    }
    // A headline carries its number only when the map shows it.
    const box = $("mapCanvas"), seen = pin => !mapReady || pin.x >= 0 && pin.y >= 0 && pin.x <= box.clientWidth && pin.y <= box.clientHeight;
    const shown = new Set((mapReady ? pins.filter(seen) : storyPins()).map(pin => pin.id));
    if (compact()) document.querySelectorAll("#g60List .g60-dev").forEach(row => row.classList.toggle("has-pin", shown.has(row.dataset.eventId)));
  }
  window.menaNumberStories = syncStories;
  document.addEventListener("mena:today-map", () => { if (compact()) render(); });
  for (const type of ["mouseover", "focusin", "mouseout", "focusout"]) document.addEventListener(type, e => {
    const id = e.target.closest?.("#g60List .g60-dev")?.dataset.eventId;
    if (id) document.querySelectorAll(`#overviewMapMount [data-story="${CSS.escape(id)}"]`).forEach(pin => pin.classList.toggle("is-on", type === "mouseover" || type === "focusin"));
  });
  // Today keeps the critical shading in every view, as its key says; the full map follows its own layer list.
  const riskOn = () => compact() || state.layers.has("risk");
  function visibleWire() {
    // The small Today map shows severity 3 and up, so it carries consequences rather than every headline.
    const eligible = data.wire.filter(i => state.layers.has(i.layer) && inWindow(i) && (!compact() || !i.severity || i.severity >= 3));
    // A story with a numbered pin is not counted again among the other reports.
    if (compact()) { const pinned = new Set(storyPins().map(pin => pin.item)); return eligible.filter(i => !pinned.has(i)); }
    if (state.preset !== "default") return eligible;
    const picked = [], byTheatre = new Map();
    for (const item of eligible.filter(i => i.materialAt && inWindow({time:i.materialAt})).sort((a, b) => b.materialAt - a.materialAt)) {
      const count = byTheatre.get(item.theatre) || 0;
      if (count >= 6) continue;
      byTheatre.set(item.theatre, count + 1);
      picked.push(item);
      if (picked.length === DEVELOPMENT_LIMIT) break;
    }
    return picked;
  }
  const timed = () => [...visibleWire(), ...allItems().filter(i => !i.layer.startsWith("w-") &&
    state.layers.has(i.layer) && (i.live || inWindow(i)))];
  function isHighlight(item) {
    const age = Date.now() - (item.firstMaterialAt ?? item.materialAt);
    return age >= 0 && age <= HIGHLIGHT_WINDOW;
  }
  function highlightCounts() {
    const counts = new Map();
    if (state.preset !== "default") return counts;
    for (const item of timed().filter(isHighlight)) {
      for (const country of item.countries) counts.set(country, (counts.get(country) || 0) + 1);
    }
    return counts;
  }

  function sources() {
    const wire = visibleWire();
    const colorOf = id => LAYERS.find(l => l[0] === id)?.[3];
    return {
      wire:{type:"FeatureCollection", features:wire.map(i => point(i, {color:TAG_COLORS[i.tag], watch:watchHit(i) ? 1 : 0}))},
      maritime:{type:"FeatureCollection", features:state.layers.has("maritime") ? data.maritime.filter(inWindow).map(i => point(i, {color:i.status === "official" ? MARITIME_COLOR : MARITIME_UNOFFICIAL, official:i.status === "official"})) : []},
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
    if (!document.querySelector('link[data-map-library]')) {
      const css = document.createElement("link");
      css.rel = "stylesheet";
      css.href = LIB + "maplibre-gl.css";
      css.dataset.mapLibrary = "";
      document.head.append(css);
    }
    loadingLib = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      const fail = () => {
        clearTimeout(timeout);
        script.remove();
        reject(Error("Map library unavailable"));
      };
      const timeout = setTimeout(fail, 10000);
      script.src = LIB + "maplibre-gl.js";
      script.async = true;
      script.onerror = fail;
      script.onload = () => {
        clearTimeout(timeout);
        if (window.maplibregl) resolve();
        else fail();
      };
      document.head.append(script);
    }).finally(() => { loadingLib = null; });
    return loadingLib;
  }

  const CLUSTER_RADIUS = ["step", ["get", "point_count"], 13, 10, 17, 30, 22, 80, 28];
  let clusterColor;
  function addLayers() {
    const add = (id, src, layer) => { if (!map.getSource(id)) map.addSource(id, src); };
    add("risk", {type:"geojson", data:data.risk || {type:"FeatureCollection", features:[]}});
    // Country names stay above the shading.
    const names = map.getStyle().layers.find(layer => layer.type === "symbol")?.id;
    map.addLayer({id:"risk-fill", type:"fill", source:"risk", paint:{
      "fill-color":["match", ["get", "band"], ...bandColors().flatMap((color,i)=>[i+1,color]), "#808080"],
      "fill-opacity":0.62}}, names);
    map.addLayer({id:"risk-line", type:"line", source:"risk", paint:{"line-color":"#ffffff", "line-opacity":0.18, "line-width":0.6}});
    map.addLayer({id:"risk-top", type:"line", source:"risk", filter:["==", ["get", "band"], 5], paint:{"line-color":bandColors()[4], "line-width":1.8, "line-dasharray":[3, 2], "line-opacity":0.95}});
    map.addLayer({id:"risk-watch", type:"line", source:"risk", filter:["==", ["get", "watch"], 1], paint:{"line-color":"#ffb000", "line-opacity":0.95, "line-width":2.4}});
    map.addLayer({id:"country-new", type:"line", source:"risk", filter:[">", ["coalesce", ["get", "highlights"], 0], 0],
      paint:{"line-color":HIGHLIGHT_COLOR, "line-width":1.6, "line-opacity":0.8}});
    add("cables", {type:"geojson", data:data.cables || {type:"FeatureCollection", features:[]}});
    map.addLayer({id:"cables", type:"line", source:"cables", paint:{"line-color":"#4dd0e1", "line-opacity":0.45, "line-width":1}});
    add("pipelines", {type:"geojson", data:{type:"FeatureCollection", features:D.pipelines.map(([name, note, coords]) => ({
      type:"Feature", properties:{id:"p" + name, title:name, note, layer:"pipelines"}, geometry:{type:"LineString", coordinates:coords}}))}});
    map.addLayer({id:"pipelines", type:"line", source:"pipelines", paint:{"line-color":"#ff7043", "line-width":2.2, "line-dasharray":[2, 1.2], "line-opacity":0.85}});
    for (const [id, rows, color] of [["chokepoints", D.chokepoints, CHOKEPOINT_COLOR], ["energy", D.energy, "#ff9800"], ["bases", D.bases, "#90a4ae"], ["nuclear", D.nuclear, "#c6ff00"]]) {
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
    // Clusters count each tag so the bubble can take the colour of its dominant tag.
    const wireTags = Object.keys(TAG_COLORS).filter(t => t !== "Regulation" && t !== "Diplomacy");
    const clusterProperties = Object.fromEntries(wireTags.map(t => ["n_" + t, ["+", ["case", ["==", ["get", "tag"], t], 1, 0]]]));
    const dominant = clusterColor = wireTags.reduce((expr, t) => [...expr, ["all", ...wireTags.filter(o => o !== t).map(o => [">=", ["get", "n_" + t], ["get", "n_" + o]])], TAG_COLORS[t]], ["case"]).concat([TAG_COLORS.Conflict]);
    add("wire", {type:"geojson", data:{type:"FeatureCollection", features:[]}, cluster:true, clusterRadius:38, clusterMaxZoom:7, clusterProperties});
    map.addLayer({id:"wire-clusters", type:"circle", source:"wire", filter:["has", "point_count"], paint:{
      "circle-color":dominant, "circle-opacity":0.55, "circle-stroke-color":dominant, "circle-stroke-width":1.5,
      "circle-radius":CLUSTER_RADIUS}});
    map.addLayer({id:"wire-count", type:"symbol", source:"wire", filter:["has", "point_count"], layout:{
      "text-field":["get", "point_count_abbreviated"], "text-font":["Open Sans Bold"], "text-size":12, "text-allow-overlap":true},
      paint:{"text-color":"#ffffff", "text-halo-color":"rgba(0,0,0,0.65)", "text-halo-width":1.2}});
    map.addLayer({id:"wire", type:"circle", source:"wire", filter:["!", ["has", "point_count"]], paint:{
      "circle-radius":5, "circle-color":["get", "color"], "circle-stroke-color":"#000", "circle-stroke-width":0.6, "circle-opacity":0.95}});
    map.addLayer({id:"wire-watch", type:"circle", source:"wire", filter:["all", ["!", ["has", "point_count"]], ["==", ["get", "watch"], 1]], paint:{
      "circle-radius":9, "circle-color":"rgba(255,176,0,0.12)", "circle-stroke-color":"#ffb000", "circle-stroke-width":2}});
    add("maritime", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"maritime-halo", type:"circle", source:"maritime", paint:{"circle-radius":13, "circle-color":"rgba(0,229,255,0.12)", "circle-stroke-color":"rgba(0,229,255,0.5)", "circle-stroke-width":1}});
    map.addLayer({id:"maritime", type:"circle", source:"maritime", paint:{"circle-radius":6, "circle-color":["get", "color"], "circle-stroke-color":"#003b44", "circle-stroke-width":1.5}});
    add("highlight", {type:"geojson", data:{type:"FeatureCollection", features:[]}});
    map.addLayer({id:"highlight", type:"circle", source:"highlight", paint:{"circle-radius":13, "circle-color":"rgba(255,255,255,0.12)", "circle-stroke-color":"#ffffff", "circle-stroke-width":2.5}});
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

  const COUNTRY_LAYERS = ["risk-fill", "country-new"];
  const CLICKABLE = ["aircraft", "maritime", "outages", "wire", "quakes", "natural", "fires", "chokepoints", "energy", "bases", "nuclear", "gps", "pipelines", "cables", "country-new", "risk-fill"];
  function bindEvents() {
    for (const id of CLICKABLE) {
      map.on("mouseenter", id, () => { map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; });
    }
    map.on("click", e => {
      const hits = map.queryRenderedFeatures(e.point, {layers:CLICKABLE.filter(id => map.getLayer(id))});
      const cluster = map.queryRenderedFeatures(e.point, {layers:["wire-clusters"]})[0];
      if (cluster && !hits.some(h => !COUNTRY_LAYERS.includes(h.layer.id))) { openCluster(cluster); return; }
      const f = hits.find(h => !COUNTRY_LAYERS.includes(h.layer.id) && h.layer.id !== "gps") || hits[0];
      if (f) {
        const nearby = ["chokepoints", "energy", "bases", "nuclear"].includes(f.layer.id) ? cluster : null;
        showPopup(f, e.lngLat, {nearby});
      }
    });
    map.on("moveend", saveHash);
    // A drag or wheel zoom by the user stops automatic re-fitting when the container resizes.
    for (const ev of ["dragstart", "zoomstart", "rotatestart", "pitchstart"]) map.on(ev, e => { if (e.originalEvent) userMoved = true; });
  }
  // Clusters: zoom in while that still separates the stories, otherwise list the stories in a popup.
  async function openCluster(cluster, {listOnly = false} = {}) {
    const src = map.getSource("wire"), id = cluster.properties.cluster_id;
    if (!listOnly) {
      let z = Infinity;
      try { z = await src.getClusterExpansionZoom(id); } catch {}
      if (!isActive() || map?.getSource("wire") !== src) return;
      if (map.getZoom() < 6 && z <= 7) { map.easeTo({center:cluster.geometry.coordinates, zoom:z + 0.3, duration:durationFor(420)}); return; }
    }
    const total = cluster.properties.point_count;
    let leaves = [];
    try { leaves = await src.getClusterLeaves(id, total, 0); } catch {}
    if (!isActive() || map?.getSource("wire") !== src) return;
    const byId = new Map(data.wire.map(item => [item.id, item]));
    const items = [...new Set(leaves.map(l => byId.get(l.properties.id)).filter(Boolean))].sort((a, b) => b.time - a.time);
    if (!items.length) {
      openPopup(cluster.geometry.coordinates, "<p>Stories changed. Select the cluster again.</p>", "Stories updated");
      return;
    }
    const html = `<div class="mp-tag">${esc(items.length)} wire ${items.length === 1 ? "story" : "stories"} here</div><ul class="mp-leaves" aria-label="Wire stories" tabindex="0">${items.map(i =>
      `<li><button type="button" data-map-item="${esc(i.id)}"><i style="--c:${esc(TAG_COLORS[i.tag] || "#fff")}"></i><span>${esc(i.title)}</span><small>${esc(i.source || "")} · ${esc(ago(i.time))}${i.reports > 1 ? ` · ${i.reports} reports` : ""}</small></button></li>`).join("")}</ul>
      ${total > items.length ? `<div class="mp-meta">Some stories have moved since the last update.</div>` : ""}`;
    // Keep the cluster position and reading order while inspecting its stories.
    function listStories(position = 0, selected = "") {
      const panel = openPopup(cluster.geometry.coordinates, html, `${items.length} wire stories`, {cluster:true});
      const list = panel.getElement().querySelector(".mp-leaves");
      list.scrollTop = position;
      if (selected) list.querySelector(`[data-map-item="${CSS.escape(selected)}"]`)?.focus({preventScroll:true});
      list.addEventListener("click", event => {
        const button = event.target.closest("[data-map-item]");
        if (!button) return;
        event.stopPropagation();
        const item = byId.get(button.dataset.mapItem), top = list.scrollTop;
        const story = showItem(item, map.getCanvas(), false);
        if (!story) return;
        const back = document.createElement("button");
        back.type = "button";
        back.className = "btn sm mp-back";
        back.textContent = "← All stories here";
        back.addEventListener("click", () => listStories(top, item.id));
        story.getElement().querySelector(".maplibregl-popup-content").prepend(back);
        back.focus({preventScroll:true});
      });
    }
    listStories();
  }

  const itemById = id => allItems().find(i => i.id === id);
  // Stories are one click from every pin: the filtered News list for its theatre, and the latest three as links to the same reader.
  const theatreNews = id => {
    const tax = window.MenaTaxonomy;
    if (!id || !tax?.theatre(id)) return "";
    return `<a class="btn sm" href="#wires?theatre=${esc(encodeURIComponent(id))}">All ${esc(tax.short(id, id))} stories</a>`;
  };
  function placeStories(theatre) {
    const rows = data.wire.filter(i => i.theatre === theatre && coverageHref(i)).sort((a, b) => b.time - a.time).slice(0, 3);
    if (!rows.length) return "";
    return `<ul class="mp-leaves mp-stories" aria-label="Latest stories here">${rows.map(i =>
      `<li><a href="${esc(coverageHref(i))}"><i style="--c:${esc(TAG_COLORS[i.tag] || "#fff")}"></i><span>${esc(i.title)}</span><small>${esc(i.source || "")} · ${esc(ago(i.time))}</small></a></li>`).join("")}</ul>`;
  }
  // Keep every source inspectable, including when distinct published events
  // share a marker. Each coverage link points to its own unmodified record.
  const externalMark = '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 16 16"><path d="M3 13L13 3M4 3H13V12" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';
  function reportLinks(item) {
    if (!item.originals) return "";
    const explanation = (label, link) => `<strong>${label}${link.ai === true ? " · AI-assisted" : ""}</strong>
      <span>${esc(link.reason)}</span>`;
    const match = item.match ? `<div class="mp-link mp-match">${explanation("One incident", item.match)}</div>` : "";
    const possible = item.possible.map(({link, report}) => {
      const href = window.MenaBriefings.wireHref(report.url);
      if (!href) return "";
      return `<div class="mp-link mp-possible">${explanation("Possible link · separate story", link)}
        <a href="${esc(href)}">${esc(report.title)}</a></div>`;
    }).join("");
    if (item.originals.length < 2) return match + possible;
    const links = item.originals.map(({report, time}) => {
      const original = safeUrl(window.menaPublisherUrl?.(report.url)) || safeUrl(report.url);
      const publisher = String(report.source || new URL(original).hostname).replace(/\s*\(via Google News\)\s*$/i, "");
      const coverage = window.MenaBriefings.wireHref(report.url);
      return `<div class="mp-report">
        <a href="${esc(original)}" target="_blank" rel="noopener" aria-label="Original at ${esc(publisher)}" title="${esc(report.title)}">${esc(publisher)} ${externalMark}</a>
        ${coverage ? `<a class="btn sm" href="${esc(coverage)}" aria-label="Full coverage of ${esc(report.title)} from ${esc(publisher)}">Coverage</a>` : ""}
        <small>${esc(timeFmt.format(time))} Dubai</small>
        ${item.match ? `<span class="mp-wording">${esc(report.title)}</span>` : ""}</div>`;
    }).join("");
    return `${match}<details class="mp-meta mp-reports"><summary>Compare ${item.originals.length} reports</summary>${links}</details>${possible}`;
  }
  function popupHtml(f) {
    const p = f.properties, layer = f.layer.id;
    if (COUNTRY_LAYERS.includes(layer)) {
      const dims = Object.entries(MenaCountryRisk.names);
      const bars = dims.filter(([k]) => Number.isFinite(Number(p[k]))).map(([k, label]) =>
        `<div class="mp-dim"><span>${label}</span><i style="--w:${Math.max(0, Math.min(10, Number(p[k]))) * 10}%;--c:${riskColor(Number(p[k]))}"></i><b>${esc(p[k])}</b></div>`).join("");
      const n = countryWire(p.id);
      return `<b>${esc(p.name)}</b><div class="mp-score">Risk score <strong>${Number(p.score).toFixed(1)}</strong>/10 · ${MenaCountryRisk.label(p.score)} · ${esc(p.trend || "")}</div><div class="mp-meta">${esc(riskDate())} · Automated, no human review</div>
        ${bars ? `<div class="mp-dims" aria-label="Score by dimension, 1 minimal to 10 critical">${bars}</div>` : ""}
        <p>${esc(p.note)}</p>
        <div class="mp-meta">${n} related ${n === 1 ? "story" : "stories"}</div>
        <div class="mp-acts"><button class="btn sm" type="button" data-map-zoom-country="${esc(p.geoName || p.name)}">Zoom to country</button>
        <a class="btn sm" href="#wires?country=${esc(p.id)}">Country news</a><a class="btn sm" href="#scorecards/${esc(p.id)}">Country profile</a></div>`;
    }
    if (layer === "gps") {
      return `<div class="mp-tag" style="--c:${p.level === "high" ? "#ff1744" : "#ffd600"}">GPS interference · ${p.level === "high" ? "high" : "medium"}</div>
        <b>${esc(p.bad)} aircraft with degraded GPS accuracy in ${esc(p.total)} position reports (${esc(p.ratio)}%)</b>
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
      return `<div class="mp-tag" style="--c:#7c4dff">Internet outage · ${esc(item.source)}</div><b>${esc(item.title)}</b>
        <div class="mp-meta">Started ${esc(timeFmt.format(item.time))} Dubai · ${esc(item.where)}</div>
        ${item.note ? `<p>${esc(item.note)}</p>` : ""}${item.asns?.length ? `<div class="mp-meta">Networks: ${esc(item.asns.join(", "))}</div>` : ""}
        <div class="mp-acts"><a class="btn sm pri" href="${esc(safeUrl(item.url) || "https://radar.cloudflare.com/outage-center")}" target="_blank" rel="noopener">Details ↗</a></div>`;
    }
    if (item?.live) {
      return `<div class="mp-tag" style="--c:${esc(p.color)}">${esc(item.tag)} aircraft · live</div><b>${esc(item.title)}</b>
        <div class="mp-meta">${esc(item.where)}${item.reg ? " · " + esc(item.reg) : ""}${item.type ? " · " + esc(item.type) : ""}</div>
        <div class="mp-meta">Position ${esc(ago(item.time))} · ADS-B via adsb.lol${WORKER ? "" : ", fetched through a public relay (unverified copy)"}. Many military aircraft do not broadcast, so this is a partial picture.</div>
        <div class="mp-acts"><a class="btn sm pri" href="${esc(item.url)}" target="_blank" rel="noopener">Track on adsb.lol ↗</a></div>`;
    }
    if (item) {
      const url = safeUrl(item.url), coverage = coverageHref(item);
      return `<div class="mp-tag" style="--c:${esc(p.color)}">${esc(window.MenaTopicLabel?.(item.tag) || item.tag)}</div>
        <b>${esc(item.title)}</b>
        <div class="mp-meta">${esc(String(item.source || "").replace(/\s*\(via Google News\)\s*$/i, ""))} · ${esc(timeFmt.format(item.publishedAt || item.time))} Dubai</div>
        <div class="mp-meta">${item.approx || /^Theatre: /.test(item.where || "") ? "Approximate position" : /^Position given by /.test(item.where || "") ? esc(item.where) : "Located from: " + esc(item.where)}${item.reports > 1 ? ` · ${item.reports} grouped reports` : ""}</div>
        <div class="mp-acts">${coverage ? `<a class="btn sm pri" href="${esc(coverage)}">Full coverage</a>` : ""}
        ${url ? `<a class="btn sm${coverage ? "" : " pri"}" href="${esc(url)}" target="_blank" rel="noopener">Open source ${externalMark}</a>` : ""}
        ${theatreNews(item.theatre)}</div>${reportLinks(item)}`;
    }
    const kind = {chokepoints:"Chokepoint", energy:"Energy terminal", bases:"Military base", nuclear:"Nuclear site", pipelines:"Pipeline", cables:"Undersea cable"}[layer] || "";
    return `<div class="mp-tag">${esc(kind)}</div><b>${esc(p.title || p.name)}</b>${p.note ? `<p>${esc(p.note)}</p>` : ""}
      ${p.link ? placeStories(p.link) : ""}
      ${p.link ? `<div class="mp-acts"><a class="btn sm" href="#theatres/${esc(p.link)}">Open theatre context</a>${theatreNews(p.link)}</div>` : ""}
      <div class="mp-meta">${layer === "cables" ? "Source: TeleGeography Submarine Cable Map (CC BY-NC-SA)" : "Approximate location from public sources"}</div>`;
  }
  // Colour of a 1..10 dimension score on the same ramp as the map.
  const riskColor = v => bandColors()[MenaCountryRisk.band(v)-1] || "#808080";
  const countryWire = id => data.wire.filter(item => inWindow(item) && item.countries.includes(id)).length;
  const countryFeature = name => data.risk?.features.find(x => x.properties.geoName === name || x.properties.name === name);
  const geoBounds = name => {
    const c = data.geo?.find(x => x.n === name);
    if (!c) return null;
    let w = 180, s2 = 90, e = -180, n = -90;
    for (const poly of c.p) for (const ring of poly) for (const [x, y] of ring) { w = Math.min(w, x); e = Math.max(e, x); s2 = Math.min(s2, y); n = Math.max(n, y); }
    return w <= e ? [[w, s2], [e, n]] : null;
  };
  // Popups open with keyboard focus when they come from the list, search or a keyboard; the opener gets focus back on close.
  function openPopup(lngLat, html, label, {focus = false, opener = null, cluster = false} = {}) {
    if (popup) { popupSuppressReturn = true; popup.remove(); popupSuppressReturn = false; }
    popupOpener = opener || (focus ? document.activeElement : null);
    const p = popup = new maplibregl.Popup({maxWidth:"320px", className:"mp-popup" + (cluster ? " mp-cluster" : ""), focusAfterOpen:focus}).setLngLat(lngLat).setHTML(html).addTo(map);
    const el = p.getElement();
    // The TV player sits over the corner of Today's map: slide the map so the pop-up is clear of it.
    const player = compact() && !$("mapTv").hidden && wideToday() ? $("mapTv").getBoundingClientRect() : null, at = el?.getBoundingClientRect();
    if (player && at && at.right > player.left && at.bottom > player.top) map.panBy([at.right - player.left + 12, 0], {duration:durationFor(300)});
    el?.setAttribute("role", "dialog");
    el?.setAttribute("aria-label", label || "Map details");
    if (cluster) {
      popupOpener = map.getCanvas();
      el.querySelector(".mp-leaves").focus({preventScroll:true});
    }
    p.on("close", () => {
      if (popup !== p) return;
      popup = null;
      const back = popupOpener; popupOpener = null;
      if (popupSuppressReturn || !back) return;
      const target = back.dataset?.mapItem ? document.querySelector(`[data-map-item="${CSS.escape(back.dataset.mapItem)}"]`) || back : back;
      if (target?.isConnected) target.focus({preventScroll:true});
    });
    return p;
  }
  function showPopup(f, at, opts = {}) {
    const item = itemById(f.properties.id);
    const label = COUNTRY_LAYERS.includes(f.layer.id) ? f.properties.name : f.properties.title || f.properties.name || item?.title;
    const shown = openPopup(f.geometry.type === "Point" ? f.geometry.coordinates : at, popupHtml(f), label, opts);
    if (opts.nearby) {
      // A static pin can cover a numbered dot. Use the exact cluster hit
      // here, independent of the three latest stories for the wider theatre.
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn sm pri mp-back";
      button.textContent = `View ${opts.nearby.properties.point_count} nearby stories`;
      button.addEventListener("click", () => openCluster(opts.nearby, {listOnly:true}));
      shown.getElement().classList.add("mp-cluster");
      shown.getElement().querySelector("b").after(button);
    }
    const reports = shown.getElement().querySelector(".mp-reports");
    // The compact and cluster layouts provide a bounded, scrollable panel.
    if (item?.match || item?.possible?.length) shown.getElement().classList.add("mp-cluster");
    else reports?.addEventListener("toggle", () => shown.getElement().classList.toggle("mp-cluster", reports.open));
    if (item) shown.getElement().addEventListener("click", event => {
      if (!fullMapActive() || !event.target.closest('a[href^="#event/"]') ||
          event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
      writeHash();
      returnToItem = {id:item.id, key:history.state?.menaRoute?.key, scroll:view.querySelector(".map-feed").scrollTop};
    });
    return shown;
  }
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && popup && !e.defaultPrevented) { e.preventDefault(); popup.remove(); }
  });

  // Label only visible crossings. Reserve space around other crossing points and labels.
  // On a wide screen each strait on Today carries its ship count against its usual level.
  const shipShare=name=>compact()&&wideToday()?window.menaShipShares?.[name]:null;
  function crossingLabels(project,width,height,size,clusters=[]){
    const points=D.chokepoints.map(([name,lon,lat,,theatre])=>{
      const [x,y]=project([lon,lat]);
      return {name,lon,lat,theatre,x,y};
    }).filter(p=>p.x>=0&&p.x<=width&&p.y>=0&&p.y<=height);
    const placed=[];
    // The open TV player, in the units of this drawing (the drawn map scales to its frame; the live one does not).
    const tv=compact()&&$("mapTv"),frame=$("overviewMapMount").getBoundingClientRect(),r=tv&&!tv.hidden&&wideToday()?tv.getBoundingClientRect():null;
    const k=r?Math.min(frame.width/width,frame.height/height)||1:1,ox=r?(frame.width-width*k)/2:0,oy=r?(frame.height-height*k)/2:0;
    const player=r?{left:(r.left-frame.left-ox)/k,top:(r.top-frame.top-oy)/k}:null;
    for(const point of points){
      const {name,x,y}=point;
      const ships=shipShare(name);
      const w=size*(Math.max(name.length,ships?ships.text.length:0)*.54+1.3),h=size*(ships?3.15:1.8);
      const options=[];
      for(const top of [y+size,y-size-h]){
        if(top<3||top+h>height-(compact()&&wideToday()?52:3))continue;   // the map key has the bottom edge there
        for(const anchor of [.5,.12,.88]){
          const left=Math.max(4,Math.min(width-w-4,x-w*anchor));
          if(placed.some(r=>left<r.left+r.w+4&&left+w+4>r.left&&top<r.top+r.h+4&&top+h+4>r.top))continue;
          if(points.some(p=>p.x>left-6&&p.x<left+w+6&&p.y>top-6&&p.y<top+h+6))continue;
          if(player&&left+w>player.left-4&&top+h>player.top-4)continue;
          if(compact()&&wideToday()&&left<136&&top<60)continue;   // nor under the Map options button
          const hits=clusters.filter(c=>c.x>left-c.radius&&c.x<left+w+c.radius&&c.y>top-c.radius&&c.y<top+h+c.radius).length;
          options.push({...point,ships,left,top,w,h,hits});
        }
      }
      const best=options.sort((a,b)=>a.hits-b.hits)[0];
      if(best)placed.push(best);
    }
    return placed;
  }
  const crossingMarkers=new Map();
  function syncCrossings(){
    const canvas=$("mapCanvas");
    const active=mapReady&&state.layers.has("chokepoints");
    const clusters=active&&map.getLayer("wire-clusters") ?
      map.queryRenderedFeatures({layers:["wire-clusters"]}).map(f=>{
        const {x,y}=map.project(f.geometry.coordinates);
        const n=f.properties.point_count;
        return {x,y,radius:n>=80?28:n>=30?22:n>=10?17:13};
      }):[];
    if(active&&compact())clusters.push(...spreadPins(pt=>{const {x,y}=map.project(pt);return [x,y]},30).map(p=>({x:p.x+p.shift,y:p.y,radius:16})));
    const labels=active ?
      crossingLabels(pt=>{const {x,y}=map.project(pt);return [x,y]},canvas.clientWidth,canvas.clientHeight,12,clusters):[];
    for(const [name,marker] of crossingMarkers){
      if(!labels.some(item=>item.name===name)){
        marker.remove();
        crossingMarkers.delete(name);
      }
    }
    for(const {name,lon,lat,theatre,ships,x,y,left,top,w,h} of labels){
      let marker=crossingMarkers.get(name);
      if(!marker){
        const tag=document.createElement("a");
        tag.className="map-crossing";
        tag.href="#theatres/"+theatre;
        tag.addEventListener("click",event=>event.stopPropagation());
        marker=new maplibregl.Marker({element:tag}).setLngLat([lon,lat]).addTo(map);
        crossingMarkers.set(name,marker);
      }
      const tag=marker.getElement(),text=name+(ships?"|"+ships.text:"");
      if(tag.dataset.text!==text){
        tag.dataset.text=text;tag.textContent=name;
        if(ships)tag.append(" ",Object.assign(document.createElement("small"),{textContent:ships.text,className:ships.low?"is-low":""}));
        tag.setAttribute("aria-label",name+(ships?" "+ships.text+", "+ships.basis+", ":" ")+"context");
        tag.title=ships?ships.text+" · "+ships.basis:"";
      }
      tag.classList.toggle("above",top<y);
      tag.style.setProperty("--pin",x-left-w/2+"px");
      const offset=[left+w/2-x,top+h/2-y];
      if(tag.dataset.offset!==offset.join()){
        tag.dataset.offset=offset.join();
        marker.setOffset(offset);
      }
    }
  }

  function fallbackViewport() {
    const width = 760, height = compact() && wideToday() ? 570 : 410;
    const focus = state.view || (compact() ? compactView() : HOME);
    const scale = 7.65 * Math.pow(2,focus.zoom - HOME.zoom);
    const project = ([lon,lat]) => [width/2+(lon-focus.center[0])*scale,height/2-(lat-focus.center[1])*scale];
    const inside = ([x,y]) => x >= 0 && y >= 0 && x <= width && y <= height;
    return {width, height, project, inside};
  }
  let outlines = {frame:"", geo:null, paths:new Map()};
  function fallbackMap() {
    const fallback = $("mapFallback");
    if (mapReady) { fallback.hidden = true; return; }
    fallback.hidden = false;
    if (!data.geo) {
      fallback.innerHTML = `<p class="empty">${checked ? "Regional map geometry is unavailable." : "Loading regional map…"}</p>`;
      return;
    }
    const {width, height, project, inside} = fallbackViewport();
    const points = (ring) => ring.map(pt=>project(pt).map(n=>n.toFixed(1)).join(",")).join("L");
    // The outlines are the slow part and change only with the frame, while the map redraws whenever news or scores arrive.
    const frame = [width, height, ...project([0, 0]), ...project([1, 1])].join();
    if (outlines.frame !== frame || outlines.geo !== data.geo) outlines = {frame, geo:data.geo, paths:new Map()};
    // On Today the preview map is for the eye: its pins stay out of the tab order (Expand opens the full map and its
    // list of mapped reports), and countries outside the region are not read out.
    const skip = compact() ? ' tabindex="-1"' : "";
    const countries = data.geo.map(country=>{
      const score = data.scores?.[country.n];
      const risk = score && riskOn() ? score.band-1 : -1;
      if (!outlines.paths.has(country)) outlines.paths.set(country, {
        path:country.p.flatMap(poly=>poly.filter(ring=>ring.length>2).map(ring=>"M"+points(ring)+"Z")).join(""),
        seen:country.p.some(poly=>poly.some(ring=>ring.some(pt=>inside(project(pt)))))});
      const {path, seen} = outlines.paths.get(country);
      const watched = score && watch.countries.has(score.id);
      const shape = `<path d="${path}" class="fallback-land${risk >= 0 ? " risk-"+risk : ""}${shownHighlights.has(score?.id) ? " country-new" : ""}${watched ? " watched" : ""}" fill-rule="evenodd"><title>${esc(country.n)}${risk>=0 ? " · risk "+score.score.toFixed(1)+"/10 · "+MenaCountryRisk.label(score.score) : ""}${watched ? " · on your watchlist" : ""}</title></path>`;
      return score && (seen || !compact()) ? `<a href="#country/${esc(score.id)}"${skip} aria-label="${esc(country.n)} risk profile">${shape}</a>` : `<g aria-hidden="true">${shape}</g>`;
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
    // Keep the offline overview legible without a tile provider. Use interior
    // label points and reserve room for the live markers and coastal labels.
    const mapped = timed().filter(item=>inside(project(item.pt))).sort((a,b)=>b.time-a.time);
    // A finger needs room, so on a phone reports closer than 24 pixels share one counted circle, as on the interactive map.
    const px = 1 / (Math.min(fallback.clientWidth/width, fallback.clientHeight/height) || 1);
    const spots = [];
    if (phone()) for (const item of mapped) {
      const at = project(item.pt), spot = spots.find(s=>Math.hypot(s.at[0]-at[0], s.at[1]-at[1]) < 24*px);
      if (spot) spot.n++; else spots.push({item, at, n:1});
    }
    const pins = compact() ? spreadPins(project, 28*px).filter(pin=>inside([pin.x, pin.y])) : [];
    const groups = spots.filter(spot=>spot.n>1);
    const recent = phone() ? spots.filter(spot=>spot.n===1).map(spot=>spot.item) : mapped.slice(0,45);
    const size=compact()||fallback.clientWidth<600 ? 21 : 15;
    const crossings=state.layers.has("chokepoints")?crossingLabels(project,width,height,size,[...groups.map(({at:[x,y]})=>({x,y,radius:12*px})),...pins.map(p=>({x:p.x+p.shift,y:p.y,radius:14*px}))]):[];
    // A circle a strait label still covers moves just clear of it, when there is room.
    for (const spot of groups) {
      const r = 12*px, [x, y] = spot.at;
      const under = ([a, b]) => crossings.some(c=>a>c.left-r && a<c.left+c.w+r && b>c.top-r && b<c.top+c.h+r);
      if (!under(spot.at)) continue;
      const free = crossings.flatMap(c=>[[x, c.top-r-2], [x, c.top+c.h+r+2], [c.left-r-2, y], [c.left+c.w+r+2, y]])
        .filter(at=>at[0]>r && at[0]<width-r && at[1]>r && at[1]<height-r && !under(at) &&
          spots.every(other=>other===spot || Math.hypot(other.at[0]-at[0], other.at[1]-at[1])>=2*r))
        .sort((a,b)=>Math.hypot(a[0]-x, a[1]-y)-Math.hypot(b[0]-x, b[1]-y))[0];
      if (free && Math.hypot(free[0]-x, free[1]-y) < 4*r) spot.at = free;
    }
    const markers = [...recent.map(item=>[...project(item.pt), 0]), ...groups.map(spot=>[...spot.at, 8*px]), ...pins.map(pin=>[pin.x + pin.shift, pin.y, 10*px])];
    const names = [["Egypt",28,26],["Saudi Arabia",44,23],["Iran",54,32],["Iraq",43,33],
      ["Türkiye",35,39],["Oman",56,20],["Yemen",47,15],["Sudan",29,16],["Libya",17,27]];
    const labels = compact() ? names.map(([name,lon,lat])=>{
      const [x,y]=project([lon,lat]);
      const margin=name.length*5;
      const yLabel=[y,y+18,y-18].find(baseline=>baseline>14 && baseline<height-14 &&
        !crossings.some(r=>x+margin>r.left&&x-margin<r.left+r.w&&baseline>r.top&&baseline-18<r.top+r.h)&&
        !markers.some(([mx,my,pad])=>Math.abs(mx-x)<margin+5+pad && Math.abs(my-baseline+6)<13+pad));
      return x>margin && x<width-margin && yLabel
        ? `<text x="${x}" y="${yLabel}" text-anchor="middle">${name}</text>` : "";
    }).join("") : "";
    // A finger cannot tell a strait's point from a counted circle over it, so there the circle wins. The strait's name stays a link.
    const giveWay=(x,y)=>groups.some(({at:[a,b]})=>Math.hypot(a-x,b-y)<12*px+5)?' pointer-events="none"':"";
    const corridors=crossings.map(({name,theatre,ships,x,y,left,top,w,h})=>
      `<a href="#theatres/${esc(theatre)}" aria-label="${esc(name+(ships?" "+ships.text+", "+ships.basis+", ":" ")+"context")}" class="crossing-tag">
        <g${giveWay(x,y)}><path d="M${x} ${y}V${top>y?top:top+h}"/><circle cx="${x}" cy="${y}" r="5"/></g>
        <rect x="${left}" y="${top}" width="${w}" height="${h}" rx="4"/>
        <text x="${left+w/2}" y="${top+h*(ships?.3:.5)}" text-anchor="middle" dominant-baseline="central" style="font-size:${size}px">${esc(name)}</text>${ships?` <text class="${ships.low?"is-low":""}" x="${left+w/2}" y="${top+h*.72}" text-anchor="middle" dominant-baseline="central" style="font-size:${size}px">${esc(ships.text)}</text>`:""}</a>`
    ).join("");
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
    const marks = recent.reverse().map(item=>{
      const [x,y] = project(item.pt);
      const coverage = coverageHref(item), url = coverage || safeUrl(item.url);
      const color = TAG_COLORS[item.tag] || LAYERS.find(layer=>layer[0]===item.layer)?.[3] || "#4fc3cf";
      const until = arrivals.get(item.id);
      const ring = until ? `<circle aria-hidden="true" class="arrival-ring" style="animation-delay:${until-Date.now()-6000}ms" cx="${x}" cy="${y}" r="7"/>` : "";
      const reach = phone() ? `<circle class="map-reach" cx="${x}" cy="${y}" style="r:${12*px}px;stroke:none;fill:transparent"/>` : "";
      const marker = `${ring}${reach}<circle cx="${x}" cy="${y}" r="${phone() ? 4*px : item.event?5:2.8}" fill="${compact() && item.layer.startsWith("w-") ? "#8fa3b0" : color}"><title>${esc(item.title)} · ${esc(item.where || "approximate location")}</title></circle>`;
      return url ? `<a href="${esc(url)}"${skip}${coverage?"":' target="_blank" rel="noopener"'} aria-label="${esc(item.title)}">${marker}</a>` : marker;
    }).join("");
    const counts = groups.map(({item, at:[x,y], n})=>`<g class="fallback-group" data-map-group="${item.pt.join()}">
        <circle cx="${x}" cy="${y}" r="${12*px}"/><text x="${x}" y="${y}" text-anchor="middle" dominant-baseline="central" style="font-size:${11*px}px">${n}</text></g>`).join("");
    const stories = pins.map(({id, n, href, title, x, y, shift})=>`<a href="${esc(href)}" class="fallback-story" data-story="${esc(id)}"${skip} aria-label="Story ${n}: ${esc(title)}">
        <circle cx="${x+shift}" cy="${y}" r="${12*px}"/><text x="${x+shift}" y="${y}" text-anchor="middle" dominant-baseline="central" style="font-size:${13*px}px">${n}</text></a>`).join("");
    const note = !phone() ? "Approximate locations" : initializingMap ? "Loading the map…" :
      mapUnavailable ? "The map could not be loaded. Tap to try again." : groups.length ? "Tap a number to zoom in" : "Approximate locations";
    // A refresh redraws the map: a keyboard reader on one of its links stays there.
    const focused = fallback.contains(document.activeElement) && document.activeElement.getAttribute("href");
    fallback.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Clickable map of MENA risk and recent reports" preserveAspectRatio="xMidYMid meet"><g class="fallback-grid">${grid.join("")}</g>${countries}<g class="fallback-labels" aria-hidden="true">${labels}</g>${gps}${lineLayers}${staticMarkers}${fires}<g${compact() ? ' aria-hidden="true"' : ""}>${counts}${marks}</g>${corridors}${stories}</svg><p class="fallback-map-note"${/^Tap a number/.test(note) ? ' aria-hidden="true"' : ""}>${note}</p>`;
    if (focused) fallback.querySelector(`a[href="${CSS.escape(focused)}"]`)?.focus({preventScroll:true});
    $("mapHome").hidden = false;
  }

  // The marker wrapper belongs to MapLibre. Animate only its child so panning
  // still works. Repeated renders during a single refresh share one deadline.
  const arrivals = new Map(), rings = new Map();
  let ringTimer;
  function renderArrivals() {
    clearTimeout(ringTimer);
    const now = Date.now();
    const visible = new Map(visibleWire().map(i => [i.id, i]));
    for (const [id, until] of arrivals) {
      if (until <= now || !visible.has(id)) arrivals.delete(id);
    }
    for (const [id, marker] of rings) {
      if (!arrivals.has(id) || !mapReady) {
        marker.remove();
        rings.delete(id);
      }
    }
    if (!arrivals.size) return;
    ringTimer = setTimeout(render, Math.max(1, Math.min(...arrivals.values()) - now));
    if (!mapReady) return;
    for (const [id, until] of arrivals) {
      if (rings.has(id)) continue;
      const el = document.createElement("div");
      el.className = "arrival-marker";
      el.setAttribute("aria-hidden", "true");
      el.innerHTML = '<span class="arrival-ring"></span>';
      el.firstChild.style.animationDelay = (until - now - 6000) + "ms";
      rings.set(id, new maplibregl.Marker({element:el}).setLngLat(visible.get(id).pt).addTo(map));
    }
  }

  function render() {
    slider.max = WINDOWS[state.window];
    if (replayHours && (compact() || replayHours > +slider.max)) return seek(0);
    renderArrivals();
    shownHighlights = highlightCounts();
    renderControls();
    if (!compact()) renderList();
    if (!mapReady) fallbackMap();
    syncStories();
    syncCrossings();
    if (!map || !map.getSource("wire")) { if (mapUnavailable) focusStory(); return; }
    const s = sources();
    for (const [id, fc] of Object.entries(s)) map.getSource(id)?.setData(fc);
    if (data.risk) map.getSource("risk")?.setData({...data.risk, features:data.risk.features.map(feature => ({
      ...feature, properties:{...feature.properties, highlights:shownHighlights.get(feature.properties.id) || 0},
    }))});
    if (data.cables) map.getSource("cables")?.setData(data.cables);
    const vis = (ids, on) => ids.forEach(id => map.getLayer(id) && map.setLayoutProperty(id, "visibility", on ? "visible" : "none"));
    vis(["risk-fill", "risk-line"], riskOn());
    for (const id of ["chokepoints", "energy", "bases", "nuclear", "pipelines", "cables"]) vis([id], state.layers.has(id));
    tone();
    focusStory();
  }
  /* Today's map says one thing: the day's stories, over plain land with only critical country risk shaded. Other reports step
     back to small grey circles. The full map keeps every colour. */
  function tone() {
    if (!map?.getLayer("risk-top")) return;
    const quiet = compact(), paint = (id, name, value) => map.setPaintProperty(id, name, value);
    const dark = isDark();
    if (tone.quiet !== quiet || tone.map !== map || tone.style !== map.getLayer("risk-top")) {
      paint("risk-fill", "fill-opacity", quiet ? ["match", ["get", "band"], 5, 0.38, 0] : 0.62);
      paint("wire-clusters", "circle-color", quiet ? "#8fa3b0" : clusterColor);
      paint("wire-clusters", "circle-stroke-color", quiet ? "#8fa3b0" : clusterColor);
      paint("wire-clusters", "circle-opacity", quiet ? 0.25 : 0.55);
      paint("wire-clusters", "circle-stroke-width", quiet ? 1 : 1.5);
      paint("wire-clusters", "circle-radius", quiet ? ["step", ["get", "point_count"], 11, 10, 13, 30, 16] : CLUSTER_RADIUS);
      paint("wire", "circle-color", quiet ? "#8fa3b0" : ["get", "color"]);
      paint("wire", "circle-radius", quiet ? 4 : 5);
      paint("wire-count", "text-color", quiet && !dark ? "#12242e" : "#ffffff");
      paint("wire-count", "text-halo-color", quiet && !dark ? "rgba(255,255,255,0.8)" : "rgba(0,0,0,0.65)");
      Object.assign(tone, {quiet, map, style:map.getLayer("risk-top")});
    }
    map.setLayoutProperty("risk-top", "visibility", quiet ? "visible" : "none");
  }
  // A map opened from a story (?event=<id>) keeps the view the link set and opens that story's pin once the wire has loaded.
  function focusStory() {
    if (!state.focusEvent || !fullMapActive() || !data.loaded.wire) return;
    const item = data.wire.find(i => i.eventIds?.has(state.focusEvent));
    if (!item) return;
    state.focusEvent = null;
    if (mapReady) showItem(item, null, false);
    else $("mapList").querySelector(`[data-map-item="${CSS.escape(item.id)}"]`)?.focus();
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
  // The layer list is built once per set of available layers and then updated in place, so keyboard focus survives toggles.
  let controlsSig = "";
  const LOADED_KEY = id => id.startsWith("w-") ? "wire" : id.startsWith("aircraft-") ? "air" : id;
  const ageShort = ms => { const m = Math.max(0, Math.round(ms / 6e4)); return m < 60 ? m + "m" : m < 2880 ? Math.round(m / 60) + "h" : Math.round(m / 1440) + "d"; };
  const shortDate = str => { const t = Date.parse(str); return Number.isFinite(t) ? new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", timeZone:"Asia/Dubai"}).format(t) : String(str || "").replace(/\s+\d{4}$/, ""); };
  const EVENT_LAYERS = new Set([...WIRE, "maritime", "quakes", "natural", "aircraft-mil", "aircraft-emg", "outages"]);
  function buildControls() {
    const ids = LAYERS.filter(l => available(l[0])).map(l => l[0]);
    const sig = ids.join(",");
    if (sig === controlsSig && $("mapLayers").firstElementChild) return;
    controlsSig = sig;
    const groups = [...new Set(LAYERS.map(l => l[1]))];
    $("mapLayers").innerHTML = `<div class="ml-actions">
      <span id="mapSelection" role="status"></span>
      <button class="btn sm" type="button" id="mapLayerReset">Reset layers</button>
      <button class="btn sm" type="button" id="mapLayerClose">Done</button>
    </div>` + groups.map(g => {
      const rows = LAYERS.filter(l => l[1] === g && available(l[0]));
      return rows.length ? `<fieldset><legend>${esc(g)}</legend>${rows.map(([id,, label, color]) =>
        `<label class="ml-row"><input type="checkbox" data-map-layer="${id}">
        <i style="--c:${color}"></i><span class="ml-text"><span>${esc(label)}${LAYER_INFO[id] || id.startsWith("w-") ? `<span class="ml-i" role="button" tabindex="0" title="${esc(LAYER_INFO[id] || "Grouped wire stories tagged " + label)}" data-tip="${esc(LAYER_INFO[id] || "Grouped wire stories tagged " + label + ", placed from place names in the headline.")}" aria-label="${esc(LAYER_INFO[id] || "Grouped wire stories tagged " + label)}">i</span>` : ""}</span><em class="ml-age" data-ml-age="${id}"></em></span><small data-ml-count="${id}">0</small></label>`).join("")}</fieldset>` : "";
    }).join("") +
      `${riskLegend()}
       <div class="ml-legend ml-gps"><span>GPS interference (share of aircraft with degraded accuracy)</span><i style="--c:#ffea00"></i><small>2–10%</small><i style="--c:#ff1744"></i><small>over 10%</small></div>
       <p class="ml-note" id="mapNote"></p>`;
  }
  const setText = (el, t) => { if (el && el.textContent !== t) el.textContent = t; };
  /* Layer captions show only "loading…" and "unavailable"; ages, delays and assessment dates are not shown. */
  function riskDate() {
    return window.MenaProv?.assessment("scores",data.scoresAsOf) || "Assessment date unavailable";
  }
  function layerStatus(id, n, week) {
    const key = LOADED_KEY(id), loaded = Date.parse(data.loaded[key]);
    const fresh = Number.isFinite(loaded);
    if (id === "risk") {
      return {text:data.scores ? riskDate() : data.errors.risk ? "unavailable" : "loading…",
        warn:!!data.errors.risk || ["dated","unknown"].includes(window.MenaProv?.stale("scores",data.scoresAsOf))};
    }
    if (data.errors[key] && !pending.has(key)) return fresh ? {text:"", warn:false} : {text:"unavailable", warn:true};
    if (key === "air" && !pending.has(key)) {
      const k = data.airKinds?.[id === "aircraft-emg" ? "emg" : "mil"];
      if (k && !k.ok) return {text:"unavailable", warn:true};
    }
    if (!EVENT_LAYERS.has(id) && id !== "gps") return {text:"", warn:false};
    if (!fresh) return {text:pending.has(key) || !checked ? "loading…" : "", warn:false};
    return {text:"", warn:false};
  }
  function renderControls() {
    $("mapTimeline").href = "#situation/all/" + state.window;
    buildControls();
    const c = counts();
    const week = {};
    for (const i of [...data.wire, ...data.maritime]) if (Date.now() - i.time <= DAY7) week[i.layer] = (week[i.layer] || 0) + 1;
    for (const box of $("mapLayers").querySelectorAll("[data-map-layer]")) {
      const id = box.dataset.mapLayer;
      if (box.checked !== state.layers.has(id)) box.checked = state.layers.has(id);
      setText($("mapLayers").querySelector(`[data-ml-count="${id}"]`), String(c[id] ?? 0));
      const st = layerStatus(id, c[id] || 0, week[id] || 0), age = $("mapLayers").querySelector(`[data-ml-age="${id}"]`);
      setText(age, st.text);
      age?.classList.toggle("ml-warn", !!st.warn);
    }
    setText($("mapNote"), `Ship incidents sit at the position UKMTO gives, where there is one. Positions of other stories come from place names in the headline; theatre-only stories are placed approximately. Static sites are approximate. Live air layers use public ADS-B data, refreshed every 5 minutes while the map is open. Earthquakes and natural events show the last 7 days whatever the time window.${data.gpsCoverage ? ` GPS layer: ${data.gpsAircraft} aircraft observations, ${data.gpsCoverage}.` : ""}`);
    const ws = $("mapWindowSel"), ps = $("mapPresetSel");
    if (ws && ws.value !== state.window) ws.value = state.window;
    view.querySelectorAll("#mapRange [data-range]").forEach(b => { const on = b.dataset.range === state.window; b.setAttribute("aria-pressed", String(on)); b.classList.toggle("on", on); });
    if (ps && ps.value !== (state.preset || "custom")) ps.value = state.preset || "custom";
    $("mapInView")?.setAttribute("aria-pressed", String(state.inView));
    const activeCount = [...state.layers].filter(available).length;
    setText($("mapLayerCount"), String(activeCount));
    setText($("mapSelection"), (PRESET_LABELS[state.preset] || "Custom") + " · " + activeCount + " selected");
    updateStatus();
    renderHighlightLinks();
    renderLegend();
    updateOpenHref();
  }
  function updateStatus() {
    const status = state.preset === "risk" ? "Country risk" + (layerStatus("risk").text ? " · " + layerStatus("risk").text : "") : eventStatus(visibleItems().length);
    setText($("mapStatus"), status);
    $("mapRetry").hidden = !mapUnavailable;
    $("mapRetry").disabled = !!initializingMap;
  }
  function renderHighlightLinks() {
    const box = $("mapHighlights");
    const links = [...shownHighlights].sort((a, b) => b[1] - a[1] || countryNames[a[0]].localeCompare(countryNames[b[0]]));
    const html = links.length ? `<span>New in the last 6 hours</span>${links.map(([id, count]) =>
      `<a href="#country/${id}">${esc(countryNames[id])} <span>${count}</span></a>`).join("")}` : "";
    if (box.innerHTML !== html) box.innerHTML = html;
    box.hidden = !html;
  }
  function updateOpenHref() {
    if (!compact()) return;
    $("watchOpenMap").href = mapHash();
    if ($("glanceMap")) $("glanceMap").href = mapHash();
  }
  // Items inside the current map view, used by the "In view" toggle and the landing map's status.
  const inViewOnly = () => state.inView || compact();
  function visibleItems() {
    const all = timed();
    if (!inViewOnly()) return all;
    if (!mapReady) {
      const {inside, project} = fallbackViewport();
      return all.filter(i => inside(project(i.pt)));
    }
    const b = map.getBounds();
    return all.filter(i => b.contains(i.pt));
  }
  function eventStatus(shown) {
    const enabled = [...state.layers].filter(available);
    const feeds = [
      ["wire", "news wire", enabled.some(id => WIRE.includes(id)), 20],
      ["maritime", "maritime notices", state.layers.has("maritime"), 20],
      ["quakes", "earthquakes", state.layers.has("quakes"), 20],
      ["natural", "natural events", state.layers.has("natural"), 20],
      ["air", "aircraft", enabled.some(id => id.startsWith("aircraft-")), 20],
      ["outages", "outages", enabled.includes("outages"), 180],
      ["fires", "satellite fires", enabled.includes("fires"), 60],
      ["gps", "GPS coverage", state.layers.has("gps"), 720],
    ].filter(([, , active]) => active);
    const limited = feeds.flatMap(([id, label, , maxAge]) => {
      const updated = Date.parse(data.loaded[id]);
      if (id === "air" && !pending.has(id)) {
        const names = {mil:"military aircraft", emg:"emergency squawks"};
        const bad = Object.entries(data.airKinds || {}).filter(([, k]) => !k.ok).map(([kind]) => names[kind] + " unavailable");
        if (bad.length) return bad;
      }
      if (id === "outages" && Number.isFinite(updated) && data.unmeasured) return [`outages not measured in ${data.unmeasured} ${data.unmeasured === 1 ? "country" : "countries"}`];
      if (Number.isFinite(updated)) return [];
      if (pending.has(id)) return [];
      if (data.errors[id] || checked && !Number.isFinite(updated)) return [label + " unavailable"];
      return [];
    });
    const hasEventLayers = enabled.some(id => EVENT_LAYERS.has(id));
    if (!hasEventLayers) return state.preset === "risk" ? "Choose a country on the map or search for one." : "No event-list layers selected";
    const total = timed().length;
    if (!total && (!checked || refreshing)) return "Checking event sources…";
    let count;
    if (!total) count = limited.length ? "No mapped items in available coverage" : "No mapped items for selected layers";
    else if (inViewOnly() && mapReady) count = `${shown} in view · ${total} ${state.preset === "default" ? "developments" : "total"}`;
    else count = `${total} ${state.preset === "default" ? (total === 1 ? "development" : "developments") : (total === 1 ? "item" : "items")}`;
    return count + (limited.length ? ` · ${limited.join(", ")}` : "");
  }
  let listHtml = "";
  function renderActivity(items) {
    const box = $("mapActivity");
    const stories = items.filter(i => i.layer.startsWith("w-"));
    box.hidden = !stories.length;
    if (box.hidden) return;
    const bins = Array(12).fill(0), topics = new Map();
    const now = Date.now(), step = WINDOWS[state.window] * 3600e3 / bins.length;
    for (const story of stories) {
      const age = Math.max(0, now - story.time);
      bins[Math.max(0, 11 - Math.floor(age / step))]++;
      topics.set(story.tag, (topics.get(story.tag) || 0) + 1);
    }
    const peak = Math.max(...bins);
    const unit = step >= 3600e3 ? "h" : "min";
    const interval = step / (unit === "h" ? 3600e3 : 60000);
    const bars = bins.map((n, i) => `<span style="height:${100*n/peak}%"
      title="${(12-i)*interval}–${(11-i)*interval} ${unit} ago · ${n}"></span>`).join("");
    const mix = [...topics].sort((a,b) => b[1]-a[1]).map(([tag,n]) =>
      `<span style="--topic:${TAG_COLORS[tag]}">${esc(tag)} <b>${n}</b></span>`).join("");
    const reports = stories.reduce((n, story) => n + story.reports, 0);
    box.innerHTML = `<strong>${stories.length} news ${stories.length===1?"story":"stories"} · ${reports} ${reports===1?"report":"reports"}</strong>
      <div class="activity-bars" role="img" aria-label="Stories by latest report, oldest first, every ${interval} ${unit}: ${bins.join(", ")}">${bars}</div>
      <div class="activity-axis"><span>${state.window} ago</span><span>Latest report</span><span>Now</span></div>
      <div class="activity-mix">${mix}</div>`;
  }

  function renderList() {
    // Official records and emergency notices lead; other developments are chronological.
    const rank = i => i.status === "official" || i.layer === "aircraft-emg" ? 2 : i.layer === "aircraft-mil" ? 0 : 1;
    const visible = visibleItems();
    renderActivity(visible);
    const items = visible.sort((a, b) => rank(b) - rank(a) || b.time - a.time).slice(0, 150);
    const html = items.length ? items.map(i => {
      const color = TAG_COLORS[i.tag] || LAYERS.find(l => l[0] === i.layer)?.[3];
      const when = i.live ? "live" : ago(i.time);
      const isNew = state.preset === "default" && isHighlight(i);
      const meta = [String(i.source || "").replace(/\s*\(via Google News\)\s*$/i, ""), when,
        i.reports > 1 ? `${i.reports} reports` : "", i.possible?.length ? "Possible link" : ""].filter(Boolean).join(" · ");
      const label = `<i style="--c:${color}"></i><span class="mi-title">${isNew ? '<span class="map-new">New</span> ' : ""}${esc(i.title)}</span>
        <span class="mi-meta">${esc(meta)}</span>`;
      if (mapReady) return `<li><button type="button" data-map-item="${esc(i.id)}">${label}</button></li>`;
      const coverage = coverageHref(i), source = coverage || safeUrl(i.url);
      return source ? `<li><a data-map-item="${esc(i.id)}" class="map-list-source" href="${esc(source)}"${coverage ? "" : ' target="_blank" rel="noopener"'}>${label}</a>${reportLinks(i)}</li>` :
        `<li><div class="map-list-source">${label}</div></li>`;
    }).join("") : `<li class="mute" style="padding:12px">${esc(eventStatus(0))}.</li>`;
    if (html === listHtml) return;
    // Keep focus on the same row when the list is rebuilt under a keyboard user.
    const focused = document.activeElement?.closest?.("#mapList") ? document.activeElement.dataset?.mapItem : null;
    listHtml = html;
    $("mapList").innerHTML = html;
    if (focused) $("mapList").querySelector(`[data-map-item="${CSS.escape(focused)}"]`)?.focus({preventScroll:true});
  }

  // ---------- legend ----------
  let legendSig = "", keySig = "";
  // Always-visible key under the Today map: one dot per active layer, so the colours on the map are explained without opening the Legend.
  function renderTodayKey(active) {
    const key = $("todayMapKey");
    if (!key || !compact()) return;
    const sig = active.map(l => l[0]).join(",") + "|" + riskDate();
    if (sig === keySig) return;
    keySig = sig;
    const risk = active.some(l => l[0] === "risk") ? [`<li class="mk-risk">${[1,2,3,4,5].map(n=>`<i class="fl" style="--c:var(--lv${n})"></i>`).join("")}Country risk, low to critical · ${esc(riskDate())}</li>`] : [];
    const items = risk.concat(active.filter(l => l[0] !== "risk").map(([, , label, color, kind]) => `<li><i class="${kind === "line" ? "ln" : kind === "fill" ? "fl" : ""}" style="--c:${color}"></i>${esc(label.replace(/ \(.*$/, ""))}</li>`));
    if (active.some(l => l[4] === "wire")) items.push(`<li class="mk-more">Number = stories</li>`);
    if (active.some(l => EVENT_LAYERS.has(l[0]))) items.push(`<li class="mk-more">Select a marker for details</li>`);
    key.innerHTML = items.join("");
    // Views such as Hormuz add marks of their own; the key on the map names them too.
    const extra = active.filter(l => l[0] !== "risk" && l[0] !== "maritime" && l[0] !== "chokepoints" && l[4] !== "wire");
    const label = $("mapLabel");
    label.querySelectorAll(".is-extra").forEach(li => li.remove());
    label.insertAdjacentHTML("beforeend", extra.map(([, , text, color, kind]) => `<li class="is-extra"><i class="${kind === "line" ? "k-line" : "k-dot"}" style="--c:${color}"></i>${esc(text.replace(/ \(.*$/, ""))}</li>`).join(""));
  }
  function renderLegend() {
    const body = $("mapLegendBody");
    if (!body) return;
    const active = LAYERS.filter(l => state.layers.has(l[0]) && available(l[0]));
    renderTodayKey(active);
    const sig = active.map(l => l[0]).join(",") + "|" + riskDate();
    if (sig === legendSig) return;
    legendSig = sig;
    const rows = active.filter(l => l[0] !== "risk").map(([, , label, color, kind]) => `<li><i class="${kind === "line" ? "ln" : kind === "fill" ? "fl" : ""}" style="--c:${color}"></i>${esc(label)}</li>`).join("");
    const watchNote = hasWatch() ? `<p class="ml-watch"><i></i>Amber outline: on your watchlist (${esc([...watch.countries].join(", ") || "keywords")})</p>` : "";
    body.innerHTML = `${watchNote}${state.layers.has("risk") ? `${riskLegend()}<p>${esc(riskDate())} · Automated, no human review</p>` : ""}<ul>${rows}</ul>${state.preset === "default" ? `<p class="map-outline-legend">Blue outline · jurisdiction mentioned in a new material development</p><p>Developments shows selected grouped stories and maritime notices. Use All for every available layer.</p>` : ""}${active.length ? "" : "<p>No layers selected.</p>"}`;
  }

  function saveLayers() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify({layers:[...state.layers], window:state.window})); } catch {}
  }
  function savedLayers() {
    try {
      const s = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
      return Array.isArray(s?.layers) ? s.layers.filter(id => LAYERS.some(l => l[0] === id) && available(id)) : null;
    } catch { return null; }
  }
  const matchPreset = set => Object.keys(PRESETS).find(k => { const ids = presetIds(k); return ids.length === set.size && ids.every(id => set.has(id)); }) || "";
  function setLayers(ids, preset = "", remember = true) {
    const airBefore = ["aircraft-mil", "aircraft-emg", "gps"].filter(id => state.layers.has(id));
    state.layers = new Set(ids.filter(available)); state.preset = preset;
    if (remember && compact()) saveLayers();
    render(); saveHash();
    // Fetch live air data when an air layer is newly switched on.
    if (["aircraft-mil", "aircraft-emg", "gps"].some(id => state.layers.has(id) && !airBefore.includes(id))) loadAir(true).then(render);
    if ((WORKER && state.layers.has("fires") && !data.fires) || (state.layers.has("outages") && !data.loaded.outages)) loadWorkerLayers().then(render);
  }
  function resetView(animate = true) {
    userMoved = false; state.view = null;
    fitTarget = compact() ? compactView().bounds : MENA_BOUNDS;
    if (mapReady) fitTo(fitTarget, {animate}); else render();
    saveHash();
  }
  document.addEventListener("fullscreenchange", () => { if (mapReady) setTimeout(() => map.resize(), 100); });
  const syncRange = () => view.querySelectorAll("#mapRange [data-range]").forEach(b => {
    const on = b.dataset.range === state.window; b.setAttribute("aria-pressed", on); b.classList.toggle("on", on);
  });
  view.addEventListener("keydown", e => { if ((e.key === "Enter" || e.key === " ") && e.target.classList?.contains("ml-i")) { e.preventDefault(); e.target.click(); } });
  view.addEventListener("click", e => { const i = e.target.closest(".ml-i"); if (i) { e.preventDefault(); e.stopPropagation(); const t = i.closest(".ml-text"), old = t.querySelector(".ml-tip"); if (old) { old.remove(); i.classList.remove("open"); } else { t.insertAdjacentHTML("beforeend", `<span class="ml-tip" role="note">${esc(i.dataset.tip)}</span>`); i.classList.add("open"); } } }, true);
  view.addEventListener("click", e => {
    if (e.target.closest("#mapProj [data-fs]")) {
      const st = view.querySelector(".map-stage");
      if (document.fullscreenElement) document.exitFullscreen?.(); else st?.requestFullscreen?.().catch(() => {});
      return;
    }
    const pj = e.target.closest("#mapProj [data-proj]"); if (pj) { setGlobe(pj.dataset.proj === "3d"); return; }
    const b = e.target.closest("#mapRange [data-range]"); if (!b) return;
    const sel = $("mapWindowSel"); if (!sel) return;
    sel.value = b.dataset.range; sel.dispatchEvent(new Event("change", {bubbles:true})); syncRange();
  });
  view.addEventListener("change", e => {
    const box = e.target.closest("[data-map-layer]");
    if (box) {
      const next = new Set(state.layers);
      box.checked ? next.add(box.dataset.mapLayer) : next.delete(box.dataset.mapLayer);
      setLayers([...next], matchPreset(next));
      return;
    }
    if (e.target.id === "mapWindowSel") { state.window = e.target.value; if (compact()) saveLayers(); render(); saveHash(); syncRange(); }
    else if (e.target.id === "mapPresetSel" && PRESETS[e.target.value]) setLayers(presetIds(e.target.value), e.target.value);
    else if (e.target.id === "mapRegion") {
      const r = REGIONS.find(x => x[0] === e.target.value);
      if (r && mapReady) { userMoved = true; fitTo(r[2]); }
      e.target.value = "";
    }
  });
  function openItem(item, opener, focus = true) {
    if (!map || !item) return;
    const target = item.approx ? 4.6 : 6.5;
    const duration = durationFor(700);
    map.flyTo({center:item.pt, zoom:Math.max(map.getZoom(), target), duration});
    afterMove(() => showItem(item, opener, focus), duration);
  }
  function showItem(item, opener, focus) {
    if (!isActive()) return;
    const layer = item.layer.startsWith("w-") ? "wire" : item.live ? "aircraft" : item.layer;
    return showPopup({layer:{id:layer}, properties:{id:item.id, title:item.title, color:TAG_COLORS[item.tag] || ""},
      geometry:{type:"Point", coordinates:item.pt}}, null, {focus, opener});
  }
  // Runs fn once the camera stops; a timer covers moves that fire no moveend (already there).
  function afterMove(fn, duration = 900) {
    if (!duration || !map.isMoving()) { fn(); return; }
    const activeMap = map;
    const run = () => {
      clearTimeout(timer);
      activeMap.off("moveend", run);
      if (map === activeMap) fn();
    };
    const timer = setTimeout(run, duration + 250);
    activeMap.once("moveend", run);
  }
  view.addEventListener("click", e => {
    if (e.target.closest("#mapLayerToggle")) {
      $("mapLayerToggle").setAttribute("aria-expanded",String(view.classList.toggle("ml-open")));
      return;
    }
    if (e.target.closest("#mapLayerReset")) {
      setLayers(presetIds("default"), "default");
      return;
    }
    if (e.target.closest("#mapLayerClose")) {
      $("mapLayerToggle").click();
      $("mapLayerToggle").focus();
      return;
    }
    if (e.target.closest("#mapHome")) { resetView(); return; }
    if (e.target.closest("#mapRefresh")) { refresh(true); return; }
    if (e.target.closest("#mapRetry")) { enter(); return; }
    if (e.target.closest("#mapInView")) {
      state.inView = !state.inView; render(); return;
    }
    if (e.target.closest("#mapLegendToggle")) {
      const open = $("mapLegendBody").hidden;
      $("mapLegendBody").hidden = !open;
      $("mapLegendToggle").setAttribute("aria-expanded", String(open));
      return;
    }
    const zc = e.target.closest("[data-map-zoom-country]");
    if (zc && map) {
      const b = geoBounds(zc.dataset.mapZoomCountry);
      if (b) { userMoved = true; fitTo(b, {maxZoom:7}); }
      return;
    }
    const it = e.target.closest("[data-map-item]");
    if (it && map) openItem(itemById(it.dataset.mapItem), it);
  });
  // Hovering or focusing a list row rings its marker on the map.
  function highlight(id) {
    const src = map?.getSource?.("highlight");
    if (!src) return;
    const item = id && itemById(id);
    src.setData({type:"FeatureCollection", features:item ? [{type:"Feature", geometry:{type:"Point", coordinates:item.pt}, properties:{}}] : []});
  }
  const rowId = e => e.target.closest?.("[data-map-item]")?.dataset.mapItem;
  view.addEventListener("mouseover", e => { const id = rowId(e); if (id && e.target.closest("#mapList")) highlight(id); });
  view.addEventListener("focusin", e => { const id = rowId(e); if (id && e.target.closest("#mapList")) highlight(id); });
  view.addEventListener("mouseout", e => { if (e.target.closest?.("#mapList")) highlight(null); });
  view.addEventListener("focusout", e => { if (e.target.closest?.("#mapList")) highlight(null); });

  function refresh(force) {
    if (refreshing) return refreshing;
    $("mapRefresh").setAttribute("aria-busy", "true");
    data.errors = {};
    // Only the wire and hazard feeds hold the Refresh button; aircraft and the worker layers load in the background.
    refreshing = Promise.allSettled([loadCore().then(render), loadLive().then(render)]).finally(() => {
      checked = true;
      refreshing = null;
      $("mapRefresh").removeAttribute("aria-busy");
      render();
      if (force) document.dispatchEvent(new CustomEvent("map:refreshed"));
    });
    track("air", loadAir(force));
    track("outages", loadWorkerLayers());
    renderControls();
    if (!compact()) renderList();
    return refreshing;
  }
  // Marks a background feed as loading so the status does not call it unavailable before it answers.
  const pending = new Set();
  function track(key, promise) {
    if (!promise) return;
    pending.add(key); if (key === "outages") pending.add("fires");
    Promise.resolve(promise).catch(() => {}).finally(() => { pending.delete(key); if (key === "outages") pending.delete("fires"); render(); });
  }

  // ---------- fitting ----------
  const fitPadding = () => {
    const el = map.getContainer(), small = el.clientWidth < 520 || el.clientHeight < 340;
    const pad = small ? 8 : 24;
    return {top:pad, bottom:pad, left:pad, right:pad};
  };
  function fitTo(bounds, {animate = true, maxZoom = 9} = {}) {
    if (!map) return;
    map.resize();
    map.fitBounds(bounds, {padding:fitPadding(), duration:animate ? durationFor(650) : 0, maxZoom});
  }

  // ---------- injected controls ----------
  function injectControls() {
    if ($("mapSearch")) return;
    const bar = view.querySelector(".map-bar"), stage = view.querySelector(".map-stage");
    const refreshBtn = $("mapRefresh");
    const sel = (id, label, opts) => `<select id="${id}" class="map-sel" aria-label="${label}">${opts}</select>`;
    refreshBtn.insertAdjacentHTML("beforebegin",
      sel("mapWindowSel", "Time window", Object.keys(WINDOWS).map(w => `<option value="${w}">${w === "7d" ? "7 d" : w.replace("h", " h")}</option>`).join("")) +
      sel("mapPresetSel", "Layer preset", Object.entries(PRESET_LABELS).map(([k, l]) => `<option value="${k}">${l}</option>`).join("") + `<option value="custom" hidden>Custom</option>`) +
      sel("mapRegion", "Jump to region", `<option value="">Jump to…</option>` + REGIONS.map(([k, l]) => `<option value="${k}">${l}</option>`).join("")) +
      `<button class="btn sm" type="button" id="mapInView" aria-pressed="false" title="List only the events inside the current map view">In view</button>`);
    stage.insertAdjacentHTML("beforeend",
      `<div class="map-search"><input id="mapSearch" type="search" role="combobox" aria-expanded="false" aria-controls="mapSearchList" aria-autocomplete="list" aria-label="Search the map: places, countries, aircraft, headlines" placeholder="Search map" autocomplete="off" spellcheck="false">
        <ul id="mapSearchList" role="listbox" aria-label="Map search results" hidden></ul></div>
       <div class="map-legend"><button class="btn sm" type="button" id="mapLegendToggle" aria-expanded="false" aria-controls="mapLegendBody">Legend</button><div id="mapLegendBody" hidden></div></div>`);
    stage.insertAdjacentHTML("beforeend",
      `<div class="map-range" id="mapRange" role="group" aria-label="Time range"><span>Time range</span>${Object.keys(WINDOWS).map(w =>
        `<button type="button" data-range="${w}" aria-pressed="false">${w === "7d" ? "7D" : w.toUpperCase()}</button>`).join("")}</div>
       <div class="map-proj" id="mapProj" role="group" aria-label="Map projection"><button type="button" data-proj="2d" aria-pressed="true" class="on">2D</button><button type="button" data-proj="3d" aria-pressed="false">3D</button><button type="button" data-fs aria-label="Full screen" title="Full screen">⛶</button></div>`);
    view.querySelector(".map-feed h2").insertAdjacentHTML("afterend",
      '<nav id="mapHighlights" class="map-highlights" aria-label="Jurisdictions with new developments" hidden></nav>');
    bar.insertBefore($("mapRange"), $("mapWindowSel"));
    initSearch();
  }

  // ---------- search ----------
  const fold = v => String(v).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  function searchResults(q) {
    q = fold(q.trim());
    if (q.length < 2) return [];
    const out = [];
    D.places.forEach(([name, lon, lat, ...aliases], i) => {
      const terms = [name, ...aliases].map(fold);
      const rank = terms[0] === q ? 0 : terms[0].startsWith(q) ? 1 : terms.some(t => t.startsWith(q)) ? 2 : terms[0].includes(q) ? 3 : terms.some(t => t.includes(q)) ? 4 : 9;
      if (rank < 9) out.push({kind:i >= firstCountry ? "Country" : "Place", name, pt:[lon, lat], rank, group:0});
    });
    out.sort((a, b) => a.rank - b.rank || (a.kind === "Country" ? -1 : 1));
    const res = out.slice(0, 5);
    for (const a of data.aircraft.filter(a => state.layers.has(a.layer) && fold(`${a.title} ${a.reg} ${a.hex}`).includes(q)).slice(0, 2)) res.push({kind:"Aircraft", name:a.title, item:a, pt:a.pt});
    for (const i of timed().filter(i => !i.live && fold(i.title).includes(q)).sort((a, b) => b.time - a.time).slice(0, 4)) res.push({kind:i.layer === "maritime" ? "Incident" : "Headline", name:i.title, item:i, pt:i.pt});
    return res;
  }
  function initSearch() {
    const input = $("mapSearch"), list = $("mapSearchList");
    let results = [], active = -1;
    const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); active = -1; };
    const paint = () => {
      list.innerHTML = results.map((r, i) => `<li role="option" id="mapSearchOpt${i}" data-i="${i}" aria-selected="${i === active}"><small>${esc(r.kind)}</small><span>${esc(r.name)}</span></li>`).join("") || `<li class="none" role="presentation">No match on the map</li>`;
      list.hidden = false; input.setAttribute("aria-expanded", "true");
      if (active >= 0) input.setAttribute("aria-activedescendant", "mapSearchOpt" + active); else input.removeAttribute("aria-activedescendant");
    };
    const pick = r => {
      close(); input.value = "";
      if (!r || !map || !mapReady) return;
      userMoved = true;
      if (r.kind === "Country") {
        const geoName = r.name === "UAE" ? "United Arab Emirates" : r.name;
        const b = geoBounds(geoName);
        if (b) fitTo(b, {maxZoom:7}); else map.flyTo({center:r.pt, zoom:5, duration:durationFor(700)});
        const f = countryFeature(geoName);
        if (f) afterMove(() => showPopup({layer:{id:"risk-fill"}, properties:f.properties, geometry:{type:"Polygon"}}, b ? [(b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2] : r.pt, {focus:true, opener:input}), durationFor(700));
      } else if (r.item) openItem(r.item, input);
      else map.flyTo({center:r.pt, zoom:Math.max(map.getZoom(), 7), duration:durationFor(700)});
    };
    input.addEventListener("input", () => { results = searchResults(input.value); active = -1; input.value.trim().length < 2 ? close() : paint(); });
    input.addEventListener("keydown", e => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (list.hidden) { results = searchResults(input.value); if (!results.length) return; }
        e.preventDefault();
        active = results.length ? (active + (e.key === "ArrowDown" ? 1 : -1) + results.length) % results.length : -1;
        paint();
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (list.hidden) results = searchResults(input.value);
        pick(results[Math.max(active, 0)]);
      } else if (e.key === "Escape") {
        if (!list.hidden || input.value) { e.preventDefault(); close(); input.value = ""; }
      }
    });
    list.addEventListener("mousedown", e => { const li = e.target.closest("[data-i]"); if (li) { e.preventDefault(); pick(results[Number(li.dataset.i)]); } });
    input.addEventListener("blur", () => setTimeout(close, 120));
  }

  let attribPinned = false;
  // ---------- map ----------
  async function initMap() {
    attribPinned = false;
    await loadLibrary();
    if (!isActive()) return;
    styleDark = isDark();
    const opts = state.view ? {center:state.view.center, zoom:state.view.zoom} : {bounds:fitTarget, fitBoundsOptions:{padding:8, maxZoom:9}};
    if (state.view) userMoved = true;
    // Fetch the basemap style ourselves so an unreachable style gives the normal "map unavailable" fallback instead of an uncaught library error.
    const style = await getJson(styleDark ? STYLE.dark : STYLE.light, 10000);
    if (!style?.layers || !isActive()) throw Error("Map style unavailable");
    map = new maplibregl.Map({container:"mapCanvas", style,
      ...opts, minZoom:1.5, maxZoom:12,
      cooperativeGestures:compact(),
      attributionControl:{compact:true, customAttribution:"Risk scores, wire and incidents: MENA Risk Terminal · USGS · NASA EONET"}});
    $("mapHome").hidden = false;
    map.addControl(new maplibregl.NavigationControl({showCompass:false}), "bottom-right");
    collapseAttribution();
    map.on("styledata", collapseAttribution);
    $("mapCanvas").addEventListener("click", e => {
      if (e.target.closest(".maplibregl-ctrl-attrib-button")) attribPinned = true;
    }, {capture: true});
    await new Promise((resolve, reject) => {
      const activeMap = map;
      const timeout = setTimeout(() => reject(Error("Map style unavailable")), 12000);
      activeMap.once("load", () => {
        clearTimeout(timeout);
        resolve();
      });
    });
    addLayers();
    bindEvents();
    mapReady = true;
    map.on("moveend",syncStories);
    map.on("moveend",syncCrossings);
    map.on("resize",syncCrossings);
    map.on("idle",syncCrossings);
    mapUnavailable = false;
    $("mapFallback").hidden = true;
    $("mapCanvas").classList.add("map-ready");
    collapseAttribution();
    if (!state.view) fitTo(fitTarget, {animate:false});
    // The place the reader tapped was only for opening; from here the map keeps its own position.
    if (phone()) state.view = null;
    render();
    // The compact attribution control opens by default on small screens and covers the map; keep only its (i) button.
    map.once("idle", collapseAttribution);
    map.on("moveend", () => {
      updateOpenHref();
      clearTimeout(moveTimer);
      moveTimer = setTimeout(() => { if (inViewOnly()) { updateStatus(); if (!compact()) renderList(); } }, 150);
    });
    // Re-fit when the container changes size (rotation, layout change) as long as the user has not moved the map.
    if (window.ResizeObserver) {
      let first = true;
      resizeObs = new ResizeObserver(() => {
        if (first) { first = false; return; }
        if (!mapReady) return;
        map.resize();
        collapseAttribution();
        requestAnimationFrame(collapseAttribution);
        if (!userMoved && !state.view) fitTo(fitTarget, {animate:false});
      });
      resizeObs.observe(view.querySelector(".map-stage"));
    }
    map.on("style.load", () => {
      applyProjection();
      addLayers();
      render();
      collapseAttribution();
      requestAnimationFrame(collapseAttribution);
    });
    syncMapTheme();
  }
  // 2D (Mercator) or 3D (globe), remembered between visits. Globe needs MapLibre 5; if it is refused the map stays flat.
  function applyProjection() {
    if (!map?.setProjection) return;
    try { map.setProjection({type: state.globe ? "globe" : "mercator"}); } catch { /* keep the current projection */ }
  }
  function setGlobe(on) {
    state.globe = !!on;
    try { localStorage.setItem("menaMapGlobe", on ? "1" : "0"); } catch { /* storage unavailable */ }
    if (mapReady) applyProjection();
    syncProjectionButtons();
  }
  function syncProjectionButtons() {
    view.querySelectorAll("#mapProj [data-proj]").forEach(b => {
      const on = (b.dataset.proj === "3d") === !!state.globe;
      b.setAttribute("aria-pressed", String(on)); b.classList.toggle("on", on);
    });
  }
  async function syncMapTheme() {
    const dark = isDark(), activeMap = map;
    if (!mapReady || styleDark === dark) return;
    // Keep the current basemap visible if the new style cannot be downloaded.
    const style = await getJson(dark ? STYLE.dark : STYLE.light, 8000).catch(() => null);
    if (!style?.layers || activeMap !== map || isDark() !== dark || styleDark === dark) return;
    styleDark = dark;
    activeMap.setStyle(style, {diff:false});
  }
  document.addEventListener("mena:scheme", syncMapTheme);
  osDark?.addEventListener?.("change", syncMapTheme);
  function collapseAttribution() {
    if (attribPinned) return;
    const a = $("mapCanvas").querySelector(".maplibregl-ctrl-attrib");
    if (!a) return;
    a.classList.remove("maplibregl-compact-show");
    a.removeAttribute("open");
  }
  /* On a phone, Today starts with the drawn map: it shows the same countries, risk, straits and reports. The interactive
     engine costs a phone about two seconds and 280 KB, so it starts when the reader taps the map or one of its buttons, or
     pinches it (scrolling past it does neither), on the full map, and at once for a reader who chose the globe. */
  let mapWanted = false;
  const drawnMapServes = () => !mapWanted && phone() && !state.globe;
  function wantMap(e) {
    if (mapWanted || !compact() || e.type === "touchstart" && e.touches.length < 2) return;
    // A country, strait or story on the drawn map is a link of its own.
    if (e.type === "click" && (e.defaultPrevented || e.target.closest("a, summary, select, [data-watch-scope]"))) return;
    mapWanted = true;
    if (map || !isActive()) return;
    // A counted circle opens the map at its place, where its reports separate.
    const group = e.target.closest("[data-map-group]");
    if (group) state.view = {center:group.dataset.mapGroup.split(",").map(Number), zoom:5.5};
    enter();
  }
  // Turning the phone changes the size of a finger on the drawn map. Its height alone changes with the address bar.
  let drawnWidth = innerWidth, turnTimer;
  addEventListener("resize", () => {
    if (innerWidth === drawnWidth) return;
    drawnWidth = innerWidth;
    clearTimeout(turnTimer);
    turnTimer = setTimeout(() => {
      if (mapReady || !compact() || !isActive()) return;
      if (!mapUnavailable) enter();
      if (data.geo) fallbackMap();
    }, 150);
  });
  view.addEventListener("click", wantMap);
  view.addEventListener("touchstart", wantMap, {passive:true});
  function enter() {
    if (fullMapActive()) readHash();
    if (!refreshTimer) {
      refresh();
      refreshTimer = setInterval(() => { if (isActive() && !document.hidden) refresh(); }, 5 * 60e3);
    }
    if (map) {
      map.resize();
      if (state.view) { userMoved = true; map.jumpTo(state.view); }
      else if (!userMoved && mapReady) fitTo(fitTarget, {animate:false});
      render();
    } else if (!initializingMap && !drawnMapServes()) {
      initializingMap = initMap().catch(() => {
        map?.remove();
        map = null;
        mapReady = false;
        // Leaving the page while it loads also ends here, and is no failure: it loads on return.
        mapUnavailable = isActive();
        // A reader who asked for the map on a phone can ask again; until then the drawn map shows the whole region.
        if (mapUnavailable && mapWanted && compact()) { mapWanted = false; state.view = null; }
        $("mapCanvas").classList.remove("map-ready");
      }).finally(() => { initializingMap = null; if (isActive()) render(); });
      updateStatus();
      if (phone()) fallbackMap();
    }
  }
  function applyWatchFilter(recenter) {
    const target = compactView();
    state.window = watchWindow;
    if (recenter) {
      state.view = null; userMoved = false; fitTarget = target.bounds;
      // On the first visit with the default scope, keep the layers the user chose last time.
      const saved = !restoredLayers && watchScope === "all" ? savedLayers() : null;
      restoredLayers = true;
      if (saved) setLayers(saved, matchPreset(new Set(saved)), false);
      else setLayers(presetIds(target.preset), target.preset, false);
      if (mapReady) fitTo(fitTarget, {animate:false});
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
    injectControls();
    if (view.parentElement !== next) {
      next.append(view);
      view.classList.remove("ml-open");
      $("mapLayerToggle").setAttribute("aria-expanded","false");
      popup?.remove();
      listHtml = "";
      state.view = null; userMoved = false;
      if (compact()) applyWatchFilter(true);
      else fitTarget = MENA_BOUNDS;
    }
    // Plain scrolling is only gated behind Ctrl on the compact card, where the page must stay scrollable.
    try { map?.cooperativeGestures?.[compact() ? "enable" : "disable"](); } catch {}
    enter();
    if (returnToItem && fullMapActive()) {
      const saved = returnToItem;
      returnToItem = null;
      if (saved.key === history.state?.menaRoute?.key) requestAnimationFrame(() => {
        if (!fullMapActive() || !mapReady) return;
        const item = itemById(saved.id);
        if (!item) return;
        const opener = $("mapList").querySelector(`[data-map-item="${CSS.escape(saved.id)}"]`);
        view.querySelector(".map-feed").scrollTop = saved.scroll;
        showItem(item, opener, true);
      });
    }
  }
  // Commands for the Ctrl+K palette: presets, layers, time windows, places and live aircraft.
  function onMap(action, hashTail) {
    if (fullMapActive() && mapReady) { action(); return; }
    location.hash = "map" + (hashTail || "");
    if (!hashTail) setTimeout(action, 400);
  }
  function flyTo(pt, zoom) {
    onMap(() => map.flyTo({center:pt, zoom, duration:durationFor(700)}), `/${state.window}/${state.preset || [...state.layers].join(".") || "none"}/${pt[1]},${pt[0]},${zoom}`);
  }
  window.menaMapSig = () => `${data.aircraft.length}|${state.layers.size}|${state.window}`;
  // Today's brief highlights a development's geography on the compact map, without leaving the page.
  window.menaMapFocus = (pt, zoom = 5) => {
    if (!Array.isArray(pt) || !isActive()) return false;
    if (mapReady) { map.flyTo({center:pt, zoom, duration:durationFor(700)}); return true; }
    // Browsers without WebGL show the drawn fallback map, which follows state.view: centre it on the place.
    if (!data.geo) return false;
    state.view = {center:pt, zoom};
    fallbackMap();
    return true;
  };
  window.menaMapCommands = () => [
    ...Object.entries(PRESET_LABELS).map(([k, label]) => ({g:"Map", t:`Map preset: ${label}`, s:`${presetIds(k).length} layers`,
      run:() => onMap(() => setLayers(presetIds(k), k), `/${state.window}/${k}`)})),
    ...LAYERS.filter(l => available(l[0])).map(([id,, label]) => ({g:"Map", t:`${state.layers.has(id) ? "Hide" : "Show"} layer: ${label}`, s:"Live map layer",
      run:() => onMap(() => { const n = new Set(state.layers); n.has(id) ? n.delete(id) : n.add(id); setLayers([...n]); })})),
    ...Object.keys(WINDOWS).map(w => ({g:"Map", t:`Map window: last ${w}`, s:"Show events from this period",
      run:() => onMap(() => { state.window = w; render(); saveHash(); })})),
    ...REGIONS.map(([k, label, b]) => ({g:"Map", t:`Map region: ${label}`, s:"Fit the map to this region",
      run:() => onMap(() => { userMoved = true; fitTo(b); })})),
    ...D.places.map(([name, lon, lat], i) => ({g:"Fly to", t:name, s:i >= firstCountry ? "Country on the live map" : "Place on the live map",
      run:() => flyTo([lon, lat], i >= firstCountry ? 5 : 7)})),
    ...data.aircraft.map(a => ({g:"Live aircraft", t:a.title, s:`${a.where}${a.reg ? " · " + a.reg : ""}`, run:() => flyTo(a.pt, 7)})),
  ];
  // For tests and tooling: is every [lon, lat] inside the visible canvas?
  window.menaMapDebug = {
    inView:pts => {
      if (!mapReady) return false;
      const el = map.getCanvas(), w = el.clientWidth, h = el.clientHeight;
      return pts.every(pt => { const p = map.project(pt); return p.x >= 0 && p.y >= 0 && p.x <= w && p.y <= h; });
    },
    zoom:() => mapReady ? map.getZoom() : null,
    center:() => { if (!mapReady) return null; const c = map.getCenter(); return [c.lng, c.lat]; },
    // What the URL asked for, whether or not WebGL drew it: window, preset, layers and the centre and zoom.
    state:() => {
      const c = mapReady ? map.getCenter() : null;
      return {ready:mapReady, window:state.window, preset:state.preset, layers:[...state.layers],
        view:c ? {center:[c.lng, c.lat], zoom:map.getZoom()} : state.view, focusEvent:state.focusEvent};
    },
  };

  // Keyboard: R reset, L layers, F full map (from the landing card), / search. Esc closes a popup (handled above).
  document.addEventListener("keydown", e => {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
    const typing = e.target.closest?.("input, textarea, select, [contenteditable]");
    if (e.key === "/" && fullMapActive() && !typing && $("mapSearch")) {
      e.preventDefault(); e.stopImmediatePropagation(); $("mapSearch").focus(); return;
    }
    if(e.key==="Escape" && view.classList.contains("ml-open") && e.target.closest?.(".map-layers")){
      e.preventDefault();
      $("mapLayerToggle").click();
      $("mapLayerToggle").focus();
      return;
    }
    if (typing || !view.contains(e.target) || !e.target.closest?.("#mapCanvas")) return;
    const k = e.key.toLowerCase();
    if (k === "r") { e.preventDefault(); resetView(); }
    else if (k === "l") {
      e.preventDefault();
      const toggle = $("mapLayerToggle");
      if (toggle.offsetParent) {
        toggle.click();
        if(toggle.getAttribute("aria-expanded")==="true")view.querySelector("[data-map-layer]")?.focus();
        else toggle.focus();
      }
    } else if (k === "f" && compact()) { e.preventDefault(); location.hash = $("watchOpenMap").getAttribute("href").slice(1); }
  }, true);

  document.addEventListener("mena:view",route);
  document.addEventListener("mena:watchlist", e => applyWatch(e.detail));
  window.addEventListener("storage", e => { if (e.key === WATCH_KEY) applyWatch(); });
  document.addEventListener("mena:watch-filter",event=>{
    watchScope=event.detail.scope;
    watchWindow=event.detail.window;
    if (compact()) applyWatchFilter(event.detail.recenter);
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && isActive()) refresh(); });
})();
