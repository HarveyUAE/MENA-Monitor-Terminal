/* The Gulf situation, first thing on Today: can ships get through, what it costs, how exposed each state is, what changed and
   what could come next. Everything here is worded by rule from published data files; no text is generated in the browser. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id), arr = v => Array.isArray(v) ? v : [];
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
  const DAY = 864e5;
  const day = t => { const n = Date.parse(String(t).length === 10 ? t + "T12:00:00Z" : t); return Number.isFinite(n) ? new Date(n).toLocaleDateString("en-GB", {day:"numeric", month:"short", timeZone:"Asia/Dubai"}) : ""; };
  const date = t => day(t).replace(" ", "\u00a0");   // in running text, a day and its month stay on one line
  const clock = t => new Date(t).toLocaleTimeString("en-GB", {hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"});
  const list = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);
  const band = n => n >= 1 ? [2.5, 4, 6, 8, 10].findIndex(max => n <= max) + 1 : 0;   // the bands of country-risk.js

  const GATES = [
    {id:"hormuz", own:"strait", name:"Strait of Hormuz", short:"Hormuz", flow:"Strait of Hormuz", dark:"crossings", at:[56.25, 26.57], tag:[10, -52]},
    {id:"babelmandeb", own:"bab", name:"Bab el-Mandeb", short:"Bab el-Mandeb", flow:"Bab el-Mandeb Strait", dark:"babCrossings", at:[43.33, 12.58], tag:[16, -26]},
    {id:"suez", name:"Suez Canal", short:"Suez", flow:"Suez Canal", at:[32.33, 30.0], tag:[12, -12]},
  ];
  // The chokepoint ladder every page uses (Methodology): the label, its tone, and how a sentence says it.
  const LADDER = {Open:["ok", "open"], Conditional:["mid", "open with conditions"], Restricted:["bad", "restricted"], Closed:["bad", "closed"]};
  // Where UKMTO places an attack, and where the count sits on the map.
  const WATERS = [
    {id:"gulf", name:"the Gulf", re:/Arabian Gulf|Persian Gulf/i, at:[50.6, 27.6], gate:"hormuz"},
    {id:"strait", name:"the strait", re:/Strait of Hormuz/i, at:[54.4, 26.35], gate:"hormuz"},
    {id:"oman", name:"the Gulf of Oman", re:/Gulf of Oman/i, at:[60.3, 24.7], gate:"hormuz"},
    {id:"bab", name:"the strait", re:/Bab|Mandeb/i, at:[43.33, 12.58], gate:"babelmandeb"},
    {id:"redsea", name:"the Red Sea", re:/Red Sea/i, at:[40.6, 16.6], gate:"babelmandeb"},
    {id:"aden", name:"the Gulf of Aden", re:/Aden/i, at:[48.0, 12.9], gate:"babelmandeb"},
  ];
  const STATES = [
    {id:"IR", name:"Iran", geo:"Iran", re:/\b(?:Iran(?!(?:ian)?[- ](?:backed|aligned|allied|Kurdish))|Tehran|IRGC|Isfahan|Bushehr|Kharg)/i},
    {id:"SA", name:"Saudi Arabia", geo:"Saudi Arabia", re:/\b(?:Saudi|Riyadh|Jeddah|Yanbu|Dammam|Jubail|Jazan|Jizan)/i, route:"Red Sea pipeline"},
    {id:"AE", name:"UAE", geo:"United Arab Emirates", re:/\b(?:UAE|Emirat|Dubai|Abu Dhabi|Fujairah|Khor Fakkan|Sharjah)/i, route:"Fujairah pipeline"},
    {id:"IQ", name:"Iraq", geo:"Iraq", re:/\b(?:Iraq|Basra|Baghdad|Kurdistan|Erbil|Kirkuk)/i, route:"almost none"},
    {id:"KW", name:"Kuwait", geo:"Kuwait", re:/\bKuwait/i, route:"none"},
    {id:"QA", name:"Qatar", geo:"Qatar", re:/\b(?:Qatar|Doha|Ras Laffan)/i, route:"none"},
    {id:"BH", name:"Bahrain", geo:"Bahrain", re:/\b(?:Bahrain|Manama)/i, route:"none"},
    {id:"OM", name:"Oman", geo:"Oman", re:/(?<!Gulf of )\bOman(?!i? Sea)|\b(?:Muscat|Khasab|Sohar|Duqm|Salalah)\b/i, fixed:"Ports outside the strait"},
    {id:"YE", name:"Yemen", geo:"Yemen", re:/\b(?:Yemen|Sana'?a|Taiz|Aden\b|Hodeidah|Ras Isa|Marib|Mocha)/i, fixed:"On Bab el-Mandeb"},
  ];
  const SCORES = [["security", "Security"], ["political", "Politics"], ["macro", "Economy"], ["energy", "Energy"], ["fx", "Currency"], ["credit", "Credit"]];

  const data = {}, tried = new Set(); let asked = false;
  const read = name => (window.menaSiteJson ? window.menaSiteJson(name, {maxAgeMs:6e4}) : fetch(name).then(r => r.ok ? r.json() : Promise.reject(r.status))).catch(() => null);
  const FILES = {desk:"data/desk.json", feed:"data/feed.json", geo:"map/shapes.json", flows:"data/portwatch.json", notices:"data/situation.json", oil:"data/hormuz-exposure.json", prices:"data/commodities.json", quotes:"data/market-quotes.json", escalation:"data/escalation.json"};
  // Fetched when first needed: the detail files when the reader first points at, or opens, a country or strait.
  const LATER = {deck:{bab:"data/bab-exposure.json", freight:"data/shipping.json"}, military:{gps:"data/layers/gps.json"}, energy:{cables:"data/layers/cables.geojson", breakeven:"data/fiscal-breakevens.json"},
    detail:{bypass:"data/bypass-routes.json", bab:"data/bab-exposure.json", week:"data/country-week.json", travel:"data/travel-advice.json", net:"data/connectivity.json", economy:"data/country-indicators.json", breakeven:"data/fiscal-breakevens.json"}}, wanted = new Set();
  const want = group => { if (LATER[group] && !wanted.has(group)) { wanted.add(group); load(LATER[group]); } };
  /** Each file shows as soon as it arrives, so one slow file holds nothing else back. A failed file keeps its last good copy. */
  function load(files = Object.assign({}, FILES, ...[...wanted].map(g => LATER[g]))) {
    for (const [key, name] of Object.entries(files)) read(name).then(v => { if (v) data[key] = v; tried.add(key); if (key === "desk") asked = true; if (key === "escalation") warChanged(); soon(); });
  }
  /* The Scenarios page (index.html) redraws when an escalation starts, ends or goes stale. */
  let war = ""; const warChanged = () => { const e = window.MenaAnswers?.escalation(data.escalation), now = e ? `${e.set} ${e.since}` : ""; if (now !== war) { war = now; document.dispatchEvent(new Event("mena:escalation")); } };
  let frame = 0; const soon = () => { frame ||= setTimeout(() => { frame = 0; render(); }, 60); };
  const none = words => window.menaDeskNone?.(words) || words;   // says so when the file has failed or is still loading
  const dated = (what, at) => window.MenaProv?.stale?.(what, at) === "dated" ? "Out of date. " : "";
  const col = (name, id) => arr(data.desk?.cols?.[name]).find(row => row?.[0] === id)?.[1];

  /** Ship attacks UKMTO recorded in the last seven days, one per notice number, by water. */
  function attacks(now = Date.now()) {
    const seen = new Map();
    for (const e of arr(data.feed?.events)) {
      const m = /^UKMTO #(\d+) · Attack · (.+)$/.exec(e.title || ""), at = Date.parse(e.first);
      if (m && now - at < 7 * DAY && at <= now) seen.set(m[1], WATERS.find(w => w.re.test(m[2]))?.id || "other");
    }
    const by = {}; for (const id of seen.values()) by[id] = (by[id] || 0) + 1;
    return {known:now - Date.parse(data.feed?.lastSuccessfulCheck) < 6 * 36e5, total:seen.size, by};   // a feed that has stopped is not a quiet week
  }
  function gates() {
    const points = col("snapshot", "latest")?.chokepoints || {}, hits = attacks();
    return GATES.map(g => {
      const p = points[g.id] || {}, row = arr(data.flows?.rows).find(r => r.name === g.flow), dark = data.flows?.[g.dark];
      const age = Date.now() - Date.parse(p.assessedAt), step = LADDER[p.ladder], known = !!step && age < 36 * 36e5;
      const waters = WATERS.filter(w => w.gate === g.id && hits.by[w.id]);
      return {...g, says:step?.[1], known, assessedAt:p.assessedAt, tone:known ? step[0] : "none", word:known ? p.ladder : "Not assessed today",
        share:row?.usual > 0 && Number.isFinite(row.current) ? Math.round(row.current / row.usual * 100) : null, row, dark, hits:waters.reduce((n, w) => n + hits.by[w.id], 0), waters, way:p.diversion?.t || "", insurance:p.insurance};
    });
  }

  /** Where the attacks around a strait were: "4 in the strait, 6 in the Gulf and 5 in the Gulf of Oman". */
  function around(g) { const by = attacks().by, near = [...g.waters].sort((a, b) => (b.id === g.own) - (a.id === g.own)); return near.length ? list(near.map(w => `${by[w.id]} in ${w.name}`)) : "none"; }
  /** A daily price from the last close before the war, as on Markets, to the delayed quote where there is one. */
  const PREWAR = "2026-02-27", BEGAN = "2026-02-28", QUOTES = {brent:"BZ"};
  function priceSeries(id) {
    const all = arr(arr(data.prices?.series).find(s => s.id === id)?.observations).filter(o => o?.[1] > 0), base = all.filter(o => o[0] <= PREWAR).at(-1); if (!base) return [];
    const obs = all.filter(o => o[0] >= base[0]), q = window.MenaObservations?.quote?.(null, data.quotes?.[QUOTES[id]]), age = q ? Date.now() - q.at * 1000 : -1;
    // The same rule as the Brent tile: a quote up to four days old, unless a later close is out. Its day is the Dubai day.
    if (!(age >= 0 && age <= 4 * DAY) || new Date(q.at * 1000).toISOString().slice(0, 10) < obs.at(-1)[0]) return obs;
    const at = new Date(q.at * 1000 + 4 * 36e5).toISOString().slice(0, 10);
    return [...obs.filter(o => o[0] < at), [at, q.price, "quote"]];
  }
  /** The latest Brent price, its date and its move since the war began, or nothing when it is over a week old. */
  function brentMove() {
    const v = priceSeries("brent"), last = v.at(-1);
    return v.length > 1 && Date.now() - Date.parse(last[0]) < 8 * DAY ? {now:last[1], at:last[0], live:last[2] === "quote", move:(last[1] / v[0][1] - 1) * 100} : null;
  }
  /** Which war the page means, while the published scenarios still treat it as one. */
  function warDay() {
    const s = col("scenarios", "iran"); if (!/\bwar\b/i.test(s?.title || "")) return "";
    return `Day ${Math.floor((Date.now() + 4 * 36e5 - Date.parse(BEGAN)) / DAY) + 1} of the US–Iran war`;
  }
  function verdict(all) {
    const hits = attacks(), bad = all.filter(g => g.known && g.tone !== "ok"), fine = all.filter(g => g.known && g.tone === "ok");
    const strikes = window.MenaAnswers?.strikes(data.escalation) || "";   // during an escalation this is the headline, and the straits move below it
    if (!all.some(g => g.known)) return strikes ? {head:strikes, sub:asked ? "No current assessment of the straits." : ""} : asked ? {head:"No current assessment of the straits.", sub:"The figures below carry their own dates."} : {head:"Reading the situation…", sub:""};
    const recent = Date.now() - Date.parse(data.flows?.through) < 14 * DAY, says = g => `${g.short} is ${g.says}${g.tone === "bad" && recent && g.share != null ? `, at ${g.share}% of usual tracked ships` : ""}`;
    const head = (bad.length ? bad.map(says).join("; ") : "The straits are open") + "." + (hits.known && hits.total ? ` ${hits.total} ship ${hits.total === 1 ? "attack" : "attacks"} reported by UKMTO in seven days.` : "");
    const top = STATES.map(s => ({...s, v:level(s.id)})).filter(s => s.v?.n === 5), up = top.filter(s => s.v.was).sort((a, b) => a.v.changedAt < b.v.changedAt ? 1 : -1)[0], oil = brentMove();
    const parts = strikes ? [head] : [];
    // The level sentence is left out while it does not yet name everywhere the strikes are falling.
    const behind = strikes && arr(data.escalation.theatres).some(id => Object.values(OWN).includes(id) && !top.some(s => OWN[s.id] === id));
    if (top.length && !behind) parts.push(`${list(top.map(s => s.name))} ${top.length === 1 ? "is" : "are"} at the highest risk level, 5 of 5${up ? `${top.length === 1 ? ", up" : `; ${up.name} rose`}${top.length === 1 ? ` from ${up.v.was}` : " to it"} on ${day(up.v.changedAt)}` : ""}.`);
    if (fine.length && bad.length) parts.push(list(fine.map(says)) + ".");
    if (oil) parts.push(`Brent ${oil.live ? "is" : "closed at"} $${oil.now.toFixed(2)}${oil.live ? "" : ` on ${day(oil.at)}`}, ${oil.move >= 0 ? "up" : "down"} ${Math.abs(oil.move).toFixed(1)}% since the war began.`);
    return {head:strikes || head, sub:parts.join(" ")};
  }
  /** The published country score: the six dimensions at the release's own weights, with its past values. */
  function score(id) {
    const release = col("scorecards", "latest"), c = card(id), w = release?.weights || {}, keys = Object.keys(w);
    if (!c || !keys.length || !keys.every(k => c[k] >= 1)) return null;
    const tenth = n => Math.floor((Math.round(n * 100) + 5) / 10) / 10, now = tenth(keys.reduce((n, k) => n + c[k] * w[k], 0)), past = arr(release.history).filter(h => h.o?.[id] >= 1).map(h => [h.d, h.o[id]]);
    const first = past[0], change = first ? Math.round((now - tenth(first[1])) * 10) / 10 : 0;
    return {now, past, change, since:first?.[0], band:band(now)};
  }
  /** The risk level of a country, 1 calm to 5 active conflict: the theatre scale, from the same review. Iran and Iraq are
      theatres of their own; the review rates the others one by one. A level more than three days old is not shown as current. */
  const LEVELS = ["Not assessed", "Calm", "Watch", "Elevated", "High", "Active conflict"], OWN = {IR:"iran", IQ:"iraq"};
  function level(id) {
    const snap = col("snapshot", "latest"), r = OWN[id] ? snap?.theatres?.[OWN[id]] : snap?.states?.[id], n = Number(r?.level), at = r?.assessedAt;
    if (!(n >= 1 && n <= 5) || !(Date.now() - Date.parse(at) < 3 * DAY)) return null;
    const was = Number(r.prev), moved = was >= 1 && was !== n && Date.now() - Date.parse(r.changedAt) < 7 * DAY;
    return {n, at, own:r.own >= 1 && r.own < n ? r.own : 0, word:LEVELS[n], line:r.line || "", refs:arr(r.refs), was:moved ? was : 0, changedAt:r.changedAt, say:moved ? `${n > was ? "Up" : "Down"} from ${was} on ${day(r.changedAt)}` : ""};
  }
  /** The worst case most likely to reach a country: of the scenario sets it is exposed to, the bad outcome with the highest probability. */
  const SETS = {iran:"US and Iran", redsea:"Red Sea and the Houthis"}, EXPOSED = {iran:["IR", "IQ", "KW", "QA", "BH", "AE", "SA", "OM"], redsea:["SA", "YE"]};
  function threat(id) {
    return Object.keys(SETS).filter(set => EXPOSED[set].includes(id)).flatMap(set => {
      const s = col("scenarios", set), cases = arr(s?.cases).filter(c => Number.isFinite(c.prob)), worst = cases.filter(c => c.color === "r4" || c.color === "r5").sort((a, b) => b.prob - a.prob)[0]; if (!worst) return [];
      const past = arr(s.history).filter(h => Number.isFinite(h.p?.[worst.id])), last = Date.parse(past.at(-1)?.d), prior = past.filter(h => last - Date.parse(h.d) >= 7 * DAY).at(-1);
      return [{set, worst, trigger:arr(worst.raise).find(x => STATES.find(s => s.id === id).re.test(x)) || worst.raise?.[0], likely:[...cases].sort((a, b) => b.prob - a.prob)[0], move:prior ? worst.prob - prior.p[worst.id] : 0, since:prior?.d}];
    }).sort((a, b) => b.worst.prob - a.worst.prob)[0];
  }
  /** Why that scenario reaches the country: what it sends through the straits, or where it stands. */
  function reach(id, set) {
    if (id === "IR") return "It is a party to the war."; if (id === "YE") return "The war is fought on its soil.";
    if (id === "SA" && set === "redsea") return "Houthi fire reaches its cities, and Yanbu on the Red Sea is its way round Hormuz.";
    if (id === "OM") return "Its waters are one side of the strait; its main ports lie outside.";
    return "";   // the rest is listed under "How Hormuz reaches it"
  }
  const card = id => arr(col("scorecards", "latest")?.countries).find(c => c.id === id);

  /* ---------- the map ---------- */
  /** The same attacks as attacks(), where UKMTO published a position. Never placed by guess. */
  function shipMarks(now = Date.now()) {
    const at = new Map();
    for (const e of arr(data.notices?.events)) { const n = /^UKMTO #(\d+) · Attack · /.exec(e.title || "")?.[1], p = arr(e.reports).find(r => Array.isArray(r.position) && r.position.every(Number.isFinite))?.position; if (n && p) at.set(n, p); }
    return arr(data.feed?.events).flatMap(e => {
      const m = /^UKMTO #(\d+) · Attack · (.+)$/.exec(e.title || ""), t = Date.parse(e.first);
      return m && at.has(m[1]) && now - t < 7 * DAY && t <= now ? [{key:"ship" + m[1], at:at.get(m[1]), when:e.first, title:`Ship attacked, ${m[2].replace("Arabian Gulf", "Gulf")}`, source:`UKMTO notice ${m[1]}`}] : [];
    });
  }
  // A strike is placed only when the headline says something was hit in, on or near a named town, or names the thing hit there.
  const HIT = /\b(?:strikes?|struck|air ?strikes?|hits?|attack(?:s|ed)?|missiles?|drones?|shell(?:s|ed|ing)|intercept(?:s|ed)?|blasts?|explosions?|debris)\b/i;
  const NOT = /\b(?:den(?:y|ies|ied)|did not|warns?|vows?|threat\w*|could|may|would|plans?|condemn\w*|funeral|imports?|study|analys[it]\w*|tankers?|vessels?|ships?|shipowners?|anchorage|lorry|bus|deals?|seiz\w*|refus\w*|restor\w*|visits?|ambassador|awards?|says? it will|contrast|calls?|talks|recall\w*|anniversary|charged|sentenc\w*|arrest\w*|bets?|fears?|shows?|fireworks|forums?|rescue\w*|will|won['’]t|presses|anxious|briefs?|guide|blames?|examines?|gains|updates?|everything you|alleges|announces they|UKMTO)\b/i;
  const NEAR = "(?:in|on|near|at|over|towards?|targets?|targeting|targeted|hits?|hitting|struck|strikes?|rocks?|outside|around|shelling|shells|into|above|across|against|of)\\s+(?:(?:the|central|northern|southern|eastern|western|north|south|east|west|capital|[A-Z][\\w-]+['’]s|of|Saudi|Yemeni|Iraqi|Iranian|(?:residential|populated)\\s+areas\\s+(?:in|of))\\s+){0,3}";
  const THING = "(?:['’]s)?\\s+(?:(?:international|oil|power|military|air|main)\\s+)?(?:station|airport|port|refinery|palace|base|airbase|market|hospital|power|depot|suburbs?|province|region|areas?|attack|strikes?|blasts?|explosions?)\\b";
  const forms = new Map(), namedAs = n => { if (!forms.has(n)) { const t = n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); forms.set(n, new RegExp(`(?:${NEAR}|^)${t}(?![\\w-])|(?<![\\w-])${t}${THING}`)); } return forms.get(n); };
  function strikeAt(title, towns) {
    const text = title.replace(/(Saudi|Iranian|Iraqi|Yemeni) capital/, (_, c) => "in " + {Saudi:"Riyadh", Iranian:"Tehran", Iraqi:"Baghdad", Yemeni:"Sanaa"}[c]);
    if (!HIT.test(text) || NOT.test(text)) return null;
    return towns.find(([name, , , ...also]) => !/Sea|Strait|Gulf/.test(name) && [name, ...also].some(n => /^[A-Z]/.test(n) && text.includes(n) && namedAs(n).test(text)));
  }
  /** Attacks and interceptions on land in the last day that a report puts at a named town: one mark a place. */
  function strikeMarks() {
    const towns = arr(window.MENA_MAP_DATA?.places), end = towns.findIndex(p => p[0] === "Iran"), found = new Map();
    for (const e of arr(data.feed?.events)) {
      if (!/^(?:Conflict|Energy)$/.test(e.tag) || !HOME.has(e.origin) || !(e.severity >= 3) || !(Date.now() - Date.parse(e.newFactAt || e.last) < DAY)) continue;
      const town = strikeAt(e.title || "", towns.slice(0, end)); if (!town || town[2] > 31 && town[1] < 39) continue;   // the Levant is not on this page
      const mark = found.get(town[0]) || {key:"at" + town[0], name:town[0], at:[town[1], town[2]], items:[]}; mark.items.push({r:e, e}); found.set(town[0], mark);
    }
    return [...found.values()];
  }

  /* What each lens shows. One subject at a time; the terrain, the straits and the countries stay. */
  const LENSES = {
    conflict:["Conflict", () => [["hit", attacks().known ? `Ship attack, 7 days, UKMTO${unplaced()}` : ships.length ? "Ship attack with a published position; the full count is not available" : "Ship attacks: not available right now"], ["strike", "Attack or interception on land, 24 hours"], ["lane", "Shipping lane, approximate"], ["rim", "Risk level"]]],
    shipping:["Shipping", () => [["dots", `Each dot, 10 tracked ships a week: dim is usual, bright is the week to ${day(data.flows?.through)}`], ["ring", `Port: ring is usual, disc is the week to ${day(data.flows?.ports?.through)}`], ["hit", "Ship attack, 7 days"]]],
    energy:["Energy and cables", () => [["oil", "Oil terminal or plant"], ["gas", "Gas"], ["pipe", "Pipeline"], ["cable", "Undersea cable (TeleGeography, CC BY-NC-SA)"], ["chip", "Oil through Hormuz in 2025, million barrels a day"]]],
    military:["Military", () => [["us", "US base"], ["base", "Other base"], ["nuke", "Nuclear site"], ["jam", "GPS interference, 6 hours"], ["strike", "Attack or interception, 24 hours"], ["hit", "Ship attack, 7 days"]]],
  };
  const PORT_AT = {"Jebel Ali":[55.03, 25.01], Dammam:[50.2, 26.5], Hamad:[51.62, 25.0], "Ras Laffan":[51.58, 25.91], "Umm Qasr":[47.95, 30.03], "Bandar Abbas (Shahid Rajaee)":[56.21, 27.15], Fujairah:[56.36, 25.17], "Khor Fakkan":[56.36, 25.36], Sohar:[56.63, 24.5], Salalah:[54.0, 16.95], Jeddah:[39.15, 21.45]};
  const unplaced = () => { const n = attacks().total - shipMarks().length; return n > 0 ? ` (${n} not placed)` : ""; };
  let lens = "conflict", marks = new Map();
  /** The marks of the lens, each with the words its card shows. */
  function marksOf(all) {
    const D = window.MENA_MAP_DATA || {}, own = STATES.find(s => s.id === picked), gate = GATES.find(g => g.id === picked), out = [], inOwn = at => !own || window.MenaGulfMap.within(own.id, at, data.geo), add = m => { if (m.kind === "town" || !out.some(o => Math.hypot(o.at[0] - m.at[0], o.at[1] - m.at[1]) < .09)) out.push(m); };
    if (lens === "military" || lens === "conflict" && own) for (const p of arr(D.bases)) if (lens === "military" || inOwn([p[1], p[2]])) add({key:"ba" + p[0], kind:/^US/.test(p[3]) ? "baseus" : "base", at:[p[1], p[2]], name:p[0].replace(/ \(.*\)| Air Base| Support Base| naval base/g, ""), title:p[0], say:p[3]});
    if (lens === "shipping" || gate) for (const r of arr(data.flows?.ports?.rows)) if (PORT_AT[r.name]) { const n = r.name.replace(/ \(.*/, ""), pc = Math.round(r.current / r.usual * 100); add({key:"port" + n, kind:"port", at:PORT_AT[r.name], name:n, more:gate || own ? `${r.current} ships a week, usually ${r.usual}` : `${pc}% of usual`, now:r.current, usual:r.usual, title:n, say:`${r.current} ships in the week to ${day(data.flows.ports.through)}. The ${data.flows.ports.year} average was ${r.usual}; the week before, ${r.prior}.`}); }
    if (lens === "energy" || gate) for (const p of arr(D.energy)) add({key:"en" + p[0], kind:/LNG|gas/i.test(p[0] + p[3]) ? "gas" : "oil", at:[p[1], p[2]], name:p[0].replace(/ (terminals?|port|processing)$/, ""), title:p[0], say:p[3]});
    if (lens === "military") for (const p of arr(D.nuclear)) add({key:"nu" + p[0], kind:"nuclear", at:[p[1], p[2]], name:p[0].replace(/ (nuclear|enrichment|\().*/, ""), title:p[0], say:p[3]});
    if (picked) { const towns = arr(D.places), end = towns.findIndex(p => p[0] === "Iran"); for (const p of towns.slice(0, end)) if (!/Sea|Strait|Gulf|Mandeb|Lebanon|Golan|Bank/.test(p[0]) && inOwn([p[1], p[2]])) add({kind:"town", at:[p[1], p[2]], name:p[0]}); }
    return out;
  }
  let shown = "", flying = false, hits = [], ships = [];
  function drawMap(all) {
    const box = $("gnMap"), M = window.MenaGulfMap; if (!data.geo?.states || !M) { if (tried.has("geo") && !box.firstChild) put("gnMap", `<p class="empty">The map could not be loaded.</p>`); return; } if (flying) return;
    const cw = Math.round(box.clientWidth), small = cw < 520, ch = Math.round(cw * (small ? .8 : .575)); if (!cw) return;
    const now = Date.now(); hits = strikeMarks();
    ships = shipMarks().map(m => ({...m, day:back(m.when), fresh:now - Date.parse(m.when) < DAY, age:(now - Date.parse(m.when)) / DAY}));
    const oil = id => arr(data.oil?.countries).find(x => x.id === id)?.total;
    const rows = STATES.map(s => { const v = level(s.id), o = oil(s.id); return {id:s.id, name:s.name, chip:lens === "conflict" ? v && String(v.n) : lens === "energy" && o ? o.toFixed(1) : "", band:v?.n}; });
    // The label counts only what UKMTO places in the strait itself; attacks in the waters around it are the dots.
    const line = g => { const n = attacks().by[g.own] || 0; return `${g.known ? g.word : "Not assessed"}${lens === "conflict" ? (n && attacks().known ? ` · ${n} of ${attacks().total} attacks, 7 days` : "") : lens === "shipping" && g.share != null ? ` · ${g.share}% of usual tracked ships` : ""}`; };
    const D = window.MENA_MAP_DATA, near = ([lo, la]) => lo > 29 && lo < 67 && la > 10 && la < 38, sites = marksOf(all), lines = [], cells = [];
    if (lens === "energy" || picked === "hormuz") for (const p of arr(D?.pipelines)) if (p[2].some(near)) lines.push({kind:"pipe", d:p[2]});
    if (lens === "energy") for (const f of arr(data.cables?.features)) for (const part of f.geometry.type === "MultiLineString" ? f.geometry.coordinates : [f.geometry.coordinates]) if (part.some(near)) lines.unshift({kind:"cable", d:part.filter((p, i) => near(p) || near(part[i - 1] || p) || near(part[i + 1] || p))});
    if (lens === "military" && now - Date.parse(data.gps?.generatedAt) < DAY / 4) for (const f of arr(data.gps.features)) { const p = f.properties, m = {key:"gps" + p.id, ring:f.geometry.coordinates[0], level:p.level, title:"GPS interference", say:`${p.bad} of ${p.total} aircraft here lost accurate GPS in the last ${data.gps.windowHours} hours.`}; cells.push(m); }
    marks = new Map([...sites, ...cells].filter(m => m.key).map(m => [m.key, m]));
    const north = !picked ? [...(lens === "conflict" || lens === "military" ? hits.filter(m => m.at[1] > 31).map(m => ({at:m.at, words:m.name, pick:m.at[0] > 46 ? "IR" : "IQ", hover:m.key})) : []), ...(lens === "military" ? [{at:[51.6, 34], words:`${arr(D?.nuclear).filter(p => /^Iran/.test(p[3]) && p[2] > 31).length} nuclear sites in Iran`, pick:"IR", hover:"IR"}] : [])] : [];
    const html = M.draw({lens, north, shapes:data.geo, picked, gates:all.map(g => ({...g, line:line(g)})), states:rows, ships:lens === "energy" && !picked ? [] : ships, strikes:lens === "energy" || lens === "shipping" && !picked ? [] : hits, sites, lines, cells, cw, ch});
    box.querySelector(".empty")?.remove(); if (box.querySelector("svg") && shown !== picked) { flying = true; shown = picked; M.fly(box, M.view(picked, data.geo, cw, ch), () => { flying = false; drawMap(gates()); returnFocus(); }); return; }
    shown = picked; put("gnMap", html); $("gnBack").hidden = !picked;
    put("gnKey", [...LENSES[lens][1](), ...(GATES.some(g => g.id === picked) && lens !== "shipping" ? [["ring", "Port: ring is usual traffic, disc is now"]] : [])].map(([k, words]) => `<b><i class="k-${k}"></i>${words}</b>`).join(""));
  }
  function lenses() {
    return Object.entries(LENSES).map(([id, [name]]) => `<button type="button" data-maplens="${id}" aria-pressed="${id === lens}">${name}</button>`).join("");
  }
  /** Ship attacks over the last week, in the seven 24-hour steps up to now, so they add up to the headline's count. Pointing at
      a step picks out its own marks on the map. */
  const back = t => Math.floor((Date.now() - Date.parse(t)) / DAY);
  function daily() {
    const n = Array(7).fill(0), a = attacks(), seen = new Map(); if (!a.known) return "";
    for (const e of arr(data.feed?.events)) { const m = /^UKMTO #(\d+) · Attack · /.exec(e.title || ""), b = back(e.first); if (m && b >= 0 && b < 7) seen.set(m[1], b); }
    for (const b of seen.values()) n[b]++;
    const top = Math.max(1, ...n), end = b => day(new Date(Date.now() - b * DAY).toISOString());
    return `<span>Ship attacks a day</span>${[6, 5, 4, 3, 2, 1, 0].map(b => { const words = `${b ? `${end(b + 1)} to ${end(b)}` : "Last 24 hours"}: ${n[b]} ship ${n[b] === 1 ? "attack" : "attacks"}`; return `<button type="button" data-day="${b}" aria-label="${words}" title="${words}"><b>${n[b]}</b><i style="block-size:${n[b] ? Math.max(3, Math.round(n[b] / top * 12)) : 2}px"></i></button>`; }).join("")}`;
  }
  const oneDay = d => document.querySelectorAll("#gnMap .ship").forEach(x => x.classList.toggle("is-dim", !!d && String(ships.find(m => m.key === x.dataset.hover)?.day) !== d));

  /* ---------- a glance: the news of whatever the pointer or the keyboard is on ---------- */
  const PLACE = {hormuz:/Hormuz|Gulf of Oman|Fujairah|Khasab|Larak|Bandar Abbas/i, babelmandeb:/\bBab[ -]|Mandeb|Red Sea|Gulf of Aden|Houthis? .*\b(?:ship|vessel|tanker)|Ras Isa/i, suez:/Suez|SUMED|Sukhna/i};
  /** Latest reports on a place: the headline names it, or it is one of at most three countries the report is about. */
  function newsOf(id, n = 3) {
    const re = STATES.find(s => s.id === id)?.re || PLACE[id], sea = {hormuz:"hormuz", babelmandeb:"redsea"}[id], all = reports().filter(({r}) => !NOTICE.test(r.title || "")), weight = ({r, e}) => Number(e.severity || 0) + ((r.title || "").search(re) <= 12) + (/Conflict|Shipping/.test(e.tag) ? .5 : 0), named = all.filter(({r, e}) => re.test(r.title || "") || sea && e.tag === "Shipping" && e.origin === sea).sort((a, b) => weight(b) - weight(a)), also = all.filter(({r, e}) => !re.test(r.title || "") && arr(e.countries).includes(id) && e.countries.length <= 3);
    const got = [...named, ...also].filter(({e}) => !(e.tag === "Markets" && Number(e.severity) < 4)), known = new Set(got.map(({r}) => r.eventId));   // then older reports still in the feed, newest first
    if (got.length < n) for (const e of arr(data.feed?.events).filter(e => HOME.has(e.origin) && !known.has(e.eventId) && !NOTICE.test(e.title) && Number(e.severity) >= 3 && re.test(e.title || "")).sort((a, b) => Date.parse(b.last) - Date.parse(a.last))) got.push({r:e, e});
    // and last, the week's serious headlines on the country, each with its day
    if (got.length < n) for (const [d, rows] of Object.entries(data.week?.countries?.[id] || {}).sort().reverse()) for (const x of arr(rows)) if (!got.some(({r, past}) => window.MenaEvents?.alike?.((r || past).title, x.title))) got.push({past:{...x, d}});
    return got.slice(0, n);
  }
  const noNews = country => `<p>${country && !data.week ? tried.has("week") ? "Older reports could not be loaded." : "Loading…" : "No recent report."}</p>`;   // a file that failed is not a quiet week
  const brief = ({r, e, past}) => { if (past) return `<li>${esc(past.title)}<span>${past.outlets > 1 ? `${past.outlets} outlets, ` : ""}${day(past.d)}</span></li>`; const [word, tone] = trust(e); return `<li>${esc(r.title)}<span><i class="t-${tone}" aria-hidden="true"></i>${esc(word)}, ${esc(e.tag || "Other")}, ${ago(r.newFactAt || r.last)} ago</span></li>`; };
  const ago = t => { const m = Math.max(1, Math.round((Date.now() - Date.parse(t)) / 6e4)); return m < 60 ? m + "m" : m < 48 * 60 ? Math.round(m / 60) + "h" : Math.round(m / 1440) + "d"; };
  let over = "", still = false;
  function glance(id, from) {
    if (id === over) return; over = id || ""; if (id) want("detail");
    const tip = $("gnTip"), s = STATES.find(x => x.id === id), g = GATES.find(x => x.id === id) && gates().find(x => x.id === id), ship = ships.find(x => x.key === id), hit = hits.find(x => x.key === id), mark = marks.get(id);
    document.querySelectorAll("#gulfNow .is-over").forEach(x => x.classList.remove("is-over"));
    if (/^set:/.test(id || "")) { tip.hidden = true; for (const c of EXPOSED[id.slice(4)] || []) document.querySelectorAll(`#gnMap .land[data-hover="${c}"], #gnStates [data-pick="${c}"]`).forEach(x => x.classList.add("is-over")); return; }
    if (!s && !g && !ship && !hit && !mark || (id === picked && id)) { tip.hidden = true; return; }
    document.querySelectorAll(`#gulfNow [data-hover="${CSS.escape(id)}"], #gnStates [data-pick="${CSS.escape(id)}"]`).forEach(x => x.classList.add("is-over"));
    const v = s && level(s.id), news = s || g ? newsOf(id, 2) : hit ? hit.items.slice(0, 3) : [];
    const head = s ? `<b>${esc(s.name)}</b>${v ? `<em style="background:var(--lv${v.n});color:var(--lv${v.n}-ink)">${v.n}</em><small>${v.word}${v.say ? `. ${v.say}` : ""}</small>` : ""}`
      : g ? `<b>${esc(g.name)}</b><small class="t-${g.tone}">${esc(g.word)}</small>` : ship || mark ? `<b>${esc((ship || mark).title)}</b>` : `<b>${esc(hit.name)}</b><small>${hit.items.length} ${hit.items.length === 1 ? "report" : "reports"} of an attack or interception in 24 hours</small>`;
    const facts = g ? `<p>${g.share != null ? `${g.share}% of the ${esc(g.row.usualYear)} average for tracked ships, week to ${day(data.flows.through)}. ` : ""}${g.id !== "suez" && attacks().known ? `Ship attacks reported by UKMTO in seven days: ${around(g)}.` : ""}</p>` : ship ? `<p>${day(ship.when)}, ${clock(ship.when)} Dubai. ${esc(ship.source)}.</p>` : mark ? `<p>${esc(mark.say)}</p>` : s ? lensFacts(s) : "";
    tip.innerHTML = `<header>${head}</header>${facts}${news.length ? `<ul>${news.map(brief).join("")}</ul>` : s || g ? noNews(s) : ""}`;
    tip.hidden = false; place(tip, id);
  }
  /** The week's serious reports on a country, a square a day: darker is more serious. */
  function weekStrip(id) {
    const days = [...arr(data.week?.days)].reverse(), rows = data.week?.countries?.[id] || {}; if (!days.length) return "";
    const top = days.map(d => Math.max(0, ...arr(rows[d]).map(x => x.level || 0))), n = top.filter(l => l >= 4).length;
    return `<p class="gn-week"><span aria-hidden="true">${days.map((d, i) => `<i title="${day(d)}"${top[i] ? ` style="background:var(--lv${top[i]})"` : ""}></i>`).join("")}</span><small>Serious news on ${n} of the last 7 days</small></p>`;
  }
  /** Under the name of a country: what the chosen lens has on it. */
  function lensFacts(s) {
    const o = arr(data.oil?.countries).find(x => x.id === s.id), v = level(s.id), t = threat(s.id), rows = [];
    if (lens === "shipping") for (const r of arr(data.flows?.ports?.rows)) if (s.re.test(r.name) || HOMEPORT[r.name.replace(/ \(.*/, "")] === s.id) rows.push([r.name.replace(/ \(.*/, ""), `${r.current} ships a week, usually ${r.usual}`]);
    if (lens === "energy") { if (o) rows.push(["Through Hormuz", `${o.total.toFixed(1)} mb/d in 2025`], ["Way round", s.route || "not viable"]); const b = data.breakeven?.estimates?.[s.id]; if (b) rows.push(["Budget balances at", `$${b.toFixed(0)} oil (IMF, ${vintage()})`]); }
    if (lens === "military") { const l = data.travel?.countries?.[s.id]?.us?.level, n = arr(window.MENA_MAP_DATA?.bases).filter(p => s.re.test(p[3] || "") && /^US/.test(p[3])).length; if (n) rows.push(["US bases shown", n]); if (l) rows.push(["US travel advice", `Level ${l} of 4`]); }
    if (lens === "conflict" && t) rows.push(["Worst case for it", `${t.worst.name}, ${t.worst.prob}%`]);
    return (lens === "conflict" && v?.line ? `<p>${esc(v.line)}</p>` : "") + (rows.length ? `<dl class="gn-facts">${rows.map(([a, b]) => `<div><dt>${esc(a)}</dt><dd>${esc(b)}</dd></div>`).join("")}</dl>` : "") + (lens === "conflict" ? weekStrip(s.id) : "");
  }
  const vintage = () => { const d = Date.parse(data.breakeven?.vintage + "-01"); return Number.isFinite(d) ? new Date(d).toLocaleDateString("en-GB", {month:"short", year:"numeric", timeZone:"UTC"}) : ""; };
  const HOMEPORT = {"Jebel Ali":"AE", Fujairah:"AE", "Khor Fakkan":"AE", Dammam:"SA", Jeddah:"SA", Hamad:"QA", "Ras Laffan":"QA", "Umm Qasr":"IQ", "Bandar Abbas":"IR", Sohar:"OM", Salalah:"OM"};
  /** Put the card in the corner of the map that covers least of what it describes. */
  function place(tip, id) {
    const box = $("gnMap").getBoundingClientRect(), mark = document.querySelector(`#gnMap [data-hover="${CSS.escape(id)}"]`)?.getBoundingClientRect() || {left:0, right:0, top:0, bottom:0};
    const w = tip.offsetWidth, h = tip.offsetHeight, m = {l:mark.left - box.left, r:mark.right - box.left, t:mark.top - box.top, b:mark.bottom - box.top};
    const spots = [[12, 12], [box.width - w - 12, 12], [12, box.height - h - 12], [box.width - w - 12, box.height - h - 56]].map(([x, y]) => { const cover = Math.max(0, Math.min(x + w, m.r) - Math.max(x, m.l)) * Math.max(0, Math.min(y + h, m.b) - Math.max(y, m.t)); return {x, y, cost:cover * 10 + Math.hypot(x + w / 2 - (m.l + m.r) / 2, y + h / 2 - (m.t + m.b) / 2)}; }).sort((a, b) => a.cost - b.cost);
    tip.style.left = spots[0].x + "px"; tip.style.top = Math.max(8, spots[0].y) + "px";
  }

  /* ---------- tables ---------- */
  let picked = "";
  /* How a closed Hormuz reaches each state: what it sends through, what goes round and where that is weak, its ports now, and the
     oil price its budget needs. Each figure keeps its own date; they are never added up into a score. */
  const CARRIES = {SA:"Saudi crude", AE:"UAE crude", IQ:"Iraqi crude", IR:"Iranian crude"};
  const oilOf = id => arr(data.oil?.countries).find(x => x.id === id), portName = r => r.name.replace(/ \(.*/, "");
  const portsOf = id => arr(data.flows?.ports?.rows).filter(r => HOMEPORT[portName(r)] === id && r.usual > 0 && Number.isFinite(r.current));
  const portDate = () => { const t = data.flows?.ports?.through; return Date.now() - Date.parse(t) < 21 * DAY ? day(t) : ""; };
  const roundOf = s => s.route ? s.route[0].toUpperCase() + s.route.slice(1) : s.id === "IR" ? "Not viable" : s.fixed || "";
  /** Ports inside the strait against their usual week, as one share. */
  function inside(id) {
    const rows = portsOf(id).filter(r => r.group === "Inside Hormuz"), usual = rows.reduce((n, r) => n + r.usual, 0);
    return portDate() && usual ? Math.round(rows.reduce((n, r) => n + r.current, 0) / usual * 100) : null;
  }
  const meter = (pc, color) => `<i class="gn-bar" aria-hidden="true"><i style="inline-size:${Math.min(100, Math.max(0, pc))}%;background:${color}"></i></i>`;
  const left = pc => pc < 34 ? "var(--bad)" : pc < 67 ? "var(--amber)" : "var(--good)";   // how much of normal remains
  const tip = (...lines) => `data-tip="${esc(lines.filter(Boolean).join("\n"))}"`;
  /** Who a strait reaches, a row a state: what depends on it, and how much of normal is left. A row opens the state. */
  function reached(gate) {
    if (gate === "babelmandeb") {
      if (!data.bab) return `<p class="empty">${tried.has("bab") ? "Not available right now." : "Loading…"}</p>`;
      const rows = arr(data.bab.countries).map(c => {
        const port = c.port && portDate() && portsOf(c.id).find(r => portName(r) === c.port), now = port ? port.current : c.now, usual = port ? port.usual : c.usual, pc = usual > 0 && Number.isFinite(now) ? Math.round(now / usual * 100) : null;
        return {...c, pc, measure:port ? `${c.port} ship calls, to ${portDate()}` : c.measure, period:port ? `of a usual week` : c.period};
      });
      return `<div class="gn-rows is-bab"><p aria-hidden="true"><span>Country</span><span>What is exposed</span><span>Latest, against before</span></p><ul>${rows.map(c => `<li>${STATES.some(s => s.id === c.id) ? `<button type="button" data-pick="${esc(c.id)}"` : `<a href="#scorecards/${esc(c.id)}"`} ${tip(c.name, c.text, c.pc == null ? "" : `${c.measure}: ${c.pc}% ${c.period}`, c.source[0])}><b>${esc(c.name)}</b><span>${esc(c.needs)}</span><em>${c.pc == null ? "<small>No current figure</small>" : `<span>${meter(c.pc, left(c.pc))}<b>${c.pc}%</b></span><small>${esc(c.measure)}, ${esc(c.period)}</small>`}</em>${STATES.some(s => s.id === c.id) ? "</button>" : "</a>"}</li>`).join("")}</ul><p class="gn-src"><small>Sources: ${rows.flatMap(c => c.port ? [["IMF PortWatch", "https://portwatch.imf.org/"]] : [c.source]).map(([name, url]) => /^https:/.test(url) ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(name.replace(/^.*, via /, ""))}</a>` : esc(name)).join(", ")}</small></p></div>`;
    }
    if (!data.oil) return `<p class="empty">${tried.has("oil") ? "Not available right now." : "Loading…"}</p>`;
    const rank = s => ["none", "almost none"].includes(s.route) ? 0 : s.id === "IR" ? 1 : s.route ? 2 : 3, top = Math.max(...arr(data.oil.countries).map(c => c.total));
    const rows = STATES.filter(s => oilOf(s.id) || s.id === "OM").sort((a, b) => rank(a) - rank(b) || (oilOf(b.id)?.total || 0) - (oilOf(a.id)?.total || 0));
    return `<div class="gn-rows"><p aria-hidden="true"><span>Country</span><span>Oil sent, mb/d</span><span>Port calls vs usual</span><span>Way round</span></p><ul>${rows.map(s => {
      const o = oilOf(s.id)?.total, pc = inside(s.id), way = s.id === "OM" ? "Not needed" : roundOf(s).replace(/ pipeline$/, "");
      return `<li><button type="button" data-pick="${s.id}" ${tip(s.name, o ? `${o.toFixed(1)} million barrels a day through Hormuz in ${data.oil.year}, before the war (IEA)` : "Its main ports lie outside the strait", pc == null ? "No tracked port inside the strait" : `Ports inside: ${portsOf(s.id).filter(r => r.group === "Inside Hormuz").map(r => `${portName(r)} ${r.current}, usually ${r.usual}`).join("; ")}, week to ${portDate()}`, `Way round: ${s.id === "OM" ? "not needed" : roundOf(s)}`)}><b>${esc(s.name)}</b><em>${o ? `<span>${meter(o / top * 100, "var(--data)")}<b>${o.toFixed(1)}</b></span>` : "<small>–</small>"}</em><em>${pc == null ? "<small>–</small>" : `<span>${meter(pc, left(pc))}<b>${pc}%</b></span>`}</em><span class="gn-way r${rank(s)}">${esc(way)}</span></button></li>`; }).join("")}</ul><p class="gn-src"><small>${data.oil?.year ? `Oil in ${data.oil.year}, before the war (IEA). ` : ""}– means none sent, or no tracked port inside the strait</small></p></div>`;
  }
  /** Ports as bars against their usual week, which is the full track. */
  const portBars = rows => `<ul class="gn-ports">${rows.map(r => { const pc = Math.round(r.current / r.usual * 100); return `<li><span>${esc(portName(r))}</span>${meter(pc, left(pc))}<b>${r.current} <small>of ${r.usual}</small></b></li>`; }).join("")}</ul>`;

  /* ---------- the panels under the map ---------- */
  let reachOf = "hormuz";
  function deck(all) {
    if (!$("gnFlow")) return;
    const oil = data.bab?.oil, max = Math.max(1, ...arr(oil?.rows).flatMap(r => [r.before, r.after])), at = n => (n / max * 100).toFixed(1);
    const dark = all.find(g => g.id === "hormuz")?.dark;
    put("gnFlow", `<ul class="gn-gates">${all.map(g => { const step = g.row ? g.row.current - g.row.prior : 0; return `<li><button type="button" data-pick="${g.id}" ${tip(g.name, g.row ? `${g.row.current} ships with signals on, week to ${day(data.flows.through)}; usually ${g.row.usual} (${g.row.usualYear})` : "No recent ship count", g.dark?.current ? `About ${g.dark.current} counting ships that go dark` : "", `Attacks in seven days: ${attacks().known ? around(g) : "no current count"}`)}><b>${esc(g.short)}</b><span class="t-${g.tone}">${esc(g.word)}</span>${g.share == null ? "<small>No recent count</small>" : `<i class="gn-bar" aria-hidden="true"><i class="t-${g.tone}" style="inline-size:${Math.min(100, g.share)}%"></i></i><small>${g.share}% of ${esc(g.row.usualYear)}<span class="gn-ships"> ships</span></small><small>${step ? `${Math.abs(step)} ${step > 0 ? "more" : "fewer"} in a week` : "No change in a week"}</small>`}</button></li>`; }).join("")}</ul>${all.some(g => g.share != null) ? `<p><small>Ships with signals on, week to ${date(data.flows.through)}, against that year’s average.${dark?.current && dark.prior ? ` With small craft and ships that go dark, Hormuz had about ${dark.current} in the week to ${date(dark.through)}, from ${dark.prior} the week before (${esc(dark.source || "tracker")}).` : ""}</small></p>` : ""}
      ${oil ? `<h3>Oil through each strait, ${[oil.before, oil.after].map(span => `<span class="gn-span">${esc(span)}</span>`).join(" to ")}</h3><ul class="gn-shift">${oil.rows.map(r => `<li ${tip(GATES.find(g => g.id === r.id).name, `${r.before} million barrels a day in ${oil.before}`, `${r.after} million in ${oil.after}`, oil.source[0])}><span>${GATES.find(g => g.id === r.id).short}</span><i aria-hidden="true"><i class="ln" style="inset-inline-start:${at(Math.min(r.before, r.after))}%;inline-size:${at(Math.abs(r.after - r.before))}%"></i><i class="was" style="inset-inline-start:${at(r.before)}%"></i><i class="now" style="inset-inline-start:${at(r.after)}%"></i></i><b><small>${r.before} to</small> ${r.after}</b></li>`).join("")}</ul><p><small>Million barrels a day. ${esc(oil.source[0])}</small></p>` : ""}`);
    put("gnReach", `<div class="gn-tabs" role="group" aria-label="Strait">${["hormuz", "babelmandeb"].map(id => `<button type="button" data-reach="${id}" aria-pressed="${id === reachOf}">${GATES.find(g => g.id === id).short}</button>`).join("")}</div>${reached(reachOf)}`);
    const ports = arr(data.flows?.ports?.rows).filter(r => r.usual > 0 && Number.isFinite(r.current)), top = 160;
    put("gnPorts", ports.length && portDate() ? `${[["Inside Hormuz", /^Inside/], ["Outside Hormuz and Red Sea", /^Outside|^Red/]].map(([group, re]) => { const rows = ports.filter(r => re.test(r.group)).sort((a, b) => a.current / a.usual - b.current / b.usual); return rows.length ? `<div><h3>${group}</h3><ul class="gn-lanes">${rows.map(r => { const pc = Math.round(r.current / r.usual * 100), s = STATES.find(s => s.id === HOMEPORT[portName(r)]); return `<li><button type="button" data-pick="${s?.id || ""}" ${tip(`${portName(r)}, ${s?.name || ""}`, `${r.current} ships in the week to ${portDate()}`, `Usually ${r.usual} (${data.flows.ports.year}); the week before, ${r.prior}`)}><span>${esc(portName(r))}</span><i aria-hidden="true"><i style="inline-size:${Math.min(100, pc / top * 100)}%;background:${left(pc)}"></i></i><b>${pc}%</b></button></li>`; }).join("")}</ul></div>` : ""; }).join("")}<p><small>Ship calls, week to ${portDate()}. The line marks a usual week of ${esc(data.flows.ports.year)}. IMF PortWatch</small></p>` : `<p class="empty">${tried.has("flows") ? "No recent port count." : "Loading…"}</p>`);
    put("gnCost", costs(all) || `<p class="empty">${tried.has("prices") ? "Not available right now." : "Loading…"}</p>`);
  }
  /* A line chart that answers to the pointer, a finger or the arrow keys with the values of one day. */
  const plots = {};
  const plot = (id, t, rows, fmt) => { plots[id] = {t, rows, fmt}; return `data-plot="${id}" tabindex="0"`; };
  function note(text, x, y, spoken) {
    const el = $("gnNote"); if (!text) { el.hidden = true; return; }
    const [head, ...lines] = text.split("\n"); el.setAttribute("aria-live", spoken ? "polite" : "off");
    el.innerHTML = `<b>${esc(head)}</b>${lines.map(l => `<span>${esc(l)}</span>`).join("")}`; el.hidden = false;
    const w = el.offsetWidth, h = el.offsetHeight; el.style.left = Math.max(8, Math.min(document.documentElement.clientWidth - w - 8, x + 14)) + "px"; el.style.top = (y + 16 + h > innerHeight - 8 ? Math.max(8, y - h - 12) : y + 16) + "px";
  }
  function readout(el, n, spoken) {
    const p = plots[el.dataset.plot]; if (!p) return; n = Math.max(0, Math.min(p.t.length - 1, n)); el.dataset.n = n;
    const f = (p.t[n] - p.t[0]) / (p.t.at(-1) - p.t[0]); let cur = el.querySelector(".gn-cur"); if (!cur) { cur = document.createElement("i"); cur.className = "gn-cur"; el.append(cur); } cur.style.insetInlineStart = f * 100 + "%";
    const box = el.getBoundingClientRect(); note([day(new Date(p.t[n]).toISOString()), ...p.rows.map(r => `${r.name ? r.name + ": " : ""}${p.fmt(r.v[n])}`)].join("\n"), box.left + f * box.width, box.top + box.height / 2, spoken);
  }
  const quiet = () => { note(""); document.querySelectorAll(":is(#gulfNow, #gnDeck) .gn-cur").forEach(x => x.remove()); document.querySelectorAll(":is(#gulfNow, #gnDeck) [data-n]").forEach(x => delete x.dataset.n); };
  function reaches(s) {
    const o = oilOf(s.id); if (!o && s.id !== "OM") return "";
    const route = CARRIES[s.id] && arr(data.bypass?.groups).flatMap(g => arr(g.routes)).find(r => r.carries === CARRIES[s.id]), be = data.breakeven?.estimates?.[s.id], oil = brentMove(), end = t => String(t).replace(/\.$/, "") + ".";
    const rows = [
      o && ["Oil", `${o.total.toFixed(1)} million barrels a day crossed in ${esc(data.oil.year)}, before the war. <small>IEA</small>`],
      o?.lng && ["Gas", `Before the war: ${esc(o.lng[0].toLowerCase() + o.lng.slice(1))} <small>IEA</small>`],
      ["Way round", route ? `${s.id === "IR" ? "Not a viable one, says the IEA. " : ""}${esc(route.name)}: ${esc(end(route.now))} <small>${day(route.asOf)}</small>` : s.route === "none" ? "None. No pipeline takes its oil round the strait." : o ? `${esc(roundOf(s))}. <small>${tried.has("bypass") ? "Details unavailable" : "Loading details…"}</small>` : "Its main ports lie outside the strait."],
      route?.limit && ["Weak point", esc(route.limit)],
      ...[["Inside Hormuz", "Ports inside"], ["Outside Hormuz", "Ports outside"]].map(([group, label]) => { const rows = portsOf(s.id).filter(r => r.group === group); return portDate() && rows.length && [label, `${portBars(rows)}<small>Ships in the week to ${portDate()}, of a usual week</small>`]; }),
      be && ["Budget", `Forecast before the war to balance at $${be.toFixed(0)} oil in ${esc(data.breakeven.year)} <small>(IMF, ${vintage()})</small>.${oil ? ` Brent was $${oil.now.toFixed(0)} on ${day(oil.at)}.` : ""}${o ? " A higher price helps only on oil that gets out." : ""}`],
    ].filter(Boolean);
    return `<h3>How Hormuz reaches it</h3><dl class="gn-how">${rows.map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("")}</dl>`;
  }
  /** The same for Bab el-Mandeb, for the two states here that depend on it. */
  function babReaches(s) {
    const c = arr(data.bab?.countries).find(x => x.id === s.id); if (!c || c.port && !portDate()) return "";   // a state with a way round has its weak point named above
    const rows = portsOf(s.id).filter(r => r.group === "Red Sea"), pc = c.usual ? Math.round(c.now / c.usual * 100) : 0;
    return `<h3>How Bab el-Mandeb reaches it</h3>${c.port ? "" : `<p>${esc(c.text)} <small>${/^https:/.test(c.source[1]) ? `<a href="${esc(c.source[1])}" target="_blank" rel="noopener">${esc(c.source[0])}</a>` : esc(c.source[0])}</small></p>`}${pc ? `<ul class="gn-ports"><li><span>${esc(c.measure)}</span>${meter(pc, left(pc))}<b>${pc}%</b></li></ul><small>${esc(c.period)}</small>` : ""}${rows.length && portDate() ? `${portBars(rows)}<small>Ships in the week to ${portDate()}, of a usual week</small>` : ""}`;
  }
  function strait(g) {
    const routes = arr(data.bypass?.groups).flatMap(x => arr(x.routes)), hits = attacks();
    const news = newsOf(g.id, 4), oilOut = data.flows?.oilOut, seen = g.id === "hormuz" && oilOut?.current > 0 && Date.now() - Date.parse(oilOut.through) < 5 * DAY, out = seen ? `<h3>Oil seen leaving</h3><p>${(oilOut.current / 1e6).toFixed(1)} million barrels a day on ${oilOut.tankers} tankers, week to ${day(oilOut.through)}. A low estimate: most large tankers hide their signal.</p>` : "", now = (re, name) => { const r = routes.find(x => re.test(x.name)); return r ? `<li><b>${name}</b> ${esc(String(r.now).replace(/\.$/, ""))} <small>${day(r.asOf)}</small></li>` : ""; };
    const fuj = portDate() && portsOf("AE").find(r => r.name === "Fujairah");
    const why = arr(col("snapshot", "latest")?.chokepoints?.[g.id]?.criteria).filter(c => !g.row || !/PortWatch|^The tracker/.test(c.t)).slice(0, 3);   // the ship counts are above
    return `<p class="gn-big"><b class="t-${g.tone}">${esc(g.word)}</b></p>
      ${g.row ? `<h3>Traffic</h3><i class="gn-bar" aria-hidden="true"><i class="t-${g.tone}" style="inline-size:${Math.min(100, g.share)}%"></i></i><p><b>${g.share}%</b> of the ${esc(g.row.usualYear)} average: ${g.row.current} ships with signals on, week to ${day(data.flows.through)}.${g.dark?.current ? ` About ${g.dark.current} counting ${g.id === "hormuz" ? "small craft and " : ""}ships that go dark, week to ${day(g.dark.through)}.` : ""}</p>` : `<p>No recent ship count.</p>`}
      <h3>Ship attacks around it in seven days</h3><p>${hits.known ? esc(around(g)).replace(/^\w/, c => c.toUpperCase()) : "No current count"}. <small>UKMTO</small></p>
      ${g.id === "suez" ? "" : `<h3>Who it reaches</h3>${reached(g.id)}`}
      ${news.length ? `<h3>Latest developments</h3><ul class="gn-list">${news.map(item).join("")}</ul>` : ""}
      ${out}
      <h3>Way round</h3>${g.id === "hormuz" ? `<ul>${now(/Fujairah/, "Fujairah line:")}${fuj ? `<li><b>Fujairah port:</b> ${fuj.current} ships, usually ${fuj.usual} <small>week to ${portDate()}</small></li>` : ""}${now(/East.West/, "Yanbu line:")}</ul>` : `<p>${esc(g.way)}</p>`}
      ${why.length ? `<h3>Why this status</h3><ul>${why.map(c => `<li>${/^https?:/.test(c.url || "") ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.t)}</a>` : esc(c.t)}</li>`).join("")}</ul>` : ""}
      <p class="gn-go"><a href="#markets/chokepoints">All chokepoint data</a></p>`;
  }
  /** What the review says of a country. The strait's part is left out where the line above has given it. */
  const told = v => v?.own ? v.line.replace(/ ?The Strait of Hormuz, on its coast.*$/, "") : v?.line;
  function country(s) {
    const c = card(s.id), v = level(s.id), all = score(s.id), t = threat(s.id); if (!c && !v) return `<p>${none("No current assessment.")}</p>`;
    const news = newsOf(s.id, 5), want = arr(c?.up).slice(0, 2), ease = arr(c?.down).slice(0, 2), bar = ([k, label]) => `<li title="${esc(c.why?.[k] || "")}"><span>${label}</span><i class="gn-bar" aria-hidden="true"><i style="inline-size:${c[k] * 10}%;background:var(--lv${Math.min(5, Math.ceil(c[k] / 2))})"></i></i><b>${c[k]}</b></li>`;
    const eco = k => data.economy?.indicators?.[k]?.values?.[s.id], adv = data.travel?.countries?.[s.id]?.us?.level, net = data.net?.countries?.[s.id];
    const glanceAt = [["Position", s.id === "YE" ? s.fixed : ""], [`GDP growth ${data.economy?.year || ""}`, eco("growth") != null ? `${eco("growth") > 0 ? "+" : "−"}${Math.abs(eco("growth"))}% (IMF forecast)` : ""], ["US travel advice", adv ? `Level ${adv} of 4` : ""], ["Internet", net?.share != null ? net.state === "normal" ? "Normal" : `${net.share}% of usual` : ""]].filter(r => r[1]);
    return `<div class="gn-big"><b class="gn-level" style="background:var(--lv${v?.n || 1});color:var(--lv${v?.n || 1}-ink)"${v ? "" : " hidden"}>${v?.n || ""}</b><span>${v ? v.word : "Risk level not assessed"}<small>${v ? `${v.say ? v.say + ". " : ""}Level ${v.n} of 5, assessed ${day(v.at)} ${clock(v.at)} Dubai` : ""}</small></span></div>
      ${v?.own ? `<p id="gnOwn"><b>Held at ${v.n} by the Strait of Hormuz,</b> on its coast or its way to sea. On its own incidents it would be ${v.own}.</p>` : ""}
      ${told(v) ? `<p>${esc(told(v))}${v.refs.length ? ` <small>${v.refs.slice(0, 3).filter(r => /^https?:/.test(r.url || "")).map(r => `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(String(r.publisher || "Source").replace(/ \(via .*\)/, ""))}</a>`).join(", ")}</small>` : ""}</p>` : ""}
      ${v ? `<p class="gn-go"><button type="button" class="btn sm" data-level-alert="level:${s.id}">${v.n < 5 ? "Set an alert if it rises" : "Set an alert if it falls"}</button></p>` : ""}
      ${weekStrip(s.id)}
      ${t ? `<section class="gn-threat"><h3>The worst case most likely to reach it</h3><p><b>${esc(t.worst.name)}</b><strong>${t.worst.prob}%</strong></p><i class="gn-bar" aria-hidden="true"><i style="inline-size:${t.worst.prob}%;background:var(--bad)"></i></i><p>The chance of this scenario by ${esc(String(col("scenarios", t.set)?.horizon || "").split(/ – | - /).at(-1))}${t.move ? `, ${t.move > 0 ? "up" : "down"} ${Math.abs(t.move)} points since ${day(t.since)}` : ""}. ${esc(reach(s.id, t.set))}</p>${t.trigger ? `<p>Likelier if: ${esc(t.trigger)}.</p>` : ""}${t.likely.id !== t.worst.id ? `<p><small>Likeliest outcome now: ${esc(t.likely.name)}, ${t.likely.prob}%.</small></p>` : ""}</section>` : ""}
      ${reaches(s)}${babReaches(s)}
      <h3>Latest developments</h3>${news.length ? `<ul class="gn-list">${news.map(item).join("")}</ul>` : noNews(s)}
      ${c ? `<h3>Country profile</h3><p><small>Slower-moving strengths and weaknesses, each 1 to 10${all ? `; ${all.now.toFixed(1)} overall` : ""}. Reviewed ${day(col("scorecards", "latest")?.asOf)}.</small></p><ul class="gn-dims">${SCORES.map(bar).join("")}</ul>` : ""}
      <h3>Key facts</h3><dl class="gn-facts">${glanceAt.map(([a, b]) => `<div><dt>${esc(a)}</dt><dd>${esc(b)}</dd></div>`).join("")}</dl>
      ${want.length ? `<h3>Risk would rise on</h3><p>${esc(want.join("; "))}</p>` : ""}${ease.length ? `<h3>And fall on</h3><p>${esc(ease.join("; "))}</p>` : ""}
      <p class="gn-go"><a href="#scorecards/${s.id}">Full country profile</a></p>`;
  }
  function detail() {
    const el = $("gnDetail"), g = gates().find(x => x.id === picked), s = STATES.find(x => x.id === picked), on = !!(g || s);
    el.hidden = !on; $("gulfNow").classList.toggle("is-picked", on); document.querySelectorAll("#gulfNow .gn-home").forEach(x => { x.hidden = on; });
    if (on) put("gnDetail", `<h2 id="gnPick" tabindex="-1">${esc((g || s).name)}<button type="button" data-pick="">Close</button></h2><div class="gn-body">${g ? strait(g) : country(s)}</div>`);
    el.dataset.of = picked;
  }
  let from = null, fromList = false, fromPanel = "", refocus = "";
  /** After closing, the keyboard goes back to the country or strait it came from, once that is drawn again. */
  function returnFocus() { const el = refocus && (fromPanel && document.querySelector(`#${fromPanel} [data-pick="${refocus}"]`) || document.querySelector(`#gulfNow button[data-pick="${refocus}"], #gulfNow .gt[data-pick="${refocus}"]`)); if (el && !flying) { refocus = ""; el.focus({preventScroll:!fromPanel && (innerWidth >= 1200 || !fromList)}); } }
  const slug = s => s.name.toLowerCase().replace(/ /g, "-");
  function pick(id, opener) {
    quiet(); glance(""); still = true; if (id) { from = id; fromList = !!opener?.closest?.("#gnStates"); fromPanel = opener?.closest?.(".gn-deck .gn-in")?.id || (opener?.closest?.("#gnDetail") ? fromPanel : ""); want("detail"); } picked = id === picked ? "" : id;
    if (GATES.some(g => g.id === picked)) reachOf = picked === "hormuz" ? "babelmandeb" : "hormuz";   // the detail lists who this strait reaches; the panel shows the other
    render();
    if (picked && opener?.closest?.(".gn-deck") && innerWidth >= 1200) $("gulfNow").scrollIntoView({block:"start"});
    if (picked) { $("gnPick")?.focus({preventScroll:true}); if (innerWidth < 1200) (innerWidth >= 768 ? $("gnPick") || document.querySelector(".gn-stage") : document.querySelector(".gn-stage")).scrollIntoView({block:innerWidth >= 768 ? "center" : "start"}); else if (!opener?.closest?.(".gn-deck") && $("gnPick")?.getBoundingClientRect().top < (document.querySelector("header")?.getBoundingClientRect().bottom || 0)) $("gulfNow").scrollIntoView({block:"start"}); }
    else if (opener) { refocus = from; returnFocus(); }
    const part = /^#overview\/([a-z-]+)/.exec(location.hash)?.[1], strait = /^(?:hormuz|redsea|suez)$/.test(part), land = STATES.find(s => slug(s) === part)?.id; if (strait && !GATES.some(g => g.id === picked) || land && land !== picked) history.replaceState(history.state, "", "#overview");
  }
  /** What the war costs: two daily prices as lines from the week it began, two rates as before and now. */
  function costs(all) {
    const cell = (href, name, now, small, art) => `<div class="gn-price"><a href="${href}"><span>${name}</span><b>${now}</b></a>${art}<small>${small}</small></div>`;
    const series = priceSeries;
    const ratios = ["brent", "jkm"].flatMap(id => { const obs = series(id); return obs.map(o => o[1] / obs[0][1]); }), low = Math.min(1, ...ratios), high = Math.max(1.01, ...ratios), Y = n => (38 - (n - low) / (high - low) * 36).toFixed(1);   // one scale for both: the change since the war began
    const price = (id, name, unit) => {
      const obs = series(id), last = obs.at(-1); if (obs.length < 3) return "";
      const move = (last[1] / obs[0][1] - 1) * 100, t = obs.map(o => Date.parse(o[0])), v = obs.map(o => o[1]), lo = Math.min(...v), hi = Math.max(...v);
      const pts = v.map((n, i) => `${((t[i] - t[0]) / (t.at(-1) - t[0]) * 200).toFixed(1)},${Y(n / v[0])}`).join(" ");
      return cell("#markets/commodities", name, `$${last[1].toFixed(2)}`, `$${obs[0][1].toFixed(2)} before the war, ${move >= 0 ? "+" : "−"}${Math.abs(move).toFixed(1)}% to ${date(last[0])}`, `<figure ${plot(id, t, [{v}], n => `$${n.toFixed(2)} ${unit}, ${n >= v[0] ? "+" : "−"}${Math.abs(Math.round((n / v[0] - 1) * 100))}% since ${day(obs[0][0])}`)} role="group" aria-label="${name} since ${day(obs[0][0])}: from $${v[0].toFixed(2)} to $${v.at(-1).toFixed(2)}, between $${lo.toFixed(2)} and $${hi.toFixed(2)}. Arrow keys read each day."><svg viewBox="0 0 200 40" preserveAspectRatio="none" aria-hidden="true"><path class="grid" d="M0 ${Y(1)}H200"/><polyline points="${pts}"/></svg></figure>`);
    };
    const pair = (was, now) => `<span class="gn-pair" aria-hidden="true"><i style="inline-size:${was / now * 100}%"></i><i style="inline-size:100%"></i></span>`;
    const box = arr(data.freight?.rates).find(r => r.id === "genoa"), risk = /(\d+(?:\.\d+)?)[-–](\d+(?:\.\d+)?)%.*?about (\d+(?:\.\d+)?)% pre-war.*?(\d{1,2} \w{3})\)/.exec(all.find(g => g.id === "hormuz")?.insurance?.t || "");
    return price("brent", "Brent crude", "a barrel") + price("jkm", "Asian LNG", "per MMBtu") +
      (box?.basePrice > 0 ? cell("#markets/shipping", `${esc(box.title)} box`, `$${box.price.toLocaleString("en-GB")}`, `$${box.basePrice.toLocaleString("en-GB")} before the war, ${date(box.asOf)}`, pair(box.basePrice, Math.max(box.price, box.basePrice))) : "") +
      (risk ? cell("#markets/chokepoints", "Hormuz war-risk cover", `${risk[1]}–${risk[2]}%`, `of hull value; ${risk[3]}% before the war, ${esc(risk[4])}`, pair(+risk[3], +risk[2])) : "");
  }
  function states() {
    return STATES.map(s => ({...s, v:level(s.id)})).sort((a, b) => (b.v?.n || 0) - (a.v?.n || 0) || (score(b.id)?.now || 0) - (score(a.id)?.now || 0)).map(({id, name, v}) =>
      `<li><button type="button" data-pick="${id}" aria-pressed="${picked === id}" aria-label="${name}, ${v ? `level ${v.n} of 5, ${v.word}${v.say ? `. ${v.say}` : ""}${v.own ? `. Held there by Hormuz, ${v.own} on its own incidents` : ""}` : "not assessed"}"><span>${name}</span><b>${v ? v.n : "–"}${v?.was ? `<span> ${v.n > v.was ? "▲" : "▼"} from ${v.was}</span>` : ""}</b><i class="gn-steps" aria-hidden="true">${[1, 2, 3, 4, 5].map(k => `<i${k <= (v?.n || 0) ? ` style="background:var(--lv${v.n})"` : ""}></i>`).join("")}</i><small>${v ? v.word : "Not assessed"}</small></button></li>`).join("");
  }
  /** What the score means and when it was set. */
  function scale() {
    const at = STATES.map(s => level(s.id)?.at).filter(Boolean).sort().at(-1); if (!at) return none("No current levels.");
    return `1 calm to 5 active conflict. Automated. Assessed ${day(at)} ${clock(at)} Dubai`;
  }
  /** Theatres at the two highest levels that the map does not show, so a war off its edge is not missed. */
  const ELSEWHERE = {levant:"Israel and Gaza", lebanon:"Lebanon and Syria", sudan:"Sudan", turkey:"Turkey", libya:"Libya and Maghreb", nile:"Egypt and Horn"};
  function beyond() {
    const rows = Object.entries(ELSEWHERE).map(([id, name]) => ({id, name, ...col("snapshot", "latest")?.theatres?.[id]})).filter(r => r.level >= 4 && Date.now() - Date.parse(r.assessedAt) < 3 * DAY).sort((a, b) => b.level - a.level);
    return lifted() + (rows.length ? `<a href="#overview/elsewhere">Beyond the map, ${rows.length} more ${rows.length === 1 ? "theatre" : "theatres"} at 4 or 5</a>` : "");   // named, with reasons, in Elsewhere in the region
  }
  /** The countries Hormuz alone holds up, and what each would be without it: "Hormuz sets the level of UAE, ...: on their own incidents ...". */
  const and = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  function lifted() {
    const up = STATES.map(s => ({name:s.name, v:level(s.id)})).filter(r => r.v?.own); if (!up.length) return "";
    const by = [...new Set(up.map(r => r.v.own))].sort().map(n => `${and(up.filter(r => r.v.own === n).map(r => r.name))} ${n}`);
    const at = [...new Set(up.map(r => r.v.n))];
    return `<span id="gnLifted">Hormuz keeps ${at.length === 1 ? `${["", "one", "two", "three", "four", "five", "six"][up.length] || up.length} at ${at[0]}` : "some levels up"}. On their own incidents: ${by.join(", ")}</span>`;
  }
  /** How far a report can be trusted, in a few words: [words, tone, explanation]. */
  function trust(e) {
    const v = e?.evidence || {}, n = v.independentCount || v.newsrooms || 0;
    const against = !v.contestChecked && window.MenaNewsEvidence?.dispute?.({title:e?.title, at:e?.last || e?.first}, data.feed?.items);
    if (v.status === "disputed" || against) return [v.contest?.state === "unresolved" ? "Unresolved" : "Disputed", "bad", against ? `Another report disputes this: ${against.title} (${against.source})` : v.label];
    if (v.official) return ["Official record", "ok", v.label];
    if (v.status === "confirmed") return [`Confirmed by ${n}`, "ok", v.label];
    if (window.MenaStoryCard?.normalizeEvidence?.(v, e?.title)?.ukmto) return ["Reported by UKMTO", "mid", v.label];
    if (v.partisanOnly || /state media|partisan/i.test(v.label || "")) return [v.sourceScope || "Partisan or state media only", "bad", v.label];
    if (v.status === "claimed") return ["Unconfirmed claim", "bad", v.label];
    if (v.status === "attributed") return ["One side's account", "mid", v.label];
    return n > 1 ? [`${n} newsrooms, unconfirmed`, "mid", v.label] : [arr(e?.sources).length > 1 ? "One original report" : "Single source", "mid", v.label];
  }
  const GRADES = {A:"completely reliable", B:"usually reliable", C:"fairly reliable", D:"not usually reliable", E:"unreliable", F:"reliability cannot be judged"};
  const HOME = new Set(["hormuz", "redsea", "gulf", "iran", "iraq"]), NOTICE = /^UKMTO #/;
  /** Reports of the last 24 hours on the Gulf, Iran, Iraq and the two straits, in the site's own order of importance. */
  let sorted = {};   // sorting the wire is the page's heaviest step: once a minute, or when the wire or the feed changes
  function reports() {
    const source = window.MenaEvents; if (!source?.ready?.()) return [];
    const minute = Math.floor(Date.now() / 6e4); if (sorted.minute === minute && sorted.today === source.today && sorted.feed === data.feed) return sorted.rows;
    const full = new Map(arr(data.feed?.events).map(e => [e.eventId, e]));
    const rows = source.today(400).map(r => ({r, e:full.get(r.eventId) || r})).filter(({r}) => HOME.has(r.origin || r.theatre) && Date.now() - Date.parse(r.newFactAt || r.last) < DAY);
    sorted = {minute, today:source.today, feed:data.feed, rows}; return rows;
  }
  function item({r, e, past}) {
    if (past) return `<li>${/^https?:/.test(past.url || "") ? `<a href="${esc(past.url)}" target="_blank" rel="noopener">${esc(past.title)}</a>` : esc(past.title)}<p class="gn-tags">${past.outlets > 1 ? `<span class="gn-tag">${past.outlets} outlets</span>` : ""}<time datetime="${esc(past.d)}">${day(past.d)}</time></p></li>`;
    const [word, tone, why] = trust(e), at = r.newFactAt || r.last, n = Number(e.severity), names = arr(e.sources), sev = n >= 3 ? (window.MenaStoryCard?.severityLabel?.(n) || "") + (tone === "ok" || word === "Reported by UKMTO" ? "" : " if confirmed") : "";
    const grade = Object.keys(e.grades || {}).map(g => g[0]).filter(g => GRADES[g]).sort()[0];
    return `<li data-event-id="${esc(r.eventId || r.key)}"><a href="${esc(window.MenaEvents.coverageHref(r) || "#wires")}">${/^(state|partisan)[a-z ]* media only$/i.test(word) && names[0] ? `<span class="gn-says">${esc(names[0])} says:</span> ` : ""}${esc(window.MenaAnswers?.notice?.(r.title, e.summary?.text || e.summary)?.title || r.title)}</a>
      <p class="gn-tags"><span class="gn-tag" title="${esc((why || "").replace("eligible ", ""))}"><i class="t-${tone}" aria-hidden="true"></i>${esc(word)}</span><span class="gn-tag">${esc(e.tag || "Other")}</span>${sev ? `<span class="gn-tag">${esc(sev)}</span>` : ""}<small${grade ? ` title="Best source grade: ${grade}, ${GRADES[grade]}"` : ""}>${esc(names[0] || "")}${names.length > 1 ? ` +${names.length - 1}` : ""}</small><time datetime="${esc(at)}">${ago(at)}</time></p></li>`;
  }
  /** Fill the list of latest developments. Until the full wire is ready the headlines already on the page (index.html) stay,
      and for two hours after their own check if the wire cannot be read. */
  let listed = [];
  function changes() {
    const source = window.MenaEvents, el = $("gnChanges"), early = el.querySelector(".is-early");
    if (!source?.ready?.() || source.failed?.()) {
      const fresh = early && Date.now() - Date.parse(el.dataset.checked) < 2 * 36e5;
      if (fresh) for (const t of el.querySelectorAll(".is-early time")) t.textContent = ago(t.dateTime);
      if (fresh && source?.failed?.() && !el.querySelector(".gn-note")) el.insertAdjacentHTML("afterbegin", `<li class="gn-note">The full wire is unavailable right now. These headlines were checked at ${clock(el.dataset.checked)} Dubai.</li>`);
      if (!fresh && !listed.length) put("gnChanges", `<li class="empty">${source?.failed?.() ? "The news feed is unavailable right now." : "Loading reports…"}</li>`);
      return;
    }
    const all = reports(), lead = source.pinned?.(window.MenaAnswers?.escalation(data.escalation)?.leadEventId);
    const pin = lead && HOME.has(lead.origin || lead.theatre) && Date.now() - Date.parse(lead.newFactAt || lead.last) < DAY ? {r:lead, e:arr(data.feed?.events).find(e => e.eventId === lead.eventId) || lead} : null;
    const rows = source.main(all.map(x => x.r), 10, Date.now(), pin?.r).map(r => r === pin?.r ? pin : all.find(x => x.r === r)); listed = rows.map(x => x.r);
    put("gnChanges", rows.map(item).join("") || `<li class="empty">No report in the last 24 hours.</li>`);
    whole();
    el.removeAttribute("aria-busy"); window.MenaChanges?.setAbove?.(listed);
  }
  /** On a wide screen the list ends with the last story that fits whole. Scrolling it shows the rest, as does All news. */
  function whole() {
    const el = $("gnChanges"), box = el?.getBoundingClientRect(); if (!box?.height) return;
    for (const li of el.children) li.classList.toggle("is-cut", innerWidth >= 1200 && !el.scrollTop && li !== el.firstElementChild && li.getBoundingClientRect().bottom > box.bottom + 1);
    const cut = el.querySelectorAll(".is-cut"), room = cut.length && box.bottom - cut[0].getBoundingClientRect().top;   // the space left says that the list goes on
    if (room >= 18) el.parentNode.dataset.more = `${cut.length} more below`; else delete el.parentNode.dataset.more;
  }
  if ($("gnChanges")) { $("gnChanges").addEventListener("scroll", whole, {passive:true}); if (window.ResizeObserver) new ResizeObserver(whole).observe($("gnChanges")); }
  let set = "iran";
  function next() {
    const tone = {r1:"ok", r2:"ok", r3:"mid", r4:"bad", r5:"bad"}, title = {iran:"US and Iran", redsea:"Red Sea and the Houthis"}, s = col("scenarios", set);
    const cases = arr(s?.cases).filter(c => Number.isFinite(c.prob)); if (!cases.length) return `<p class="empty">${asked ? none("No scenario set yet.") : "Loading…"}</p>`;
    const past = arr(s.history).filter(h => cases.every(c => Number.isFinite(h.p?.[c.id]))), t = past.map(h => Date.parse(h.d)), t0 = t[0], t1 = t.at(-1), W = 360, H = 96;
    const X = n => (n - t0) / (t1 - t0) * W, peak = Math.max(70, ...past.flatMap(h => cases.map(c => h.p[c.id]))), Y = n => H - n / peak * H, prior = past.filter(h => t1 - Date.parse(h.d) >= 7 * DAY).at(-1);
    // Odds set before the strikes began stay in view, without arrows or a signpost, until a newer review is published.
    const old = window.MenaAnswers?.underReview(data.escalation, set, s.assessedAt || s.asOf), iran = col("scenarios", "iran");
    const assumed = set === "redsea" && window.MenaAnswers?.underReview(data.escalation, "iran", iran?.assessedAt || iran?.asOf) && window.MenaAnswers.assumesIran({id:set, ...s});
    const chart = past.length > 2 ? `<figure${old ? ' class="is-old"' : ""}><div ${plot("odds", t, cases.map(c => ({name:c.name, v:past.map(h => h.p[c.id])})), n => n + "%")} role="group" aria-label="${title[set]}: probability of each outcome. Arrow keys read each day."><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${[25, 50].map(n => `<path d="M0 ${Y(n)}H${W}" class="grid"/>`).join("")}${cases.map(c => `<polyline class="t-${tone[c.color] || "none"}" points="${past.map((h, i) => `${X(t[i]).toFixed(1)},${Y(h.p[c.id]).toFixed(1)}`).join(" ")}"/>`).join("")}</svg></div><figcaption><span>${day(past[0].d)}</span><span>${day(past.at(-1).d)}</span></figcaption></figure>` : "";
    const worse = cases.filter(c => tone[c.color] === "bad").sort((a, b) => b.prob - a.prob)[0], lead = worse?.raise?.[0];
    return `<div class="gn-tabs" role="group" aria-label="Scenario set">${["iran", "redsea"].map(id => `<button type="button" data-set="${id}" aria-pressed="${id === set}">${title[id]}</button>`).join("")}</div>${old ? `<p class="gn-review"><b>Under review.</b> ${esc(window.MenaAnswers.reviewReason(s.assessedAt || s.asOf))}</p>` : assumed ? `<p class="gn-review">Assumes the Iran base case, which is under review.</p>` : ""}${chart}
      <ul class="gn-out${old ? " is-old" : ""}">${cases.map(c => { const d = prior && !old ? c.prob - prior.p[c.id] : 0; return `<li data-hover="set:${set}"><i class="t-${tone[c.color] || "none"}" aria-hidden="true"></i><span>${esc(c.name)}</span><small>${d ? `${d > 0 ? "▲" : "▼"} ${Math.abs(d)}` : ""}</small><b>${c.prob}%</b></li>`; }).join("")}</ul>
      ${lead && !old ? `<p><b>${esc(worse.name)} becomes likelier if</b> ${esc(/^(An?|The) /.test(lead) ? lead[0].toLowerCase() + lead.slice(1) : lead)}.</p>` : ""}<p><small>${dated("scenarios", s.assessedAt || s.asOf)}Automated estimates to ${esc((s.horizon || "").split(/ – | - /).at(-1))}. ${prior && !old ? `Arrows show the change since ${day(prior.d)}.` : ""}</small></p>`;
  }
  /** Replace a panel when its content changed. The keyboard stays on the same story, country or button. */
  const SAME = ["data-event-id", "data-pick", "data-maplens", "data-day", "data-set", "data-reach", "data-plot", "href"];
  function put(id, html) {
    const el = $(id); if (!el || el.dataset.h === html) return;
    const at = el.contains(document.activeElement) && document.activeElement !== el ? document.activeElement : null, key = at && SAME.map(a => { const n = a === "data-event-id" ? at.closest(`[${a}]`) : at.hasAttribute(a) ? at : null; return n && `[${a}="${CSS.escape(n.getAttribute(a))}"]${a === "data-event-id" ? " > a" : ""}`; }).find(Boolean);
    const scroll = el.querySelector(".gn-body")?.scrollTop, title = at?.id === "gnPick", read = at?.dataset.n;
    el.innerHTML = html; el.dataset.h = html; if (scroll && el.dataset.of === picked) el.querySelector(".gn-body").scrollTop = scroll; if (key || title) el.querySelector(title ? "#gnPick" : key)?.focus({preventScroll:true});
    if (read && document.activeElement?.dataset.plot) readout(document.activeElement, Number(read));   // the day being read stays
  }
  function render() {
    if (!$("gulfNow")) return;
    const all = gates(), v = verdict(all), at = all.map(g => g.assessedAt).filter(Boolean).sort().at(-1);
    $("gnHead").textContent = v.head; $("gnSub").textContent = v.sub;
    $("gnAt").textContent = [warDay(), at ? `Straits assessed ${day(at)} ${clock(at)} Dubai` : ""].filter(Boolean).join(". ");
    drawMap(all); put("gnStates", states()); $("gnScale").textContent = scale(); put("gnBeyond", beyond()); put("gnLens", lenses()); put("gnDays", daily()); changes(); put("gnNext", next()); deck(all); detail();
    if (over && !$("gnTip").hidden) { const id = over; over = ""; glance(id); }   // an open card gains what has just arrived
  }
  /** A Gulf country's dependence on Hormuz, for the Exposure page. The files are the caller's, so the page need not have been on Today first. */
  function exposure(id, files) {
    const s = STATES.find(x => x.id === id); if (!s) return null;
    const total = arr(files.oil?.countries).find(c => c.id === id)?.total, t = files.flows?.ports?.through, fresh = Date.now() - Date.parse(t) < 21 * DAY;
    const ports = arr(files.flows?.ports?.rows).filter(r => HOMEPORT[portName(r)] === id && r.group === "Inside Hormuz" && r.usual > 0 && Number.isFinite(r.current)), usual = ports.reduce((n, r) => n + r.usual, 0);
    return {id, name:s.name, oil:Number.isFinite(total) ? total : 0, way:id === "OM" ? "Not needed" : roundOf(s), rank:["none", "almost none"].includes(s.route) ? 0 : id === "IR" ? 1 : s.route ? 2 : 3,
      ports:fresh && usual ? Math.round(ports.reduce((n, r) => n + r.current, 0) / usual * 100) : null, detail:ports.map(r => `${portName(r)} ${r.current}, usually ${r.usual}`).join("; "), through:fresh ? day(t) : ""};
  }
  window.MenaGulfNow = {render, escalation:() => data.escalation, trust, exposure, attacks, gates, verdict, level, threat, listed:() => listed, strikeAt, pick:id => pick(id)};
  // The strip of four panels can stand below, among the panels the reader arranges (today-arrange.js). It answers there as it does here.
  const home = $("gulfNow"), strip = $("gnDeck");
  const both = (type, answer, options) => { home?.addEventListener(type, answer, options); strip?.addEventListener(type, e => { if (!home.contains(strip)) answer(e); }, options); };
  both("click", e => {
    const look = e.target.closest("[data-maplens]"), date = e.target.closest("[data-day]"), tab = e.target.closest("[data-set]"), side = e.target.closest("[data-reach]"), spot = e.target.closest("[data-pick]");
    if (look) { lens = look.dataset.maplens; glance(""); for (const b of $("gnLens").children) b.setAttribute("aria-pressed", b === look); $("gnDays").hidden = lens !== "conflict"; drawMap(gates()); want(lens); }
    else if (date) oneDay(date.dataset.day);
    else if (tab) { set = tab.dataset.set; put("gnNext", next()); document.querySelector(`#gnNext [data-set="${set}"]`)?.focus(); }
    else if (side) { reachOf = side.dataset.reach; quiet(); deck(gates()); }
    else if (e.target.closest("[data-plot]")) return;
    else if (spot) pick(spot.dataset.pick, spot);
    else { const mark = e.target.closest("#gnMap [data-hover]"); glance(mark?.dataset.hover || ""); }   // a tap on a mark shows its card; a tap elsewhere puts it away
  });
  both("keydown", e => {
    if (e.key === "Escape" && $("gnTip").hidden && picked && !e.target.closest("#mapTv")) pick("", e.target);
    else if ((e.key === "Enter" || e.key === " ") && e.target.matches(".gt")) { e.preventDefault(); pick(e.target.dataset.pick, e.target); }
  });
  /* The panels' own card: every row and chart says more where the pointer or the keyboard is. */
  const lit = id => document.querySelectorAll("#gnMap .land").forEach(x => x.classList.toggle("is-over", !!id && x.dataset.hover === id));
  function over2(e) {
    if (e.type === "pointermove" && e.pointerType === "touch" && !e.target.closest("[data-plot]")) return;
    const chart = e.target.closest("[data-plot]"), row = e.target.closest("[data-tip]");
    if (chart) { const p = plots[chart.dataset.plot], box = chart.getBoundingClientRect(), x = p && p.t[0] + (e.clientX - box.left) / box.width * (p.t.at(-1) - p.t[0]); if (p) readout(chart, p.t.reduce((best, t, i) => Math.abs(t - x) < Math.abs(p.t[best] - x) ? i : best, 0)); }
    else if (row && e.pointerType !== "touch") { note(row.dataset.tip, e.clientX, e.clientY); if (row.closest(".gn-deck")) lit(row.dataset.pick); }
    else if (!$("gnNote").hidden) { quiet(); lit(""); }
  }
  for (const type of ["pointermove", "pointerdown"]) both(type, over2);
  both("pointerleave", e => { if (e.pointerType !== "touch") { quiet(); lit(""); } });   // a lifted finger leaves the reading up; the next tap elsewhere closes it
  document.addEventListener("pointerdown", e => { if (!e.target.closest("#gulfNow, #gnDeck") && $("gnNote") && !$("gnNote").hidden) quiet(); }); addEventListener("scroll", () => { if (!$("gnNote")?.hidden) quiet(); }, {passive:true, capture:true});
  both("focusin", e => { if (!e.target.matches(":focus-visible")) return; const box = e.target.getBoundingClientRect(); if (e.target.dataset.plot) readout(e.target, plots[e.target.dataset.plot].t.length - 1, true); else if (e.target.dataset.tip) note(e.target.dataset.tip, box.left, box.bottom - 12); });
  both("focusout", quiet);
  both("keydown", e => {
    const el = e.target.closest("[data-plot]"), step = {ArrowLeft:-1, ArrowRight:1, Home:-1e6, End:1e6}[e.key]; if (el && step) { e.preventDefault(); readout(el, Number(el.dataset.n ?? plots[el.dataset.plot].t.length - 1) + step, true); }
    if (e.key === "Escape" && !$("gnNote").hidden) { quiet(); e.stopImmediatePropagation(); e.stopPropagation(); }
  }, true);
  const target = e => e.target.closest?.("#gnMap [data-hover]")?.dataset.hover || e.target.closest?.("#gnNext [data-hover]")?.dataset.hover || e.target.closest?.("#gnStates [data-pick]")?.dataset.pick || "";
  $("gnDays")?.addEventListener("pointerover", e => { const b = e.target.closest("[data-day]"); if (e.pointerType === "mouse") oneDay(b?.dataset.day); });
  $("gnDays")?.addEventListener("focusin", e => oneDay(e.target.dataset.day));
  for (const type of ["pointerleave", "focusout"]) $("gnDays")?.addEventListener(type, () => oneDay(""));
  $("gulfNow")?.addEventListener("pointerover", e => { if (e.pointerType === "mouse" && !still) glance(target(e)); });
  $("gulfNow")?.addEventListener("pointermove", e => { if (still && (e.movementX || e.movementY)) { still = false; if (e.pointerType === "mouse") glance(target(e)); } });
  $("gulfNow")?.addEventListener("pointerleave", () => glance(""));
  $("gulfNow")?.addEventListener("focusin", e => { if (e.target.matches(":focus-visible")) glance(target(e)); });
  $("gulfNow")?.addEventListener("focusout", () => glance(""));
  document.addEventListener("mena:scheme", () => { if ($("gulfNow")) drawMap(gates()); });
  // Escape puts the card away wherever the keyboard is; with no card, it closes the open country or strait (above).
  document.addEventListener("keydown", e => { if (e.key !== "Escape" || !$("gulfNow")) return; if (!$("gnTip").hidden) { still = true; glance(""); } else if (picked && document.activeElement === document.body && $("gulfNow").getClientRects().length) pick("", document.body); });
  const near = $("gnDeck") && window.IntersectionObserver && new IntersectionObserver(rows => { if (rows.some(r => r.isIntersecting)) { near.disconnect(); want("deck"); } }, {rootMargin:"300px"}); if (near) near.observe($("gnDeck")); else want("deck");
  render(); load(); setInterval(() => load(), 5 * 6e4);
  for (const type of ["mena:changes", "mena:events-updated", "mena:feed-updated"]) document.addEventListener(type, () => { sorted = {}; soon(); });
  // #overview/hormuz, /redsea and /suez open that strait, #overview/uae or /saudi-arabia that country; plain #overview shows the region again. Leaving Today closes the detail.
  const linked = () => {
    const [view, part] = location.hash.slice(1).split("?")[0].split("/"), id = {hormuz:"hormuz", redsea:"babelmandeb", suez:"suez"}[part] || STATES.find(s => slug(s) === part)?.id;
    if (view === "overview" && part === "map") { location.replace("#map"); return; }
    if (id && view === "overview") { if (id !== picked) pick(id); } else if (picked && (view !== "overview" || !part)) pick("");
  };
  addEventListener("hashchange", linked); linked();
  // Today opened from another page draws its map then; a country closed meanwhile takes the map back to the region.
  if ($("gnMap") && window.ResizeObserver) new ResizeObserver(() => { if ($("gnMap").clientWidth && (shown !== picked || !$("gnMap").querySelector("svg"))) drawMap(gates()); }).observe($("gnMap"));
  let width = innerWidth; addEventListener("resize", () => { if (Math.abs(innerWidth - width) > 60) { width = innerWidth; render(); } });
})();
