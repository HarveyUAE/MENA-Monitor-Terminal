/* The Gulf situation, first thing on Today: can ships get through, what it costs, how exposed each state is, what changed and
   what could come next. Everything here is worded by rule from published data files; no text is generated in the browser. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id), arr = v => Array.isArray(v) ? v : [];
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
  const DAY = 864e5, DUBAI = 4 * 36e5;
  const day = t => { const n = Date.parse(String(t).length === 10 ? t + "T12:00:00Z" : t); return Number.isFinite(n) ? new Date(n).toLocaleDateString("en-GB", {day:"numeric", month:"short", timeZone:"Asia/Dubai"}) : ""; };
  const clock = t => new Date(t).toLocaleTimeString("en-GB", {hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"});
  const list = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);
  const band = n => n >= 1 ? [2.5, 4, 6, 8, 10].findIndex(max => n <= max) + 1 : 0;   // the bands of country-risk.js

  const GATES = [
    {id:"hormuz", name:"Strait of Hormuz", short:"Hormuz", flow:"Strait of Hormuz", dark:"crossings", at:[56.25, 26.57], tag:[10, -52]},
    {id:"babelmandeb", name:"Bab el-Mandeb", short:"Bab el-Mandeb", flow:"Bab el-Mandeb Strait", dark:"babCrossings", at:[43.33, 12.58], tag:[16, -26]},
    {id:"suez", name:"Suez Canal", short:"Suez", flow:"Suez Canal", at:[32.33, 30.0], tag:[12, -12]},
  ];
  const TONE = {closed:"bad", restricted:"bad", disrupted:"mid", recovering:"ok", open:"ok"};
  // Where UKMTO places an attack, and where the count sits on the map.
  const WATERS = [
    {id:"gulf", name:"the Gulf", re:/Arabian Gulf|Persian Gulf/i, at:[50.6, 27.6], gate:"hormuz"},
    {id:"strait", name:"the strait", re:/Strait of Hormuz/i, at:[54.4, 26.35], gate:"hormuz"},
    {id:"oman", name:"the Gulf of Oman", re:/Gulf of Oman/i, at:[60.3, 24.7], gate:"hormuz"},
    {id:"redsea", name:"the Red Sea", re:/Red Sea|Bab|Mandeb/i, at:[40.6, 16.6], gate:"babelmandeb"},
    {id:"aden", name:"the Gulf of Aden", re:/Aden/i, at:[48.0, 12.9], gate:"babelmandeb"},
  ];
  const STATES = [
    {id:"IR", name:"Iran", geo:"Iran", re:/Iran|Tehran|IRGC/i, fixed:"Holds the north shore of Hormuz"},
    {id:"SA", name:"Saudi Arabia", geo:"Saudi Arabia", re:/Saudi|Riyadh|Jeddah|Yanbu|Dammam|Jubail/i, route:"Red Sea pipeline"},
    {id:"AE", name:"UAE", geo:"United Arab Emirates", re:/UAE|Emirat|Dubai|Abu Dhabi|Fujairah|Khor Fakkan|Sharjah/i, route:"Fujairah pipeline"},
    {id:"IQ", name:"Iraq", geo:"Iraq", re:/Iraq|Basra|Baghdad|Kurdistan/i, route:"almost none"},
    {id:"KW", name:"Kuwait", geo:"Kuwait", re:/Kuwait/i, route:"none"},
    {id:"QA", name:"Qatar", geo:"Qatar", re:/Qatar|Doha|Ras Laffan/i, route:"none"},
    {id:"BH", name:"Bahrain", geo:"Bahrain", re:/Bahrain|Manama/i, route:"none"},
    {id:"OM", name:"Oman", geo:"Oman", re:/Oman(?!i? Sea)|Muscat|Khasab|Sohar|Duqm|Salalah/i, fixed:"Ports outside the strait"},
    {id:"YE", name:"Yemen", geo:"Yemen", re:/Yemen|Sanaa|Taiz|Aden|Hodeidah|Ras Isa|Marib/i, fixed:"On Bab el-Mandeb"},
  ];
  const SCORES = [["security", "Security"], ["political", "Politics"], ["macro", "Economy"], ["energy", "Energy"], ["fx", "Currency"], ["credit", "Credit"]];
  const WORDS = ["Not assessed", "Minimal", "Moderate", "Elevated", "Severe", "Critical"];

  let data = {}, asked = false;
  const read = name => (window.menaSiteJson ? window.menaSiteJson(name, {maxAgeMs:6e4}) : fetch(name).then(r => r.ok ? r.json() : Promise.reject(r.status))).catch(() => null);
  async function load() {
    const names = ["data/desk.json", "data/feed.json", "data/portwatch.json", "data/hormuz-exposure.json", "data/bypass-routes.json", "data/commodities.json", "data/shipping.json", "data/country-week.json", "map/shapes.json", "data/situation.json"];
    const got = await Promise.all(names.map(read));
    const [desk, feed, flows, oil, bypass, prices, freight, week, geo, notices] = got.map((v, i) => v || data.raw?.[i] || null);
    data = {raw:[desk, feed, flows, oil, bypass, prices, freight, week, geo, notices], desk, feed, flows, oil, bypass, prices, freight, week, geo, notices};
    asked = true; render();
  }
  const col = (name, id) => arr(data.desk?.cols?.[name]).find(row => row?.[0] === id)?.[1];

  /** Ship attacks UKMTO recorded in the last seven days, one per notice number, by water. */
  function attacks(now = Date.now()) {
    const seen = new Map();
    for (const e of arr(data.feed?.events)) {
      const m = /^UKMTO #(\d+) · Attack · (.+)$/.exec(e.title || ""), at = Date.parse(e.first);
      if (m && now - at < 7 * DAY && at <= now) seen.set(m[1], WATERS.find(w => w.re.test(m[2]))?.id || "other");
    }
    const by = {}; for (const id of seen.values()) by[id] = (by[id] || 0) + 1;
    return {known:!!data.feed, total:seen.size, by};
  }
  function gates() {
    const points = col("snapshot", "latest")?.chokepoints || {}, hits = attacks();
    return GATES.map(g => {
      const p = points[g.id] || {}, row = arr(data.flows?.rows).find(r => r.name === g.flow), dark = data.flows?.[g.dark];
      const age = Date.now() - Date.parse(p.assessedAt), known = TONE[p.status] && age < 36 * 36e5;
      const waters = WATERS.filter(w => w.gate === g.id && hits.by[w.id]);
      return {...g, status:p.status, known, assessedAt:p.assessedAt, tone:known ? TONE[p.status] : "none", word:known ? p.status[0].toUpperCase() + p.status.slice(1) : "Not assessed today",
        share:row?.usual > 0 && Number.isFinite(row.current) ? Math.round(row.current / row.usual * 100) : null, row, dark, hits:waters.reduce((n, w) => n + hits.by[w.id], 0), waters, way:p.diversion?.t || "", insurance:p.insurance};
    });
  }

  function verdict(all) {
    const hits = attacks(), bad = all.filter(g => g.known && g.tone !== "ok"), fine = all.filter(g => g.known && g.tone === "ok");
    if (!all.some(g => g.known)) return asked ? {head:"No current assessment of the straits.", sub:"The figures below carry their own dates."} : {head:"Reading the situation…", sub:""};
    const says = g => `${g.short} is ${g.status}`;
    const head = (bad.length ? list(bad.map(says)) : "The straits are open") + (hits.total ? `, with ${hits.total} ship ${hits.total === 1 ? "attack" : "attacks"} in seven days` : "") + ".";
    const ranked = STATES.map(s => ({...s, s:score(s.id)})).filter(s => s.s).sort((a, b) => b.s.now - a.s.now), up = ranked.filter(s => s.s.change >= .1).sort((a, b) => b.s.change - a.s.change);
    const parts = [];
    if (fine.length && bad.length) parts.push(list(fine.map(says)) + ".");
    if (up.length) parts.push(`Instability has risen most in ${list(up.slice(0, 3).map(s => s.name))} since ${day(up[0].s.since)}.`);
    return {head, sub:parts.join(" ")};
  }
  /** The published country score: the six dimensions at the release's own weights, with its past values. */
  function score(id) {
    const release = col("scorecards", "latest"), c = card(id), w = release?.weights || {}, keys = Object.keys(w);
    if (!c || !keys.length || !keys.every(k => c[k] >= 1)) return null;
    const tenth = n => Math.floor((Math.round(n * 100) + 5) / 10) / 10, now = tenth(keys.reduce((n, k) => n + c[k] * w[k], 0)), past = arr(release.history).filter(h => h.o?.[id] >= 1).map(h => [h.d, h.o[id]]);
    const first = past[0], change = first ? Math.round((now - tenth(first[1])) * 10) / 10 : 0;
    return {now, past, change, since:first?.[0], band:band(now)};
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
  const HIT = /\b(?:strikes?|struck|air ?strikes?|hits?|attack(?:s|ed)?|missiles?|drones?|shell(?:s|ed|ing)|intercept(?:s|ed)?|blasts?|explosions?)\b/i, NOT = /\b(?:den(?:y|ies|ied)|did not|warns?|vows?|threat\w*|could|may|would|plans?|condemns?|funeral|imports?|markets? fall|study|analysis)\b/i;
  /** Strikes and attacks on land in the last day that a report puts at a named town: one mark a place. */
  function strikeMarks() {
    const towns = arr(window.MENA_MAP_DATA?.places), end = towns.findIndex(p => p[0] === "Iran"), found = new Map();
    for (const e of arr(data.feed?.events)) {
      const r = e; if (!HOME.has(e.origin) || !(e.severity >= 3) || Date.now() - Date.parse(e.newFactAt || e.last) > DAY) continue;
      const title = (r.title || "").replace(/Saudi capital/, "Riyadh"); if (e.tag !== "Conflict" || !HIT.test(title) || NOT.test(title)) continue;
      const town = towns.slice(0, end).find(([name, , , ...also]) => [name, ...also].some(n => /^[A-Z]/.test(n) && new RegExp(`(?<![\\p{L}])${n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}])`, "u").test(title)));
      if (!town || /Sea|Strait|Gulf/.test(town[0]) || town[2] > 31 && town[1] < 39) continue;   // the Levant is not on this page
      const mark = found.get(town[0]) || {key:"at" + town[0], name:town[0], at:[town[1], town[2]], items:[]}; mark.items.push({r, e}); found.set(town[0], mark);
    }
    return [...found.values()];
  }
  let shown = "", flying = false, hits = [], ships = [];
  function drawMap(all) {
    const box = $("gnMap"), M = window.MenaGulfMap; if (!data.geo?.states || !M || flying) return;
    const cw = Math.round(box.clientWidth), small = cw < 520, ch = Math.round(cw * (small ? .8 : .62)); if (!cw) return;
    ships = shipMarks(); hits = strikeMarks();
    const rows = STATES.map(s => { const v = score(s.id); return {id:s.id, name:s.name, score:v?.now.toFixed(1), band:v?.band}; });
    const D = window.MENA_MAP_DATA, own = STATES.find(s => s.id === picked), sites = !own ? [] : [...arr(D?.energy).filter(p => own.re.test(p[3] || "")).map(p => ({name:p[0].replace(/ (terminals?|port|processing)$/, ""), at:[p[1], p[2]]})), ...arr(D?.bases).filter(p => own.re.test(p[3] || "")).map(p => ({name:p[0].replace(/ \(.*\)/, ""), at:[p[1], p[2]], base:true}))];
    const html = M.draw({shapes:data.geo, picked, gates:all, states:rows, ships, strikes:hits, ports:arr(data.flows?.ports?.rows), sites, cw, ch});
    const svg = box.querySelector("svg");
    if (svg && shown !== picked) { flying = true; shown = picked; M.fly(svg, M.view(picked, data.geo, cw, ch), () => { flying = false; drawMap(gates()); }); return; }
    shown = picked; put("gnMap", html); $("gnBack").hidden = !picked;
  }

  /* ---------- a glance: the news of whatever the pointer or the keyboard is on ---------- */
  const PLACE = {hormuz:/Hormuz|Gulf of Oman|Fujairah|Khasab|Larak|Bandar Abbas/i, babelmandeb:/Bab[ -]|Mandeb|Red Sea|Aden|Houthis? .*(?:ship|vessel|tanker)|Ras Isa/i, suez:/Suez|SUMED|Sukhna/i};
  /** Latest reports on a place: the headline names it, or it is one of at most three countries the report is about. */
  function newsOf(id, n = 3) {
    const re = STATES.find(s => s.id === id)?.re || PLACE[id], sea = {hormuz:"hormuz", babelmandeb:"redsea"}[id], all = reports(400), weight = ({r, e}) => Number(e.severity || 0) + ((r.title || "").search(re) <= 12) + (/Conflict|Shipping/.test(e.tag) ? .5 : 0), named = all.filter(({r, e}) => re.test(r.title || "") || sea && e.tag === "Shipping" && e.origin === sea).sort((a, b) => weight(b) - weight(a)), also = all.filter(({r, e}) => !re.test(r.title || "") && arr(e.countries).includes(id) && e.countries.length <= 3);
    return [...named, ...also].slice(0, n);
  }
  const brief = ({r, e}) => { const [word, tone] = trust(e); return `<li>${esc(r.title)}<span><i class="t-${tone}" aria-hidden="true"></i>${esc(word)}, ${esc(e.tag || "Other")}, ${ago(r.newFactAt || r.last)} ago</span></li>`; };
  const ago = t => { const m = Math.max(1, Math.round((Date.now() - Date.parse(t)) / 6e4)); return m < 60 ? m + "m" : m < 48 * 60 ? Math.round(m / 60) + "h" : Math.round(m / 1440) + "d"; };
  let over = "", still = false;
  function glance(id, from) {
    if (id === over) return; over = id || "";
    const tip = $("gnTip"), s = STATES.find(x => x.id === id), g = GATES.find(x => x.id === id) && gates().find(x => x.id === id), ship = ships.find(x => x.key === id), hit = hits.find(x => x.key === id);
    document.querySelectorAll("#gulfNow .is-over").forEach(x => x.classList.remove("is-over"));
    if (!s && !g && !ship && !hit || (id === picked && id)) { tip.hidden = true; return; }
    document.querySelectorAll(`#gulfNow [data-hover="${CSS.escape(id)}"], #gnStates [data-pick="${CSS.escape(id)}"]`).forEach(x => x.classList.add("is-over"));
    const v = s && score(s.id), news = s || g ? newsOf(id) : hit ? hit.items.slice(0, 3) : [];
    const head = s ? `<b>${esc(s.name)}</b>${v ? `<em style="background:var(--lv${v.band});color:var(--lv${v.band}-ink)">${v.now.toFixed(1)}</em><small>${WORDS[v.band]}${v.change ? `, ${v.change > 0 ? "up" : "down"} ${Math.abs(v.change).toFixed(1)} since ${day(v.since)}` : ""}</small>` : ""}`
      : g ? `<b>${esc(g.name)}</b><small class="t-${g.tone}">${esc(g.word)}</small>` : ship ? `<b>${esc(ship.title)}</b>` : `<b>${esc(hit.name)}</b><small>${hit.items.length} ${hit.items.length === 1 ? "report" : "reports"} of an attack in 24 hours</small>`;
    const facts = g ? `<p>${g.share != null ? `${g.share}% of its usual tracked ships. ` : ""}${g.id !== "suez" ? `${g.hits} ${g.hits === 1 ? "attack" : "attacks"} nearby in seven days.` : ""}</p>` : ship ? `<p>${day(ship.when)}, ${clock(ship.when)} Dubai. ${esc(ship.source)}.</p>` : "";
    tip.innerHTML = `<header>${head}</header>${facts}${news.length ? `<ul>${news.map(brief).join("")}</ul>` : s || g ? "<p>No report in the last 24 hours.</p>" : ""}`;
    tip.hidden = false; place(tip, id);
  }
  /** Put the card in the corner of the map that covers least of what it describes. */
  function place(tip, id) {
    const box = $("gnMap").getBoundingClientRect(), mark = document.querySelector(`#gnMap [data-hover="${CSS.escape(id)}"]`)?.getBoundingClientRect() || {left:0, right:0, top:0, bottom:0};
    const w = tip.offsetWidth, h = tip.offsetHeight, m = {l:mark.left - box.left, r:mark.right - box.left, t:mark.top - box.top, b:mark.bottom - box.top};
    const spots = [[12, 12], [box.width - w - 12, 12], [12, box.height - h - 12], [box.width - w - 12, box.height - h - 56]].map(([x, y]) => { const cover = Math.max(0, Math.min(x + w, m.r) - Math.max(x, m.l)) * Math.max(0, Math.min(y + h, m.b) - Math.max(y, m.t)); return {x, y, cost:cover * 10 + Math.hypot(x + w / 2 - (m.l + m.r) / 2, y + h / 2 - (m.t + m.b) / 2)}; }).sort((a, b) => a.cost - b.cost);
    tip.style.left = spots[0].x + "px"; tip.style.top = Math.max(8, spots[0].y) + "px";
  }

  /* ---------- tables ---------- */
  let picked = "";
  function strait(g) {
    const routes = arr(data.bypass?.groups).flatMap(x => arr(x.routes)), hits = attacks();
    const news = newsOf(g.id, 4), now = (re, name) => { const r = routes.find(x => re.test(x.name)); return r ? `<li><b>${name}</b> ${esc(String(r.now).replace(/\.$/, ""))} <small>${day(r.asOf)}</small></li>` : ""; };
    const why = arr(col("snapshot", "latest")?.chokepoints?.[g.id]?.criteria).slice(0, 3);
    return `<p class="gn-big"><b class="t-${g.tone}">${esc(g.word)}</b></p>
      ${g.row ? `<h4>Traffic</h4><i class="gn-bar" aria-hidden="true"><i class="t-${g.tone}" style="inline-size:${Math.min(100, g.share)}%"></i></i><p><b>${g.share}%</b> of the ${esc(g.row.usualYear)} average: ${g.row.current} ships with signals on, week to ${day(data.flows.through)}.${g.dark?.current ? ` About ${g.dark.current} counting ${g.id === "hormuz" ? "small craft and " : ""}ships that go dark, week to ${day(g.dark.through)}.` : ""}</p>` : `<p>No recent ship count.</p>`}
      <h4>Attacks in seven days</h4><p><b>${hits.known ? g.hits : "–"}</b>${g.waters.length ? `: ${esc(list(g.waters.map(w => `${hits.by[w.id]} in ${w.name}`)))}` : ""}. <small>UKMTO</small></p>
      ${news.length ? `<h4>Latest developments</h4><ul class="gn-list">${news.map(item).join("")}</ul>` : ""}
      <h4>Way round</h4>${g.id === "hormuz" ? `<ul>${now(/Fujairah/, "Fujairah line:")}${now(/East.West/, "Yanbu line:")}</ul>` : `<p>${esc(g.way)}</p>`}
      ${g.id === "hormuz" ? `<h4>What it costs</h4><div class="gn-cost">${costs([g])}</div>` : ""}
      ${why.length ? `<h4>Why this status</h4><ul>${why.map(c => `<li>${/^https?:/.test(c.url || "") ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.t)}</a>` : esc(c.t)}</li>`).join("")}</ul>` : ""}
      <p class="gn-go"><a href="#markets/chokepoints">All chokepoint data</a></p>`;
  }
  function country(s) {
    const c = card(s.id), v = score(s.id), oil = arr(data.oil?.countries).find(x => x.id === s.id); if (!c || !v) return "<p>No current score.</p>";
    const pts = [...v.past.filter(p => p[0] < (col("scorecards", "latest")?.asOf ? "9999" : "")), ["now", v.now]].map(p => p[1]), lo = Math.min(...pts) - .3, hi = Math.max(...pts) + .3;
    const spark = pts.length > 2 ? `<svg class="gn-spark" viewBox="0 0 120 32" aria-hidden="true"><polyline points="${pts.map((n, i) => `${(i / (pts.length - 1) * 116 + 2).toFixed(1)},${(30 - (n - lo) / (hi - lo) * 28).toFixed(1)}`).join(" ")}"/></svg>` : "";
    const news = newsOf(s.id, 5), want = arr(c.up).slice(0, 2), ease = arr(c.down).slice(0, 2);
    return `<div class="gn-big"><b>${v.now.toFixed(1)}</b><span>${WORDS[v.band]}<small>${v.change ? `${v.change > 0 ? "Up" : "Down"} ${Math.abs(v.change).toFixed(1)}` : "No change"} since ${day(v.since)}</small></span>${spark}</div>
      <p>${esc(c.note || "")}</p>
      <h4>Latest developments</h4>${news.length ? `<ul class="gn-list">${news.map(item).join("")}</ul>` : "<p>No report in the last 24 hours.</p>"}
      <h4>Behind the score</h4>
      <ul class="gn-dims">${SCORES.map(([k, label]) => `<li title="${esc(c.why?.[k] || "")}"><span>${label}</span><i class="gn-bar" aria-hidden="true"><i style="inline-size:${c[k] * 10}%;background:var(--lv${Math.min(5, Math.ceil(c[k] / 2))})"></i></i><b>${c[k]}</b></li>`).join("")}</ul>
      <h4>Exposure to the straits</h4><p>${oil ? `${oil.total.toFixed(1)} million barrels a day went through Hormuz in 2025. Way round: ${esc(s.route || "not viable")}.` : esc(s.fixed || "")}</p>
      ${want.length ? `<h4>Score would rise on</h4><p>${esc(want.join("; "))}</p>` : ""}${ease.length ? `<h4>And fall on</h4><p>${esc(ease.join("; "))}</p>` : ""}
      <p class="gn-go"><a href="#risk/${s.id}">Full country profile</a></p>`;
  }
  function detail() {
    const el = $("gnDetail"), g = gates().find(x => x.id === picked), s = STATES.find(x => x.id === picked), on = !!(g || s);
    el.hidden = !on; $("gulfNow").classList.toggle("is-picked", on); document.querySelectorAll("#gulfNow .gn-home").forEach(x => { x.hidden = on; });
    if (on) put("gnDetail", `<h2 id="gnPick" tabindex="-1">${esc((g || s).name)}<button type="button" data-pick="">Close</button></h2><div class="gn-body">${g ? strait(g) : country(s)}</div>`);
  }
  let from = null;
  function pick(id, opener) {
    glance(""); still = true; if (id) from = id; picked = id === picked ? "" : id;
    render();
    if (picked) { $("gnPick")?.focus({preventScroll:true}); if (innerWidth < 1200) document.querySelector(".gn-stage").scrollIntoView({block:"start"}); }
    else if (opener) document.querySelector(`#gulfNow button[data-pick="${from}"], #gulfNow .gt[data-pick="${from}"]`)?.focus({preventScroll:innerWidth >= 1200});
  }
  function costs(all) {
    const series = id => arr(arr(data.prices?.series).find(s => s.id === id)?.observations).filter(o => Number.isFinite(o?.[1]));
    const price = (id, name, href, unit) => {
      const obs = series(id), last = obs.at(-1), prior = last && obs.filter(o => Date.parse(last[0]) - Date.parse(o[0]) >= 7 * DAY).at(-1); if (!last) return "";
      const move = prior ? (last[1] / prior[1] - 1) * 100 : null;
      return `<a href="${href}"><span>${name}</span><b>$${last[1].toFixed(2)}</b><small>${move == null ? "" : `${move >= 0 ? "+" : "−"}${Math.abs(move).toFixed(1)}% in a week, `}${day(last[0])}</small></a>`;
    };
    const box = arr(data.freight?.rates).find(r => r.id === "genoa"), risk = /(\d+(?:\.\d+)?[-–]\d+(?:\.\d+)?%).*?about (\d+(?:\.\d+)?%) pre-war.*?(\d{1,2} \w{3})\)/.exec(all[0].insurance?.t || "");
    return price("brent", "Brent crude", "#markets/oil") + price("jkm", "Asian LNG", "#markets/oil") +
      (box ? `<a href="#markets/shipping"><span>${esc(box.title)} box</span><b>$${box.price.toLocaleString("en-GB")}</b><small>${box.changePct > 0 ? "+" : "−"}${Math.abs(Math.round(box.changePct))}% since the war began, ${day(box.asOf)}</small></a>` : "") +
      (risk ? `<a href="#markets/chokepoints"><span>Hormuz war-risk cover</span><b>${esc(risk[1].replace("-", "–"))} of hull</b><small>${esc(risk[2])} before the war, ${esc(risk[3])}</small></a>` : "");
  }
  function states() {
    return STATES.map(s => ({...s, v:score(s.id)})).sort((a, b) => (b.v?.now || 0) - (a.v?.now || 0)).map(({id, name, v}) =>
      `<li><button type="button" data-pick="${id}" aria-pressed="${picked === id}"><span>${name}</span><b>${v ? v.now.toFixed(1) : "–"}</b><i class="gn-bar" aria-hidden="true"><i style="inline-size:${(v?.now || 0) * 10}%;background:var(--lv${v?.band || 1})"></i></i><small>${!v ? "" : v.change ? `${v.change > 0 ? "▲" : "▼"} ${Math.abs(v.change).toFixed(1)}` : "No change"}</small></button></li>`).join("");
  }
  /** How far a report can be trusted, in one or two words: [words, tone, explanation]. */
  function trust(e) {
    const v = e?.evidence || {}, n = v.independentCount || v.newsrooms || 0;
    if (v.official) return ["Official record", "ok", v.label];
    if (v.status === "confirmed") return [`Confirmed by ${n}`, "ok", v.label];
    if (v.partisanOnly || /state media|partisan/i.test(v.label || "")) return ["State media only", "bad", v.label];
    if (v.status === "claimed") return ["Unconfirmed claim", "bad", v.label];
    if (v.status === "attributed") return ["One side's account", "mid", v.label];
    return n > 1 ? [`${n} newsrooms, unconfirmed`, "mid", v.label] : ["Single source", "mid", v.label];
  }
  const GRADES = {A:"completely reliable", B:"usually reliable", C:"fairly reliable", D:"not usually reliable", E:"unreliable", F:"reliability cannot be judged"};
  const HOME = new Set(["hormuz", "redsea", "gulf", "iran", "iraq"]);
  /** Reports of the last 24 hours on the Gulf, Iran, Iraq and the two straits, in the site's own order of importance. */
  function reports(limit = 60) {
    const source = window.MenaEvents; if (!source?.ready?.()) return [];
    const full = new Map(arr(data.feed?.events).map(e => [e.eventId, e]));
    return source.today(limit).map(r => ({r, e:full.get(r.eventId) || r})).filter(({r}) => HOME.has(r.origin || r.theatre) && Date.now() - Date.parse(r.newFactAt || r.last) < DAY);
  }
  function item({r, e}) {
    const [word, tone, why] = trust(e), at = r.newFactAt || r.last, n = Number(e.severity), names = arr(e.sources), sev = n >= 3 ? window.MenaStoryCard?.severityLabel?.(n) : "";
    const grade = Object.keys(e.grades || {}).map(g => g[0]).filter(g => GRADES[g]).sort()[0], mins = Math.max(1, Math.round((Date.now() - Date.parse(at)) / 6e4));
    return `<li><a href="${esc(window.MenaEvents.coverageHref(r) || "#wires")}">${esc(r.title)}</a>
      <p class="gn-tags"><span class="gn-tag" title="${esc((why || "").replace("eligible ", ""))}"><i class="t-${tone}" aria-hidden="true"></i>${esc(word)}</span><span class="gn-tag">${esc(e.tag || "Other")}</span>${sev ? `<span class="gn-tag">${esc(sev)}</span>` : ""}<small${grade ? ` title="Best source grade: ${grade}, ${GRADES[grade]}"` : ""}>${esc(names[0] || "")}${names.length > 1 ? ` +${names.length - 1}` : ""}</small><time datetime="${esc(at)}">${mins < 60 ? mins + "m" : Math.round(mins / 60) + "h"}</time></p></li>`;
  }
  function changes() {
    if (!window.MenaEvents?.ready?.()) return `<li class="empty">Loading reports…</li>`;
    return reports().slice(0, 10).map(item).join("") || `<li class="empty">No report in the last 24 hours.</li>`;
  }
  let set = "iran";
  function next() {
    const tone = {r1:"ok", r2:"ok", r3:"mid", r4:"bad", r5:"bad"}, title = {iran:"US and Iran", redsea:"Red Sea and the Houthis"}, s = col("scenarios", set);
    const cases = arr(s?.cases).filter(c => Number.isFinite(c.prob)); if (!cases.length) return `<p class="empty">${asked ? "No scenario set yet." : "Loading…"}</p>`;
    const past = arr(s.history).filter(h => cases.every(c => Number.isFinite(h.p?.[c.id]))), t = past.map(h => Date.parse(h.d)), t0 = t[0], t1 = t.at(-1), W = 360, H = 96;
    const X = n => (n - t0) / (t1 - t0) * W, Y = n => H - n / 70 * H, prior = past.filter(h => t1 - Date.parse(h.d) >= 7 * DAY).at(-1);
    const chart = past.length > 2 ? `<figure><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Probability of each outcome from ${day(past[0].d)} to ${day(past.at(-1).d)}">${[25, 50].map(n => `<path d="M0 ${Y(n)}H${W}" class="grid"/>`).join("")}${cases.map(c => `<polyline class="t-${tone[c.color] || "none"}" points="${past.map((h, i) => `${X(t[i]).toFixed(1)},${Y(h.p[c.id]).toFixed(1)}`).join(" ")}"/>`).join("")}</svg><figcaption><span>${day(past[0].d)}</span><span>${day(past.at(-1).d)}</span></figcaption></figure>` : "";
    const worse = cases.filter(c => tone[c.color] === "bad").sort((a, b) => b.prob - a.prob)[0], lead = worse?.raise?.[0];
    return `<div class="gn-tabs" role="group" aria-label="Scenario set">${["iran", "redsea"].map(id => `<button type="button" data-set="${id}" aria-pressed="${id === set}">${title[id]}</button>`).join("")}</div>${chart}
      <ul class="gn-out">${cases.map(c => { const d = prior ? c.prob - prior.p[c.id] : 0; return `<li><i class="t-${tone[c.color] || "none"}" aria-hidden="true"></i><span>${esc(c.name)}</span><small>${d ? `${d > 0 ? "▲" : "▼"} ${Math.abs(d)}` : ""}</small><b>${c.prob}%</b></li>`; }).join("")}</ul>
      ${lead ? `<p><b>${esc(worse.name)} becomes likelier if</b> ${esc(/^(An?|The) /.test(lead) ? lead[0].toLowerCase() + lead.slice(1) : lead)}.</p>` : ""}<p><small>Estimates to ${esc((s.horizon || "").split(/ – | - /).at(-1))}. ${prior ? `Arrows show the change since ${day(prior.d)}.` : ""}</small></p>`;
  }
  const put = (id, html) => { const el = $(id); if (el && el.dataset.h !== html) { el.innerHTML = html; el.dataset.h = html; } };
  function render() {
    if (!$("gulfNow")) return;
    const all = gates(), v = verdict(all), at = all.map(g => g.assessedAt).filter(Boolean).sort().at(-1);
    $("gnHead").textContent = v.head; $("gnSub").textContent = v.sub;
    $("gnAt").textContent = at ? `Automated assessment, ${day(at)} ${clock(at)} Dubai` : "";
    drawMap(all); put("gnStates", states()); put("gnChanges", changes()); put("gnNext", next()); detail();
  }
  window.MenaGulfNow = {render, attacks, gates, verdict};
  $("gulfNow")?.addEventListener("click", e => {
    const tab = e.target.closest("[data-set]"), spot = e.target.closest("[data-pick]");
    if (tab) { set = tab.dataset.set; put("gnNext", next()); document.querySelector(`#gnNext [data-set="${set}"]`)?.focus(); }
    else if (spot) pick(spot.dataset.pick, spot);
  });
  $("gulfNow")?.addEventListener("keydown", e => {
    if (e.key === "Escape" && over && !picked) glance("");
    else if (e.key === "Escape" && picked && !e.target.closest("#mapTv")) pick("", e.target);
    else if ((e.key === "Enter" || e.key === " ") && e.target.matches(".gt")) { e.preventDefault(); pick(e.target.dataset.pick, e.target); }
  });
  const target = e => e.target.closest?.("#gnMap [data-hover]")?.dataset.hover || e.target.closest?.("#gnStates [data-pick]")?.dataset.pick || "";
  $("gulfNow")?.addEventListener("pointerover", e => { if (e.pointerType === "mouse" && !still) glance(target(e)); });
  $("gulfNow")?.addEventListener("pointermove", e => { if (still && (e.movementX || e.movementY)) { still = false; if (e.pointerType === "mouse") glance(target(e)); } });
  $("gulfNow")?.addEventListener("pointerleave", () => glance(""));
  $("gulfNow")?.addEventListener("focusin", e => { if (e.target.matches(":focus-visible")) glance(target(e)); });
  $("gulfNow")?.addEventListener("focusout", () => glance(""));
  document.addEventListener("mena:scheme", () => { if ($("gulfNow")) drawMap(gates()); });
  load(); setInterval(load, 5 * 6e4);
  for (const type of ["mena:changes", "mena:today-map"]) document.addEventListener(type, () => { put("gnChanges", changes()); drawMap(gates()); });
  let width = innerWidth; addEventListener("resize", () => { if (Math.abs(innerWidth - width) > 60) { width = innerWidth; render(); } });
})();
