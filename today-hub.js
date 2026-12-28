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

  /** The engine's notes on a level, in plain words. Anything it does not know is shown as it came. */
  function reasonText(reasons) {
    const day = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
    const names = { SA: "Saudi Arabia", AE: "UAE", QA: "Qatar", KW: "Kuwait", BH: "Bahrain", OM: "Oman", YE: "Yemen" };
    return arr(reasons).map(String).map(r => {
      let m;
      if ((m = /^held at (\d): criterion last met (\d{4}-\d\d-\d\d), hold until (\d{4}-\d\d-\d\d)$/.exec(r))) return `Held at ${m[1]}: last met on ${day(m[2])}. It can fall after ${day(m[3])} if nothing as serious happens.`;
      if ((m = /^criterion (\d) met$/.exec(r))) return `This week's reports meet level ${m[1]}.`;
      if ((m = /^chokepoint floor (\d)$/.exec(r))) return `The strait's status sets a minimum of ${m[1]}.`;
      if ((m = /^highest of its countries: (.+)$/.exec(r))) return `Set by its highest country: ${m[1].split(", ").map(c => names[c] || c).join(", ")}.`;
      if ((m = /^evidence rule failed for proposed level (\d)$/.exec(r))) return `Reports pointing to ${m[1]} came from too few reliable sources to count.`;
      if ((m = /^lowered from (\d):/.exec(r))) return `Reports pointing to ${m[1]} covered too few days or sources.`;
      if (r === "no assessment this run") return "Not rated again in the latest review.";
      return r;
    }).join(" ");
  }

  function buildHoldLabel(levelRow, nowMs = Date.now()) {
    const reasons = arr(levelRow?.reasons);
    const holdText = reasons.find(r => /hold until/i.test(String(r)));
    if (holdText) return reasonText([holdText]);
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
    reasonText,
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
  function bindEvents() {
    document.addEventListener("click", e => {
      const report = e.target.closest("[data-open-report]");
      if (report) cfg?.openReportDrawer?.(report.dataset.openReport);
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
  }

  function start(options) {
    cfg = options;
    bindEvents();
  }

  root.MenaTodayHub = { pure, start };
})(typeof window !== "undefined" ? window : globalThis);
