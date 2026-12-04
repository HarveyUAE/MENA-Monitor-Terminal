(() => {
  "use strict";
  // Exposure lens: pick countries, sectors and chokepoints, get the score and its change, the profile
  // exposure fields, per-case sector impacts ordered by scenario probability, linked wire events (72 h)
  // and dated triggers. Everything is a join over data/desk.json and data/feed.json; nothing is invented.
  // Mounts into #exposureMount (created by the shell); no-ops when it is absent.
  const SEL_KEY = "menaExposure.v1", WATCH_KEY = "menaWatchlist.v1";
  const SECTORS = ["Banks", "Deals", "FX", "Sovereigns"];
  const CHOKES = [["hormuz", "Hormuz"], ["redsea", "Red Sea"]];
  const EXPOSURE_OTHER = [["oilPrice", "Oil price"]];
  const WIN72 = 72 * 3600e3;
  const DIMS = ["political", "security", "macro", "fx", "energy", "credit"];
  const DIM_LABEL = {political:"Political", security:"Security", macro:"Macro", fx:"FX", energy:"Energy", credit:"Credit"};

  let mount = null, desk = null, feed = null, loading = null, loadError = false, sel = null, wired = false;

  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const safeUrl = raw => { try { const u = new URL(raw); return u.protocol === "https:" || u.protocol === "http:" ? u.href : ""; } catch { return ""; } };
  const lsGet = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
  const num = v => Number.isFinite(Number(v)) && v !== null && v !== "" ? Number(v) : null;
  const re = term => new RegExp("(^|[^a-z0-9])" + String(term).replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "([^a-z0-9]|$)", "i");
  const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const short = ms => Number.isFinite(ms) ? `${new Date(ms).getUTCDate()} ${MONTHS[new Date(ms).getUTCMonth()]}` : "";
  // Desk dates arrive as "29 Nov 2026" or ISO strings.
  const parseDate = s => { const t = Date.parse(String(s || "")); if (Number.isFinite(t)) return t; const m = String(s || "").match(/(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})/); return m ? Date.UTC(+m[3], MONTHS.findIndex(x => x.toLowerCase() === m[2].toLowerCase()), +m[1]) : NaN; };
  const sd = d => short(parseDate(d)) || String(d || "");
  const ago = ms => { const m = Math.max(0, Math.round((Date.now() - ms) / 6e4)); return m < 60 ? `${m}m` : m < 2880 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`; };

  // ----- provenance (shared helper when present, plain text otherwise) -----
  function prov(asOf, section) {
    const ms = parseDate(asOf), label = short(ms) || String(asOf || "date n/a");
    let state = "";
    try { state = window.MenaProv?.stale?.(section, asOf) || ""; } catch {}
    if (!state && Number.isFinite(ms)) { const lim = {scenarios:48, scores:72, events:168}[section] || 72; state = Date.now() - ms > lim * 3600e3 ? "dated" : "fresh"; }
    try {
      if (window.MenaProv?.chip) return window.MenaProv.chip({kind:"automated", asOf, pipeline:"desk routine via sync_desk.py"});
    } catch {}
    return `<span class="ex-prov${state === "dated" ? " dated" : ""}" data-prov="automated" title="Produced by an automated pipeline from cited sources; not human-reviewed.">Automated · ${esc(label)}${state === "dated" ? " · dated" : ""}</span>`;
  }

  // ----- data -----
  const siteJson = (path, maxAgeMs) => {
    if (typeof window.menaSiteJson === "function") return window.menaSiteJson(path, {maxAgeMs});
    return fetch(path, {cache:"no-cache"}).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
  };
  function load() {
    if (loading) return loading;
    loading = Promise.allSettled([siteJson("data/desk.json", 60000), siteJson("data/feed.json", 60000)]).then(([d, f]) => {
      desk = d.status === "fulfilled" ? d.value : desk;
      feed = f.status === "fulfilled" ? f.value : feed;
      loadError = !desk?.cols;
    }).finally(() => { loading = null; });
    return loading;
  }
  const col = (name) => desk?.cols?.[name] || [];
  const scorecard = () => col("scorecards")[0]?.[1] || null;
  const profiles = () => Object.fromEntries(col("profiles").map(([id, p]) => [id, p]));
  const scenarioSets = () => col("scenarios").map(([id, s]) => ({id, ...s}));

  function weightedOverall(c, w) {
    let s = 0, t = 0;
    for (const d of DIMS) { const ww = Number(w?.[d]); if (!Number.isFinite(ww)) continue; const v = num(c[d]); if (v == null) continue; s += v * ww; t += ww; }
    return t ? Math.round(s / t * 10) / 10 : null;
  }
  // Latest weighted score, previous distinct observation (history, then current), and the date of that observation.
  function scoreDelta(c, sc, now) {
    const hist = (sc?.history || []).map(h => ({d: h.d, v: num(h.o?.[c.id])})).filter(h => h.v != null).sort((a, b) => String(a.d).localeCompare(String(b.d)));
    if (!hist.length || now == null) return null;
    const last = hist.at(-1);
    const base = Math.abs(last.v - now) < 0.05 ? hist.at(-2) : last;
    return base ? {delta: Math.round((now - base.v) * 10) / 10, since: base.d} : null;
  }

  // ----- selection -----
  function watchlist() { const w = lsGet(WATCH_KEY); return w && typeof w === "object" ? w : {}; }
  const GCC = ["AE", "SA", "QA", "KW", "OM", "BH"];
  const hidden = () => !!mount?.closest("[hidden]");
  function ensureSel() {
    // The GCC default is applied once the view is actually showing, so a hidden mount does no work.
    if (sel?.pendingDefault && !hidden()) { sel.countries = GCC.slice(); sel.isDefault = true; delete sel.pendingDefault; }
    if (sel) return sel;
    const saved = lsGet(SEL_KEY);
    const w = watchlist();
    if (saved && typeof saved === "object" && Array.isArray(saved.countries)) {
      sel = {countries: saved.countries, sectors: saved.sectors || [], chokes: saved.chokes || [], fromWatch: false};
    } else {
      sel = {countries: (w.countries || []).map(c => String(c).toUpperCase()), sectors: (w.sectors || []).filter(s => SECTORS.includes(s)), chokes: (w.chokepoints || []).filter(c => CHOKES.some(x => x[0] === c)), fromWatch: !!(w.countries || []).length};
      // Nothing stored and no watchlist countries: show the GCC six so the first paint is the table, not an empty hint.
      if (!sel.countries.length) { if (hidden()) sel.pendingDefault = true; else { sel.countries = GCC.slice(); sel.isDefault = true; } }
    }
    return sel;
  }
  const save = () => lsSet(SEL_KEY, {countries: sel.countries, sectors: sel.sectors, chokes: sel.chokes});

  // ----- sections -----
  function nameHit(text, c, profile) {
    const terms = [c.name, ...(profile?.keywords || [])].filter(t => t && String(t).length > 2);
    return terms.some(t => re(t).test(text));
  }
  function countryTable(cs, sc, profs) {
    const w = sc?.weights;
    const rows = cs.map(c => {
      const p = profs[c.id], now = weightedOverall(c, w), d = scoreDelta(c, sc, now);
      const dTxt = d == null ? `<span class="mute" title="Needs at least two dated observations">n/a</span>`
        : d.delta === 0 ? `<span class="mute">0.0 since ${esc(sd(d.since))}</span>`
        : `<span class="${d.delta > 0 ? "up" : "down"}" title="Higher score means more risk">${d.delta > 0 ? "▲ +" : "▼ "}${d.delta.toFixed(1)}</span> <span class="mute">since ${esc(sd(d.since))}</span>`;
      const exp = sel.chokes.map(k => [k, p?.exposure?.[k]]);
      const expTxt = [...exp, ...EXPOSURE_OTHER.map(([k]) => [k, p?.exposure?.[k]])];
      const dimTxt = DIMS.map(k => num(c[k]) == null ? "" : `<span title="${DIM_LABEL[k]}">${DIM_LABEL[k][0]}${esc(c[k])}</span>`).join(" ");
      return `<tr><th scope="row"><a href="#country/${esc(c.id)}">${esc(c.name)}</a></th>
        <td class="n">${now == null ? "n/a" : now.toFixed(1)}</td><td>${dTxt}</td>
        <td>${esc(c.trend || "n/a")}</td><td class="dims">${dimTxt}</td>
        <td>${expTxt.map(([k, v]) => `<div><b>${esc((CHOKES.find(x => x[0] === k) || EXPOSURE_OTHER.find(x => x[0] === k) || [k, k])[1])}</b> ${v ? esc(v) : '<span class="mute">n/a in source</span>'}</div>`).join("")}</td></tr>`;
    }).join("");
    return `<section class="ex-sec" data-desk="scores" data-prov="automated"><h3>Scores and profile exposure ${prov(sc?.asOf, "scores")}</h3>
      <div class="ex-scroll"><table class="ex-table"><thead><tr><th>Country</th><th class="n">Score</th><th>Change</th><th>Trend</th><th>Dimensions</th><th>Exposure</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="ex-note">Score: weighted mean of six dimensions (1 low, 10 severe). Change compares with the previous dated observation in the score history.</p></section>`;
  }
  function caseDelta(set, c) {
    const h = (set.history || []).filter(x => x?.p && num(x.p[c.id]) != null).sort((a, b) => String(a.d).localeCompare(String(b.d)));
    if (!h.length) return null;
    const last = h.at(-1), base = last.p[c.id] === c.prob ? h.at(-2) : last;
    return base ? {delta: c.prob - base.p[c.id], since: base.d} : null;
  }
  function scenarioSection(cs, profs) {
    const sectors = sel.sectors.length ? sel.sectors : SECTORS;
    const sets = scenarioSets();
    if (!sets.length) return `<section class="ex-sec"><h3>Scenario impacts</h3><p class="mute">Scenario data unavailable.</p></section>`;
    const names = cs.map(c => c.name);
    const html = sets.map(set => {
      const cases = [...(set.cases || [])].sort((a, b) => (b.prob || 0) - (a.prob || 0));
      const rows = cases.map(c => {
        const d = caseDelta(set, c);
        const dTxt = d == null || d.delta === 0 ? "" : `<span class="${d.delta > 0 ? "up" : "down"}">${d.delta > 0 ? "+" : ""}${d.delta} pts since ${esc(sd(d.since))}</span>`;
        const cells = sectors.map(s => {
          const text = c.impact?.[s];
          if (!text) return `<div><b>${esc(s)}</b> <span class="mute">n/a in source</span></div>`;
          const hits = cs.filter(k => re(k.name).test(text));
          return `<div><b>${esc(s)}</b> ${esc(text)}${hits.length ? ` <span class="ex-hit">names ${hits.map(h => esc(h.id)).join(", ")}</span>` : ""}</div>`;
        }).join("");
        return `<li><div class="ex-case"><span class="ex-bar" style="--w:${Math.max(0, Math.min(100, c.prob || 0))}%"></span><b>${esc(c.name)}</b> <span class="n">${esc(c.prob)}%</span> ${dTxt}</div>${cells}</li>`;
      }).join("");
      return `<div class="ex-set"><h4>${esc(set.title || set.id)} <span class="mute">${esc(set.horizon || "")}</span> ${prov(set.asOf, "scenarios")}</h4><ol class="ex-cases">${rows}</ol></div>`;
    }).join("");
    return `<section class="ex-sec" data-desk="scenarios" data-prov="automated"><h3>Scenario impacts by sector</h3>${html}
      <p class="ex-note">Cases are ordered by probability. Impact text is regional, not country-specific, so "names" flags only where the text mentions a selected country (${esc(names.join(", ") || "none")}). It is not a numeric forecast.</p></section>`;
  }
  function feedItems(cs, profs) {
    const items = Array.isArray(feed?.items) ? feed.items : [];
    const cut = Date.now() - WIN72, ids = new Set(cs.map(c => c.id));
    const out = [];
    for (const it of items) {
      const t = Date.parse(it.publishedAt || it.t);
      if (!Number.isFinite(t) || t < cut) continue;
      const text = `${it.title || ""} ${it.summary || ""}`;
      const tagged = Array.isArray(it.countries) && it.countries.some(c => ids.has(String(c).toUpperCase()));
      const hit = tagged ? cs.filter(c => it.countries.map(String).map(s => s.toUpperCase()).includes(c.id)) : cs.filter(c => nameHit(text, c, profs[c.id]));
      if (hit.length) out.push({it, t, hit});
    }
    return out.sort((a, b) => b.t - a.t);
  }
  function eventSection(cs, profs) {
    if (!feed?.items) return `<section class="ex-sec"><h3>Wire, last 72 h</h3><p class="mute">Wire unavailable.</p></section>`;
    const list = feedItems(cs, profs);
    const rows = list.slice(0, 10).map(({it, t, hit}) => `<li><span class="n">${esc(ago(t))}</span> <span class="g">${esc(it.grade || "")}</span>
      <a href="${esc(safeUrl(it.url))}" target="_blank" rel="noopener noreferrer">${esc(it.title)}</a> <span class="mute">${esc(it.source || "")} · ${hit.map(h => esc(h.id)).join(", ")}</span></li>`).join("");
    return `<section class="ex-sec"><h3>Wire, last 72 h <span class="mute">${list.length} matching</span></h3>${rows ? `<ul class="ex-list">${rows}</ul>` : `<p class="mute">No wire items name the selected countries in the last 72 hours.</p>`}
      <p class="ex-note">Matched on country tags when present, otherwise on country names and profile keywords. Source grades are the wire's Admiralty grades.</p></section>`;
  }
  function triggers(cs, profs) {
    const now = Date.now(), out = [];
    const theatres = new Set(cs.flatMap(c => (profs[c.id]?.conflictProximity || []).map(x => x.theatre)));
    for (const it of col("events")[0]?.[1]?.items || []) {
      const t = Date.parse(it.date);
      if (!Number.isFinite(t) || t < now - 864e5) continue;
      const hit = cs.some(c => nameHit(it.title || "", c, profs[c.id]));
      if (hit || theatres.has(it.theatre)) out.push({t, title: it.title, url: it.url, why: hit ? "names a selected country" : `theatre: ${it.theatre}`, src: "Desk calendar"});
    }
    for (const set of scenarioSets()) for (const k of set.keyDates || []) {
      const t = Date.parse(k.date);
      if (!Number.isFinite(t) || t < now - 864e5) continue;
      if (cs.some(c => nameHit(k.label || "", c, profs[c.id]))) out.push({t, title: k.label, url: "", why: `${set.title || set.id} key date`, src: "Scenario"});
    }
    out.sort((a, b) => a.t - b.t);
    const seen = new Set();
    return out.filter(o => { const k = o.t + o.title; if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, 8);
  }
  function triggerSection(cs, profs) {
    const list = triggers(cs, profs);
    const rows = list.map(o => `<li><span class="n">${esc(short(o.t))}</span> ${o.url && safeUrl(o.url) ? `<a href="${esc(safeUrl(o.url))}" target="_blank" rel="noopener noreferrer">${esc(o.title)}</a>` : esc(o.title)} <span class="mute">${esc(o.src)} · ${esc(o.why)}</span></li>`).join("");
    return `<section class="ex-sec" data-desk="events" data-prov="automated"><h3>Dated triggers ${prov(col("events")[0]?.[1]?.asOf || desk?.asOf, "events")}</h3>${rows ? `<ul class="ex-list">${rows}</ul>` : `<p class="mute">No dated triggers match the selection.</p>`}</section>`;
  }

  // ----- render -----
  function chips(label, group, items, active) {
    return `<div class="ex-pick" role="group" aria-label="${esc(label)}"><span class="ex-lab">${esc(label)}</span>${items.map(([id, name]) =>
      `<button type="button" class="ex-chip" data-ex="${group}" data-id="${esc(id)}" aria-pressed="${active.includes(id)}">${esc(name)}</button>`).join("")}</div>`;
  }
  function render() {
    if (!mount) return;
    ensureSel();
    if (loading && !desk) { mount.innerHTML = `<p class="mute">Loading exposure data…</p>`; return; }
    const sc = scorecard();
    if (!sc?.countries?.length) { mount.innerHTML = `<div class="ex" data-ex-root><p class="mute">${loadError ? "Desk data unavailable, so exposure cannot be computed." : "No country scorecard available."}</p></div>`; return; }
    const profs = profiles();
    const all = sc.countries;
    sel.countries = sel.countries.filter(id => all.some(c => c.id === id));
    const chosen = sel.countries.map(id => all.find(c => c.id === id));
    const w = watchlist(), wc = (w.countries || []).map(c => String(c).toUpperCase()).filter(id => all.some(c => c.id === id));
    const body = chosen.length ? countryTable(chosen, sc, profs) + scenarioSection(chosen, profs) + eventSection(chosen, profs) + triggerSection(chosen, profs)
      : `<p class="mute ex-empty">Select one or more countries${wc.length ? ", or use your watchlist," : ""} to see exposure.</p>`;
    mount.innerHTML = `<div class="ex" data-ex-root>
      <div class="ex-head"><h2>Exposure lens</h2><span class="mute">${chosen.length} ${chosen.length === 1 ? "country" : "countries"} · ${sel.sectors.length || "all"} sector${sel.sectors.length === 1 ? "" : "s"}</span>${sel.isDefault ? `<span class="mute ex-default">Showing GCC by default ·</span>` : ""}
        <button type="button" class="ex-chip" data-ex-act="watch"${wc.length ? "" : " disabled"} title="${wc.length ? "Replace the selection with your watchlist countries" : "Your watchlist has no countries"}">Use my watchlist</button>
        <button type="button" class="ex-chip" data-ex-act="clear"${chosen.length ? "" : " disabled"}>Clear</button></div>
      ${chips("Countries", "countries", all.map(c => [c.id, c.name]), sel.countries)}
      ${chips("Sectors", "sectors", SECTORS.map(s => [s, s]), sel.sectors)}
      ${chips("Chokepoints", "chokes", CHOKES, sel.chokes)}
      ${body}</div>`;
  }
  function onClick(e) {
    const act = e.target.closest("[data-ex-act]");
    if (act && mount.contains(act)) {
      if (act.dataset.exAct === "clear") sel = {countries: [], sectors: [], chokes: []};
      else if (act.dataset.exAct === "watch") { const w = watchlist(); sel = {countries: (w.countries || []).map(c => String(c).toUpperCase()), sectors: (w.sectors || []).filter(s => SECTORS.includes(s)), chokes: (w.chokepoints || []).filter(c => CHOKES.some(x => x[0] === c))}; }
      save(); render(); return;
    }
    const b = e.target.closest("[data-ex]");
    if (!b || !mount.contains(b)) return;
    sel.isDefault = false;
    const list = sel[b.dataset.ex], i = list.indexOf(b.dataset.id);
    if (i >= 0) list.splice(i, 1); else list.push(b.dataset.id);
    save(); render();
    mount.querySelector(`[data-ex="${b.dataset.ex}"][data-id="${CSS.escape(b.dataset.id)}"]`)?.focus();
  }

  const CSS_TEXT = `
.ex{font-size:var(--fs-md,14px);color:var(--ink)}
.ex-head{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;margin-bottom:var(--sp-2,8px)}.ex-head h2{margin:0;font-size:var(--fs-lg,16px);margin-right:4px}
.ex-pick{display:flex;flex-wrap:wrap;align-items:center;gap:5px;margin:4px 0}.ex-lab{min-width:84px;color:var(--mute);font-size:var(--fs-sm,12px)}
.ex-chip{min-height:26px;padding:0 9px;border:1px solid var(--line);border-radius:var(--radius,3px);background:var(--panel);color:var(--ink);font:inherit;font-size:var(--fs-sm,12px);cursor:pointer}
.ex-chip[aria-pressed="true"]{background:color-mix(in srgb,var(--data) 14%,var(--panel));border-color:var(--data);color:var(--data)}
.ex-chip:disabled{opacity:.5;cursor:default}
.ex-sec{margin-top:var(--sp-4,16px)}.ex-sec h3{margin:0 0 6px;font-size:var(--fs-md,14px);display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.ex-set h4{margin:8px 0 4px;font-size:var(--fs-sm,12px);display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.ex-scroll{overflow-x:auto}.ex-table{border-collapse:collapse;width:100%;min-width:640px}
.ex-table th,.ex-table td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-weight:400}
.ex-table thead th{font-size:var(--fs-xs,11px);color:var(--mute);font-weight:500;white-space:nowrap}.ex-table tbody th{font-weight:600;white-space:nowrap}
.ex .n{font-variant-numeric:tabular-nums;font-family:var(--font-data,var(--font-mono,ui-monospace,monospace));font-size:var(--fs-sm,12px)}.ex-table td.n,.ex-table th.n{text-align:right}
.ex .up{color:var(--bad)}.ex .down{color:var(--data)}.ex .mute{color:var(--mute)}.ex .dims{white-space:nowrap;font-size:var(--fs-xs,11px);color:var(--mute)}
.ex-cases,.ex-list{list-style:none;margin:0;padding:0}.ex-cases>li{padding:6px 0;border-bottom:1px solid var(--line)}
.ex-case{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:3px;position:relative}
.ex-bar{display:inline-block;width:60px;height:6px;border-radius:var(--radius,3px);background:linear-gradient(90deg,var(--amber) var(--w),var(--line) var(--w))}
.ex-cases>li>div:not(.ex-case){margin:2px 0 0 0;line-height:1.4}.ex-hit{color:var(--amber);font-size:var(--fs-xs,11px)}
.ex-list li{padding:4px 0;border-bottom:1px solid var(--line);line-height:1.4}.ex .g{font-family:var(--font-data,var(--font-mono,ui-monospace,monospace));font-size:var(--fs-xs,11px);color:var(--mute)}
.ex-prov{display:inline-block;padding:0 7px;border:1px solid var(--line);border-radius:var(--radius,3px);font-size:var(--fs-xs,11px);font-weight:400;color:var(--mute);line-height:18px;white-space:nowrap}
.ex-prov.dated{color:var(--amber);border-color:var(--amber)}
.ex-note{margin:6px 0 0;font-size:var(--fs-xs,11px);color:var(--mute);line-height:1.45}.ex-empty{padding:14px 0}
@media (pointer:coarse){.ex-chip{min-height:44px;padding:0 12px}}
@media (max-width:600px){.ex-lab{flex:1 0 100%}}`;

  function init() {
    mount = document.getElementById("exposureMount");
    if (!mount) return false;
    if (!document.getElementById("exposureStyle")) { const s = document.createElement("style"); s.id = "exposureStyle"; s.textContent = CSS_TEXT; document.head.appendChild(s); }
    if (!wired) {
      wired = true;
      mount.addEventListener("click", onClick);
      document.addEventListener("mena:desk-updated", () => { if (mount?.isConnected) { loading = null; load().then(render); } });
      document.addEventListener("mena:watchlist", () => { if (mount?.isConnected && !lsGet(SEL_KEY)) { sel = null; render(); } else if (mount?.isConnected) render(); });
      document.addEventListener("mena:view", () => { const m = document.getElementById("exposureMount"); if (m && m !== mount) { mount = m; mount.addEventListener("click", onClick); } if (mount) refresh(); });
    }
    refresh();
    return true;
  }
  function refresh() {
    if (!mount) return;
    render();
    load().then(render);
  }
  window.MenaExposure = {refresh, select(ids) { ensureSel(); sel.countries = [...ids]; save(); render(); }};

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
  // The shell may inject the mount after this script runs.
  window.addEventListener("load", () => { if (!mount) init(); });
})();
