/* Story links: one helper that turns a story (a backend event, ideally decorated with its `impact` block) into every
 * hash route the terminal offers for it. The story reader, the story card, the Map, Markets, Analysis, Situation, Live TV,
 * Following and the Changes log all build their cross-tab links here, so a theatre, instrument or scenario is named once
 * and every surface agrees. The helper only builds hrefs; the data (theatre, geo, markets, scenarios, countries, entities,
 * tv) is computed by the collector (scripts/news_index.py) and arrives in story.impact.
 *
 * MenaStoryLinks.for(story, {now}) ->
 *   { id, story, feed, theatre (profile), theatreId, map, markets (first instrument route), instruments:[{id,label,why,href}],
 *     scenario (first), scenarios:[{set,indicator,direction,href}], situation, tv, countries:[{id,profile,feed}],
 *     follow:{story, theatre, countries:[ISO], entities:[name]}, changes }
 * Any link that has no data behind it is "" (or an empty list), so callers can test truthiness. Every href matches
 * /^#[\w\-./?=&%:,~]*$/ and never contains "undefined".
 *
 * Also: feedHref({theatre,country,topic,q,triage,src}), mapHref(...), instrumentHref(id), countryHref(id), scenarioHref(set, indicator),
 * storyHref(id), tvHref(scope), and the readers of those routes: parseQuery(hash), SAFE. Pure; runs in node for tests. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaStoryLinks = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const SAFE = /^#[\w\-./?=&%:,~]*$/;
  const enc = (v) => encodeURIComponent(String(v));
  const clean = (v) => (typeof v === "string" || typeof v === "number") && String(v).trim() ? String(v).trim() : "";
  const keep = (href) => (SAFE.test(href) && !/undefined|NaN|null/.test(href) ? href : "");

  /* Instruments the Markets tab can chart (data/commodities.json series ids) and the section each belongs to. */
  const INSTRUMENTS = {
    brent: ["Brent crude", "commodities"], wti: ["WTI crude", "commodities"], "dubai-crude": ["Dubai crude", "commodities"],
    ttf: ["Dutch TTF gas", "commodities"], jkm: ["Asian LNG", "commodities"], "japan-lng": ["LNG (Japan landed)", "commodities"], "henry-hub": ["Henry Hub gas", "commodities"],
    wheat: ["Wheat", "commodities"], gold: ["Gold", "commodities"], silver: ["Silver", "commodities"], copper: ["Copper", "commodities"],
    urea: ["Urea", "commodities"], "fed-upper": ["Fed funds rate", "commodities"], iorb: ["IORB", "commodities"], sofr: ["SOFR", "commodities"],
  };
  /* Map presets that exist in map.js; the layer a tag opens on. */
  const PRESETS = ["default", "overview", "risk", "conflict", "shipping", "energy", "military", "all", "minimal"];
  const TAG_LAYER = { Shipping: "shipping", Conflict: "conflict", Energy: "energy", Markets: "energy", Sanctions: "conflict", Military: "military" };
  const WINDOWS = [["6h", 6], ["24h", 24], ["48h", 48], ["72h", 72], ["7d", 168]];
  /* The Situation timeline exists for three topics only. */
  const SITUATION = { hormuz: "hormuz", gulf: "hormuz", redsea: "redsea" };

  const feedHref = (f = {}) => {
    const parts = [];
    for (const k of ["theatre", "topic", "country", "src", "triage", "q"]) {
      const v = clean(f[k]);
      if (v) parts.push(k + "=" + enc(k === "country" ? v.toUpperCase() : v));
    }
    return "#wires" + (parts.length ? "?" + parts.join("&") : "");
  };
  const storyHref = (id) => (/^[A-Za-z0-9_-]{1,40}$/.test(String(id || "")) ? "#wires/story/" + id : "");
  const countryHref = (id) => (/^[A-Za-z]{2}$/.test(String(id || "")) ? "#scorecards/" + String(id).toUpperCase() : "");
  const theatreHref = (id) => (/^[a-z][a-z0-9-]{1,20}$/.test(String(id || "")) ? "#theatres/" + id : "");
  const tvHref = (scope) => (/^[a-z][a-z0-9-]{1,20}$/.test(String(scope || "")) ? "#tv?scope=" + scope : "");
  const scenarioHref = (set, indicator) => (/^[a-z][a-z0-9-]{1,30}$/.test(String(set || ""))
    ? "#scenarios?set=" + set + (clean(indicator) ? "&indicator=" + enc(indicator) : "") : "");

  function instrumentHref(id) {
    const key = String(id || "").toLowerCase();
    if (!/^[a-z0-9-]{2,30}$/.test(key)) return "";
    if (INSTRUMENTS[key]) return "#markets/chart/" + key;
    if (/^(?:index|equity|idx)/.test(key)) return "#markets/indices";
    return "#markets/commodities";
  }
  const instrumentLabel = (id, fallback) => (INSTRUMENTS[String(id).toLowerCase()] || [])[0] || fallback || String(id).toUpperCase();

  function windowFor(first, now) {
    const t = Date.parse(first || "");
    if (!Number.isFinite(t)) return "24h";
    const hours = Math.max(0, ((now || Date.now()) - t) / 36e5);
    return (WINDOWS.find(([, h]) => hours <= h) || WINDOWS[WINDOWS.length - 1])[0];
  }
  /* #map/<window>/<preset>/<lat>,<lon>,<zoom>?event=<id>; the map reads the part before "?" as before. */
  function mapHref({ lat, lon, zoom, layer, window: win, event } = {}) {
    const la = Number(lat), lo = Number(lon), z = Number(zoom);
    if (!Number.isFinite(la) || !Number.isFinite(lo) || Math.abs(la) > 85 || Math.abs(lo) > 180) return "";
    const zz = Number.isFinite(z) && z >= 0 && z <= 18 ? z : 5.5;
    const preset = PRESETS.includes(layer) ? layer : "default";
    const w = WINDOWS.some(([k]) => k === win) ? win : "24h";
    const e = storyHref(event) ? "?event=" + event : "";
    return `#map/${w}/${preset}/${la.toFixed(2)},${lo.toFixed(2)},${zz.toFixed(1)}${e}`;
  }
  const layerFor = (story) => {
    const geo = (story.impact && story.impact.geo) || {};
    // A chokepoint theatre opens on its own layer (shipping); elsewhere the story's topic picks it.
    if (PRESETS.includes(geo.layer) && geo.layer !== "default") return geo.layer;
    return TAG_LAYER[story.tag] || "default";
  };

  /* The query part of a hash as an object: "#map/24h/x?event=ab" -> {event:"ab"}. */
  function parseQuery(hash) {
    const i = String(hash || "").indexOf("?");
    const out = {};
    if (i < 0) return out;
    for (const pair of String(hash).slice(i + 1).split("&")) {
      const [k, ...v] = pair.split("=");
      if (!k) continue;
      try { out[k] = decodeURIComponent(v.join("=")); } catch { out[k] = v.join("="); }
    }
    return out;
  }

  function forStory(story, opts = {}) {
    const s = story && typeof story === "object" ? story : {};
    const impact = s.impact && typeof s.impact === "object" ? s.impact : {};
    const id = clean(s.eventId) || clean(s.key);
    const theatreId = clean(impact.theatre) || clean(s.theatre);
    const geo = impact.geo && typeof impact.geo === "object" ? impact.geo : null;
    const out = {
      id: storyHref(id) ? id : "",
      story: storyHref(id),
      theatreId: /^[a-z][a-z0-9-]{1,20}$/.test(theatreId) ? theatreId : "",
      feed: "", theatre: "", map: "", markets: "", instruments: [], scenario: "", scenarios: [], situation: "", tv: "",
      countries: [], follow: { story: storyHref(id) ? id : "", theatre: "", countries: [], entities: [] }, changes: "",
    };
    if (out.theatreId) {
      out.feed = feedHref({ theatre: out.theatreId });
      out.theatre = theatreHref(out.theatreId);
      out.follow.theatre = out.theatreId;
      if (SITUATION[out.theatreId]) {
        const at = clean(s.first) && Number.isFinite(Date.parse(s.first)) ? "?at=" + enc(new Date(Date.parse(s.first)).toISOString()) : "";
        out.situation = keep("#situation/" + SITUATION[out.theatreId] + "/7d" + at);
      } else if (s.tag === "Sanctions") out.situation = "#situation/sanctions/7d";
    }
    if (geo) out.map = keep(mapHref({ lat: geo.lat, lon: geo.lon, zoom: geo.zoom, layer: layerFor(s), window: windowFor(s.first, opts.now), event: out.id }));
    const tvScope = clean(impact.tv);
    out.tv = tvScope && tvScope !== "all" ? tvHref(tvScope) : tvScope === "all" ? "#tv" : "";
    const seen = new Set();
    for (const m of Array.isArray(impact.markets) ? impact.markets : []) {
      const mid = clean(m && m.id).toLowerCase();
      if (!mid || seen.has(mid)) continue;
      seen.add(mid);
      const href = keep(instrumentHref(mid));
      if (href) out.instruments.push({ id: mid, label: instrumentLabel(mid), why: clean(m.why), href });
    }
    /* A markets story with no named instrument still has a destination: the Gulf indices. */
    if (!out.instruments.length && s.tag === "Markets") out.instruments.push({ id: "indices", label: "Gulf indices", why: "Regional equity indices", href: "#markets/indices" });
    out.markets = out.instruments.length ? out.instruments[0].href : "";
    const sc = new Set();
    for (const x of Array.isArray(impact.scenarios) ? impact.scenarios : []) {
      if (!x || !clean(x.set)) continue;
      const k = x.set + "|" + (x.indicator || "");
      if (sc.has(k)) continue;
      sc.add(k);
      const href = keep(scenarioHref(x.set, x.indicator));
      if (href) out.scenarios.push({ set: x.set, indicator: clean(x.indicator), direction: x.direction === "lower" ? "lower" : "raise", href });
    }
    out.scenario = out.scenarios.length ? out.scenarios[0].href : "";
    const iso = (Array.isArray(impact.countries) ? impact.countries : Array.isArray(s.countries) ? s.countries : []).map((c) => String(c || "").toUpperCase());
    for (const c of [...new Set(iso)].filter((c) => /^[A-Z]{2}$/.test(c))) {
      out.countries.push({ id: c, profile: countryHref(c), feed: feedHref({ country: c }) });
      out.follow.countries.push(c);
    }
    out.follow.entities = (Array.isArray(impact.entities) ? impact.entities : Array.isArray(s.entities) ? s.entities : [])
      .filter((e) => typeof e === "string" && e.trim() && e.length <= 60).slice(0, 6);
    /* The Changes log lists material events only (attacks on GCC states, Gulf shipping and energy, rate decisions, designations). */
    out.changes = out.id && s.material && s.material.kind ? "#overview/changes?event=" + out.id : "";
    return out;
  }

  /* A story-shaped object for a place that has no news event of its own (a Situation topic, a theatre), so the same links resolve.
     `taxonomy` is MenaTaxonomy (or anything with theatre(id) -> {map:{lat,lon,zoom,layer}, tvScope}). */
  function theatreStory(id, taxonomy, extra = {}) {
    const t = taxonomy && taxonomy.theatre ? taxonomy.theatre(id) : null;
    if (!t) return { ...extra, theatre: String(id || ""), impact: { theatre: String(id || "") } };
    return { ...extra, theatre: id, impact: { theatre: id, geo: t.map ? { lat: t.map.lat, lon: t.map.lon, zoom: t.map.zoom, layer: t.map.layer } : null, tv: t.tvScope || "" } };
  }

  /* The watchlist group and value behind each follow target, for MenaWatchlist.toggle. */
  const followTarget = (kind, value) => ({ theatre: "theatres", country: "countries", entity: "keywords" }[kind] ? { group: { theatre: "theatres", country: "countries", entity: "keywords" }[kind], value } : null);

  return { for: forStory, feedHref, mapHref, instrumentHref, instrumentLabel, scenarioHref, storyHref, countryHref, theatreHref, tvHref,
    windowFor, parseQuery, followTarget, theatreStory, SAFE, INSTRUMENTS, PRESETS };
});
