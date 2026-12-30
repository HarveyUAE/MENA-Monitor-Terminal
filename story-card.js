/* Story card: one renderer for a story (a cluster of reports about one development) wherever the terminal lists one:
 * News Stories and Wire, the Today headline panels and the Today event table.
 *
 * Input is a plain model (see model fields below), so the markup can be tested in node and every surface shows the same
 * facts for the same story. The page builds the model from a cluster (index.html, storyModel); nothing here reads globals
 * except the optional MenaTaxonomy. Every dynamic value goes through esc(); links must be "#route" or https.
 *
 * model: {key, eventId, idx, title, url, href, theatre:{id,name}, topic, sev (0-5), summary:{text,by,kind}|null,
 *   evidence:{status,tip,official,newsrooms,outlets,independent,partisanOnly}|null, reports, outlets (names), independent,
 *   time (ISO), first (ISO), updated (bool), spark:[n...], chips:[{text,href,kind,title}], also:[outlet names], alsoMore,
 *   read, isNew, saved, watch, watchWhy:[rule labels], mapHref, lead (label of the lead outlet), leadUrl}
 * opts: {variant: "lead" | "row" | "wire" | "compact", cls, attrs, tail, detail, titleClass, now (ms)}
 * Output: window.MenaStoryCard = {render, evidenceShort, severityLabel, sparkline, fmtAge}. Also exported for node tests. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaStoryCard = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const link = (u) => { const s = String(u || ""); return /^#[\w\-./?=&%:,~]*$/.test(s) || /^https:\/\//i.test(s) ? s : ""; };
  const SEV = ["", "Routine", "Notable", "Significant", "Serious", "Critical"];
  const severityLabel = (n) => SEV[Math.max(0, Math.min(5, Number(n) || 0))] || "";

  /* "12m", "3h", "2d" as the rest of the terminal writes ages; a date beyond two days. */
  function fmtAge(iso, now = Date.now()) {
    const t = Date.parse(iso || "");
    if (!Number.isFinite(t)) return "";
    const m = (now - t) / 6e4;
    if (m < 1) return "now";
    const mins = Math.round(m);
    if (mins < 60) return mins + "m";
    if (m < 2880) return Math.round(m / 60) + "h";
    return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  }

  /* The evidence chip is the collector's computed status in few words. Never a grade, never invented. */
  /* UKMTO, the UK's maritime office, takes reports from the ships themselves. What it says is no side's account and no bare claim. */
  const UKMTO_SAYS = /\bUKMTO (?:says|said|reports?|issues?|warns?|confirms?)\b|^UKMTO: |: UKMTO$/i;
  function normalizeEvidence(ev, title) {
    if (!ev || ev.official || ev.status === "disputed") return ev;
    if (!ev.ukmto && !ev.partisanOnly && ev.status !== "confirmed" && (/^(?:UKMTO|UK Maritime Trade Operations)\b/.test(ev.speaker || "") || !ev.speaker && ev.status !== "claimed" && UKMTO_SAYS.test(title || ""))) ev = { ...ev, ukmto:true };
    if (ev.partisanOnly) return { ...ev, status:"claimed", independentCount:0, confirmers:[] };
    if (ev.status === "confirmed" && !(Number(ev.independentCount ?? ev.newsrooms) >= 2))
      return { ...ev, status:"reported", confirmers:[], tip:"Insufficient independent reporting for confirmation." };
    return ev;
  }

  const clipWord = (s, max) => { const t = String(s || "").trim(); return t.length > max ? t.slice(0, max - 1).trimEnd() + "\u2026" : t; };

  /* How far a report can be trusted, in the words Today uses (trust() in situation-now.js), so one story never carries two labels. */
  function evidenceShort(ev, n) {
    ev = normalizeEvidence(ev);
    const k = Number(n) || 1;
    if (!ev || !ev.status) return { text: k > 1 ? k + " reports" : "Single source", status: "" };
    const rooms = Number(ev.independentCount ?? ev.newsrooms) || 0;
    if (ev.status === "disputed") {
      const label = ev.contest?.state === "unresolved" ? "Unresolved" : "Disputed";
      return { text: label + (ev.contest?.scope ? " · " + ev.contest.scope : ""), status:"disputed" };
    }
    if (ev.ukmto) return { text: "Reported by UKMTO", status: "attributed" };
    if (ev.amendment) return {text:"Corrected notice · " + ev.amendment.label, status:ev.status};
    switch (ev.status) {
      case "confirmed":
        if (ev.official) return { text: "Official record", status: "confirmed" };
        return { text: rooms > 1 ? "Confirmed by " + rooms : "Confirmed", status: "confirmed" };
      case "attributed":
        return { text: "One side\u2019s account", status: "attributed" };
      case "claimed": {
        return { text: ev.partisanOnly ? ev.sourceScope || "Partisan or state media only" : "Unconfirmed claim", status: "claimed" };
      }
      default:
        if (ev.unverifiedFigures?.length) return { text:"Figures unconfirmed", status:"reported" };
        if (rooms > 1) return { text: rooms + " newsrooms, unconfirmed", status: "reported" };
        if (ev.provenance && !rooms) return { text: "No independent report", status: "reported" };
        if (k > 1) return { text: "One original report", status: "reported" };
        return { text: "Single source", status: "reported" };
    }
  }

  /* A few bars: reports per time bucket from first to latest report. aria-hidden; the numbers are in the title. */
  function sparkline(buckets, title) {
    const b = (buckets || []).map((n) => Math.max(0, Number(n) || 0));
    const max = Math.max(...b, 0);
    if (b.length < 3 || max < 1 || b.reduce((a, c) => a + c, 0) < 3) return "";
    const w = 4, gap = 1, h = 14;
    if (b.filter((n) => n > 0).length < 2) return "";
    const bars = b.map((n, i) => {
      const bh = n ? Math.max(3, Math.round((n / max) * h)) : 1;
      return `<rect${n ? "" : ' class="z"'} x="${i * (w + gap)}" y="${h - bh}" width="${w}" height="${bh}" rx="1"/>`;
    }).join("");
    return `<svg class="sc-spark" width="${b.length * (w + gap) - gap}" height="${h}" viewBox="0 0 ${b.length * (w + gap) - gap} ${h}" role="img" aria-label="${esc(title || "Reports over time")}"><title>${esc(title || "Reports over time")}</title>${bars}</svg>`;
  }

  function chipHtml(c) {
    const cls = `sc-chip${c.kind ? " sc-" + esc(c.kind) : ""}`;
    const href = link(c.href);
    const title = c.title ? ` title="${esc(c.title)}"` : "";
    return href ? `<a class="${cls}" href="${esc(href)}"${title}>${esc(c.text)}</a>` : `<span class="${cls}"${title}>${esc(c.text)}</span>`;
  }

  // The label sits beside the title and opens the report that denies it.
  const disputeHtml = (m) => m.dispute && link(m.dispute.url) ? ` <a class="sc-dispute" href="${esc(m.dispute.url)}" target="_blank" rel="noopener" title="Another report disputes this: ${esc(m.dispute.title)} (${esc(m.dispute.source)})">Disputed</a>` : "";
  function titleHtml(m, o) { return linkedTitle(m, o) + disputeHtml(m); }
  function linkedTitle(m, o) {
    const cls = `sc-title${o.titleClass ? " " + esc(o.titleClass) : ""}`;
    const href = link(m.href), title = globalThis.MenaAnswers?.notice(m.title, m.notice)?.title || m.title;   // a sea notice in plain words
    if (href) return `<a class="${cls}" href="${esc(href)}" data-wire-url="${esc(m.localKey || m.url || "")}" dir="auto">${esc(title)}</a>`;
    if (m.idx >= 0 && m.idx != null) return `<button class="${cls}" type="button" data-rd="n:${Number(m.idx)}" data-wire-url="${esc(m.localKey || m.url || "")}" dir="auto">${esc(title)}</button>`;
    return `<span class="${cls}" dir="auto">${esc(title)}</span>`;
  }

  function sevHtml(m) {
    const sev = Math.max(0, Math.min(5, Number(m.sev) || 0));
    const ev = normalizeEvidence(m.evidence);
    const suffix = sev >= 3 && ev && ev.status !== "confirmed" && !ev.ukmto ? " if confirmed" : "";
    const name = sev ? `Severity ${sev} of 5, ${SEV[sev]}${suffix}` : "Severity not rated";
    const text = sev >= 3 ? `<span class="sc-sevtext" aria-hidden="true">${esc(SEV[sev] + suffix)}</span>` : "";
    return `<span class="sc-sev" title="${esc(name + " · Potential consequences inferred from the headline. Evidence is assessed separately.")}"><span class="sr">${esc(name)}</span>${text}</span>`;
  }

  /* A story is as old as its last new fact, the clock Today uses. The wire, which lists what came in last, shows the last report. */
  function timeHtml(m, now, wire) {
    const at = !wire && m.news || m.time;
    if (!at) return "";
    const age = fmtAge(at, now), said = [m.updated ? "" : "First reported " + age, m.updated && !wire && m.news ? "Last new fact " + age : "",
      m.updated ? "last report " + fmtAge(m.time, now) : "", m.updated && m.first && m.first !== m.time ? "first reported " + fmtAge(m.first, now) : ""].filter(Boolean).join(" · ");
    return `<time class="sc-time" datetime="${esc(at)}" title="${esc(said.replace(/^./, c => c.toUpperCase()))}">${esc(age)}</time>`;
  }

  function evidenceHtml(m) {
    // Newsrooms repeating a claim that another report denies do not confirm it.
    const told = m.dispute && normalizeEvidence(m.evidence);
    if (told && told.status === "confirmed") return `<span class="ev-chip sc-ev ev-reported" title="Another report disputes this: ${esc(m.dispute.title)}">Reported${Number.isInteger(m.independent) ? ` \u00b7 ${m.independent} ${m.independent === 1 ? "newsroom" : "newsrooms"}` : ""}</span>`;
    const e = evidenceShort(m.evidence, m.reports);
    const ev = normalizeEvidence(m.evidence);
    const tip = ev?.partisanOnly
      ? `Unverified claim \u00b7 ${ev.sourceScope || "Partisan or state media only"} \u00b7 0 independent reporting origins. Repeated coverage does not establish the incident.`
      : (ev?.status === "attributed" && ev.speaker ? `Attributed to ${clipWord(ev.speaker, 60)}. ` : "") + (ev?.tip || "") || "How many reports carry this story. No independent confirmation is computed for it.";
    return `<span class="ev-chip sc-ev${e.status ? " ev-" + e.status : ""}" title="${esc(tip)}">${esc(e.text)}</span>`;
  }

  function sourcesHtml(m) {
    const n = (m.outlets || []).length;
    if (!n) return "";
    const ind = Number(m.independent) || 0, ev = m.evidence || {};
    // The outlets matched to the headline itself. Most others react to it or cover another part of the story, but matching reads
    // wording and can miss one, so the page does not say what each of them did.
    const carry = Number(ev.outlets) || 0;
    if (carry && carry < n)
      return `<span class="sc-src" title="${esc((m.outlets || []).join(", "))}. The other ${n - carry} react to it, cover another part of the story or could not be matched to this headline.">${esc(`${carry} of ${n} outlets`)}<span class="sc-ind"> report this</span></span>`;
    const text = n + (n === 1 ? " outlet" : " outlets");
    // Newsrooms repeating one side's claim are not independent confirmation of it.
    const more = ind > 1 && ind < n && !["claimed", "attributed"].includes(ev.status) ? `<span class="sc-ind">, ${ind} independent</span>` : "";
    return `<span class="sc-src" title="${esc((m.outlets || []).join(", "))}">${esc(text)}${more}</span>`;
  }

  function actionsHtml(m) {
    const star = `<button type="button" class="sc-save" data-save="${m.idx >= 0 && m.idx != null ? Number(m.idx) : -1}" data-wire-url="${esc(m.localKey || m.url || "")}" aria-pressed="${!!m.saved}" aria-label="${m.saved ? "Remove from saved" : "Save story"}" title="${m.saved ? "Remove from saved" : "Save story"}">${m.saved ? "\u2605" : "\u2606"}</button>`;
    const orig = !m.localKey && /^https:\/\//i.test(m.url || "") ? `<a class="sc-act-btn publisher-link" href="${esc(m.url)}" target="_blank" rel="noopener noreferrer" data-wire-url="${esc(m.localKey || m.url)}" aria-label="${esc("Original at " + (m.lead || "the publisher") + ": " + m.title + " (opens in new tab)")}">Original<svg width="13" height="13" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 13L13 3M4 3H13V12" fill="none" stroke="currentColor" stroke-width="1.5"/></svg></a>` : "";
    const mapUrl = link(m.mapHref);
    const map = mapUrl ? `<a class="sc-act-btn sc-map" href="${esc(mapUrl)}" aria-label="${esc("Show on map: " + m.title)}">Map</a>` : "";
    const ask = `<button type="button" class="sc-act-btn" data-askabout="${esc(m.title)}" data-asksum="${esc(m.summary && m.summary.text ? m.summary.text : m.title)}" aria-label="${esc("Ask AI about: " + m.title)}">Ask AI</button>`;
    return `<div class="sc-act">${orig}${map}${ask}${star}</div>`;
  }

  function summaryHtml(m) {
    const s = m.summary;
    if (!s || !s.text) return "";
    const by = s.by ? `<span class="sc-by">${esc(s.by)}</span>` : "";
    return `<p class="sc-sum" dir="auto"${s.claimId ? ` data-claim-id="${esc(s.claimId)}"` : ""}>${by}${by ? " " : ""}${esc(s.text)}</p>`;
  }

  function whyHtml(m, variant) {
    if (!m.why || (variant !== "lead" && !(variant === "row" && Number(m.sev) >= 4))) return "";
    return `<p class="sc-why" dir="auto" title="AI-drafted impact note grounded in this story&#39;s reports"><span>AI impact</span> ${esc(m.why)}</p>`;
  }

  function alsoHtml(m) {
    const names = m.also || [];
    if (!names.length) return "";
    const more = Number(m.alsoMore) > 0 ? ` +${Number(m.alsoMore)}` : "";
    return `<p class="sc-also"><span>Also</span> ${names.map(esc).join(", ")}${more}</p>`;
  }

  function render(m, o = {}) {
    const variant = ["lead", "row", "wire", "compact"].includes(o.variant) ? o.variant : "row";
    const now = o.now || Date.now();
    const sev = Math.max(0, Math.min(5, Number(m.sev) || 0));
    const cls = ["sc", "sc-" + variant, "sev" + sev, m.read ? "read" : "", m.isNew ? "new" : "", m.watch ? "hit" : "", o.cls || ""].filter(Boolean).join(" ");
    const attrs = `data-news-key="${esc(m.key)}"${m.eventId ? ` data-event-id="${esc(m.eventId)}"` : ""} data-sev="${sev}"${o.attrs ? " " + o.attrs : ""}`;
    const gulfBadge = m.exposure === "gulf-direct" && sev >= 3 ? `<span class="sc-chip sc-gulf" title="Direct Gulf state or maritime chokepoint exposure">Gulf direct</span>` : "";
    const chips = gulfBadge + (m.chips || []).map(chipHtml).join("");
    const newDot = m.changed && !m.read ? '<span class="sc-new sc-changed" title="New evidence since you read this story">Updated</span>' : m.isNew && !m.read ? `<span class="sc-new" title="Reported since your last visit">New</span>` : "";
    const why = Array.isArray(m.watchWhy) ? m.watchWhy.filter(Boolean) : [];
    const watchText = "Watchlist" + (why.length ? ": " + why.slice(0, 2).join(", ") + (why.length > 2 ? " +" + (why.length - 2) : "") : "");
    const watch = m.watch ? `<a class="sc-chip sc-watch" href="#following" title="${esc(why.length ? "Matches your watchlist rule: " + why.join(", ") : "Matches your watchlist")}">${esc(watchText)}</a>` : "";
    if (variant === "compact") {
      const outlet = o.showOutlet && m.lead ? `<span class="sc-lead-outlet">${esc(m.lead)}</span>` : "";
      const meta = [timeHtml(m, now), outlet, m.theatre && (m.theatre.short || m.theatre.name) ? `<span class="sc-th">${esc(m.theatre.short || m.theatre.name)}</span>` : "", m.evidence ? evidenceHtml(m) : (m.reports > 1 ? `<span class="sc-src">${m.reports} reports</span>` : ""), watch].filter(Boolean).join("");
      return `<li class="${cls}" ${attrs}><span class="sc-h">${sevHtml(m)}${titleHtml(m, o)}</span><span class="sc-meta">${newDot}${meta}</span>${o.tail || ""}${o.detail || ""}</li>`;
    }
    if (variant === "wire") {
      const names = (m.outlets || []).slice(0, 3).map(esc).join(" \u00b7 ");
      const rest = (m.outlets || []).length - 3;
      const outlets = names ? `<span class="sc-src" title="${esc((m.outlets || []).join(", "))}">${names}${rest > 0 ? " +" + rest : ""}</span>` : "";
      return `<li class="${cls}" ${attrs}><div class="sc-when">${newDot}${timeHtml(m, now, true)}</div><div class="sc-body"><h3 class="sc-h">${titleHtml(m, o)}</h3><div class="sc-foot"><div class="sc-meta">${outlets}${m.theatre && m.theatre.name ? `<span class="sc-th">${esc(m.theatre.name)}</span>` : ""}</div>${actionsHtml(m)}</div>${o.detail || ""}</div><div class="sc-side">${sevHtml(m)}${evidenceHtml(m)}</div></li>`;
    }
    return `<li class="${cls}" ${attrs}><div class="sc-body"><h3 class="sc-h">${titleHtml(m, o)}</h3>${summaryHtml(m)}${whyHtml(m, variant)}<div class="sc-foot"><div class="sc-chips">${watch}${chips}</div>${actionsHtml(m)}</div>${o.detail || ""}</div>` +
      `<div class="sc-side"><span class="sc-top">${sevHtml(m)}<span class="sc-when">${newDot}${timeHtml(m, now)}</span></span>${evidenceHtml(m)}<span class="sc-src-row">${sourcesHtml(m)}${sparkline(m.spark, m.sparkTitle)}</span></div></li>`;
  }

  function publisherCredit(publisher, wire) {
    return wire && wire !== publisher ? wire + " via " + publisher : publisher;
  }

  return { render, publisherCredit, normalizeEvidence, evidenceShort, severityLabel, sparkline, fmtAge, link };
});
