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
  const band = n => n > 0 ? Math.min(5, Math.ceil(n / 2)) : 0;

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
    {id:"SA", name:"Saudi Arabia", geo:"Saudi Arabia", re:/Saudi|Riyadh|Jeddah|Yanbu|Dammam|Jubail/i, route:"Red Sea pipeline"},
    {id:"AE", name:"UAE", geo:"United Arab Emirates", re:/UAE|Emirat|Dubai|Abu Dhabi|Fujairah|Khor Fakkan|Sharjah/i, route:"Fujairah pipeline"},
    {id:"IQ", name:"Iraq", geo:"Iraq", re:/Iraq|Basra|Baghdad|Kurdistan/i, route:"almost none"},
    {id:"KW", name:"Kuwait", geo:"Kuwait", re:/Kuwait/i, route:"none"},
    {id:"QA", name:"Qatar", geo:"Qatar", re:/Qatar|Doha|Ras Laffan/i, route:"none"},
    {id:"BH", name:"Bahrain", geo:"Bahrain", re:/Bahrain|Manama/i, route:"none"},
    {id:"OM", name:"Oman", geo:"Oman", re:/Oman(?!i? Sea)|Muscat|Khasab|Sohar|Duqm|Salalah/i, fixed:"Ports outside the strait"},
    {id:"YE", name:"Yemen", geo:"Yemen", re:/Yemen|Sanaa|Taiz|Aden|Hodeidah|Ras Isa|Marib/i, fixed:"On Bab el-Mandeb"},
  ];
  const SCORES = [["security", "Security"], ["macro", "Economy"], ["energy", "Energy"], ["fx", "Currency"], ["credit", "Credit"]];

  let data = {}, asked = false;
  const read = name => (window.menaSiteJson ? window.menaSiteJson(name, {maxAgeMs:6e4}) : fetch(name).then(r => r.ok ? r.json() : Promise.reject(r.status))).catch(() => null);
  async function load() {
    const names = ["data/desk.json", "data/feed.json", "data/portwatch.json", "data/hormuz-exposure.json", "data/bypass-routes.json", "data/commodities.json", "data/shipping.json", "data/country-week.json", "mena-geo.json"];
    const got = await Promise.all(names.map(read));
    const [desk, feed, flows, oil, bypass, prices, freight, week, geo] = got.map((v, i) => v || data.raw?.[i] || null);
    data = {raw:[desk, feed, flows, oil, bypass, prices, freight, week, geo], desk, feed, flows, oil, bypass, prices, freight, week, geo};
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
    const cards = STATES.map(s => ({...s, card:card(s.id)})).filter(s => s.card), up = cards.filter(s => s.card.trend === "up").map(s => s.name);
    const top = Math.max(0, ...cards.map(s => Number(s.card.security) || 0)), worst = cards.filter(s => Number(s.card.security) >= Math.max(8, top - 1)).map(s => s.name);
    const parts = [];
    if (fine.length && bad.length) parts.push(list(fine.map(says)) + ".");
    if (worst.length) parts.push(`Security risk is highest in ${list(worst)}${up.length ? `, and overall risk is rising in ${list(up)}` : ""}.`);
    return {head, sub:parts.join(" ")};
  }
  const card = id => arr(col("scorecards", "latest")?.countries).find(c => c.id === id);

  /* ---------- the map ---------- */
  function map(all) {
    const small = $("gnMap").clientWidth < 520, W = 640, H = small ? 480 : 430, z = small ? 1.6 : 1, L0 = 30.9, L1 = 63.6;
    const rad = d => d * Math.PI / 180, merc = la => Math.log(Math.tan(Math.PI / 4 + rad(la) / 2)), k = W / rad(L1 - L0), top = merc(31.6);
    const P = ([lo, la]) => [(rad(lo - L0) * k).toFixed(1), ((top - merc(la)) * k).toFixed(1)].map(Number);
    const inside = poly => arr(poly?.[0]).some(([lo, la]) => lo > L0 - 3 && lo < L1 + 3 && la > 9 && la < 34);
    const line = pts => "M" + pts.map(p => P(p).join(",")).join("L");
    const risk = {}; for (const s of STATES) risk[s.geo] = [s.id, card(s.id)?.security, s.name]; risk.Iran = ["IR", card("IR")?.security, "Iran"];
    const land = arr(data.geo).flatMap(c => {
      const polys = arr(c.p).filter(inside); if (!polys.length) return [];
      const d = polys.map(poly => poly.map(ring => line(ring) + "Z").join("")).join(""), r = risk[c.n];
      return [`<path d="${d}"${r?.[1] ? ` style="fill:var(--lv${band(r[1])})"` : ""}/>`];
    }).join("");
    const label = (at, text, cls = "") => { const [x, y] = P(at); return `<text x="${x}" y="${y}" class="${cls}" style="font-size:${12 * z}px">${esc(text)}</text>`; };
    const places = [[[44.8, 23.0], "Saudi Arabia"], [[54.8, 29.9], "Iran"], [[43.4, small ? 31.0 : 30.9], "Iraq"], [[47.4, 16.0], "Yemen"], [[56.7, 20.9], "Oman"], ...(small ? [] : [[[53.9, 23.2], "UAE"], [[46.3, 29.3], "Kuwait"], [[51.2, 24.55], "Qatar"], [[33.2, 27.0], "Egypt"], [[33.6, 17.2], "Sudan"]])];
    const pipes = [[[49.68, 25.94], [46.7, 24.7], [42, 24.3], [38.05, 24.08]], [[53.6, 23.8], [55, 24.4], [56.36, 25.17]]].map(p => `<path d="${line(p)}" class="pipe"/>`).join("");
    const hits = attacks(), marks = WATERS.filter(w => hits.by[w.id]).map(w => { const [x, y] = P(w.at); return `<g><title>${hits.by[w.id]} ship attacks in ${esc(w.name)}, seven days</title><circle cx="${x}" cy="${y}" r="${11 * z}" class="hit"/><text x="${x}" y="${y + 4 * z}" class="hitn" style="font-size:${12 * z}px">${hits.by[w.id]}</text></g>`; }).join("");
    const tags = all.map(g => {
      const [x, y] = P(g.at), w = Math.max((small ? g.short : g.name).length, g.known ? g.word.length : 1) * 7 * z + 22, h = 38 * z, tx = Math.min(W - w - 4, x + g.tag[0]), ty = Math.max(4, Math.min(H - h - 4, y + g.tag[1] * z));
      return `<a href="#markets/chokepoints" aria-label="${esc(g.name)}: ${esc(g.word)}"><circle cx="${x}" cy="${y}" r="${6 * z}" class="gate t-${g.tone}"/><rect x="${tx}" y="${ty}" width="${w}" height="${h}" rx="4" class="tag"/><text x="${tx + 10}" y="${ty + 16 * z}" class="tn" style="font-size:${12 * z}px">${esc(small ? g.short : g.name)}</text><text x="${tx + 10}" y="${ty + 31 * z}" class="ts t-${g.tone}" style="font-size:${12 * z}px">${esc(g.known ? g.word : "–")}</text></a>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="Map of the Gulf and its chokepoints">${land}${pipes}${places.map(p => label(...p)).join("")}${marks}${tags}</svg>`;
  }

  /* ---------- tables ---------- */
  function ships(all) {
    const routes = arr(data.bypass?.groups).flatMap(g => arr(g.routes)), route = re => routes.find(r => re.test(r.name));
    const now = r => r ? `${String(r.now).split(/\. /)[0].replace(/ \([^)]*\)/g, "").replace(/\.$/, "")} (${day(r.asOf)})` : "";
    const east = now(route(/East.West/)), fuj = now(route(/Fujairah/));
    return all.map(g => {
      const seen = !g.row ? `<b class="gn-n">–</b><small>${asked ? "No recent count" : "Loading…"}</small>` :
        `<b class="gn-n">${g.share}%</b> <span class="gn-u">of ${esc(g.row.usualYear)}, signals on</span><i class="gn-bar" aria-hidden="true"><i class="t-${g.tone}" style="inline-size:${Math.min(100, g.share)}%"></i></i>
         <small>${g.row.current} ships, week to ${day(data.flows.through)}${g.dark?.current ? `. About ${g.dark.current} to ${day(g.dark.through)} counting ${g.id === "hormuz" ? "small craft and " : ""}ships that go dark` : ""}</small>`;
      const way = g.id === "hormuz" ? [fuj && "<b>Fujairah line:</b> " + esc(fuj[0].toLowerCase() + fuj.slice(1)), east && "<b>Yanbu line:</b> " + esc(east[0].toLowerCase() + east.slice(1))].filter(Boolean).join("<br>") || esc(g.way) : esc(g.way.replace(/^Cape of Good Hope: roughly|^Alternative is the Cape route \(roughly/, "Round Africa:").replace(/ \(approximate\)|\)$/g, "").replace("extra days", "days longer"));
      return `<tr><th scope="row"><a href="#markets/chokepoints">${esc(g.name)}</a><span class="t-${g.tone}">${esc(g.word)}</span></th><td>${seen}</td>
        <td data-h="Attacks, 7 days"><b class="gn-n">${attacks().known ? g.hits : "–"}</b><small>${g.waters.length ? esc(list(g.waters.map(w => `${attacks().by[w.id]} in ${w.name}`))) : g.id === "suez" ? "The risk is at its southern approach" : ""}</small></td><td data-h="Way round" class="gn-way">${way}</td></tr>`;
    }).join("");
  }
  function costs(all) {
    const series = id => arr(arr(data.prices?.series).find(s => s.id === id)?.observations).filter(o => Number.isFinite(o?.[1]));
    const price = (id, name, href, unit) => {
      const obs = series(id), last = obs.at(-1), prior = last && obs.filter(o => Date.parse(last[0]) - Date.parse(o[0]) >= 7 * DAY).at(-1); if (!last) return "";
      const move = prior ? (last[1] / prior[1] - 1) * 100 : null;
      return `<a href="${href}"><span>${name}</span><b>$${last[1].toFixed(2)}</b><small>${move == null ? "" : `${move >= 0 ? "Up" : "Down"} ${Math.abs(move).toFixed(1)}% in a week, `}${day(last[0])}</small></a>`;
    };
    const box = arr(data.freight?.rates).find(r => r.id === "genoa"), risk = /(\d+(?:\.\d+)?[-–]\d+(?:\.\d+)?%).*?about (\d+(?:\.\d+)?%) pre-war.*?(\d{1,2} \w{3})\)/.exec(all[0].insurance?.t || "");
    return price("brent", "Brent crude", "#markets/oil") + price("jkm", "Asian LNG", "#markets/oil") +
      (box ? `<a href="#markets/shipping"><span>Box, ${esc(box.title)}</span><b>$${box.price.toLocaleString("en-GB")}</b><small>${box.changePct > 0 ? "Up" : "Down"} ${Math.abs(Math.round(box.changePct))}% since ${day(box.baseDate)}. Rate of ${day(box.asOf)}</small></a>` : "") +
      (risk ? `<a href="#markets/chokepoints"><span>Hormuz war-risk cover</span><b>${esc(risk[1].replace("-", "–"))} of hull</b><small>${esc(risk[2])} before the war. Last quote ${esc(risk[3])}</small></a>` : "");
  }
  function incident(state) {
    const days = arr(data.week?.days), rows = days.flatMap(d => arr(data.week.countries?.[state.id]?.[d]).map(x => ({...x, d}))).filter(x => x.level >= 4 && state.re.test(x.title));
    return rows.sort((a, b) => b.d.localeCompare(a.d) || b.level - a.level || b.outlets - a.outlets)[0];
  }
  function states() {
    // Highest security risk first; ties by energy.
    const rank = s => (Number(card(s.id)?.security) || 0) * 100 + (Number(card(s.id)?.energy) || 0);
    return [...STATES].sort((a, b) => rank(b) - rank(a)).map(s => {
      const c = card(s.id), oil = arr(data.oil?.countries).find(x => x.id === s.id), hit = incident(s);
      const score = ([key, label]) => { const n = Number(c?.[key]); return n > 0 ? `<td class="gn-s" data-h="${label}"><i style="background:var(--lv${band(n)});color:var(--lv${band(n)}-ink)" title="${esc(c.why?.[key] || "")}">${n}</i></td>` : `<td class="gn-s" data-h="${label}">–</td>`; };
      const route = oil ? `<b>${oil.total.toFixed(1)} mb/d</b> <small>Way round: ${s.route}</small>` : `<small>${s.fixed || "–"}</small>`;
      return `<tr><th scope="row"><a href="#risk/${s.id}">${s.name}</a>${c?.trend === "up" ? '<span class="gn-up">Rising</span>' : c?.trend === "down" ? '<span class="gn-down">Easing</span>' : ""}</th>${SCORES.map(score).join("")}<td class="gn-oil" data-h="Oil via Hormuz">${route}</td>
        <td class="gn-hit" data-h="Latest serious report">${hit ? `<a href="${esc(/^https?:/.test(hit.url) ? hit.url : "#wires")}" target="_blank" rel="noopener">${esc(hit.title)}</a><small>${day(hit.d)}, ${hit.outlets} ${hit.outlets === 1 ? "outlet" : "outlets"}</small>` : `<small>${data.week ? "None in the last seven days" : "–"}</small>`}</td></tr>`;
    }).join("");
  }
  const HOME = new Set(["hormuz", "redsea", "gulf", "iran", "iraq"]);
  function changes() {
    const source = window.MenaEvents; if (!source?.ready?.()) return `<li class="empty">${asked ? "Loading reports…" : ""}</li>`;
    const rows = source.today(24).filter(r => HOME.has(r.origin || r.theatre) && Date.now() - Date.parse(r.newFactAt || r.last) < DAY).slice(0, 5);
    return rows.map(r => {
      const ok = r.evidence?.status === "confirmed" || /^(Corroborated|Official)/.test(r.evidence?.label || ""), at = r.newFactAt || r.last;
      const today = new Date(Date.parse(at) + DUBAI).toISOString().slice(0, 10) === new Date(Date.now() + DUBAI).toISOString().slice(0, 10);
      return `<li><time datetime="${esc(at)}">${today ? clock(at) : day(at)}</time><p><a href="${esc(source.coverageHref(r) || "#wires")}">${esc(r.title)}</a><small class="${ok ? "" : "is-weak"}">${esc((r.evidence?.label || "Unconfirmed").replace("eligible ", ""))}</small></p></li>`;
    }).join("") || `<li class="empty">No serious change reported in the last 24 hours.</li>`;
  }
  function next() {
    const tone = {r1:"ok", r2:"ok", r3:"mid", r4:"bad", r5:"bad"}, title = {iran:"US and Iran", redsea:"Saudi Arabia and the Houthis"};
    return ["iran", "redsea"].map(id => {
      const s = col("scenarios", id), cases = arr(s?.cases).filter(c => Number.isFinite(c.prob)); if (!cases.length) return "";
      const worse = cases.filter(c => tone[c.color] === "bad").sort((a, b) => b.prob - a.prob)[0], range = c => /\$(\d+)\s?[–-]\s?\$?(\d+)/.exec(c.markets || "");
      return `<section><h3>${title[id]} <small>${esc(s.horizon || "")}</small></h3><div class="gn-sb" aria-hidden="true">${cases.map(c => `<i class="t-${tone[c.color] || "none"}" style="inline-size:${c.prob}%"></i>`).join("")}</div>
        <table class="gn-sc"><caption class="sr-only">${title[id]}: model estimates</caption><thead class="sr-only"><tr><th scope="col">Outcome</th><th scope="col">Probability</th><th scope="col">Brent range</th></tr></thead><tbody>${cases.map(c => `<tr><th scope="row"><i class="t-${tone[c.color] || "none"}" aria-hidden="true"></i>${esc(c.name)}</th><td><b>${c.prob}%</b></td><td>${range(c) ? `Brent $${range(c)[1]}–${range(c)[2]}` : ""}</td></tr>`).join("")}</tbody></table>
        ${arr(worse?.raise)[0] ? `<p><b>${esc(worse.name)} rises if:</b> ${esc(worse.raise[0][0].toLowerCase() === worse.raise[0][0] || /^(An?|The) /.test(worse.raise[0]) ? worse.raise[0][0].toLowerCase() + worse.raise[0].slice(1) : worse.raise[0])}</p>` : ""}</section>`;
    }).join("");
  }

  const put = (id, html) => { const el = $(id); if (el && el.dataset.h !== html) { el.innerHTML = html; el.dataset.h = html; } };
  function render() {
    if (!$("gulfNow")) return;
    const all = gates(), v = verdict(all), at = all.map(g => g.assessedAt).filter(Boolean).sort().at(-1);
    $("gnHead").textContent = v.head; $("gnSub").textContent = v.sub;
    $("gnAt").textContent = at ? `Automated assessment, ${day(at)} ${clock(at)} Dubai` : "";
    put("gnMap", data.geo ? map(all) : ""); put("gnShips", ships(all)); put("gnCost", costs(all)); put("gnStates", states()); put("gnChanges", changes()); put("gnNext", next());
  }
  window.MenaGulfNow = {render, attacks, gates, verdict};
  load(); setInterval(load, 5 * 6e4);
  for (const type of ["mena:changes", "mena:today-map"]) document.addEventListener(type, () => put("gnChanges", changes()));
  let width = innerWidth; addEventListener("resize", () => { if ((innerWidth < 840) !== (width < 840)) render(); width = innerWidth; });
})();
