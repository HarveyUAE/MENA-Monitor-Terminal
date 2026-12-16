/* Conflict desk: one full-page desk per theatre at #theatres/<id>[/background].
   Pulls the already-published JSON (feed, situation, signals, level history, theatre levels, calendar, quotes) and merges it into one timeline.
   Every module is omitted when it has no data. Nothing here writes to the data files. */
(() => {
  "use strict";
  const L = () => window.MenaLevels || null;
  const esc = s => String(s ?? "").replace(/[&<>"']/g, m => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[m]));
  const arr = v => Array.isArray(v) ? v : [];
  const DAY = 864e5;
  const SEEN_KEY = id => "menaDeskSeen." + id;
  const SEEN_AFTER = () => Number(window.MENA_DESK_SEEN_MS) || 10000;
  const POLL = 3 * 60e3;
  const TABS = ["timeline", "markets", "scenarios", "background"];
  const FILTERS = [["all", "All"], ["wire", "Wire"], ["osint", "OSINT"], ["official", "Official"], ["levels", "Levels"]];
  const TYPE_LABEL = {wire: "WIRE", osint: "OSINT", official: "OFFICIAL", level: "LEVEL", scen: "SCEN"};
  const safeUrl = u => { try { const x = new URL(u, location.href); return /^https?:$/.test(x.protocol) ? x.href : ""; } catch { return ""; } };

  const state = {id: null, mount: null, tab: "timeline", filter: "all", older: false, open: new Set(), data: null, rows: [], loadedAt: 0,
    lastVisit: null, spSeenAtVisit: null, timer: null, poll: null, token: 0, root: null};

  /* ---------- data ---------- */
  const getJson = async (path, maxAgeMs = 60e3) => {
    try {
      if (typeof window.menaSiteJson === "function") { const r = await window.menaSiteJson(path, {maxAgeMs}); if (r != null) return r; }
    } catch {}
    try { const r = await fetch(path, {cache: "no-cache"}); return r.ok ? await r.json() : null; } catch { return null; }
  };
  async function load() {
    const names = ["feed", "situation", "signals", "level-history", "theatre-levels", "calendar", "market-quotes", "desk"];
    const res = await Promise.all(names.map(n => getJson("data/" + n + ".json", n === "market-quotes" ? 60e3 : 120e3).catch(() => null)));
    return Object.fromEntries(names.map((n, i) => [n, res[i]]));
  }

  /* ---------- matching ---------- */
  const SCOPE_MAP = {hormuz: ["hormuz"], redsea: ["redsea"]};
  const AREA_MAP = {Gulf: ["gulf"], Iran: ["iran"], "Red Sea": ["redsea"], "Horn of Africa": ["horn"], Sudan: ["sudan"], "North Africa": ["maghreb", "libya"],
    "Levant & Iraq": ["levant", "iraq", "lebanon", "syria"], "Israel & Palestine": ["levant"]};
  const KEYWORDS = {
    hormuz: /hormuz|strait|tanker|fujairah|gulf of oman|lng/i, iran: /\biran|tehran|irgc|blockade|nuclear/i, redsea: /red sea|houthi|yemen|suez|bab|yanbu/i,
    levant: /israel|gaza|palestin|west bank|idf/i, lebanon: /leban|hezbollah|unifil|beirut/i, sudan: /sudan|rsf|khartoum/i, syria: /syria|damascus/i,
    opec: /opec|crude|oil|brent|aramco/i, iraq: /iraq|baghdad|kurd|basra/i, turkey: /turk|lira|ankara|tcmb/i, horn: /somali|eritrea|ethiopia|djibouti|horn/i,
    gulf: /gulf|uae|saudi|qatar|kuwait|bahrain|oman|gcc/i, libya: /libya|tripoli|benghazi/i, eastmed: /cyprus|east(ern)? med|gas|egypt/i,
    nile: /nile|gerd|egypt|ethiopia/i, maghreb: /morocco|algeria|tunisia|sahara|maghreb/i};
  const scenSetId = id => id === "hormuz" || id === "iran" ? "iran" : id === "redsea" ? "redsea" : null;
  const sitMatches = (ev, id) => {
    const t = [...arr(ev.theatres)]; if (ev.theatre) t.push(ev.theatre);
    if (t.length) return t.includes(id);
    if (SCOPE_MAP[ev.scope]) return SCOPE_MAP[ev.scope].includes(id);
    if (ev.scope === "sanctions") return /iran/i.test(ev.title || "") ? id === "iran" : id === "gulf";
    return false;
  };
  const sigMatches = (s, id) => {
    if (arr(s.theatres).length) return s.theatres.includes(id);
    return arr(s.areas).some(a => (AREA_MAP[a] || []).includes(id));
  };
  const calMatches = (c, id) => {
    const t = [...arr(c.theatres)]; if (c.theatre) t.push(c.theatre);
    if (t.length) return t.includes(id);
    const kw = KEYWORDS[id]; return kw ? kw.test((c.title || "") + " " + (c.context || "")) : false;
  };

  /* ---------- timeline rows ---------- */
  const gradeRank = g => { const m = /^([A-F])([1-6])/.exec(g || ""); return m ? (m[1].charCodeAt(0) - 65) * 6 + Number(m[2]) : 99; };
  const bestGrade = grades => Object.keys(grades || {}).sort((a, b) => gradeRank(a) - gradeRank(b))[0] || "";
  const pickUrl = urls => { const u = arr(urls).filter(x => safeUrl(x)); return u.find(x => !/news\.google\.com/.test(x)) || u[0] || ""; };
  const ms = v => { const t = Date.parse(v); return Number.isFinite(t) ? t : 0; };

  function buildRows(id, D) {
    const rows = [];
    const feed = D.feed || {};
    const evKeys = new Set();
    for (const e of arr(feed.events)) {
      evKeys.add(e.key);
      if (e.theatre !== id) continue;
      rows.push({type: "wire", t: ms(e.last || e.first), title: e.title, grade: bestGrade(e.grades), n: arr(e.sources).length || e.size || 1, sev: e.severity,
        url: pickUrl(e.items), key: "w:" + e.key});
    }
    for (const x of arr(feed.items)) {
      if (x.theatre !== id || (Number(x.severity) || 0) < 3 || evKeys.has(x.eventKey) || evKeys.has(x.eventId)) continue;
      rows.push({type: "wire", t: ms(x.publishedAt || x.t), title: x.title, grade: x.grade || "", n: 1 + arr(x.alsoReportedBy).length, sev: x.severity,
        url: x.url, key: "i:" + (x.sourceId || x.url)});
    }
    const wireUrls = new Set(arr(feed.events).filter(e => e.theatre === id).flatMap(e => arr(e.items)));
    for (const ev of arr(D.situation?.events)) {
      if (!sitMatches(ev, id)) continue;
      const rep = arr(ev.reports)[0] || {};
      const official = ev.status === "official" || rep.kind === "official";
      if (!official && arr(ev.reports).some(r => wireUrls.has(r.url))) continue;
      rows.push({type: official ? "official" : "wire", t: ms(ev.publishedAt || ev.latestReportAt || ev.updatedAt), title: ev.title, grade: official ? "A2" : "",
        n: arr(ev.reports).length || 1, url: rep.url || "", key: "s:" + ev.id, sit: ev});
    }
    for (const s of arr(D.signals?.items)) {
      if (!sigMatches(s, id)) continue;
      rows.push({type: "osint", t: ms(s.at), title: s.title, grade: "", n: 1, url: s.url, key: "o:" + s.url, src: s.source});
    }
    const seenLv = new Set();
    for (const c of arr(D["level-history"]?.changes)) {
      if (c.theatre !== id) continue;
      const k = c.at + "|" + c.to; if (seenLv.has(k)) continue; seenLv.add(k);
      rows.push({type: "level", t: ms(c.at), title: `Level ${c.from} \u2192 ${c.to}`, grade: "", n: 0, key: "l:" + k, up: c.to > c.from});
    }
    const sid = scenSetId(id), set = sid && L()?.scen(sid);
    const B = window.MenaScenarioBands;
    if (set && B) {
      const h = arr(set.history).filter(r => ms(r.d)).sort((a, b) => ms(a.d) - ms(b.d));
      for (let i = 1; i < h.length; i++) for (const c of arr(set.cases)) {
        const a = h[i - 1].p?.[c.id], b = h[i].p?.[c.id];
        if (!Number.isFinite(Number(a)) || !Number.isFinite(Number(b)) || B.band(a) === B.band(b)) continue;
        rows.push({type: "scen", t: ms(h[i].d) + 12 * 36e5, dateOnly: true, title: `${c.name}: ${B.word(a)} \u2192 ${B.word(b)} (${a}% \u2192 ${b}%)`, grade: "", n: 0, key: "c:" + c.id + h[i].d, up: b > a});
      }
    }
    return rows.filter(r => r.t && r.title).sort((a, b) => b.t - a.t);
  }

  /* ---------- time ---------- */
  const dxb = (t, o) => new Date(t).toLocaleString("en-GB", {timeZone: "Asia/Dubai", hour12: false, ...o});
  const timeCell = r => {
    const now = Date.now(), same = dxb(r.t, {day: "numeric", month: "numeric"}) === dxb(now, {day: "numeric", month: "numeric"});
    if (r.dateOnly) return dxb(r.t, {day: "numeric", month: "short"});
    return same ? dxb(r.t, {hour: "2-digit", minute: "2-digit"}) : dxb(r.t, {day: "numeric", month: "short"}) + " " + dxb(r.t, {hour: "2-digit", minute: "2-digit"});
  };
  const dateLabel = t => dxb(t, {day: "numeric", month: "short"});

  /* ---------- header ---------- */
  const lastChange = (id, D) => {
    const ch = arr(D["level-history"]?.changes).filter(c => c.theatre === id).sort((a, b) => ms(b.at) - ms(a.at))[0];
    return ch || null;
  };
  function headerHtml(id, D) {
    const M = L(), t = M.TM[id], s = M.lvl(id), tl = D["theatre-levels"]?.theatres?.[id];
    const pub = M.lv(id), model = tl && Number.isFinite(Number(tl.level)) ? Number(tl.level) : null;
    const ch = lastChange(id, D);
    const sinceIso = ch && ch.to === pub ? ch.at : (tl && model === pub ? tl.since : null);
    const days = sinceIso ? Math.max(0, Math.floor((Date.now() - ms(sinceIso)) / DAY)) : null;
    const bits = [];
    bits.push(M.lvBadge(id));
    if (s.basis !== "structural" && s.trend) bits.push(`<span class="desk-trend">${M.arrowT(s.trend)} ${esc(M.cwWord(s.trend))}</span>`);
    if (days != null) bits.push(`<span class="desk-meta mono">${days}d at level</span>`);
    if (ch) bits.push(`<span class="desk-meta">Last change <b class="mono">${esc(ch.from)} \u2192 ${esc(ch.to)}</b> ${esc(dateLabel(ms(ch.at)))}</span>`);
    if (model != null && model !== pub) bits.push(`<span class="desk-chip" title="The automated model's reading differs from the published level">Model reads ${model}</span>`);
    return `<header class="desk-head"><div class="desk-title"><a class="desk-back" href="#theatres" aria-label="All theatres">Theatres</a><span class="desk-sep" aria-hidden="true">/</span>
      <h1 tabindex="-1">${esc(t[1])}</h1><span class="desk-type">${esc(t[2])}</span></div><div class="desk-badges">${bits.join("")}</div>
      <div class="desk-links"><a class="btn sm" href="${esc(mapHref(id))}">Open on map \u2192</a>${guideLink(id)}</div></header>`;
  }
  const guideLink = id => { const h = L().guideHref(id); return h ? `<a class="btn sm" href="${esc(h)}">Theatre guide</a>` : ""; };
  const mapHref = id => {
    const c = L().TM[id]?.[3], z = id === "hormuz" ? 7 : 5;
    return Array.isArray(c) ? `#map/24h/default/${c[1]},${c[0]},${z}` : "#map";
  };

  /* ---------- AI line ---------- */
  function aiHtml(id, D, rows) {
    const tl = D["theatre-levels"]?.theatres?.[id];
    let label = "", body = "", chips = "";
    if (tl?.delta) { label = "What changed"; body = tl.delta; }
    else if (tl?.criterion) {
      label = "Model criterion"; body = tl.criterion;
      chips = arr(tl.refs).filter(r => r && r.title).slice(0, 5).map(r => {
        const u = safeUrl(r.url);
        const inner = `<b class="mono">${esc(r.grade || "\u2013")}</b> ${esc(String(r.publisher || "").slice(0, 24))}`;
        return u ? `<a class="desk-cite" href="${esc(u)}" target="_blank" rel="noopener" title="${esc(r.title)}">${inner}</a>` : `<span class="desk-cite" title="${esc(r.title)}">${inner}</span>`;
      }).join("");
    } else {
      const ev = rows.find(r => r.sit)?.sit, ins = ev?.insight;
      const what = ins?.what?.text, why = ins?.why?.text;
      if (what) { label = "Latest assessment"; body = what + (why ? " " + why : ""); }
    }
    const since = sinceHtml(id, D, rows);
    if (!body && !since) return "";
    return `<section class="desk-ai" aria-label="Desk read">${body ? `<p><span class="desk-label">${esc(label)}</span> ${esc(body)}</p>` : ""}${chips ? `<div class="desk-cites">${chips}</div>` : ""}${since}</section>`;
  }
  const spStats = id => {
    const set = scenSetId(id) && L()?.scen(scenSetId(id)); if (!set) return null;
    const sp = arr(set.cases).flatMap(c => arr(c.signposts));
    return sp.length ? {seen: sp.filter(x => x.status === "seen").length, total: sp.length} : null;
  };
  function sinceHtml(id, D, rows) {
    if (!state.lastVisit) return "";
    const n = rows.filter(r => r.t > state.lastVisit && r.type !== "scen").length, sp = spStats(id);
    const dsp = sp && state.spSeenAtVisit != null ? Math.max(0, sp.seen - state.spSeenAtVisit) : null;
    return `<p class="desk-since" data-since><span class="desk-label">Since your last visit</span> <b class="mono">+${n}</b> events${dsp != null ? ` \u00b7 <b class="mono">${dsp}</b> signposts seen` : ""}<span class="desk-meta"> (${esc(dateLabel(state.lastVisit))} ${esc(dxb(state.lastVisit, {hour: "2-digit", minute: "2-digit"}))} Dubai)</span></p>`;
  }

  /* ---------- timeline ---------- */
  function rowHtml(r) {
    const fresh = state.lastVisit && r.t > state.lastVisit;
    const open = state.open.has(r.key);
    const tag = `<span class="desk-tag" data-type="${r.type}">${TYPE_LABEL[r.type]}</span>`;
    const grade = r.grade ? `<span class="desk-grade mono" title="Source grade">${esc(r.grade)}</span>` : `<span class="desk-grade"></span>`;
    const n = r.n ? `<span class="desk-n mono" title="${r.n} source${r.n === 1 ? "" : "s"}">${r.n} src</span>` : `<span class="desk-n"></span>`;
    const act = r.sit ? "sit" : r.type === "wire" ? "wire" : r.type === "osint" ? "osint" : "";
    const title = act ? `<button type="button" class="desk-ttl" data-act="${act}" data-key="${esc(r.key)}" aria-expanded="${r.sit ? open : "false"}">${esc(r.title)}</button>` : `<span class="desk-ttl static">${esc(r.title)}</span>`;
    const detail = r.sit && open ? sitDetail(r.sit) : "";
    return `<li class="desk-row${fresh ? " is-new" : ""}" data-type="${r.type}" data-key="${esc(r.key)}"${r.sev >= 4 ? ` data-sev="high"` : ""}>
      <span class="desk-dot" ${fresh ? `title="New since your last visit" role="img" aria-label="New since your last visit"` : `aria-hidden="true"`}></span>
      <time class="desk-time mono" datetime="${new Date(r.t).toISOString()}">${esc(timeCell(r))}</time>${tag}${grade}${title}${n}${detail}</li>`;
  }
  function sitDetail(ev) {
    const ins = ev.insight || {}, row = (k, v) => v?.text ? `<dt>${k}</dt><dd>${esc(v.text)}</dd>` : "";
    const body = row("What", ins.what) + row("Why", ins.why) + row("Watch", ins.watch);
    const rep = arr(ev.reports)[0], u = safeUrl(rep?.url);
    return `<div class="desk-detail">${body ? `<dl>${body}</dl>` : `<p class="mute">${esc(rep?.excerpt || "No assessment yet for this event.")}</p>`}${u ? `<a class="desk-src" href="${esc(u)}" target="_blank" rel="noopener">${esc(rep.publisher || "Source")} \u2197</a>` : ""}</div>`;
  }
  function timelineHtml() {
    const all = state.rows;
    const match = r => state.filter === "all" || (state.filter === "levels" ? r.type === "level" || r.type === "scen" : r.type === state.filter);
    const counts = Object.fromEntries(FILTERS.map(([k]) => [k, all.filter(r => k === "all" || (k === "levels" ? r.type === "level" || r.type === "scen" : r.type === k)).length]));
    const cutoff = Date.now() - 7 * DAY;
    const rows = all.filter(match), recent = rows.filter(r => r.t >= cutoff), older = rows.filter(r => r.t < cutoff);
    const shown = state.older ? rows : recent;
    const chips = FILTERS.filter(([k]) => k === "all" || counts[k]).map(([k, label]) =>
      `<button type="button" class="desk-f" data-filter="${k}" aria-pressed="${state.filter === k}">${label}<span class="mono"> ${counts[k]}</span></button>`).join("");
    let last = "", html = "";
    for (const r of shown) {
      const day = dateLabel(r.t);
      if (day !== last) { html += `<li class="desk-day" aria-hidden="true">${esc(day)}</li>`; last = day; }
      html += rowHtml(r);
    }
    return `<section class="desk-panel" aria-label="Timeline"><div class="desk-ph"><h2>Timeline</h2><div class="desk-filters" role="group" aria-label="Filter timeline">${chips}</div></div>
      ${shown.length ? `<ul class="desk-list" data-count="${shown.length}">${html}</ul>` : `<p class="desk-none">Nothing in the last 7 days${older.length ? "." : " for this filter."}</p>`}
      ${older.length && !state.older ? `<button type="button" class="btn sm desk-older" data-older>Show older (${older.length})</button>` : ""}</section>`;
  }

  /* ---------- side modules ---------- */
  const mod = (cls, title, body, more = "") => `<section class="desk-panel desk-mod ${cls}" aria-label="${esc(title)}"><div class="desk-ph"><h2>${esc(title)}</h2>${more}</div>${body}</section>`;

  const KPI_BY_CHANNEL = id => ({
    Oil: ["BZ"], LNG: ["jkm"], Gas: ["jkm"],
    Shipping: id === "hormuz" ? ["hormuz", "warrisk", "strikes"] : [],
    FX: [id === "iran" ? "irr" : "egp"]
  });
  function marketsHtml(id, D) {
    const M = L(), chn = M.CHN[id]; if (!chn) return "";
    const kpis = Object.fromEntries(arr(M.snap()?.kpis).map(k => [k.id, k]));
    const map = KPI_BY_CHANNEL(id), ids = [];
    for (const c of chn) for (const k of arr(map[c])) if (!ids.includes(k)) ids.push(k);
    const rows = [];
    for (const k of ids) {
      if (k === "BZ") {
        const q = D["market-quotes"]?.BZ;
        if (q && Number.isFinite(q.price) && Date.now() - q.at * 1000 < 4 * DAY) {
          const ch = Number(q.change);
          rows.push(`<li><span>Brent futures</span><b class="mono">$${q.price.toFixed(2)}</b><span class="mono ${ch > 0 ? "up" : ch < 0 ? "dn" : ""}">${Number.isFinite(ch) ? (ch > 0 ? "+" : ch < 0 ? "\u2212" : "") + Math.abs(ch).toFixed(2) + "%" : ""}</span></li>`);
        }
      } else if (kpis[k]) {
        const x = kpis[k];
        rows.push(`<li title="${esc(x.delta || "")}"><span>${esc(x.label)}</span><b class="mono">${esc(x.value)}</b><span class="mute mono">${esc(x.unit || "")}</span></li>`);
      }
    }
    if (!rows.length) return "";
    return mod("mod-markets", "Markets", `<ul class="desk-kv">${rows.join("")}</ul><p class="desk-foot">Channels: ${esc(chn.join(", "))} \u00b7 <a href="#markets">Markets</a></p>`);
  }
  function scenariosHtml(id) {
    const sid = scenSetId(id), set = sid && L().scen(sid), B = window.MenaScenarioBands;
    if (!set || !arr(set.cases).length || !B) return "";
    const cases = arr(set.cases).map(c => {
      const mv = B.move(set.history, c.id, c.prob);
      return `<li><span>${esc(c.name)}</span><b class="mono">${esc(c.prob)}%</b><span class="desk-band">${esc(B.word(c.prob))}${mv ? ` <span class="desk-mv" data-dir="${mv.dir}" title="Was ${esc(mv.from)}">${mv.dir === "up" ? "\u25b2" : "\u25bc"}</span>` : ""}</span></li>`;
    }).join("");
    const sp = spStats(id);
    const note = id === "hormuz" ? `<p class="desk-foot">Uses the US\u2013Iran scenario set.</p>` : "";
    return mod("mod-scen", "Scenarios", `<ul class="desk-kv desk-cases">${cases}</ul>${sp ? `<p class="desk-foot"><b class="mono">${sp.seen}/${sp.total}</b> signposts seen \u00b7 as of ${esc(set.asOf || "")}</p>` : ""}${note}`,
      `<a class="desk-more" href="#scenarios">Open \u2192</a>`);
  }
  function calendarHtml(id, D) {
    const today = new Date().toISOString().slice(0, 10), end = new Date(Date.now() + 14 * DAY).toISOString().slice(0, 10);
    const items = arr(D.calendar?.items).filter(c => /^\d{4}-\d{2}-\d{2}$/.test(c.date) && c.date >= today && c.date <= end && calMatches(c, id))
      .sort((a, b) => a.date.localeCompare(b.date)).slice(0, 8);
    if (!items.length) return "";
    const li = items.map(c => {
      const u = safeUrl(c.url), t = esc(c.title);
      return `<li><time class="mono">${esc(new Date(c.date + "T12:00:00Z").toLocaleDateString("en-GB", {day: "numeric", month: "short", timeZone: "UTC"}))}</time><span>${u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${t}</a>` : t}${c.status === "tentative" ? `<span class="desk-meta"> (tentative)</span>` : ""}</span></li>`;
    }).join("");
    return mod("mod-cal", "Next 14 days", `<ul class="desk-cal">${li}</ul>`);
  }
  function actorsHtml(id) {
    const M = L(), c = M.ctx()?.theatres?.[id]; if (!c) return "";
    const dis = arr(c.disagree), actors = arr(c.actors);
    if (!dis.length && !actors.length) return "";
    let body = "";
    if (dis.length) { try { body += `<details class="desk-fold"><summary>Where views differ <span class="mono">${dis.length}</span></summary>${dis.map(d => M.disCard(d, id)).join("")}${c.deskView ? `<p class="desk-view">${esc(c.deskView)}</p>` : ""}</details>`; } catch {} }
    if (actors.length) body += `<details class="desk-fold"><summary>Actors <span class="mono">${actors.length}</span></summary>${actors.map(a => `<div class="desk-actor"><b>${esc(a.name)}</b><dl><dt>Aims</dt><dd>${esc(a.aims)}</dd><dt>Red lines</dt><dd>${esc(a.redlines)}</dd><dt>Leverage</dt><dd>${esc(a.leverage)}</dd></dl></div>`).join("")}</details>`;
    return body ? mod("mod-actors", "Actors & views", body) : "";
  }

  /* ---------- background ---------- */
  function backgroundHtml(id) {
    const M = L(), t = M.TM[id], g = M.guideHref(id);
    return `<section class="desk-panel pane-bg" aria-label="Background"><div class="desk-ph"><h2>Background</h2>${g ? `<a class="desk-more" href="${esc(g)}">Full theatre guide \u2192</a>` : ""}</div>
      <div class="desk-bg"><p>${esc(t[4])}</p><h3 class="desk-label">Indicators to watch</h3><ul>${arr(t[5]).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
      <div id="deskGuide" class="desk-guide" aria-live="polite"></div></div></section>`;
  }
  async function fillGuide(id, token) {
    const box = state.root?.querySelector("#deskGuide"); if (!box) return;
    const g = await getJson("data/guides/" + id + ".json", 300e3);
    if (token !== state.token || !g || !Array.isArray(g.chapters)) return;
    const href = L().guideHref(id); if (!href) return;
    box.innerHTML = `<h3 class="desk-label">Guide chapters</h3><ul class="desk-chap">${g.chapters.map(c => `<li><a href="${esc(L().guideHref(id, c.id) || href + "/" + c.id)}">${esc(c.title)}</a></li>`).join("")}</ul>`;
  }

  /* ---------- render ---------- */
  const tabsHtml = id => TABS.map(t => `<a class="desk-tab" data-tab="${t}" href="#theatres/${esc(id)}${t === "timeline" ? "" : "/" + t}" aria-current="${state.tab === t ? "page" : "false"}">${t[0].toUpperCase() + t.slice(1)}</a>`).join("");

  function paint() {
    const {id, data: D} = state, M = L(); if (!M || !D) return;
    const scroller = state.root?.querySelector(".desk-list");
    const prevY = scroller ? scrollY : null;
    const side = [marketsHtml(id, D), scenariosHtml(id), calendarHtml(id, D), actorsHtml(id)].filter(Boolean).join("");
    state.rows = buildRows(id, D);
    state.root.dataset.tab = state.tab;
    state.root.innerHTML = headerHtml(id, D) + aiHtml(id, D, state.rows) + `<nav class="desk-tabs" aria-label="Desk sections">${tabsHtml(id)}</nav>
      <div class="desk-grid"><main class="desk-main"><div class="pane-tl">${timelineHtml()}</div>${backgroundHtml(id)}</main><aside class="desk-side">${side}</aside></div>`;
    if (prevY != null) scrollTo(0, prevY);
    if (state.tab === "background") fillGuide(id, state.token);
  }

  function readSeen(id) {
    try {
      const v = JSON.parse(localStorage.getItem(SEEN_KEY(id)));
      if (v && Number.isFinite(v.at)) return v;
    } catch {}
    return null;
  }
  function saveSeen() {
    const {id, data: D} = state; if (!id) return;
    const sp = spStats(id);
    try { localStorage.setItem(SEEN_KEY(id), JSON.stringify({at: Date.now(), sp: sp ? sp.seen : null})); } catch {}
  }

  async function render(id, mount, tab) {
    const M = L(); if (!M || !M.TM[id] || !mount) return;
    const t = TABS.includes(tab) ? tab : "timeline";
    if (state.id === id && state.mount === mount && state.data) {
      if (t !== state.tab) { state.tab = t; paint(); document.title = `${M.TM[id][1]} \u00b7 MENA Monitor`; }
      return;
    }
    leave();
    state.id = id; state.mount = mount; state.tab = t; state.filter = "all"; state.older = false; state.open = new Set(); state.data = null;
    const token = ++state.token;
    const seen = readSeen(id);
    state.lastVisit = seen ? seen.at : null; state.spSeenAtVisit = seen ? seen.sp : null;
    mount.innerHTML = `<div class="desk" data-tab="${t}" data-desk-root><p class="desk-none">Loading ${esc(M.TM[id][1])} desk\u2026</p></div>`;
    state.root = mount.firstElementChild;
    const D = await load();
    if (token !== state.token) return;
    state.data = D; state.loadedAt = Date.now();
    paint();
    state.root.querySelector("h1")?.focus({preventScroll: true});
    state.timer = setTimeout(saveSeen, SEEN_AFTER());
    state.poll = setInterval(refresh, POLL);
    document.addEventListener("mena:feed-updated", onFeed);
    document.addEventListener("visibilitychange", onVis);
    addEventListener("pagehide", saveSeen);
  }
  async function refresh() {
    if (document.hidden || !state.id) return;
    const token = state.token, D = await load();
    if (token !== state.token || !state.id) return;
    state.data = D; state.loadedAt = Date.now(); paint();
  }
  let feedDebounce = 0;
  const onFeed = () => { clearTimeout(feedDebounce); feedDebounce = setTimeout(() => { if (state.id && Date.now() - state.loadedAt > 30e3) refresh(); }, 4000); };
  const onVis = () => { if (!document.hidden && state.id && Date.now() - state.loadedAt > POLL) refresh(); };
  function leave() {
    if (!state.id) return;
    clearTimeout(state.timer); clearInterval(state.poll); clearTimeout(feedDebounce);
    document.removeEventListener("mena:feed-updated", onFeed);
    document.removeEventListener("visibilitychange", onVis);
    removeEventListener("pagehide", saveSeen);
    if (state.data) saveSeen();
    state.id = null; state.data = null; state.token++;
    if (state.mount) state.mount.innerHTML = "";
    state.mount = null; state.root = null;
  }

  /* ---------- interaction ---------- */
  document.addEventListener("click", e => {
    const root = state.root; if (!root || !root.contains(e.target)) return;
    const f = e.target.closest("[data-filter]");
    if (f) { state.filter = f.dataset.filter; state.older = false; paint(); root.querySelector(`[data-filter="${state.filter}"]`)?.focus(); return; }
    if (e.target.closest("[data-older]")) { state.older = true; paint(); return; }
    const b = e.target.closest("[data-act]"); if (!b) return;
    const row = state.rows.find(r => r.key === b.dataset.key); if (!row) return;
    if (b.dataset.act === "sit") {
      state.open.has(row.key) ? state.open.delete(row.key) : state.open.add(row.key);
      paint(); root.querySelector(`[data-key="${CSS.escape(row.key)}"] .desk-ttl`)?.focus();
    } else if (b.dataset.act === "osint") {
      const u = safeUrl(row.url); if (u) window.open(u, "_blank", "noopener");
    } else if (row.url) L().openSource(row.url, row.title);
  });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || !state.id || e.defaultPrevented) return;
    if (document.querySelector("dialog[open]") || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
    location.hash = "#theatres";
  });

  window.MenaDesk = {render, leave, _state: state};
})();
