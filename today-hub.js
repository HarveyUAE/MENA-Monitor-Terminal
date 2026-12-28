/* Today Hub: flagship executive landing page modules & interactive Deep Dives studio.
   Pure helpers are exposed on MenaTodayHub.pure for Node unit testing; DOM wiring runs only in browser. */
(function (root) {
  "use strict";

  const esc = s => String(s ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const checkedUrls = new Map();   // the same few thousand story links are checked on every redraw
  const safeUrl = u => {
    if (typeof u !== "string" || /[\r\n]/.test(u)) return "";
    if (checkedUrls.has(u)) return checkedUrls.get(u);
    let safe = "";
    try { const p = new URL(u); if (p.protocol === "https:" && !p.username && !p.password) safe = p.href; } catch {}
    if (checkedUrls.size > 6000) checkedUrls.clear();
    checkedUrls.set(u, safe);
    return safe;
  };
  const arr = v => Array.isArray(v) ? v : [];
  const clip = (t, n) => {
    t = String(t || "").trim();
    if (t.length <= n) return t;
    const cut = t.slice(0, n - 1);
    const sp = cut.lastIndexOf(" ");
    return (sp > n * 0.6 ? cut.slice(0, sp) : cut).trimEnd().replace(/[,;:\-]+$/, "") + "…";
  };

  const DANGLING_WORD = /\s+(?:a|an|the|of|to|in|on|at|by|for|from|with|as|and|or|but|that|which|who|into|over|under|after|before|during|between|ahead|amid|against|toward|towards|about|within|without|through|is|are|was|were|be|been|has|have|had)$/i;

  function possessive(name) {
    const s = String(name || "").trim();
    if (!s) return "";
    if (/'s?$/i.test(s) || /’s?$/i.test(s)) return s;
    return /s$/i.test(s) ? s + "'" : s + "'s";
  }

  function clipSentence(text, max = 180) {
    const s = String(text || "").replace(/\s+/g, " ").trim();
    if (!s || s.length <= max) return s;
    const slice = s.slice(0, max);
    const ends = [...slice.matchAll(/[.!?](?=\s|$)/g)];
    if (ends.length) {
      const idx = ends.at(-1).index + 1;
      if (idx >= Math.min(28, max * 0.32)) return slice.slice(0, idx).trim();
    }
    const sp = slice.lastIndexOf(" ");
    let out = (sp > max * 0.5 ? slice.slice(0, sp) : slice).trimEnd();
    while (DANGLING_WORD.test(out) && out.length > 24) {
      out = out.replace(DANGLING_WORD, "").trimEnd();
    }
    return out.replace(/[,;:\-–—]+$/, "").trimEnd() + "…";
  }

  function curateUpcoming(items) {
    const list = arr(items).filter(e => e && typeof e.title === "string" && e.title.trim());
    const chrono = [...list].sort((a, b) => String(a.date || "").localeCompare(String(b.date || "")));
    const seen = new Set();
    const deduped = [];
    for (const item of chrono) {
      const key = item.title.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      if (seen.has(key)) continue;
      seen.add(key);
      deduped.push(item);
    }
    const rank = r => r === "high" ? 0 : r === "medium" ? 1 : 2;
    return deduped.sort((a, b) => rank(a.relevance) - rank(b.relevance) || String(a.date || "").localeCompare(String(b.date || "")));
  }

  function formatOperatorNote(text) {
    const s = String(text || "").replace(/\s+/g, " ").trim();
    if (!s) return { lead: "", rest: "" };
    const m = s.match(/^(.{25,210}?[.!?])(?:\s+(.+))$/);
    if (m && m[2]) return { lead: m[1].trim(), rest: m[2].trim() };
    if (s.length <= 165) return { lead: s, rest: "" };
    const cut = clipSentence(s, 155);
    return { lead: cut, rest: s };
  }

  /* ---------- Pure data & formatting helpers (unit-tested in tests/today_hub.test.mjs) ---------- */

  function attentionSeries(attDays, theatreId, maxDays = 19) {
    const days = arr(attDays).slice(-maxDays);
    return days.map(d => ({ d: d?.d || "", v: Number(d?.counts?.[theatreId]) || 0 }));
  }

  /* Report counts start at zero. Prices use their own range, or every move would look flat. */
  function attentionSparkSvg(series, colorVar = "var(--data)", price = false) {
    const pts = arr(series).map(p => Number(Array.isArray(p) ? p[1] : p?.v) || 0);
    if (pts.length < 2 || pts.every(v => v === 0)) return "";
    const lo = price ? Math.min(...pts) : 0, mx = price ? Math.max(...pts) : Math.max(...pts, 1), w = 64, h = 16, pad = 1.5;
    const step = (w - pad * 2) / (pts.length - 1);
    const coords = pts.map((v, i) => [pad + i * step, h - pad - ((v - lo) / (mx - lo || 1)) * (h - pad * 2)]);
    const line = coords.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    const area = line + ` L${coords.at(-1)[0].toFixed(1)} ${h} L${coords[0][0].toFixed(1)} ${h}Z`;
    const peak = Math.max(...pts), latest = pts.at(-1);
    return `<svg class="th-att-spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><title>${price ? "Price" : "Reports per day"} (${pts.length}d): latest ${latest}, ${price ? "high" : "peak"} ${peak}</title><path d="${area}" fill="${colorVar}" fill-opacity="0.14"/><path d="${line}" fill="none" stroke="${colorVar}" stroke-width="1.35" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  }

  function formatPortwatchDelta(row) {
    const cur = Number(row?.current), prior = Number(row?.prior);
    if (!Number.isFinite(cur)) return { name: String(row?.name || ""), current: "—", prior: "—", pct: null, dir: "flat", text: "Unavailable" };
    if (!Number.isFinite(prior) || prior <= 0) return { name: String(row?.name || ""), current: cur, prior: Number.isFinite(prior) ? prior : null, pct: null, dir: "flat", text: `${cur} transits` };
    const pct = ((cur - prior) / prior) * 100;
    const dir = pct > 0.5 ? "up" : pct < -0.5 ? "dn" : "flat";
    const sign = pct > 0 ? "+" : "";
    const week = `${sign}${pct.toFixed(0)}% vs prior 7d`, usual = Number(row?.usual), usualYear = Number(row?.usualYear);
    // A disrupted strait shows no change from week to week, so an ordinary year is the comparison that comes first.
    if (usualYear && usual > 0) {
      const share = (cur / usual) * 100;
      return { name: String(row?.name || ""), current: cur, prior, pct, dir: share < 75 ? "dn" : dir,
        text: `${share < 1 && cur ? "<1" : share.toFixed(0)}% of ${usualYear} average · ${week}` };
    }
    return { name: String(row?.name || ""), current: cur, prior, pct, dir, text: week };
  }

  const shortDay = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", timeZone:"UTC"});
  /* The same tracker's other figures, each checked before it is shown and dropped when more than five days old. `theatres`
     picks the ones that bear on a page; the oil that leaves without crossing Hormuz belongs to the Gulf. */
  function trackerRows(data, theatres, nowMs = Date.now()) {
    const whole = n => Number.isSafeInteger(n) && n >= 0;
    const {crossings:all, oilOut:oil, gasOut:gas, dryCargo:cargo, fujairah:port, babCrossings:bab} = data || {}, rows = [];
    const add = (theatre, row, label, value, note, ...needed) => {
      const age = nowMs - Date.parse(row?.through || "");
      if ((!theatres || theatres.includes(theatre)) && age >= 0 && age < 5 * 864e5 && [row.current, ...needed].every(whole))
        rows.push({label, value:value(), note:note(), through:row.through});
    };
    const millions = n => (n / 1e6).toFixed(1) + "m", ships = (n, one, many) => `${n} ${n === 1 ? one : many}`;
    add("hormuz", all, "Hormuz crossings, small vessels included", () => `${all.current} a week`, () =>
      "Also counts ships whose signal disappeared on the way" + (whole(all.day?.total) && whole(all.day.inbound) && whole(all.day.outbound) && nowMs - Date.parse(all.day.to) < 8 * 36e5 ?
        `. Last 24 hours: ${all.day.total} (${all.day.inbound} in, ${all.day.outbound} out)` : ""));
    add("hormuz", oil, "Oil out through Hormuz, a low estimate", () => `${millions(oil.current)} barrels a day`, () =>
      `${ships(oil.tankers, "tanker", "tankers")} found to have left. Most large tankers hide their signal, so this is a small part of the oil that moves`, oil?.tankers);
    add("hormuz", gas, "Gas out through Hormuz, a low estimate", () => `${(Math.round(gas.current/1000)*1000).toLocaleString("en-GB")} tonnes a week`, () =>
      `LNG and LPG, ${ships(gas.ships, "carrier", "carriers")} found to have left`, gas?.ships);
    add("hormuz", cargo, "Dry cargo through Hormuz", () => `${ships(cargo.current, "ship", "ships")} a week`, () =>
      `Bulk, container and general cargo: at least ${millions(cargo.tonsIn)} tonnes in, ${millions(cargo.tonsOut)} out, as some ships give no size`, cargo?.tonsIn, cargo?.tonsOut);
    add("gulf", port, "Crude loaded at Fujairah, outside Hormuz", () => `${millions(port.current)} barrels a day`, () =>
      `${ships(port.loadings, "tanker", "tankers")}, against ${millions(port.prior)} on ${port.priorLoadings} the week before${whole(port.usual) ? `; the source gives ${millions(port.usual)} as the 2025 average` : ""}. Leaves out mid-size tankers at the port, which may carry fuel oil`, port?.loadings, port?.prior, port?.priorLoadings);
    add("gulf", port?.atSea && {...port.atSea, through:port.through}, "Oil moved between ships in the Gulf of Oman, then exported", () => `${millions(port.atSea.current)} barrels a day`, () =>
      `${ships(port.atSea.transfers, "transfer", "transfers")}, less barrels already counted at Hormuz or Fujairah`, port?.atSea?.transfers);
    add("redsea", bab, "Bab el-Mandeb crossings", () => `${bab.current} a week`, () => "Also counts ships whose signal disappeared on the way");
    return rows;
  }

  const country = new Intl.DisplayNames(["en"], {type:"region", fallback:"none"});
  const countryOf = code => { try { return country.of(code) || ""; } catch { return ""; } };
  // Where a tanker says it is going. A port code (KRUSN, MY PGG) gets its country, for the countries this oil goes to: any
  // five letters look like a code. Other text is shown as sent.
  const PORTS = new Set("SG MY ID KR CN JP IN TH TW VN PH PK LK BD EG ZA KE NL IT ES FR GB US AE OM SA".split(" "));
  function boundFor(text) {
    if (!text) return "no destination given";
    if (/^AE ?FJR$|FUJ/.test(text)) return "destination not updated";   // still names the port it has left
    const code = /^([A-Z]{2}) ?[A-Z]{3}$/.exec(text)?.[1];
    return `bound for ${PORTS.has(code) ? `${countryOf(code)} (${text})` : text}`;
  }

  function trackerTable(data, {theatres = null, ships = true, title = "Oil and ships, 7 days to"} = {}, nowMs = Date.now()) {
    const rows = trackerRows(data, theatres, nowMs);
    if (!rows.length) return "";
    const day = value => shortDay.format(Date.parse(value)), through = rows.map(r => r.through).sort().at(-1);
    const left = ships && (!theatres || theatres.includes("gulf")) && nowMs - Date.parse(data.fujairah?.through || "") < 5 * 864e5 ? arr(data.fujairah.ships)
      .filter(s => s && typeof s.name === "string" && Number.isSafeInteger(s.barrels) && Number.isFinite(Date.parse(s.left))) : [];
    return `<div class="ship-est"><p class="ship-est-head">${title} ${day(through)}</p><ul>${rows.map(r =>
        `<li><span>${esc(r.label)}<small>${esc(r.note)}${r.through === through ? "" : `. To ${day(r.through)}`}.</small></span><b>${esc(r.value)}</b></li>`).join("")}</ul>
      ${left.length ? `<details><summary>Latest tankers loaded at Fujairah</summary><ul>${left.map(s =>
        `<li><span>${esc(s.name)}<small>${countryOf(s.flag) ? `${esc(countryOf(s.flag))} flag, ` : ""}${esc(boundFor(s.to))}. Left ${day(s.left)}.</small></span><b>${(s.barrels / 1e6).toFixed(1)}m barrels if full</b></li>`).join("")}</ul></details>` : ""}
      <p class="ship-est-note">Estimates from ship signals. Tankers are taken as 95% full, and recent days can still change. Not comparable with PortWatch or with total exports from other sources. Source: <a href="https://hormuz.data-tracking.net/" target="_blank" rel="noopener">hormuz.data-tracking.net</a> (CC BY 4.0), added up here.</p></div>`;
  }

  function buildHoldLabel(levelRow, nowMs = Date.now()) {
    const reasons = arr(levelRow?.reasons);
    const holdText = reasons.find(r => /hold until/i.test(String(r)));
    if (holdText) return String(holdText);
    const since = Date.parse(levelRow?.since || "");
    if (!Number.isFinite(since)) return "";
    const days = Math.max(0, Math.floor((nowMs - since) / 864e5));
    return days < 1 ? "Changed in the last 24h" : `At this level for ${days} ${days === 1 ? "day" : "days"}`;
  }

  function computeBreakevenRows(estimates, exporters, brentFutures) {
    return arr(exporters).map(([id, name]) => {
      const raw = estimates?.[id];
      if (raw == null || raw === "") return null;
      const val = Number(raw);
      if (!Number.isFinite(val)) return null;
      const diff = Number.isFinite(brentFutures) ? brentFutures - val : null;
      return { id, name, val, diff, over: diff !== null && val > brentFutures };
    }).filter(Boolean).sort((a, b) => b.val - a.val);
  }

  function filterOsintItems(items, sourcesById, filter = "all") {
    const rows = arr(items).filter(it => it && typeof it.title === "string" && it.title.trim());
    if (filter === "spectator") return rows.filter(it => it.source === "spectatorindexen.bsky.social" || /spectator/i.test(sourcesById?.[it.source]?.name || ""));
    if (filter === "institutional") return rows.filter(it => it.source !== "spectatorindexen.bsky.social" && !/spectator/i.test(sourcesById?.[it.source]?.name || ""));
    return rows;
  }

  function filterImpactKeys(keys, scope) {
    const list = arr(keys);
    if (!scope || scope === "all") return list;
    const rx = {
      banks: /bank/i,
      deals: /deal|m&a|ipo|swf/i,
      fx: /fx|peg|currenc|egp/i,
      sovereigns: /sovereign|spread|debt|credit|fiscal/i,
    }[scope];
    if (rx) {
      const hit = list.filter(k => rx.test(String(k)));
      return hit.length ? hit : list;
    }
    return list;
  }

  function filterImpactText(text, scope) {
    const s = String(text || "");
    const rx = { gcc: /\b(GCC|Gulf|Saudi|UAE|Qatar|Kuwait|Oman|Bahrain|AED|SAR)\b/i, sa: /\b(Saudi|Riyadh|SAR|PIF|Tadawul)\b/i, ae: /\b(UAE|Emirat|Abu Dhabi|Dubai|AED|ADIB|ADGM|DIFC)\b/i, eg: /\b(Egypt|Cairo|EGP)\b/i }[scope];
    return rx ? rx.test(s) : true;
  }

  function assembleDossier({ id, name, levelObj, guide, context, shadow, stories, research, reports, nowMs }) {
    const chapters = {};
    for (const ch of arr(guide?.chapters)) chapters[ch.id] = ch;
    if (levelObj?.ended) shadow = null;   // the comparison review must not stand in for a level that has run out
    const lvlNum = Number(levelObj?.level) || Number(shadow?.published) || Number(shadow?.level) || 0;
    return {
      id,
      name: name || id,
      level: lvlNum,
      line: String(levelObj?.line || shadow?.criterion || levelObj?.criterion || "").trim(),
      holdLabel: buildHoldLabel(shadow || { since: levelObj?.changedAt }, nowMs),
      question: String(guide?.question || "").trim(),
      reviewed: String(guide?.reviewed || "").trim(),
      gulf: shadow?.gulf && shadow.gulf.text ? shadow.gulf : null,
      deskView: String(context?.deskView || "").trim(),
      actors: arr(context?.actors),
      disagree: arr(context?.disagree),
      viewQuestion: String(context?.question || "").trim(),
      chapters,
      milestones: arr(guide?.milestones),
      sources: guide?.sources || {},
      stories: arr(stories).slice(0, 3),
      reports: arr(reports).slice(0, 3),
      research: arr(research).slice(0, 6),
    };
  }

  function wireContext({publisher,evidence}) {
    const status = evidence?.status;
    const label = status==="disputed" ? (evidence.contest?.state==="unresolved"?"Unresolved":"Disputed") :
      evidence?.amendment ? "Corrected notice" : status==="claimed" ? "Unverified claim" :
      status==="attributed" ? "Attributed claim" :
      evidence?.partisanOnly ? "Unverified" :
      status==="confirmed" && evidence?.official ? "Official source" :
      status==="confirmed" && evidence?.independentCount>=2 ? "Multiple newsrooms" :
      status==="reported" ? "Unconfirmed" : "";
    return [...new Set([publisher,label,evidence?.sourceScope].filter(Boolean))].join(" · ");
  }

  function editorialBrief({brief, deskBriefs, today, yesterday, changes, calendar, followed, reviewed}) {
    const edition = [today,yesterday].includes(brief?.date) ? brief : null;
    const briefHref = edition ? "#brief/" + edition.date : "#brief";
    const section = arr(edition?.sections).find(row => /^what changed\b/i.test(row.h));
    // Avoid promoting clipped syndication titles. Keep the original in the wire.
    const clipped = /(?:…|\.{3}|\b(?:in|with|from|after|over|during|under)\s+(?:a |the )?[a-z]{1,2})\s*$/;
    const material = arr(changes).filter(row => row.severity >= 3 && row.title && !clipped.test(row.title));
    const updates = (material.length ? material.map(row => ({
      text:row.title, href:row.href || "#overview/changes",
      ...(row.type==="wire" ? {context:wireContext(row)} : {}),
    })) : arr(section?.points).filter(point => point.t).map(point => ({
      text:point.t, href:briefHref,
    }))).slice(0,2);
    // A statement that later reports have overtaken does not lead (scripts/facts.py).
    const stands = (row, key) => !arr(row?.updates).some(update => update?.key === key && update.kind === "reversed");
    const assessmentText = row => Object.entries(row?.implications || {})
      .flatMap(([side, texts]) => arr(texts).filter((text, i) => stands(row, `implications.${side}.${i}`)))
      .find(text => typeof text === "string" && text.trim()) ||
      arr(row?.keyJudgments).find((judgment, i) => judgment.t && stands(row, `keyJudgments.${i}`))?.t ||
      (stands(row, "bottomLine") ? row?.bottomLine : arr(row?.updates).find(update => update.key === "bottomLine")?.now);
    const assessment = [brief,...arr(deskBriefs)].filter(row =>
      row && !row.wire && /^\d{4}-\d{2}-\d{2}$/.test(row.date) && row.date <= today && assessmentText(row))
      .sort((a,b) => b.date.localeCompare(a.date))[0];
    const next = arr(edition?.watch).find(text => typeof text === "string" && text.trim());
    return {
      updates, briefHref, edition,
      implication:assessment && {text:assessmentText(assessment), date:assessment.date, href:"#brief/" + assessment.date},
      watch:next ? {text:next,href:briefHref} : calendar,
      followed, sinceReview:Boolean(reviewed && material.length), reviewed:Number(reviewed) || 0,
      fromChanges:material.length > 0,
    };
  }

  function riskMoves(score) {
    const risk = root.MenaCountryRisk || (typeof module !== "undefined" && require("./country-risk.js"));
    const release = risk?.validRelease?.(score);
    if (!release?.history.length) return null;
    const moves = release.countries.flatMap(country=>{
      const change = risk.change(release,country);
      return change?.delta ? [{id:country.id,name:country.name,...change}] : [];
    }).sort((a,b)=>Math.abs(b.delta)-Math.abs(a.delta)).slice(0,3);
    if (!moves.length) return null;
    const from = moves.every(m=>m.since===moves[0].since) ? moves[0].since : null;
    return {from,to:release.asOf,moves};
  }
  // Coverage groups combine reporting only. Published ratings stay attached to their theatre.
  function theatreStories(items,group) {
    const stories=new Map();
    for(const row of arr(items)){
      // Set by scripts/fetch_feeds.py: an accident, a culture piece or a story no theatre rule matched.
      if(!row?.title || !safeUrl(row.url) || row.offTheatre)continue;
      if(!group.theatres.includes(row.theatre) &&
          !arr(row.countries).some(code=>arr(group.countries).includes(code)))continue;
      const stamp=Date.parse(row.publishedAt||row.t);
      if(!Number.isFinite(stamp))continue;
      const key=row.eventKey||row.story||row.url;
      if(!stories.has(key)||stamp>stories.get(key).stamp)stories.set(key,{row,stamp});
    }
    return [...stories.values()].sort((a,b)=>b.stamp-a.stamp);
  }
  // Reserve a lead for each desk before filling the remaining space by recency. Routine items (severity 1) lead only
  // when there is nothing else.
  function theatreLeads(all,group){
    const routine=({row})=>Number(row.severity)<2;
    const stories=[...all.filter(s=>!routine(s)),...all.filter(routine)];
    const leads=new Set(group.theatres.map(key=>stories.find(s=>s.row.theatre===key)).filter(Boolean));
    for(const item of stories){
      if(leads.size>=3)break;
      leads.add(item);
    }
    return [...leads].sort((a,b)=>b.stamp-a.stamp);
  }
  const pure = {
    trackerTable,
    theatreLeads,
    theatreStories,
    riskMoves,
    editorialBrief,
    attentionSeries,
    attentionSparkSvg,
    formatPortwatchDelta,
    buildHoldLabel,
    computeBreakevenRows,
    filterOsintItems,
    filterImpactKeys,
    filterImpactText,
    assembleDossier,
    possessive,
    clipSentence,
    curateUpcoming,
    formatOperatorNote,
  };

  /* ---------- Browser runtime ---------- */
  if (typeof document === "undefined") {
    if (typeof module !== "undefined" && module.exports) module.exports = { pure };
    root.MenaTodayHub = { pure };
    return;
  }

  let cfg = null;
  let signalsData = null, portwatchData = null, theatreLevelsData = null, insightsData = null;
  let osintFilter = "all", railTab = "changes", activeDiveTab = "overview", shelfTab = "flagship";
  let scenTabId = "iran", exposureScope = "all", rankDim = "overall", rankAll = false;
  let currentDiveId = "gulf", diveToken = 0, secOpen = false;
  const guideCache = new Map();

  const SECONDARY_THEATRES = ["lebanon", "sudan", "turkey", "libya", "nile"];
  const PRIORITY_THEATRES = ["gulf", "hormuz", "iran", "redsea", "iraq", "levant"];

  const safeAgo = iso => {
    const ms = Date.parse(iso || "");
    if (!Number.isFinite(ms)) return "";
    const mins = Math.max(0, Math.round((Date.now() - ms) / 60000));
    if (mins < 1) return "just now";
    if (mins < 60) return mins + "m ago";
    const hrs = Math.round(mins / 60);
    return hrs < 48 ? hrs + "h ago" : Math.round(hrs / 24) + "d ago";
  };

  async function fetchAux() {
    if (!cfg?.getJson) return;
    const [sig, pw, tl, ins] = await Promise.all([
      cfg.getJson("data/signals.json", { maxAgeMs: 120000 }).catch(() => null),
      cfg.getJson("data/portwatch.json", { maxAgeMs: 300000 }).catch(() => null),
      cfg.getJson("data/theatre-levels.json", { maxAgeMs: 300000 }).catch(() => null),
      cfg.getJson("data/ai-insights.json", { maxAgeMs: 180000 }).catch(() => null),
    ]);
    if (sig?.items) signalsData = sig;
    if (pw?.rows) portwatchData = pw;
    if (tl?.theatres) theatreLevelsData = tl;
    if (ins?.cards) insightsData = ins;
    renderAll();
  }

  /* ---- Band 1: Enriched tape (WTI, Gold + PortWatch Hormuz context) & Alert Pill ---- */
  function renderAlertPill() {
    const pill = document.getElementById("todayAlertPill");
    if (!pill || !cfg) return;
    const breached = arr(cfg.breachedAlerts?.());
    pill.hidden = !breached.length;
    if (breached.length) {
      pill.textContent = `${breached.length} ${breached.length === 1 ? "alert" : "alerts"} active`;
      pill.title = breached.slice(0, 4).map(a => a.label || a.name || "").filter(Boolean).join(" · ");
    }
  }

  function renderExtraQuotes() {
    const tapeRest = document.getElementById("tapeRest");
    if (!tapeRest || !cfg) return;
    const quotes = cfg.marketQuotes?.() || {};
    const existing = tapeRest.querySelectorAll("[data-hub-quote]");
    // Replace existing tiles on polling, including when retrieval fails.
    const revision = JSON.stringify(["CL","GC"].map(sym=>{
      const q=quotes[sym];
      return q && [q.price,q.change,q.at,q.retained,Date.now()-q.at*1000>3600e3];
    }));
    if (!existing.length || revision !== tapeRest.dataset.quoteRevision) {
      tapeRest.dataset.quoteRevision = revision;
      existing.forEach(el => el.remove());
      const items = [];
      for (const [sym, label, unit] of [["CL", "WTI futures", "$/bbl"], ["GC", "Gold futures", "$/oz"]]) {
        const q = quotes[sym];
        if (!q || !Number.isFinite(q.price) || !Number.isFinite(q.at) || q.at<=0 || q.at*1000>Date.now()) continue;
        const late = q.retained || Date.now()-q.at*1000>3600e3;
        const ch = late ? null : q.change;
        const hasMove = Number.isFinite(ch);
        const dir = ch > 0.05 ? "up" : ch < -0.05 ? "dn" : "flat";
        const move = hasMove ? `${ch > 0 ? "+" : ""}${ch.toFixed(2)}%` : "";
        const trend = late ? [] : arr(q.trend).slice(-24).map((v, i) => [i, v]).filter(p => Number.isFinite(p[1]));
        const spark = trend.length >= 3 ? attentionSparkSvg(trend, dir === "dn" ? "var(--amber)" : "var(--data)", true) : "";
        const url = typeof window.menaFuturesUrl === "function" ? window.menaFuturesUrl(sym) : "";
        const stamp = new Date(q.at*1000);
        if (!Number.isFinite(+stamp)) continue;
        const date = root.MenaObservations.quoteTime(+stamp);
        const state = q.retained ? "Retained" : Date.now()-stamp>3600e3 ? "Last price" : "Delayed";
        const inner = `<span>${esc(label)}</span><b>${sym === "GC" ? "$" + Math.round(q.price).toLocaleString("en-GB") : "$" + q.price.toFixed(2)}<span class="tape-unit">${esc(unit)}</span></b><small>${move ? `<span class="ts-move" data-move="${dir}">${esc(move)}</span> · ` : ""}${state} · ${date}</small>${spark}`;
        items.push(safeUrl(url) ? `<a class="hub-tape-link" data-hub-quote="${sym}" title="Yahoo Finance · ${sym}=F · ${date} · ${state}" href="${esc(url)}" target="_blank" rel="noopener">${inner}</a>` : `<span class="hub-tape-link" data-hub-quote="${sym}" title="Yahoo Finance · ${sym}=F · ${date} · ${state}">${inner}</span>`);
      }
      if (items.length) tapeRest.insertAdjacentHTML("beforeend", items.join(""));
    }
    // Weekly all-vessel counts belong in the dedicated PortWatch panel.
    cfg.syncTapePager?.();
  }

  /* ---- Band 2: Right Rail OSINT / Spectator Index Stream ---- */
  function renderOsintRail() {
    const box = document.getElementById("todayOsint");
    if (!box) return;
    const sourcesById = Object.fromEntries(arr(signalsData?.sources).map(s => [s.id, s]));
    const items = filterOsintItems(signalsData?.items, sourcesById, osintFilter).slice(0, 12);
    const pills = [["all", "All"], ["spectator", "Spectator Index"], ["institutional", "Institutional"]]
      .map(([k, lab]) => `<button type="button" class="hub-pill" data-osint-filter="${k}" aria-pressed="${osintFilter === k}">${esc(lab)}</button>`).join("");
    const rowsHtml = items.length ? items.map(it => {
      const src = sourcesById[it.source] || { name: it.source };
      const isSpec = it.source === "spectatorindexen.bsky.social";
      const url = safeUrl(it.url);
      const areas = arr(it.areas).slice(0, 2).join(" · ");
      const title = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(it.title)}</a>` : esc(it.title);
      return `<li class="osint-row${isSpec ? " is-spectator" : ""}">
        <div class="osint-meta">
          <span class="osint-src${isSpec ? " spec-badge" : ""}">${esc(src.name)}${isSpec ? " · Lead" : ""}</span>
          ${areas ? `<span class="osint-area">${esc(areas)}</span>` : ""}
          <time datetime="${esc(it.at || "")}">${esc(safeAgo(it.at))}</time>
        </div>
        <p class="osint-title">${title}</p>
      </li>`;
    }).join("") : `<li class="empty">No recent alerts in this filter.</li>`;
    box.innerHTML = `<div class="hub-osint-bar" role="group" aria-label="Filter OSINT leads">${pills}<a class="hub-osint-more" href="#signals">All sources →</a></div>
      <p class="hub-osint-note">Unranked public leads (Bluesky &amp; official feeds). Excluded from newsroom confirmation.</p>
      <ul class="osint-list">${rowsHtml}</ul>`;
  }

  function setRailTab(tab) {
    railTab = tab === "osint" ? "osint" : "changes";
    const chg = document.getElementById("todayChanges");
    const osint = document.getElementById("todayOsint");
    const title = document.getElementById("todayChangesTitle");
    if (chg) chg.hidden = railTab !== "changes";
    if (osint) osint.hidden = railTab !== "osint";
    document.querySelectorAll("[data-rail-tab]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.railTab === railTab)));
    const nextLabel = railTab === "osint" ? "Live alerts & OSINT" : "What changed";
    const span = title?.querySelector(".rail-title-text");
    if (span) span.textContent = nextLabel;
    else if (title) title.textContent = nextLabel;
    if (railTab === "osint") renderOsintRail();
  }

  /* ---- Band 4: Live Desk Pulse (rescues data/ai-insights.json) ---- */
  function renderInsightsPulse() {
    const host = document.getElementById("todayInsightsPulse");
    if (!host) return;
    const cards = insightsData?.cards || {};
    const textOf = v => typeof v === "string" ? v : (v && typeof v.text === "string" ? v.text : "");
    const list = [["Watch", cards.watch], ["Markets", cards.markets]].filter(([, c]) => c && (c.headline || textOf(c.what)));
    const expired = Date.parse(insightsData?.expiresAt) < Date.now();   // written for a few hours only
    host.hidden = !list.length || expired;
    if (host.hidden) return;
    const age = safeAgo(insightsData?.generatedAt);
    host.innerHTML = `<div class="hub-pulse-head"><span class="hub-pulse-title">Live desk pulse <span class="hub-cadence is-baseline">AI-drafted</span></span>${age ? `<small>Updated ${esc(age)}</small>` : ""}</div>
      <div class="hub-pulse-grid">${list.map(([k, c]) => {
        const why = textOf(c.why);
        const watch = textOf(c.watch);
        return `<div class="hub-pulse-card">
          <span class="hub-pulse-k">${esc(k)}</span>
          <p class="hub-pulse-h">${esc(c.headline || "")}</p>
          ${why ? `<p class="hub-pulse-b">${esc(clipSentence(why, 195))}</p>` : ""}
          ${watch ? `<p class="hub-pulse-w"><b>Watch:</b> ${esc(clipSentence(watch, 165))}</p>` : ""}
        </div>`;
      }).join("")}</div>`;
  }

  /* ---- Phone: panels below the brief start as one-line headings and open on tap. Wider screens show them in full. ---- */
  const FOLDS = ["#todayInsightsPulse", "#todayImpl", "#todayChokeFreight", "#todayBreakevens", ".pulse-impact", "#todayRisk", ".today-briefing"];
  const FOLD_KEY = "menaTodayOpen.v1";
  const openPanels = () => { try { const v = JSON.parse(localStorage.getItem(FOLD_KEY) || "[]"); return new Set(Array.isArray(v) ? v : []); } catch { return new Set(); } };
  function applyFolds() {
    const open = openPanels();
    for (const sel of FOLDS) {
      const card = document.querySelector(`.view[data-view="overview"] ${sel}`);
      const head = card?.querySelector(".today-section-head, .hub-pulse-head");
      if (!head) continue;
      let btn = head.querySelector(".fold-btn");
      if (!btn) {
        btn = document.createElement("button");
        btn.type = "button";
        btn.className = "fold-btn";
        btn.dataset.fold = sel;
        btn.setAttribute("aria-label", (head.querySelector("h2, .hub-pulse-title")?.firstChild?.textContent || "Panel").trim());
        head.append(btn);
      }
      btn.setAttribute("aria-expanded", String(open.has(sel)));
      card.dataset.fold = open.has(sel) ? "open" : "closed";
    }
  }
  function toggleFold(sel) {
    const open = openPanels();
    if (!open.delete(sel)) open.add(sel);
    try { localStorage.setItem(FOLD_KEY, JSON.stringify([...open])); } catch { /* the panel still opens for this visit */
      const card = document.querySelector(`.view[data-view="overview"] ${sel}`);
      card.dataset.fold = card.dataset.fold === "open" ? "closed" : "open";
      card.querySelector(".fold-btn").setAttribute("aria-expanded", String(card.dataset.fold === "open"));
      return;
    }
    applyFolds();
  }

  /* ---- Band 3: Crown-Jewel Deep Dives & Theatre Intelligence Hub ---- */
  function syncSecondaryVisibility() {
    const host = document.getElementById("tsSecondary");
    const btn = document.getElementById("tsSecToggle");
    if (!host) return;
    const expanded = secOpen || SECONDARY_THEATRES.includes(currentDiveId);
    host.hidden = !expanded;
    if (btn) {
      btn.setAttribute("aria-expanded", String(expanded));
      const activeName = SECONDARY_THEATRES.includes(currentDiveId) && cfg ? ` · ${cfg.shortName(currentDiveId)}` : "";
      btn.innerHTML = `${expanded ? `Hide other ${SECONDARY_THEATRES.length} theatres` : `Other ${SECONDARY_THEATRES.length} theatres${esc(activeName)}`} <span aria-hidden="true">${expanded ? "▴" : "▾"}</span>`;
    }
  }

  function renderSecondaryLights() {
    const host = document.getElementById("tsSecondary");
    if (!host || !cfg) return;
    host.innerHTML = SECONDARY_THEATRES.map(id => {
      const name = cfg.shortName(id);
      const n = cfg.levelOf(id);
      const active = currentDiveId === id;
      const high = n >= 4;
      return `<button type="button" class="th-sec-pill${high ? " is-high" : ""}" data-dive="${esc(id)}" aria-controls="diveDetail" aria-pressed="${active}">
        <span>${esc(name)}</span><b class="th-sec-lv" data-lv="${n || 0}">${n || "–"}</b>
      </button>`;
    }).join("");
    syncSecondaryVisibility();
  }

  function enhancePriorityLights() {
    const ul = document.getElementById("tsLights");
    if (!ul || !cfg) return;
    const att = cfg.attentionDays?.() || [];
    for (const btn of ul.querySelectorAll("[data-dive]")) {
      const id = btn.dataset.dive;
      btn.setAttribute("aria-pressed", String(id === currentDiveId));
      const existing = btn.querySelector(".th-att-spark");
      if (!existing && att.length >= 2) {
        const series = attentionSeries(att, id);
        const svg = attentionSparkSvg(series, "var(--mute)");
        if (svg) btn.insertAdjacentHTML("beforeend", svg);
      }
    }
    if (ul.querySelector(".th-att-spark") && !ul.parentElement.querySelector(".th-att-note"))
      ul.insertAdjacentHTML("afterend", '<p class="note th-att-note">Small line: reports per day, not risk.</p>');
  }

  function refsHtml(ids, sources) {
    return arr(ids).flatMap(sid => {
      const r = sources?.[sid];
      const url = r && safeUrl(r.url);
      return url ? [`<a class="guide-ref" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(r.title || sid)}">${esc(r.publisher || sid)}</a>`] : [];
    }).join(" ");
  }

  function paintDossier(d) {
    const box = document.getElementById("diveDetail");
    if (!box || !cfg) return;
    const channels = cfg.channelsOf?.(d.id) || [];
    const tabs = [
      ["overview", "Overview & Gulf Impact"],
      ["actors", "Actors & Redlines"],
      ["disagree", `${d.viewQuestion ? "Where Views Differ" : "Views & Evidence"}${d.disagree.length ? ` (${d.disagree.length})` : ""}`],
      ["timeline", "Timeline & Outlook"],
      ["research", "Research"],
    ];
    const chSummary = d.chapters.summary;
    const chOrigins = d.chapters.origins;
    const chActors = d.chapters.actors;
    const chDisagree = d.chapters.disagreements;
    const chSpill = d.chapters.spillovers;
    const chOutlook = d.chapters.outlook;

    const overviewPanel = `<div class="dd-panel-grid">
      <div class="dd-col">
        ${d.gulf ? `<div class="dd-gulf-box"><span class="dd-kicker">Gulf transmission · ${esc(d.gulf.channel || "Regional")}</span><p>${esc(d.gulf.text)}</p></div>` : ""}
        <p class="dd-lead">${esc(d.line || d.deskView || "No current level rationale available.")}</p>
        ${chSummary ? arr(chSummary.entries).map(e => `<p class="dd-prose">${esc(e.text)} ${refsHtml(e.sources, d.sources)}</p>`).join("") : ""}
      </div>
      <div class="dd-col">
        <h4 class="dd-sub">Latest reporting in ${esc(d.name)}</h4>
        ${d.stories.length ? `<ul class="dd-stories">${d.stories.map(s => {
          const href = cfg.coverageHref?.(s) || "#wires?theatre=" + encodeURIComponent(d.id);
          return `<li><a class="dd-story-link" href="${esc(href)}">${esc(s.title)}</a><small>${esc(s.sources?.[0] || "Wire")} · ${esc(safeAgo(s.last))}${s.evidence?.label ? " · " + esc(s.evidence.label) : ""}</small></li>`;
        }).join("")}</ul>` : `<p class="mute">${esc(cfg.noStories?.() || "No recent ranked reports in this theatre.")}</p>`}
      </div>
    </div>`;

    const actorsPanel = `${d.actors.length ? `<div class="dd-actors-grid">${d.actors.map(a => `<article class="dd-actor">
      <h4>${esc(a.name)}</h4>
      <dl>
        ${a.aims ? `<dt>Aims</dt><dd>${esc(a.aims)}</dd>` : ""}
        ${a.redlines && a.redlines !== "—" ? `<dt>Red line</dt><dd>${esc(a.redlines)}</dd>` : ""}
        ${a.leverage ? `<dt>Leverage</dt><dd>${esc(a.leverage)}</dd>` : ""}
      </dl>
    </article>`).join("")}</div>` : `<p class="mute">No actor matrix recorded for this theatre yet.</p>`}
    ${chActors ? arr(chActors.entries).map(e => `<p class="dd-prose">${esc(e.text)} ${refsHtml(e.sources, d.sources)}</p>`).join("") : ""}`;

    /* Contested points come from the guide, where sources answer the same question. The reports below them are
       separate events, so each keeps its own claim and basis and none is set against another. */
    const viewContext = { question: d.viewQuestion };
    const disagreePanel = `${chDisagree ? `<h4 class="dd-sub">${esc(chDisagree.title || "Where accounts diverge")}</h4>${arr(chDisagree.entries).map(e => `<p class="dd-prose">${esc(e.text)} ${refsHtml(e.sources, d.sources)}</p>`).join("")}` : ""}
    ${d.disagree.length ? `<h4 class="dd-sub">${esc(cfg.viewsTitle?.(viewContext) || "What recent reports point to")}</h4>
    <p class="dd-views-note">${esc(cfg.viewsNote?.(viewContext) || "")}</p>
    <div class="dd-disagree-grid">${d.disagree.map(item => {
      const label = cfg.cleanPublisher?.(item.who || item.source) || item.side || item.label || "Published view";
      const claim = item.view || item.text || item.position || item.note || "";
      const reads = cfg.readsAs?.(item.stance) || "", near = cfg.supportedCase?.(d.id, item) || "";
      const url = safeUrl(item.url), basis = item.evidence || (url ? "Source report" : "");
      return `<article class="dd-dis-card">
        <div class="dd-dis-head"><strong>${esc(label)}</strong>${reads ? `<small class="dd-stance" title="Automated reading of this report">${esc(reads)}</small>` : ""}</div>
        <p>${esc(claim)}</p>
        ${basis ? `<p class="dd-dis-ev"><b>Based on:</b> ${url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(basis)} ↗</a>` : esc(basis)}</p>` : ""}
        ${near || item.confidence ? `<p class="dd-dis-ev">${[near ? `Closest scenario: ${esc(near)}` : "", item.confidence ? `${esc(item.confidence)} confidence in this reading` : ""].filter(Boolean).join(" · ")}</p>` : ""}
      </article>`;
    }).join("")}</div>` : `<p class="mute">No reports with a clear reading are recorded for this theatre.</p>`}
    ${d.deskView ? `<p class="dd-prose"><b>Assessment:</b> ${esc(d.deskView)}</p>` : ""}`;

    const timelinePanel = `<div class="dd-panel-grid">
      <div class="dd-col">
        <h4 class="dd-sub">Key milestones</h4>
        ${d.milestones.length ? `<ol class="dd-timeline">${d.milestones.slice().reverse().map(m => `<li><time>${esc(m.date)}</time><div><strong>${esc(m.title)}</strong><p>${esc(m.text)} ${refsHtml(m.sources, d.sources)}</p></div></li>`).join("")}</ol>` : `<p class="mute">No timeline milestones listed.</p>`}
      </div>
      <div class="dd-col">
        ${chOrigins ? `<h4 class="dd-sub">How we got here</h4>${arr(chOrigins.entries).map(e => `<p class="dd-prose">${esc(e.text)} ${refsHtml(e.sources, d.sources)}</p>`).join("")}` : ""}
        ${chSpill ? `<h4 class="dd-sub">Regional spillover</h4>${arr(chSpill.entries).map(e => `<p class="dd-prose">${esc(e.text)} ${refsHtml(e.sources, d.sources)}</p>`).join("")}` : ""}
        ${chOutlook ? `<h4 class="dd-sub">What could change next</h4>${arr(chOutlook.entries).map(e => `<p class="dd-prose">${esc(e.text)} ${refsHtml(e.sources, d.sources)}</p>`).join("")}` : ""}
      </div>
    </div>`;

    const srcEntries = Object.entries(d.sources);
    /* This theatre's own work first. A flagship on another theatre is offered separately, with the reason it is here. */
    const elsewhere = d.reports.length ? [] : arr(cfg.reports?.()).slice(0, 2);
    const guideHref = cfg.guideHref?.(d.id, "summary") || "";
    const reportItem = r => `<li><button type="button" class="dd-link-btn" data-open-report="${esc(r.id)}">${esc(r.title)}</button><small>MENA Monitor deep dive${r.date ? " · " + esc(r.date) : ""}${r.summary ? " · " + esc(clipSentence(r.summary, 130)) : ""}</small></li>`;
    const researchPanel = `<div class="dd-panel-grid">
      <div class="dd-col">
        <h4 class="dd-sub">Research on ${esc(d.name)}</h4>
        ${d.reports.length || d.research.length || guideHref ? `<ul class="dd-stories">
          ${d.reports.map(reportItem).join("")}
          ${guideHref ? `<li><a class="dd-story-link" href="${esc(guideHref)}">${esc(d.name)}: background guide</a><small>MENA Monitor theatre guide${d.reviewed ? " · reviewed " + esc(d.reviewed) : ""}</small></li>` : ""}
          ${d.research.map(x => `<li><button type="button" class="dd-link-btn" data-rd="t:${x.idx}" data-wire-url="${esc(x.item.url || "")}">${esc(x.item.title)}</button><small>${esc(x.item.org || "")}${x.item.author ? " · " + esc(x.item.author) : ""}${x.item.date ? " · " + esc(x.item.date) : ""}</small></li>`).join("")}
        </ul>` : `<p class="mute">No matching publications indexed.</p>`}
        ${elsewhere.length ? `<h4 class="dd-sub">Wider regional context</h4>
        <p class="dd-views-note">No deep dive covers ${esc(d.name)} on its own. These cover the war and the oil shock that affect every theatre.</p>
        <ul class="dd-stories">${elsewhere.map(reportItem).join("")}</ul>` : ""}
      </div>
      <div class="dd-col">
        <h4 class="dd-sub">Primary &amp; dossier sources</h4>
        ${srcEntries.length ? `<ul class="dd-stories">${srcEntries.map(([, r]) => {
          const url = safeUrl(r.url);
          return `<li>${url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(r.title)} ↗</a>` : esc(r.title)}<small>${esc([r.publisher, r.kind, r.date].filter(Boolean).join(" · "))}</small></li>`;
        }).join("")}</ul>` : `<p class="mute">No guide sources loaded.</p>`}
      </div>
    </div>`;

    const panels = { overview: overviewPanel, actors: actorsPanel, disagree: disagreePanel, timeline: timelinePanel, research: researchPanel };
    const lvLabel = d.level ? `${d.level}/5 · ${esc(cfg.levelWord(d.level))}` : "Not currently assessed";
    const guideBase = `#reports/theatre/${encodeURIComponent(d.id)}`;
    const html = `<div class="dd-stage">
      <div class="dd-stage-head">
        <div class="dd-title-wrap">
          <div class="dd-badges">
            <a class="dd-lv-badge" data-lv="${d.level || 0}" href="#theatres/${esc(d.id)}">${lvLabel}</a>
            ${d.holdLabel ? `<span class="dd-hold">${esc(d.holdLabel)}</span>` : ""}
            ${channels.map(c => `<span class="dd-chn">${esc(c)}</span>`).join("")}
          </div>
          <h3>${esc(cfg.fullName(d.id))}</h3>
          ${d.question ? `<p class="dd-question">${esc(d.question)}</p>` : ""}
        </div>
        <nav class="dd-pivots" aria-label="${esc(d.name)} deep dive links">
          <a href="${guideBase}/summary">Overview</a>
          <a href="${guideBase}/origins">How it started</a>
          <a href="${guideBase}/actors">Who’s involved</a>
          <a href="#theatres/${esc(d.id)}/news">News timeline</a>
          <a href="#wires?theatre=${esc(d.id)}">News →</a>
        </nav>
      </div>
      <div class="dd-tabs" role="tablist" aria-label="Theatre dossier sections">
        ${tabs.map(([k, lab]) => `<button type="button" role="tab" id="ddTab-${k}" aria-controls="ddPanel-${k}" aria-selected="${activeDiveTab === k}" data-dive-tab="${k}">${esc(lab)}</button>`).join("")}
      </div>
      <div class="dd-tabpanel" role="tabpanel" id="ddPanel-${activeDiveTab}" aria-labelledby="ddTab-${activeDiveTab}">${panels[activeDiveTab] || overviewPanel}</div>
    </div>`;
    if (box.dataset.h === html) return;
    // A wire update redraws the box: a reader on one of its links or tabs stays there.
    const at = box.contains(document.activeElement) ? document.activeElement : null;
    const mark = el => el.id || el.getAttribute("href") || el.textContent;
    const same = () => [...box.querySelectorAll(at.tagName)].filter(el => mark(el) === mark(at));
    const nth = at ? same().indexOf(at) : -1;
    box.innerHTML = html;
    box.dataset.h = html;
    if (nth >= 0) (same()[nth] || same()[0])?.focus({ preventScroll: true });
  }

  async function selectTheatreDossier(id) {
    if (!cfg || !id) return;
    currentDiveId = id;
    if (SECONDARY_THEATRES.includes(id)) secOpen = true;
    renderSecondaryLights();
    enhancePriorityLights();
    const myTok = ++diveToken;
    let guide = guideCache.get(id) || null;
    if (!guide && cfg.getJson && document.getElementById("diveDetail")?.closest(".view")?.hidden === false) {
      // Paint immediately with desk data, then enrich once the lazy guide JSON resolves.
      paintDossier(buildDossier(id, null));
      guide = await cfg.getJson(`data/guides/${id}.json`, { maxAgeMs: 300000 }).catch(() => null);
      if (guide?.version === 1 && guide.id === id) guideCache.set(id, guide);
      else guide = null;
      if (myTok !== diveToken) return;
    }
    paintDossier(buildDossier(id, guide));
  }

  function buildDossier(id, guide) {
    return assembleDossier({
      id,
      name: cfg.shortName(id),
      levelObj: cfg.theatreLevelObj(id),
      guide,
      context: cfg.theatreContext(id),
      shadow: theatreLevelsData?.theatres?.[id] || null,
      stories: cfg.storiesForTheatre?.(id) || [],
      research: cfg.researchForTheatre?.(id) || [],
      reports: cfg.reportsForTheatre?.(id) || [],
    });
  }

  /* ---- Band 3b: Compact 1-Row Flagship Deep-Dive Reports Bar ---- */
  function renderReportsShelf() {
    const host = document.getElementById("todayReportsShelf");
    if (!host || !cfg) return;
    const reports = arr(cfg.reports?.());
    const pills = reports.length
      ? reports.slice(0, 4).map(r => `<button type="button" class="hub-report-pill" data-open-report="${esc(r.id)}" title="${esc(clipSentence(r.summary || r.title, 220))}"><strong>${esc(r.title)}</strong>${r.date ? `<small>${esc(r.date)}</small>` : ""}</button>`).join("")
      : `<span class="mute">No flagship deep dives published yet.</span>`;
    host.innerHTML = `<div class="hub-reports-bar"><span class="hub-reports-label">Flagship deep dives</span><div class="hub-reports-pills">${pills}</div><a class="more" href="#reports">All research →</a></div>`;
  }

  /* ---- Band 5: IMF PortWatch Transits + IMF Fiscal Breakevens on Today ---- */
  function renderPortwatchPanel() {
    const host = document.getElementById("todayPortwatch");
    if (!host) return;
    const rows = arr(portwatchData?.rows);
    if (!rows.length) { host.hidden = true; return; }
    host.hidden = false;
    const thru = portwatchData?.through ? `7d through ${portwatchData.through}` : "";
    host.innerHTML = `<div class="hub-pw-head"><span>IMF PortWatch · vessels per week with AIS on</span><small>${portwatchData.ok===false?"Retained · ":""}${esc(thru)}</small></div>
      <div class="hub-pw-grid">${rows.map(r => {
        const d = formatPortwatchDelta(r);
        return `<div class="hub-pw-cell"><span class="hub-pw-name">${esc(d.name.replace(/\s+Strait$/i, ""))}</span><b>${esc(d.current)}</b><small data-dir="${d.dir}">${esc(d.text)}</small></div>`;
      }).join("")}</div>${trackerTable(portwatchData, {ships:false})}`;
  }

  function renderTodayBreakevens() {
    const box = document.getElementById("todayBreakevensBody");
    const sub = document.getElementById("todayBeSub");
    if (!box || !cfg) return;
    const fiscal = cfg.fiscalData?.();
    const brentObj = cfg.brentRef?.();
    const brent = brentObj?.value;
    const rows = computeBreakevenRows(fiscal?.estimates, cfg.exportersList?.() || [], brent);
    if (!rows.length || !Number.isFinite(brent)) {
      if (sub) sub.textContent = "";
      box.innerHTML = `<p class="mute">Fiscal breakeven data loading…</p>`;
      return;
    }
    const mx = Math.max(brent, ...rows.map(r => r.val)) * 1.08;
    const pos = v => ((v / mx) * 100).toFixed(1) + "%";
    const overCount = rows.filter(r => r.over).length;
    const basis = brentObj?.note || "";
    if (sub) sub.textContent = `${fiscal.year || ""} IMF projections · ${overCount} of ${rows.length} above Brent futures`;
    box.innerHTML = `<p class="be-key">The line marks Brent at $${brent.toFixed(2)}/bbl${basis ? `, ${esc(basis)}` : ""}. Hatched bars show higher projected annual breakevens${fiscal.vintage ? ` (IMF, ${esc(fiscal.vintage)})` : ""}. Budget balances also depend on export volumes, realised prices and spending.</p>
      <div class="hub-be-bars">${rows.map(r => `<div class="be-row">
        <button type="button" class="hub-be-country" data-c="${esc(r.id)}">${esc(r.name)}</button>
        <div class="be-track"><i class="be-bar${r.over ? " over" : ""}" style="inline-size:${pos(r.val)}"></i><i class="be-brent" style="inset-inline-start:${pos(brent)}"></i></div>
        <b class="num">$${r.val.toFixed(1)}${r.over ? " · above" : ""}</b>
      </div>`).join("")}</div>`;
  }

  /* ---- Band 5 Quadrant 4: Scenario Set Switcher + Top 3 Triggers + Exposure Filter ---- */
  function renderScenarioControls() {
    const box = document.getElementById("todayScenControls");
    const indBox = document.getElementById("todayScenIndicators");
    if (!box || !cfg) return;
    const sets = cfg.scenarioSets?.() || {};
    const ids = Object.keys(sets).sort((a, b) => a === "iran" ? -1 : b === "iran" ? 1 : 0);
    if (!ids.includes(scenTabId)) scenTabId = ids[0] || "iran";
    const cur = sets[scenTabId];
    box.innerHTML = `<div class="hub-pill-row" role="group" aria-label="Choose scenario impact set">
      ${ids.slice(0, 2).map(id => `<button type="button" class="hub-pill" data-hub-scen="${esc(id)}" aria-pressed="${id === scenTabId}">${esc(id === "iran" ? "Iran war" : id === "redsea" ? "Red Sea & Houthis" : (sets[id]?.title || id))}</button>`).join("")}
      <span class="hub-ctrl-sep" aria-hidden="true"></span>
      ${[["all", "All"], ["banks", "Banks"], ["deals", "Deals"], ["fx", "FX"], ["sovereigns", "Sovereigns"], ["gcc", "GCC"], ["sa", "Saudi"], ["ae", "UAE"], ["eg", "Egypt"]].map(([k, lab]) =>
        `<button type="button" class="hub-pill sm" data-hub-exp="${k}" aria-pressed="${exposureScope === k}">${esc(lab)}</button>`).join("")}
      <a class="hub-osint-more" href="#scenarios">Full impact matrix →</a>
    </div>`;

    if (indBox) {
      const inds = arr(cur?.indicators).slice(0, 3);
      indBox.innerHTML = inds.length ? `<div class="hub-ind-head"><span>Trigger watch · ${esc(scenTabId === "iran" ? "Iran war" : "Red Sea")}</span><a href="#scenarios?set=${encodeURIComponent(scenTabId)}">All indicators →</a></div>
        <ul class="hub-ind-list">${inds.map(ind => {
          const st = ["red", "amber", "green"].includes(ind.status) ? ind.status : "amber";
          const stWord = st === "red" ? "Escalation" : st === "green" ? "Easing" : "Watch";
          return `<li data-ind="${st}"><span class="hub-ind-dot" aria-hidden="true"></span><div><b>${esc(ind.name)}</b><small>${esc(stWord)} · ${esc(clipSentence(ind.threshold || ind.current || "", 125))}</small></div></li>`;
        }).join("")}</ul>` : "";
    }
    applyImpactFilter();
  }

  function applyImpactFilter() {
    const tbl = document.getElementById("ovImpact");
    if (!tbl || !cfg) return;
    const set = cfg.scenarioSets?.()?.[scenTabId];
    if (!set) return;
    const cs = arr(set.cases).filter(c => c.impact);
    const allKeys = [...new Set(cs.flatMap(c => Object.keys(c.impact)))];
    const keys = filterImpactKeys(allKeys, exposureScope);
    const isCountry = ["gcc", "sa", "ae", "eg"].includes(exposureScope);
    const sum = document.getElementById("todayImpact")?.querySelector("summary");
    if (sum) sum.textContent = `Impact by scenario · ${scenTabId === "iran" ? "Iran war" : scenTabId === "redsea" ? "Red Sea & Houthis" : (set.title || scenTabId)}`;
    tbl.innerHTML = cs.length ? `<thead><tr><th>Exposure</th>${cs.map(c => `<th class="cs" style="--c:${cfg.caseColor(c)}">${esc(c.name)} · ${esc(cfg.wep(c.prob))}</th>`).join("")}</tr></thead><tbody>${keys.map(k => {
      const dim = isCountry && !cs.some(c => filterImpactText(c.impact[k], exposureScope));
      return `<tr${dim ? ' class="is-dimmed"' : ""}><td><b>${esc(k)}</b></td>${cs.map(c => `<td>${esc(c.impact[k] || "—")}</td>`).join("")}</tr>`;
    }).join("")}</tbody>` : "";
  }

  /* ---- Band 6b: 20-Country Risk Scorecard Dimension Switcher + Expand Toggle ---- */
  function renderRankMiniControls() {
    const box = document.getElementById("todayRiskControls");
    const rankEl = document.getElementById("rankMini");
    if (!box || !rankEl || !cfg) return;
    const dims = [["overall", "Overall"], ["security", "Security"], ["political", "Political"], ["macro", "Macro"], ["fx", "FX"], ["energy", "Energy"], ["credit", "Credit"]];
    const total = arr(cfg.scoreData?.()?.countries).length || 20;
    box.innerHTML = `<select class="btn sm" id="todayRankDim" aria-label="Rank countries by dimension">${dims.map(([k, l]) => `<option value="${k}"${k === rankDim ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>
      <button type="button" class="btn sm" id="todayRankToggle" aria-expanded="${rankAll}">${rankAll ? "Show top 8" : `Show all ${total}`}</button>`;
    rankEl.classList.toggle("is-expanded", rankAll);
    if (rankDim !== "overall") {
      const s = cfg.scoreData?.();
      if (s?.countries?.length) {
        const sorted = [...s.countries].map(c => ({ ...c, val: Number(c[rankDim]) || 0 })).sort((a, b) => b.val - a.val);
        rankEl.innerHTML = sorted.map(c => `<button class="rrow" data-c="${esc(c.id)}"><span>${esc(c.name)}</span><div aria-hidden="true"><div class="b" style="width:${c.val * 10}%;background:${cfg.scoreColor(c.val)}"></div></div><b>${c.val.toFixed(1)}</b><i class="rk-d">${esc(rankDim.toUpperCase().slice(0, 3))}</i></button>`).join("");
      }
    }
  }

  function renderEditorialBrief() {
    const mount = document.getElementById("todayEditorial");
    if (!cfg || !mount) return;
    const inputs=cfg.editorialInputs();
    if (!inputs.brief && mount.querySelector(".is-early") && root.menaDeskNone?.("") === "Loading…") return; // keep the first line while the desk file loads
    const model = editorialBrief(inputs);
    const risk = !model.followed && riskMoves(inputs.score);
    const stamp = d=>new Date(d).toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"2-digit",timeZone:"UTC"});
    const link = ({text,href}) => {
      const url = /^#(?:brief|overview|event|wires|markets|alerts|theatres|scorecards|countries|situation|scenarios|following)(?:$|[/?])/.test(href) ? href : safeUrl(href);
      const label = esc(text);
      return url ? `<a dir="auto" href="${esc(url)}">${label}</a>` : `<span dir="auto">${label}</span>`;
    };
    const {updates, briefHref, edition, implication, watch, followed, sinceReview, reviewed, fromChanges} = model;
    const reviewDay = reviewed ? new Date(reviewed).toLocaleDateString("en-GB",{day:"numeric",month:"short",timeZone:"Asia/Dubai"}) : "";
    const period = sinceReview ? `Since your last review${reviewDay ? ", " + reviewDay : ""}` : fromChanges ? "In the last 24 hours" : edition ? "In this brief" : "";
    // One line on the page; the button opens the rest.
    const line = (edition && !edition.wire && edition.title) || updates[0]?.text || (root.menaDeskNone || String)("No briefing published yet.");
    const open = mount.querySelector("details")?.open;
    const html = `<details><summary><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24"><path d="M13 2 4 14h6l-1 8 10-13h-7z" fill="currentColor"/></svg>
      <h2>60-second briefing</h2><span class="minute-line" dir="auto">${esc(line)}</span><span class="minute-read" aria-hidden="true"></span></summary>
      <header class="today-editorial-head">
        ${edition ? `<a href="${esc(briefHref)}">${edition.wire ? "Wire brief" : "Daily brief"} · <time datetime="${esc(edition.date)}">${esc(edition.date)}</time></a>` : ""}
      </header>
      <div class="today-editorial-grid">
        <section><h3>What changed</h3>
          ${period ? `<small class="brief-period">${esc(period)}</small>` : ""}
          ${updates.length ? `<ul>${updates.map(row => `<li>${link(row)}${row.context ? `<small class="brief-origin" dir="auto">${esc(row.context)}</small>` : ""}</li>`).join("")}</ul>` :
            '<p>No material developments available in this briefing.</p>'}
        </section>
        <section><h3>Desk assessment</h3>
          ${implication ? `<small>Automated desk brief · <time datetime="${esc(implication.date)}">${esc(implication.date)}</time></small>
            <p>${link({...implication,text:clip(implication.text,220)})}</p>` : '<p>Desk assessment unavailable.</p>'}
        </section>
        <section><h3>Watch next</h3>
          ${watch ? `<p>${link(watch)}</p>` : '<p>No upcoming item available.</p>'}
        </section>
      </div>
      ${followed ? `<section class="today-editorial-follow" aria-label="Personalized briefing">
        <h3>My watchlist</h3><p>${link(followed)}</p><a href="#following">Open watchlist</a>
      </section>` : risk ? `<section class="risk-moves" aria-label="Largest country risk changes in points">
        <h3>Country risk, between assessments</h3><small>${risk.from ? stamp(risk.from)+" → " : "As of "}${stamp(risk.to)}, not your review period</small>
        ${risk.moves.map(m=>`<a href="#scorecards/${encodeURIComponent(m.id)}">${esc(m.name)}${risk.from ? "" : " since "+stamp(m.since)}
          <b class="${m.delta>0?"higher":"lower"}">${m.delta>0?"+":""}${m.delta.toFixed(1)}</b></a>`).join("")}
        <a href="#scorecards">All scores →</a>
      </section>` : ""}</details>`;
    if (mount.dataset.h !== html) {
      const focused = document.activeElement?.tagName === "SUMMARY" && mount.contains(document.activeElement);
      mount.innerHTML = html;
      mount.querySelector("details").open = Boolean(open);
      if (focused) mount.querySelector("summary").focus({preventScroll:true});
      mount.dataset.h = html;
    }
  }

  // One data push announces itself as desk, events and feed: draw once for all three.
  let renderFrame = 0;
  function renderSoon() {
    if (!renderFrame) renderFrame = requestAnimationFrame(() => { renderFrame = 0; renderAll(); });
  }

  function renderAll() {
    if (!cfg) return;
    renderEditorialBrief();
    renderAlertPill();
    renderExtraQuotes();
    if (railTab === "osint") renderOsintRail();
    renderInsightsPulse();
    applyFolds();
    renderSecondaryLights();
    enhancePriorityLights();
    if (currentDiveId && document.getElementById("diveDetail")) {
      paintDossier(buildDossier(currentDiveId, guideCache.get(currentDiveId) || null));
    }
    renderReportsShelf();
    renderPortwatchPanel();
    renderTodayBreakevens();
    renderScenarioControls();
    renderRankMiniControls();
  }

  function bindEvents() {
    document.addEventListener("click", e => {
      const head = e.target.closest('.view[data-view="overview"] [data-fold] :is(.today-section-head, .hub-pulse-head)');
      if (head && !e.target.closest("a, select, input, button:not(.fold-btn)") && matchMedia("(max-width: 839px)").matches) {
        toggleFold(head.querySelector(".fold-btn").dataset.fold);
        return;
      }
      const rt = e.target.closest("[data-rail-tab]");
      if (rt) { setRailTab(rt.dataset.railTab); return; }

      const of = e.target.closest("[data-osint-filter]");
      if (of) { osintFilter = of.dataset.osintFilter; renderOsintRail(); return; }

      const dt = e.target.closest("[data-dive-tab]");
      if (dt) { activeDiveTab = dt.dataset.diveTab; selectTheatreDossier(currentDiveId); return; }

      const st = e.target.closest("[data-shelf-tab]");
      if (st) { shelfTab = st.dataset.shelfTab; renderReportsShelf(); return; }

      const secTog = e.target.closest("#tsSecToggle");
      if (secTog) { secOpen = !secOpen; syncSecondaryVisibility(); return; }

      const sc = e.target.closest("[data-hub-scen]");
      if (sc) { scenTabId = sc.dataset.hubScen; renderScenarioControls(); return; }

      const ex = e.target.closest("[data-hub-exp]");
      if (ex) { exposureScope = ex.dataset.hubExp; renderScenarioControls(); return; }

      const rtog = e.target.closest("#todayRankToggle");
      if (rtog) { rankAll = !rankAll; renderRankMiniControls(); return; }

      const rbtn = e.target.closest("[data-open-report]");
      if (rbtn) { cfg?.openReportDrawer?.(rbtn.dataset.openReport); return; }

      const beC = e.target.closest(".hub-be-country[data-c]");
      if (beC) { cfg?.openCountryDrawer?.(beC.dataset.c); return; }

      const secDive = e.target.closest("#tsSecondary [data-dive]");
      if (secDive) {
        const id = secDive.dataset.dive;
        const pick = document.getElementById("divePick");
        if (pick) pick.value = id;
        selectTheatreDossier(id);
      }
    });

    document.addEventListener("change", e => {
      if (e.target.id === "todayRankDim") {
        rankDim = e.target.value;
        if (rankDim === "overall") cfg?.rerenderScore?.();
        renderRankMiniControls();
      }
    });

    // In-place Story Reader intercept on Today links (preserving href for middle-click/new tab/SEO).
    document.addEventListener("click", e => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      const a = e.target.closest(':is(.view[data-view="overview"], html.theatre-open .theatre-panel) a:is([href^="#event/"],[href^="#wires/story/"])');
      if (!a) return;
      const href = a.getAttribute("href") || "";
      if (!/^#(?:event\/|wires\/story\/)/.test(href)) return;
      if (cfg?.openStoryInDrawer?.(href, a)) e.preventDefault();
    });

    for (const type of ["mena:desk-updated", "mena:events-updated", "mena:feed-updated"]) document.addEventListener(type, renderSoon);
    document.addEventListener("mena:changes", () => {
      renderAlertPill();
      renderEditorialBrief();
    });
    document.addEventListener("mena:watchlist", renderEditorialBrief);
    document.addEventListener("mena:view", renderEditorialBrief);
  }

  function start(options) {
    cfg = options;
    applyFolds();
    bindEvents();
    fetchAux();
    setTimeout(renderAll, 250);
  }

  root.MenaTodayHub = {
    pure,
    start,
    selectTheatreDossier,
    renderAll,
    renderSoon,
    renderEditorialBrief,
    renderExtraQuotes,
    renderTodayBreakevens,
    renderScenarioControls,
    renderRankMiniControls,
  };
})(typeof window !== "undefined" ? window : globalThis);
