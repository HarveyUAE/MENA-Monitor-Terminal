/* Top events: a dense table of clustered wire events, rendered into #todayEvents.
 *
 * Data: top-level events[] in data/feed.json (written by scripts/fetch_feeds.py). Each event is a cluster of reports of
 *   the same development: {key,title,theatre,tag,countries,entities,severity,first,last,size,grades,gradeMix,sources,
 *   items,timeline,score}. When events[] is absent (older feed.json) the table degrades to the latest graded items.
 * Inputs: window.menaSiteJson (shared cached fetch, falls back to fetch), "mena:feed-updated" {items,events},
 *   "mena:watchlist", localStorage menaWatchlist.v1 (read only), window.MenaBriefings.wireHref (optional deep link).
 * Outputs: window.MenaEvents {render, latest, rowsFrom}; "mena:event-select" {event} when a row is expanded.
 * Severity is rule-based on the headline (see severity_of in fetch_feeds.py). It is not an analyst judgement. */
(() => {
  "use strict";
  const MOUNT_ID = "todayEvents";
  const VISIBLE = 12;
  const MAX_ROWS = 30;
  const REFRESH_MS = 120000;
  const THEATRES = {
    hormuz: "Hormuz", redsea: "Red Sea", opec: "OPEC", iran: "Iran", levant: "Levant", lebanon: "Lebanon",
    syria: "Syria", iraq: "Iraq", sudan: "Sudan", turkey: "Turkey", horn: "Horn", libya: "Libya", nile: "Egypt",
    maghreb: "Maghreb", eastmed: "E. Med", gulf: "Gulf"
  };
  const SEV_LABEL = ["", "Routine", "Notable", "Significant", "Serious", "Critical"];

  let events = [];
  let degraded = false;
  let asOf = "";
  let expandedKey = "";
  let showAll = false;
  let loaded = false;
  let failed = false;
  let timer = 0;

  const mount = () => document.getElementById(MOUNT_ID);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https:\/\//i.test(String(u || "")) ? String(u) : "");
  const ms = (iso) => { const t = Date.parse(iso || ""); return Number.isFinite(t) ? t : 0; };

  function ago(iso) {
    const t = ms(iso);
    if (!t) return "";
    const m = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (m < 1) return "now";
    if (m < 60) return m + "m";
    if (m < 2880) return Math.round(m / 60) + "h";
    return Math.round(m / 1440) + "d";
  }
  function clock(iso) {
    const t = ms(iso);
    if (!t) return "";
    try { return new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC" }) + " UTC"; }
    catch { return iso; }
  }

  function watchlist() {
    try {
      const w = JSON.parse(localStorage.getItem("menaWatchlist.v1") || "null");
      if (w && typeof w === "object") {
        return {
          countries: Array.isArray(w.countries) ? w.countries.map(String) : [],
          theatres: Array.isArray(w.theatres) ? w.theatres.map(String) : [],
          keywords: Array.isArray(w.keywords) ? w.keywords.map((k) => String(k).toLowerCase()).filter(Boolean) : []
        };
      }
    } catch {}
    return { countries: [], theatres: [], keywords: [] };
  }
  function watchHit(ev, w) {
    const title = (ev.title || "").toLowerCase();
    if ((ev.countries || []).some((c) => w.countries.includes(c))) return true;
    if (w.theatres.includes(ev.theatre)) return true;
    return w.keywords.some((k) => title.includes(k));
  }

  /* Rows from events[]; or, for a feed without events[], one row per story from the latest graded items. */
  function rowsFrom(feed) {
    if (Array.isArray(feed?.events) && feed.events.length) return { rows: feed.events.slice(0, MAX_ROWS), degraded: false };
    const items = Array.isArray(feed?.items) ? feed.items : [];
    const rank = (x) => ("ABCDEF".indexOf((x.grade || "C")[0]) + 1 || 9);
    const cutoff = Date.now() - 36 * 3600 * 1000;
    const fresh = items.filter((x) => ms(x.t) >= cutoff && x.url && x.title);
    const byStory = new Map();
    for (const x of [...fresh].sort((a, b) => rank(a) - rank(b) || ms(b.t) - ms(a.t))) {
      const k = x.eventKey || x.story || x.url;
      const g = byStory.get(k);
      if (g) g.members.push(x); else byStory.set(k, { lead: x, members: [x] });
    }
    const rows = [...byStory.values()]
      .sort((a, b) => ((b.lead.severity || 0) - (a.lead.severity || 0)) || b.members.length - a.members.length || ms(b.lead.t) - ms(a.lead.t))
      .slice(0, MAX_ROWS)
      .map(({ lead, members }) => {
        const grades = {};
        for (const m of members) grades[m.grade || "C3"] = (grades[m.grade || "C3"] || 0) + 1;
        const sorted = [...members].sort((a, b) => ms(a.t) - ms(b.t));
        return {
          key: lead.eventKey || lead.story || lead.url, title: lead.title, theatre: lead.theatre, tag: lead.tag,
          countries: lead.countries || [], entities: lead.entities || [], severity: lead.severity || 0,
          first: sorted[0].t, last: sorted[sorted.length - 1].t, size: members.length, grades,
          gradeMix: Object.keys(grades).sort().map((g) => grades[g] + "\u00d7" + g).join(" \u00b7 "),
          sources: [...new Set(members.map((m) => String(m.source || "").replace(" (via Google News)", "")))].slice(0, 12),
          items: members.map((m) => m.url),
          timeline: sorted.slice(0, 6).map((m) => ({ t: m.t, source: String(m.source || "").replace(" (via Google News)", ""), grade: m.grade || "C3", title: m.title, url: m.url }))
        };
      });
    return { rows, degraded: true };
  }

  function leadUrl(ev) {
    const tl = Array.isArray(ev.timeline) ? ev.timeline : [];
    const hit = tl.find((t) => t.title === ev.title && safeUrl(t.url));
    return safeUrl(hit?.url) || safeUrl(tl[0]?.url) || safeUrl((ev.items || [])[0]);
  }
  function coverageHref(ev) {
    try { return window.MenaBriefings?.wireHref?.(leadUrl(ev)) || ""; } catch { return ""; }
  }

  function rowHtml(ev, w) {
    const open = ev.key === expandedKey;
    const sev = Math.min(5, Math.max(0, Number(ev.severity) || 0));
    const url = leadUrl(ev);
    const title = url
      ? `<a class="ev-title" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(ev.title)}</a>`
      : `<span class="ev-title">${esc(ev.title)}</span>`;
    const countries = (ev.countries || []).slice(0, 4).map((c) => `<span class="ev-cc">${esc(c)}</span>`).join("");
    const th = THEATRES[ev.theatre] ? `<span class="ev-th">${esc(THEATRES[ev.theatre])}</span>` : "";
    const hit = watchHit(ev, w);
    const n = Number(ev.size) || 1;
    const sevText = sev ? `${sev}` : "\u2013";
    const sevName = sev ? `Severity ${sev} of 5, ${SEV_LABEL[sev]}` : "Severity not rated";
    return `<li class="ev${open ? " open" : ""}${hit ? " hit" : ""}" data-key="${esc(ev.key)}" data-sev="${sev}">` +
      `<div class="ev-row">` +
      `<button type="button" class="ev-tg" aria-expanded="${open}" aria-label="${esc(sevName + ". " + n + (n === 1 ? " report" : " reports") + ". Show timeline")}" title="${esc(sevName + " (rule-based)")}">` +
      `<span class="ev-sev s${sev}">${sevText}</span></button>` +
      `<time class="ev-age" datetime="${esc(ev.last)}" title="${esc("Latest report " + clock(ev.last))}">${esc(ago(ev.last))}</time>` +
      `${title}` +
      `<span class="ev-meta">${hit ? '<span class="ev-watch" title="Matches your watchlist">Watching</span>' : ""}${th}${countries}` +
      `<span class="ev-mix" title="${esc("Grades of the " + n + " reports in this event")}">${esc(ev.gradeMix || "")}</span></span>` +
      `</div>${open ? detailHtml(ev) : ""}</li>`;
  }

  function detailHtml(ev) {
    const tl = (Array.isArray(ev.timeline) ? ev.timeline : []).map((t) => {
      const u = safeUrl(t.url);
      const head = u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t.title)}</a>` : esc(t.title);
      return `<li><time datetime="${esc(t.t)}">${esc(clock(t.t))}</time> <span class="ev-g">${esc(t.grade)}</span> <b>${esc(t.source)}</b> ${head}</li>`;
    }).join("");
    const more = (Number(ev.size) || 0) > (ev.timeline || []).length ? `<p class="ev-more">${(Number(ev.size) || 0) - (ev.timeline || []).length} more reports in this event.</p>` : "";
    const ents = (ev.entities || []).length ? `<p class="ev-ents"><b>Named:</b> ${(ev.entities || []).map(esc).join(", ")}</p>` : "";
    const src = (ev.sources || []).length ? `<p class="ev-srcs"><b>${ev.sources.length} ${ev.sources.length === 1 ? "source" : "sources"}:</b> ${ev.sources.map(esc).join(", ")}</p>` : "";
    const cov = coverageHref(ev);
    const covLink = cov ? `<a class="btn sm" href="${esc(cov)}">Full coverage</a>` : "";
    return `<div class="ev-detail"><ol class="ev-tl">${tl}</ol>${more}${src}${ents}` +
      `<div class="ev-acts">${covLink}<span class="ev-note">Severity is rule-based on the headline, not an analyst judgement.</span></div>` +
      `<div class="ev-impl" data-event="${esc(ev.key)}"></div></div>`;
  }

  const CSS = `
  #${MOUNT_ID} .ev-list{list-style:none;margin:0;padding:0;font-size:.8125rem}
  #${MOUNT_ID} .ev{border-top:1px solid var(--line,#ddd)}
  #${MOUNT_ID} .ev:first-child{border-top:0}
  #${MOUNT_ID} .ev.hit{box-shadow:inset 2px 0 0 var(--amber,#915000)}
  #${MOUNT_ID} .ev-row{display:grid;grid-template-columns:26px 34px minmax(0,1fr) auto;align-items:center;gap:0 6px;min-height:26px;padding:1px 4px 1px 2px}
  #${MOUNT_ID} .ev-tg{all:unset;box-sizing:border-box;display:grid;place-items:center;width:26px;height:24px;cursor:pointer;border-radius:3px}
  #${MOUNT_ID} .ev-tg:focus-visible,#${MOUNT_ID} .ev-title:focus-visible{outline:2px solid var(--ink,#222);outline-offset:1px}
  #${MOUNT_ID} .ev-sev{display:inline-grid;place-items:center;width:18px;height:18px;border-radius:3px;border:1px solid var(--line,#ccc);font:650 .6875rem/1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mute,#555);background:var(--panel2,#f7f7f5)}
  #${MOUNT_ID} .ev-sev.s3{border-color:var(--amber,#915000);color:var(--amber,#915000)}
  #${MOUNT_ID} .ev-sev.s4{border-color:var(--bad,#b52c30);color:var(--bad,#b52c30)}
  #${MOUNT_ID} .ev-sev.s5{border-color:var(--bad,#b52c30);background:var(--bad,#b52c30);color:var(--panel,#fff)}
  #${MOUNT_ID} .ev-age{font:.75rem/1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mute,#555);text-align:right}
  #${MOUNT_ID} .ev-title{color:var(--ink,#222);text-decoration:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
  #${MOUNT_ID} a.ev-title:hover{text-decoration:underline}
  #${MOUNT_ID} .ev.open .ev-title{white-space:normal}
  #${MOUNT_ID} .ev-meta{display:inline-flex;align-items:center;gap:4px;white-space:nowrap;font-size:.75rem;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-th,#${MOUNT_ID} .ev-cc,#${MOUNT_ID} .ev-watch{border:1px solid var(--line,#ccc);border-radius:3px;padding:0 4px;line-height:1.35}
  #${MOUNT_ID} .ev-watch{border-color:var(--amber,#915000);color:var(--amber,#915000)}
  #${MOUNT_ID} .ev-cc{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
  #${MOUNT_ID} .ev-mix{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
  #${MOUNT_ID} .ev-detail{padding:2px 8px 8px 34px;color:var(--ink,#222)}
  #${MOUNT_ID} .ev-tl{list-style:none;margin:0;padding:0}
  #${MOUNT_ID} .ev-tl li{padding:2px 0;border-top:1px dotted var(--line,#ddd);line-height:1.4}
  #${MOUNT_ID} .ev-tl li:first-child{border-top:0}
  #${MOUNT_ID} .ev-tl time{font:.75rem ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-tl a{color:var(--ink,#222)}
  #${MOUNT_ID} .ev-g{font:650 .6875rem ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;border:1px solid var(--line,#ccc);border-radius:3px;padding:0 3px}
  #${MOUNT_ID} .ev-detail p{margin:4px 0 0;font-size:.75rem;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-acts{display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px;margin-top:6px}
  #${MOUNT_ID} .ev-note{font-size:.75rem;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-impl:empty{display:none}
  #${MOUNT_ID} .ev-foot{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:4px 8px;padding:5px 6px;border-top:1px solid var(--line,#ddd);font-size:.75rem;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-foot button{all:unset;cursor:pointer;color:var(--ink,#222);text-decoration:underline}
  #${MOUNT_ID} .ev-foot button:focus-visible{outline:2px solid var(--ink,#222);outline-offset:2px}
  #${MOUNT_ID} .ev-empty{padding:9px;color:var(--mute,#555)}
  @media (max-width:640px){
    #${MOUNT_ID} .ev-row{grid-template-columns:26px 30px minmax(0,1fr);padding:3px 4px 3px 2px}
    #${MOUNT_ID} .ev-title{white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
    #${MOUNT_ID} .ev-meta{grid-column:3;flex-wrap:wrap;white-space:normal;margin-top:1px}
    #${MOUNT_ID} .ev-detail{padding-left:10px}
  }`;

  function ensureStyle() {
    if (document.getElementById("eventsStyle")) return;
    const s = document.createElement("style");
    s.id = "eventsStyle";
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  function render() {
    const el = mount();
    if (!el) return;
    ensureStyle();
    if (!loaded) {
      if (failed) el.innerHTML = `<p class="empty ev-empty">Events are unavailable: the wire could not be loaded.</p>`;
      return;
    }
    if (!events.length) {
      el.innerHTML = `<p class="empty ev-empty">No events in the current wire.</p>`;
      return;
    }
    const w = watchlist();
    const rows = showAll ? events : events.slice(0, VISIBLE);
    const foot = [];
    if (degraded) foot.push("Event grouping is not in this wire file yet. Showing the latest graded reports.");
    else foot.push(`${events.length} events ranked by severity, source diversity and recency`);
    if (asOf) foot.push("wire " + ago(asOf) + " ago");
    const toggle = events.length > VISIBLE ? `<button type="button" data-ev-more>${showAll ? "Show fewer" : "Show " + (events.length - VISIBLE) + " more"}</button>` : "";
    el.innerHTML = `<ul class="ev-list" aria-label="Top events">${rows.map((ev) => rowHtml(ev, w)).join("")}</ul>` +
      `<div class="ev-foot"><span>${esc(foot.join(" \u00b7 "))}</span>${toggle}</div>`;
    el.dataset.events = String(events.length);
  }

  function ingest(feed, notify) {
    if (!feed || typeof feed !== "object") return;
    const r = rowsFrom(feed);
    events = r.rows;
    degraded = r.degraded;
    asOf = feed.latestPublishedAt || feed.updated || feed.checkedAt || "";
    loaded = true;
    failed = false;
    render();
  }

  async function load() {
    const get = window.menaSiteJson
      ? () => window.menaSiteJson("data/feed.json", { maxAgeMs: 60000 })
      : () => fetch("data/feed.json", { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); });
    try { ingest(await get()); }
    catch { if (!loaded) { failed = true; render(); } }
  }

  function onClick(e) {
    const el = mount();
    if (!el || !el.contains(e.target)) return;
    if (e.target.closest("[data-ev-more]")) { showAll = !showAll; render(); return; }
    const tg = e.target.closest(".ev-tg");
    if (!tg) return;
    const li = tg.closest(".ev");
    const key = li?.dataset.key || "";
    expandedKey = expandedKey === key ? "" : key;
    render();
    if (expandedKey) {
      const ev = events.find((x) => x.key === expandedKey);
      if (ev) document.dispatchEvent(new CustomEvent("mena:event-select", { detail: { event: ev } }));
      el.querySelector(`.ev[data-key="${CSS_escape(expandedKey)}"] .ev-tg`)?.focus({ preventScroll: true });
    }
  }
  const CSS_escape = (s) => (window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/["\\]/g, "\\$&"));

  function start() {
    if (!mount()) return;
    ensureStyle();
    mount().addEventListener("click", onClick);
    document.addEventListener("mena:feed-updated", (e) => {
      const d = e.detail || {};
      if (Array.isArray(d.events) || Array.isArray(d.items)) ingest({ events: d.events, items: d.items, updated: d.updated, latestPublishedAt: d.latestPublishedAt });
      else load();
    });
    document.addEventListener("mena:watchlist", render);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { render(); } });
    load();
    timer = setInterval(() => { if (!document.hidden) { load(); } }, REFRESH_MS);
  }

  window.MenaEvents = { render, rowsFrom, latest: () => events.slice(), version: 1 };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
