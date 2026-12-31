/* Story reader: the one place a story is read. It replaces the Quick read drawer, the event brief page and the Reporting
 * drawer. Two containers share this markup: a side panel (desktop) or full-screen sheet (phone) over the News list
 * (#wires/story/<key>), and the page host (#event/...) used by Today, Map, Following and Changes.
 *
 * Reading order, headline down: status line > what happened > why it matters > reports (when there is more than one) >
 * what it affects > related > explore and how it was assessed (both folded) > actions (sticky).
 * Each fact has one place: a section with nothing to add is left out, not shown empty.
 *
 * The pure builders below take a model from briefings.js and a helper bag `h` ({esc, time, timeTag, link, shownPublisher,
 * safeUrl, evidenceText, evidenceTip}) so they run in node. Every dynamic value passes through h.esc; links pass h.safeUrl.
 * Cross-tab routes come from window.MenaStoryLinks.for(story) (story-links.js); absent, the
 * reader shows only the links it can build itself.
 * Exports: window.MenaStoryReader = {milestones, timelineHtml, impactHtml, exploreHtml, evidenceHtml, typeMix, panel, ...}. */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaStoryReader = api;
})(typeof self !== "undefined" ? self : this, function (root) {
  "use strict";

  const KIND_LABEL = {
    first: "First report", confirmation: "Second newsroom", official: "Official record",
    correction: "Correction", "number-change": "Figure changed", development: "Development", update: "Report", latest: "Latest report",
  };
  const TYPE_LABEL = {
    wire: "Wire agency", global: "Global outlet", regional: "Regional outlet", business: "Business press",
    official: "Official", analysis: "Analysis", aggregator: "Aggregator", state: "State media", partisan: "Partisan",
  };
  /* Google News carries a publisher's report; it did not write it. Name the publisher first and the relay second. */
  const RELAY = /\(via Google News\)\s*$/i;
  const relayed = (row) => RELAY.test(String((row && row.publisher) || ""));
  const sourceKind = (row) => {
    const type = row.label === "aggregator" ? (relayed(row) ? "" : "News aggregator") : TYPE_LABEL[row.label] || "";
    return [type, relayed(row) ? "link via Google News" : ""].filter(Boolean).join(", ");
  };
  const TYPE_ORDER = ["wire", "global", "regional", "business", "analysis", "official", "state", "partisan", "aggregator"];
  const stamp = (v) => { const n = Date.parse(v || ""); return Number.isFinite(n) ? n : NaN; };
  const canon = (u) => String(u || "").split("#", 1)[0];

  /* Every report of the story, oldest first, each tagged with the milestone the collector found for it (event.timeline
     entries carry kind and delta) or, when the feed predates milestones, a rule of our own: the first report, official
     records, and the rest as plain updates. */
  function milestones(model) {
    const rows = Array.isArray(model.sources) ? model.sources : [];
    const marks = new Map();
    for (const e of (model.event && model.event.timeline) || []) if (e && e.url) marks.set(canon(e.url), e);
    const all = rows.map((row, order) => {
      const mark = marks.get(canon(row.url)) || {};
      return {
        order, t: row.publishedAt, ms: stamp(row.publishedAt), kind: mark.kind || (row.kind === "official" ? "official" : "update"),
        delta: mark.delta || "", publisher: row.publisher, title: row.title, url: row.url, language: row.language,
        precision: row.precision, label: row.label, row,
      };
    });
    // A timeline entry the group no longer lists (an archived report) still marks a step in the story.
    const have = new Set(all.map((e) => canon(e.url)));
    for (const [url, mark] of marks) {
      if (have.has(url) || !mark.kind || mark.kind === "update") continue;
      all.push({ order: all.length, t: mark.t, ms: stamp(mark.t), kind: mark.kind, delta: mark.delta || "", publisher: mark.source,
        title: mark.title, url: mark.url, language: /[\u0600-\u06ff]/.test(mark.title || "") ? "ar" : "en", row: mark });
    }
    all.sort((a, b) => (Number.isNaN(a.ms) - Number.isNaN(b.ms)) || (a.ms - b.ms) || (a.order - b.order));
    if (all.length) {
      // Exactly one "first": the report the collector says began this event (one before it is about something else), or the oldest.
      const start = Math.max(0, all.findIndex((e) => e.kind === "first"));
      all.forEach((e, i) => { if (e.kind === "first" && i !== start) e.kind = "update"; });
      if (all[start].kind === "update") all[start].kind = "first";
    }
    // A step is a report that moved the story on: a higher toll, a denial, an envoy sent. A second newsroom alone moves nothing.
    const moved = (e) => ["development", "number-change", "correction"].includes(e.kind) || (e.kind === "confirmation" && !!e.delta);
    if (all.some(moved)) {
      for (const e of all) e.step = e.milestone = e.kind === "first" || e.kind === "official" || moved(e);
      countAfter(all);
      return all;
    }
    const lastIndex = all.length - 1;
    all.forEach((e, i) => { e.milestone = e.kind !== "update" || (i === lastIndex && lastIndex > 0); if (i === lastIndex && lastIndex > 0 && e.kind === "update") e.kind = "latest"; });
    countAfter(all);
    return all;
  }

  // reports that follow each milestone, up to the next one (shown as "N more reports")
  function countAfter(all) {
    let open = null;
    for (const e of all) {
      if (e.milestone) { open = e; e.after = 0; } else if (open) open.after += 1;
    }
  }

  // What a step added, in the collector's words: "Deaths 3 to 5", "Envoys sent".
  const stepLabel = (e) => {
    const said = e.delta ? e.delta[0].toUpperCase() + e.delta.slice(1) : "";
    return ["development", "number-change", "confirmation"].includes(e.kind) ? said || KIND_LABEL[e.kind]
      : [KIND_LABEL[e.kind], said].filter(Boolean).join(" \u00b7 ");
  };

  function typeMix(rows) {
    const counts = new Map();
    let google = 0;
    for (const row of rows || []) {
      const label = row && row.label;
      if (!label || !TYPE_LABEL[label]) continue;
      counts.set(label, (counts.get(label) || 0) + 1);
      if (label === "aggregator" && relayed(row)) google += 1;
    }
    // The feed does not rate an outlet it receives only through Google News, so the label describes the route.
    const name = (k) => (k === "aggregator" && google === counts.get(k) ? "Via Google News, outlet not typed" : TYPE_LABEL[k]);
    return TYPE_ORDER.filter((k) => counts.has(k)).map((k) => ({ type: k, name: name(k), count: counts.get(k) }));
  }

  // Compare separate event groups without changing the evidence set. Resolve only
  // explicit links to the current story, never a chain of possible matches.
  function incidentStories(feed, sources, canonicalUrl, eligible = () => true) {
    if (!feed || feed.curatedOnly || feed.coverage?.servedStale || !Array.isArray(feed.items)
        || !Array.isArray(feed.incidentLinks) || !feed.incidentLinks.length) return [];
    const urls = new Set(sources.map(s => canonicalUrl(s.url)).filter(Boolean));
    const own = new Set(feed.items.filter(row => row?.eventKey && urls.has(canonicalUrl(row.url))).map(row => row.eventKey));
    const links = new Map();
    for (const group of feed.incidentLinks) {
      if (!["matched","possible"].includes(group?.kind) || typeof group.reason !== "string" || !group.reason.trim()
          || !Array.isArray(group.keys) || !group.keys.some(key => own.has(key))) continue;
      for (const key of group.keys) {
        if (typeof key !== "string" || !key || own.has(key) || links.get(key)?.kind === "matched") continue;
        links.set(key, group);
      }
    }
    if (!links.size) return [];
    // Use exactly the lead assessed by scripts/incident_links.py. Unranked
    // keys use their first published row. Never substitute another report.
    const titles = new Map((feed.events || []).map(event => [event.key,event.title]));
    const results = [];
    for (const lead of feed.items) {
      const key = lead?.eventKey;
      if (!links.has(key) || (titles.has(key) && titles.get(key) !== lead.title)) continue;
      const {kind,reason,ai} = links.get(key);
      links.delete(key);
      const url = canonicalUrl(lead.url);
      if (!url || urls.has(url) || !lead.title || !lead.source || !Number.isFinite(stamp(lead.t)) || !eligible(lead)) continue;
      urls.add(url);
      results.push({lead, kind, reason, ai:ai===true});
    }
    return results.sort((a,b) => Number(a.kind==="possible") - Number(b.kind==="possible") || stamp(b.lead.t) - stamp(a.lead.t));
  }

  const COMMON = 6;   // stories in one edition, of some 160
  // Related is a reading path only. Keep reports and corroboration separate. Match the
  // entire visible feed by eventKey because event.items can stop after twenty reports.
  function relatedStories(feed, sources, canonicalUrl, exclude = new Set()) {
    if (!feed || feed.curatedOnly || feed.coverage?.servedStale || !Array.isArray(feed.events) || !Array.isArray(feed.items)) return [];
    const urls = new Set(sources.map(s => canonicalUrl(s.url)).filter(Boolean));
    const own = new Set(), leads = new Map();
    const titles = new Map(feed.events.map(e => [e.key, e.title]));
    for (const row of feed.items) {
      if (!row.eventKey) continue;
      if (urls.has(canonicalUrl(row.url))) own.add(row.eventKey);
      if (titles.get(row.eventKey) === row.title && !leads.has(row.eventKey)) leads.set(row.eventKey, row);
    }
    const here = feed.events.filter(e => own.has(e.key));
    const linked = new Set(here.flatMap(e => e.relatedEvents || []));
    const tags = new Set(here.flatMap(e => e.entities || []));
    const spread = new Map();
    for (const event of feed.events) for (const tag of new Set(event.entities || [])) spread.set(tag, (spread.get(tag) || 0) + 1);
    const candidates = [];
    for (const event of feed.events) {
      const lead = leads.get(event.key);
      if (!lead || own.has(event.key) || exclude.has(event.key) || !canonicalUrl(lead.url)) continue;
      const shared = (event.entities || []).filter(tag => tag && tags.has(tag));
      const topic = linked.has(event.key);
      // "United Nations" or "Donald Trump" is on dozens of stories a day; sharing it alone relates nothing.
      if (!topic && shared.length < 2 && !shared.some(tag => spread.get(tag) <= COMMON)) continue;
      candidates.push({lead, shared, topic});
    }
    return candidates.sort((a,b) => Number(b.topic) - Number(a.topic) || b.shared.length - a.shared.length ||
      stamp(b.lead.t) - stamp(a.lead.t)).slice(0, 3);
  }

  // One AI-drafted line on why the story matters; what happened is told in the publisher's words. Every report it rests on
  // must still belong to the story in the version the model read. story_notes.py writes it again when the lead, the
  // summary, a correction or an official report changes, and takes it down after nine hours.
  const NOTE_LIFE = 12 * 36e5;   // longer than the nine hours, for a page served while the headline job is late
  function supportedNote(event, items, safeUrl) {
    const note = event?.note;
    const valid = v => typeof v === "string" && v.trim().length >= 30 && v.length <= 420 && !/https?:|[<>]/.test(v);
    if (note?.kind !== "ai" || !valid(note.why) || !/^[0-9a-f]{64}$/.test(note.inputRevision)
        || !Number.isFinite(stamp(note.at)) || !Array.isArray(note.refs) || !note.refs.length || note.refs.length > 4) return null;
    const bound = ref => ref && safeUrl(ref.url) && ref.title && ref.source && Number.isFinite(stamp(ref.t))
      && items.some(row => row.eventKey === event.key && row.url === ref.url && row.title === ref.title
        && row.source === ref.source && row.t === ref.t && (row.sourceVersion || "") === (ref.sourceVersion || ""));
    return note.refs.every(bound) && Date.now() - stamp(note.at) < NOTE_LIFE ? note : null;
  }

  // One bar per Dubai clock interval. Keep undated and day-only records out of an intraday chart.
  function activity(rows) {
    const times = (rows || []).filter(r => r.kind !== "official" && r.precision !== "day")
      .map(r => stamp(r.publishedAt)).filter(Number.isFinite);
    if (times.length < 3) return null;
    const first = Math.min(...times), last = Math.max(...times);
    if (last - first < 60000) return null;
    const minutes = [1, 5, 10, 15, 30, 60, 120, 240, 360, 720, 1440].find(n => last - first <= n * 60000 * 23);
    if (!minutes) return null;
    const period = minutes * 60000, offset = 4 * 3600000;
    const start = Math.floor((first + offset) / period) * period - offset;
    const bin = t => Math.floor((t - start) / period);
    const bins = new Array(bin(last) + 1).fill(0);
    for (const t of times) bins[bin(t)]++;
    return {first, last, start, period, bins, minutes};
  }

  function activityHtml(model, h) {
    const a = activity(model.sources);
    if (!a) return "";
    const {esc} = h;
    const label = a.minutes < 60 ? a.minutes + " min" : a.minutes === 60 ? "hour" : a.minutes / 60 + " hours";
    const fmt = t => {
      const c = h.clock(new Date(t).toISOString());
      return c.date + " " + c.hm;
    };
    const peak = Math.max(...a.bins);
    const bars = a.bins.map((count, i) => {
      const tip = fmt(a.start + i * a.period) + " Dubai · " + count + (count === 1 ? " report" : " reports");
      return `<span title="${esc(tip)}"><i style="height:${count ? Math.max(10, Math.round(count * 100 / peak)) : 0}%"></i></span>`;
    }).join("");
    const range = esc(fmt(a.first) + " – " + fmt(a.last) + " Dubai");
    return `<div class="rd-activity" role="img" aria-label="Reports per ${esc(label)} ${range}. Counts starting ${esc(fmt(a.start))} Dubai: ${a.bins.join(", ")}">
      <span>Reports per ${esc(label)}</span><span class="rd-bars">${bars}</span>
      <span class="rd-range">${range}</span></div>`;
  }

  /* One list of reports, oldest first: outlet, headline, type and what each milestone added. */
  function timelineHtml(model, h) {
    const all = milestones(model);
    // One report is the page itself: its headline, outlet and time are at the top and its link is at the foot.
    if (all.length < 2) return "";
    const { esc } = h;
    const ms = all.filter((e) => e.milestone).length;
    const steps = all.some((e) => e.step);
    // A short list is shown whole; the milestone view only earns its place on long ones.
    const folded = all.length > 5 && all.length > ms;
    let lastDay = "", lastMilestoneDay = "";
    const items = all.map((e) => {
      let when = "";
      const c = e.t && h.clock ? h.clock(e.t, e.precision) : null;
      if (c) {
        // The first report on a new day may itself be hidden in milestones mode.
        const showDate = c.day !== lastDay || (folded && e.milestone && c.day !== lastMilestoneDay);
        if (e.milestone) lastMilestoneDay = c.day;
        lastDay = c.day;
        when = `<time datetime="${esc(e.t)}" title="${esc(c.title)}">${showDate ? `<span class="rd-d">${esc(c.date)}</span>` : ""}${c.hm ? `<span class="rd-h">${esc(c.hm)}</span>` : ""}</time>`;
      } else if (e.t) when = h.timeTag({ publishedAt: e.t, precision: e.precision });
      const lang = e.language === "ar" ? ' lang="ar" dir="rtl"' : "";
      const title = `<span${lang}>${esc(e.title)}</span>`;
      const step = e.step ? `<p class="rd-tl-step">${esc(stepLabel(e))}</p>` : "";
      const kind = e.kind !== "update" && (!e.step || e.kind === "confirmation") ? KIND_LABEL[e.kind] || "" : "";
      const meta = [esc(sourceKind(e)), kind ? `<span class="rd-tl-kind">${esc(kind)}</span>` : "",
        e.delta && !e.step ? `<span class="rd-delta">${esc(e.delta)}</span>` : ""].filter(Boolean).join(" \u00b7 ");
      const more = folded && e.milestone && e.after > 0 ? `<p class="rd-tl-more">${e.after} more ${e.after === 1 ? "report follows" : "reports follow"}</p>` : "";
      return `<li class="rd-tl-item" data-kind="${esc(e.kind)}" data-ms="${e.milestone ? 1 : 0}"><span class="rd-tl-dot" aria-hidden="true"></span>`
        + `<div class="rd-tl-when">${when}</div><div class="rd-tl-what">${step}<p class="rd-tl-src"><strong>${esc(e.publisher ? h.shownPublisher(e.publisher) : "Unnamed source")}</strong>${meta ? ` <span class="rd-tl-meta">${meta}</span>` : ""}</p>`
        + `<p class="rd-tl-title">${h.link({ url: e.url }, title)}</p>${more}</div></li>`;
    }).join("");
    const toggle = folded
      ? `<div class="rd-toggle" role="group" aria-label="Report list"><button type="button" data-rd-tl="milestones" aria-pressed="true">${steps ? "Key events" : "Key reports"} (${ms})</button>`
        + `<button type="button" data-rd-tl="all" aria-pressed="false">All (${all.length})</button></div>` : "";
    return `<section class="rd-sec rd-timeline rd-coverage" aria-labelledby="rdTlH"><div class="rd-sec-head"><h3 id="rdTlH">Reports</h3>${toggle}</div>`
      + `${steps ? `<p class="rd-tl-note">Labels are automatic and confirm nothing.</p>` : ""}`
      + `${all.length > 7 ? activityHtml(model, h) : ""}<ol class="rd-tl" data-mode="${folded ? "milestones" : "all"}">${items}</ol></section>`;
  }

  const LINK_SAFE = /^#[\w\-./?=&%:,~]*$/;
  const routes = (model) => (root && root.MenaStoryLinks && model.linkStory && root.MenaStoryLinks.for) ? root.MenaStoryLinks.for(model.linkStory) : null;
  const factRows = (rows, cls, h) => rows.length ? `<dl class="rd-facts ${cls}">${rows.map(([k, v]) => `<div><dt>${h.esc(k)}</dt><dd>${v}</dd></div>`).join("")}</dl>` : "";
  const countryIds = (model, links, names) => (links ? links.countries.map((c) => c.id) : ((model.event && model.event.impact && model.event.impact.countries) || (model.impl && model.impl.countries) || []))
    .filter((id) => names && names.country && names.country(id)).slice(0, 6);
  const linker = (esc) => (href, text, cls, title) => (typeof href === "string" && LINK_SAFE.test(href)
    ? `<a${cls ? ` class="${cls}"` : ""} href="${esc(href)}"${title ? ` title="${esc(title)}"` : ""}>${text}</a>` : text);

  /* What the story affects: the markets and countries the collector tied to it. The theatre is already named above the headline.
     Ways to go elsewhere are in exploreHtml, so this holds findings only. Scenario rows are mounted below it by briefings.js. */
  function impactHtml(model, h, names) {
    const { esc } = h, a = linker(esc), links = routes(model), rows = [];
    const impact = (model.event && model.event.impact) || {};
    const instruments = links ? links.instruments : (impact.markets || []).filter((m) => m && m.id).map((m) => ({ id: m.id, why: m.why, label: (names && names.market && names.market(m.id)) || String(m.id).toUpperCase(), href: "#markets" }));
    if (instruments.length) {
      rows.push(["Markets", instruments.map((m) => `<span class="rd-pill rd-market">${a(m.href, esc(m.label), "", "Open " + m.label + " in Markets")}${m.why ? ` <span class="rd-sub">${esc(m.why)}</span>` : ""}</span>`).join(" ")]);
    }
    const scn = links ? links.scenarios : (impact.scenarios || []).filter((x) => x && x.set).map((x) => ({ ...x, href: "#scenarios" }));
    // The scenario join below lists the same indicators with their status; the pill row is only the fallback.
    if (scn.length && !model.impl) {
      rows.push(["Scenario", scn.slice(0, 3).map((x) => `<span class="rd-pill rd-scn">${a(x.href, esc((names && names.set && names.set(x.set)) || x.set), "", "Open this scenario and indicator")}${x.indicator ? ` \u203a ${esc(x.indicator)}` : ""} <span class="rd-sub">${x.direction === "lower" ? "would lower" : "would raise"}</span></span>`).join(" ")]);
    }
    const ids = countryIds(model, links, names);
    if (ids.length) rows.push(["Countries", ids.map((id) => {
      const profile = root && root.MenaStoryLinks ? root.MenaStoryLinks.countryHref(id) : `#scorecards/${encodeURIComponent(id)}`;
      return `<span class="rd-pill">${a(profile, esc(names.country(id)), "", names.country(id) + " country profile")}</span>`;
    }).join(" ")]);
    return factRows(rows, "rd-impact", h);
  }

  /* Every way on from the story, in one closed list: its theatre, its countries' news, other views, and what to follow.
     Hrefs come from MenaStoryLinks (story-links.js) so every surface builds the same routes. `extra` is built by briefings.js. */
  function exploreHtml(model, h, names, extra = "") {
    const { esc } = h, a = linker(esc), links = routes(model), rows = [];
    const theatre = (links && links.theatreId) || (model.event && model.event.impact && model.event.impact.theatre) || model.topic;
    const tname = (names && names.theatre) || model.scope || "";
    if (theatre && tname) {
      const parts = [a(links ? links.feed : `#wires?theatre=${encodeURIComponent(theatre)}`, "All stories", "rd-pill rd-act", "Show " + tname + " in News")];
      if (links && links.theatre) parts.push(a(links.theatre, "Profile", "rd-pill", tname + " profile"));
      rows.push([tname, parts.join(" ")]);
    }
    const ids = countryIds(model, links, names);
    if (ids.length) rows.push(["News on", ids.map((id) => a(root && root.MenaStoryLinks ? root.MenaStoryLinks.feedHref({ country: id }) : `#wires?country=${encodeURIComponent(id)}`, esc(names.country(id)), "rd-pill")).join(" ")]);
    if (links) {
      const out = [["situation", "Situation timeline"], ["tv", "Watch coverage"], ["changes", "Changes log"]]
        .filter(([k]) => typeof links[k] === "string" && LINK_SAFE.test(links[k])).map(([k, label]) => a(links[k], label, "rd-pill"));
      if (out.length) rows.push(["See also", out.join(" ")]);
      const f = links.follow || {};
      const btn = (group, value, label) => `<button type="button" class="rd-pill rd-follow" data-wl-follow="${esc(group + "|" + value)}" aria-pressed="false">${esc(label)}</button>`;
      /* The theatre is the primary follow; countries and entities sit behind one compact "Follow..." menu. */
      const primary = f.theatre && tname ? btn("theatres", f.theatre, "Follow " + tname) : "";
      const more = [];
      for (const id of (f.countries || []).filter((c) => names && names.country && names.country(c)).slice(0, 3)) more.push(btn("countries", id, "Follow " + names.country(id)));
      for (const e of (f.entities || []).slice(0, 2)) more.push(btn("keywords", e, "Follow " + e));
      const menu = more.length ? `<details class="rd-fmenu"><summary class="rd-pill" data-follow-summary>Follow\u2026</summary><div class="rd-fmenu-body">${more.join(" ")}</div></details>` : "";
      const buttons = [primary, menu].filter(Boolean);
      if (buttons.length) rows.push(["Follow", buttons.join(" ") + ' <a class="rd-sub" href="#following">Watchlist</a>']);
    }
    const body = factRows(rows, "rd-routes", h) + extra;
    return body ? `<details class="rd-sec rd-explore"><summary>Explore and follow</summary>${body}</details>` : "";
  }

  /* An AI line that says again what the summary above it says is cut to the part that adds something. Only a whole sentence or a
     clause after a semicolon goes, and only when nearly all its words are already on the page. */
  const words = (text) => new Set(String(text || "").toLowerCase().normalize("NFKD").match(/[a-z]{4,}|\d+/g)?.map((w) => w.slice(0, 5)) || []);
  // A denial or a doubt is never a repeat, however many words it shares with the claim it qualifies.
  const QUALIFIES = /\b(?:not|no|never|none|without|neither|nor|un(?:confirmed|verified|clear)|may|might|could|would|den(?:y|ies|ied)|disput\w*|alleg\w*|reportedly|claim\w*|suspected|according|but|however|although|though|if)\b|n['\u2019]t\b/i;
  function addsOnly(why, said) {
    const seen = words(said), parts = String(why || "").split(/(?<=[.!?;])\s+/);
    if (parts.length < 2 || !seen.size) return why;
    const kept = parts.filter((part) => { if (QUALIFIES.test(part)) return true; const own = [...words(part)]; return own.length < 4 || own.filter((w) => seen.has(w)).length / own.length < 0.75; });
    const text = kept.join(" ").replace(/;$/, ".").trim();
    return kept.length && kept.length < parts.length && text.length >= 40 ? text[0].toUpperCase() + text.slice(1) : why;
  }

  /* The four counts a reader meets for one story, each with what it counts, what it leaves out and the way to the
     reports behind it. The collector's rules: scripts/fetch_feeds.py (newsrooms) and scripts/digest_quality.py (families). */
  const SET_ASIDE = new Set(["state", "partisan", "analysis", "social", "osint"]);
  function countsHtml(model, h) {
    const { esc } = h;
    const ev = model.evidence || {};
    const reports = (model.sources || []).filter((r) => r.kind !== "official");
    if (!reports.length) return "";
    const name = (r) => h.shownPublisher(r.publisher);
    const outlets = [...new Set(reports.map(name).filter(Boolean))];
    const families = ((model.event && model.event.publisherCoverage) || {}).families;
    const known = Array.isArray(families) ? families.filter((f) => typeof f === "string" && f) : [];
    const rooms = Number(ev.independentCount ?? ev.newsrooms);
    const aside = [...new Set(reports.filter((r) => SET_ASIDE.has(r.label)).map(name).filter(Boolean))];
    const times = reports.map((r) => r.publishedAt).filter((t) => Number.isFinite(stamp(t))).sort((a, b) => stamp(a) - stamp(b));
    const at = (t) => { const c = h.clock ? h.clock(t) : null; return c ? [c.date, c.hm].filter(Boolean).join(", ") : ""; };
    const span = times.length > 1 && at(times[0]) ? `, published ${at(times[0])} to ${at(times[times.length - 1])} Dubai` : "";
    const old = reports.filter((r) => r.archived).length;
    const one = (n, word) => `<b>${n}</b> ${word}${n === 1 ? "" : "s"}`;
    const rows = [
      [one(reports.length, "report"), `Every article grouped with this story${esc(span)}.${old ? ` ${old} came from the archive and ${old === 1 ? "is" : "are"} not in the counts below.` : ""}${(model.sources || []).length > 1 ? ' <button type="button" class="rd-link" data-rd-jump="rdTlH">See the reports</button>' : ""}`],
      [one(outlets.length, "outlet"), "The publishers behind those reports. One outlet can file several."],
    ];
    if (known.length) {
      const id = model.event && model.event.eventId;
      rows.push([`<b>${known.length}</b> ${ev.provenance?"publisher":"reporting"} ${known.length === 1 ? "family" : "families"}${ev.provenance?" across the story":""}`,
        `Outlets after sister titles, wire copies and republished text are counted once: ${esc(known.join(", "))}. <a href="trust/${id ? "#event-" + encodeURIComponent(id) : ""}">Publisher coverage</a>`]);
    }
    if (ev.provenance && Number.isInteger(rooms)) {
      const counted = reports.filter(r => r.evidenceRole === "counted" && r.evidenceFamily);
      const cited = (r, label) => h.link(r, esc(label));
      const names = counted.map(r => cited(r, r.evidenceFamily === name(r)
        ? name(r) : r.evidenceFamily + " via " + name(r)));
      const limit = ev.status === "disputed"
        ? " The number of reports cannot resolve the disputed detail."
        : ev.unverifiedFigures?.length
        ? " Fewer than two independent newsrooms give the same " + esc(ev.unverifiedFigures.map(k=>({injured:"injury count",deaths:"death toll",missing:"missing person count"})[k] || "figure").join(" and ")) + " in their headlines."
        : ev.status === "attributed" ? " Coverage of an account does not independently establish the incident." : "";
      rows.push([one(rooms, "independent newsroom"), "One report per independent reporting family covering the headline." + limit +
        (names.length ? `<div class="rd-origins">${names.join(" · ")}</div>` : "") +
        (names.length !== rooms ? " Some counted reports are unavailable in this view." : "")]);
      const reasons = new Map([["shared","Same family or repeated text"], ["secondary","Cites other coverage"],
        ["related","Different detail or event"], ["reacts","Reaction"], ["excluded","Ineligible source type"]]);
      const omitted = [];
      for (const [role, label] of reasons) {
        const group = reports.filter(r => r.evidenceRole === role);
        if (group.length) omitted.push(`<div><strong>${label}</strong> · ${group.map(r=>cited(r,name(r))).join(" · ")}</div>`);
      }
      if (omitted.length) rows.push(["Outside the count", omitted.join("")]);
      return countsSection(rows);
    }
    const carry = Number(ev.outlets) || 0, others = outlets.length - carry;
    if (Number.isInteger(rooms) && rooms >= 0) rows.push([one(rooms, "newsroom"),
      `Independent newsrooms that report the headline itself, the number on the evidence label. ${carry && others > 0 ? `${others} of the outlets react${others === 1 ? "s" : ""} to it, cover${others === 1 ? "s" : ""} another part of the story or could not be matched to this headline. ` : ""}State, partisan and analysis publishers do not count${aside.length ? `; set aside here: ${esc(aside.join(", "))}` : ""}.${ev.status === "confirmed" && !ev.official ? " Two or more are needed for \u201cCorroborated\u201d." : ["claimed", "attributed"].includes(ev.status) ? " Repeating one side\u2019s account does not confirm it." : ""}`]);
    return countsSection(rows);
  }

  function countsSection(rows) {
    return `<section class="rd-counts" aria-labelledby="rdCountsH"><h4 id="rdCountsH">How the counts work</h4><dl>${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl></section>`;
  }

  // Resolve both citations from the same published edition. The counter-report
  // can have a different event key and must stay outside this story's counts.
  function currentAssessment(feed, event, lead, {safeUrl, retainNews, directOfficial}) {
    const proof = event?.evidence;
    if ((!proof?.contest && !proof?.amendment) || !feed?.events?.includes(event) ||
        feed.curatedOnly || feed.coverage?.servedStale || !Array.isArray(feed.items) ||
        !lead?.eventId || lead.eventId !== event.eventId || lead.eventKey !== event.key ||
        !event.evidenceRevision || lead.evidenceRevision !== event.evidenceRevision ||
        !event.evidenceSources?.some(([id, version]) => id === lead.sourceId && version === lead.sourceVersion)) return null;
    const resolve = id => {
      if (!id) return null;
      const hits = feed.items.filter(row => row.sourceId === id);
      const row = hits.length === 1 && hits[0];
      return row?.title && row.source && safeUrl(row.url) && Number.isFinite(stamp(row.t))
        ? retainNews(row)[0] : null;
    };
    const anchor = resolve(lead.sourceId);
    if (!anchor || anchor.sourceVersion !== lead.sourceVersion || anchor.url !== lead.url || anchor.title !== lead.title) return null;
    const contest = proof.contest;
    if (proof.status === "disputed" && contest?.scope) {
      if (contest.state === "unresolved" && !lead.claimRole) return {scope:contest.scope};
      if (contest.state !== "active") return null;
      const claim = resolve(contest.claim), challenge = resolve(contest.challenge);
      if (!claim || !challenge || claim.url === challenge.url ||
          !contest.claimVersion || !contest.challengeVersion || claim.sourceVersion !== contest.claimVersion ||
          challenge.sourceVersion !== contest.challengeVersion ||
          (![claim.sourceId, challenge.sourceId].includes(lead.sourceId) &&
           (lead.claimRole || lead.contestScope !== contest.scope))) return null;
      return {scope:contest.scope, claim, challenge};
    }
    const update = proof.amendment, number = /^UPDATE\s+(\d{1,3})\s*:/i.exec(anchor.summary || "");
    if (number && update?.label === "UKMTO update " + number[1] && update.sourceId === anchor.sourceId &&
        directOfficial?.(anchor) && anchor.source === "UKMTO" &&
        event.timeline?.some(step => step.kind === "correction" && step.url === anchor.url && step.delta === update.label))
      return {amendment:anchor, label:update.label};
    return null;
  }

  function assessmentHtml(assessment, h) {
    if (!assessment) return "";
    const {esc, link, timeTag, shownPublisher} = h;
    const {scope, claim, challenge, amendment, label} = assessment;
    const cite = row => `<div class="rd-note">${link(row, esc(shownPublisher(row.source)))} · ${timeTag({publishedAt:row.t})}</div>`;
    if (amendment) return `<section class="rd-why-callout rd-amendment" aria-label="Official correction">
      <strong>Official correction · ${esc(label)}</strong>
      <div dir="auto">${esc(amendment.summary.replace(/^UPDATE\s+\d{1,3}\s*:\s*/i,""))}</div>${cite(amendment)}</section>`;
    const side = (name, row) => `<li><strong>${name}</strong> · <span dir="auto">${esc(row.title)}</span>${cite(row)}</li>`;
    return `<section class="rd-why-callout rd-contest" aria-label="Competing accounts">
      <strong>${esc(scope)} · ${claim && challenge ? "Disputed" : "Unresolved"}</strong>
      ${claim && challenge ? `<ul class="rd-records">${side("Claim", claim)}${side("Challenge", challenge)}</ul>`
        : '<p class="rd-note">An earlier report challenged this detail. Only one account remains available in this edition.</p>'}</section>`;
  }

  function evidenceHtml(model, h) {
    const { esc } = h;
    const ev = model.evidence;
    const parts = [];
    if (ev && h.evidenceText) {
      parts.push(`<p class="rd-ev-line">${esc(h.evidenceText(ev))}</p>`);
      if (h.evidenceTip) parts.push(`<p class="rd-note">${esc(h.evidenceTip(ev))}</p>`);
    }
    const reporting = (model.sources || []).filter((r) => r.kind !== "official");
    parts.push(countsHtml(model, h));
    const facts = [];
    const origins = new Set(reporting.map((r) => r.origin).filter(Boolean)).size;
    if (origins && !ev?.provenance) facts.push(["Origins", `${origins} distinct reporting ${origins === 1 ? "origin" : "origins"} identified`]);
    const mix = typeMix(model.sources);
    if (mix.length) {
      const total = mix.reduce((n, m) => n + m.count, 0);
      const bar = mix.map((m) => `<span class="rd-seg rd-t-${esc(m.type)}" style="flex:${m.count}" title="${esc(m.name + ": " + m.count)}"></span>`).join("");
      const legend = mix.map((m) => `<li><i class="rd-key rd-t-${esc(m.type)}" aria-hidden="true"></i>${esc(m.name)} ${m.count}</li>`).join("");
      facts.push(["Source types", `<div class="rd-mix" role="img" aria-label="${esc(mix.map((m) => m.name + " " + m.count).join(", ") + " of " + total + " reports")}">${bar}</div><ul class="rd-legend">${legend}</ul>`]);
    }
    if (model.official && model.official.length) {
      facts.push(["Primary records", `<ul class="rd-records">${model.official.map((r) => `<li>${h.link(r, esc(r.title || r.publisher || "Primary record"))}${r.publisher ? ` <span class="rd-sub">${esc(h.shownPublisher(r.publisher))}</span>` : ""}</li>`).join("")}</ul>`]);
    }
    if (facts.length) parts.push(`<dl class="rd-facts">${facts.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`).join("")}</dl>`);
    parts.push('<p class="rd-note">Different newsrooms can rely on the same witness or statement. MENA Monitor has not independently verified this story.</p>');
    return `<details class="rd-sec rd-evidence"><summary id="rdEvH">How this was assessed</summary>${parts.join("")}${model.methodHtml || ""}</details>`;
  }

  const SEV_WORD = ["", "Routine", "Notable", "Significant", "Serious", "Critical"];
  const EXPOSURE_WORD = { "gulf-direct": "Gulf direct", "gulf-transmission": "Gulf knock-on" };

  /* One status line: how serious, who it reaches, how well it is supported, and how much reporting there is. */
  function scorecardHtml(model, h) {
    const { esc } = h;
    const ev = model.event || {};
    const rows = Array.isArray(model.sources) ? model.sources : [];
    // null is an answer: the event's label is not about this report (briefings.js).
    const evObj = model.evidence === null ? null : model.evidence || ev.evidence || null;
    if (!ev.severity && !evObj && !rows.length) return "";
    const sev = Math.max(0, Math.min(5, Number(ev.severity) || 0));
    const reporting = rows.filter((r) => r.kind !== "official");
    const cells = [];
    if (sev) {
      const held = evObj || ev.evidence, unconfirmed = sev >= 3 && held && held.status !== "confirmed" && !held.ukmto;
      const word = SEV_WORD[sev] + (unconfirmed ? " if confirmed" : "");
      cells.push(`<strong class="rd-sc-v rd-sev sev${sev}" title="Severity ${sev} of 5">${esc(word)}</strong>`);
    }
    if (EXPOSURE_WORD[ev.exposure]) cells.push(`<span class="rd-sc-sub${ev.exposure === "gulf-direct" ? " rd-sc-gulf" : ""}">${esc(EXPOSURE_WORD[ev.exposure])}</span>`);
    const labelStatus = t => /^confirmed/i.test(t) ? "confirmed" : /account|attributed/i.test(t) ? "attributed" : /unverified|claim|state|partisan/i.test(t) ? "claimed" : "reported";
    const short = evObj?.status && root?.MenaStoryCard?.evidenceShort ? root.MenaStoryCard.evidenceShort(evObj, reporting.length || rows.length)
      : evObj?.label ? { text: evObj.label, status: evObj.status || labelStatus(evObj.label) }
        : evObj?.status ? { text: evObj.status, status: evObj.status } : null;
    if (short && !model.assessment) cells.push(`<span class="ev-chip${short.status ? " ev-" + esc(short.status) : ""}">${esc(short.text)}</span>`);
    if (rows.length > 1) {
      const times = rows.map((r) => stamp(r.publishedAt)).filter(Number.isFinite);
      const mins = times.length > 1 ? Math.round((Math.max(...times) - Math.min(...times)) / 60000) : 0;
      const span = mins < 1 ? "" : mins < 60 ? ` in ${mins}m` : mins < 2880 ? ` in ${Math.round(mins / 60)}h` : ` in ${Math.round(mins / 1440)}d`;
      cells.push(`<button type="button" class="rd-sc-jump" data-rd-jump="rdTlH">${rows.length} reports${span}</button>`);
    }
    // A split or unindexed story can have a source without an event assessment.
    if (!cells.length && rows.length === 1) cells.push(`<span class="rd-sc-sub">${reporting.length ? "1 report" : "1 official source"}</span>`);
    return cells.length ? `<div class="rd-scorecard" role="group" aria-label="Story status">${cells.join("")}</div>` : "";
  }

  /* Original-language reporting in the same theatre, kept strictly separate from English corroboration. */
  const REG_LANG = { ar: "AR", fa: "FA", fr: "FR", tr: "TR" };
  function regionalHtml(model, h) {
    const { esc } = h;
    const rows = (model.regionalLinks || []).filter((r) => r && r.title && h.safeUrl(r.url) && REG_LANG[r.lang]);
    if (!rows.length) return "";
    const langs = [...new Set(rows.map((r) => REG_LANG[r.lang]))].join(" / ");
    const list = rows.slice(0, 4).map((r) => `<li><span class="rd-reg-lang">${esc(REG_LANG[r.lang])}</span>`
      + `<div>${h.link({ url: r.url }, `<span lang="${esc(r.lang)}" dir="auto">${esc(r.title)}</span>`)}`
      + `<span class="rd-sub">${esc(r.source || "")}${r.place ? " \u00b7 " + esc(r.place) : ""}${r.t ? " \u00b7 " + h.timeTag({ publishedAt: r.t }) : ""}</span></div></li>`).join("");
    return `<details class="rd-regional"><summary>Original reporting in this theatre (${esc(langs)} \u00b7 ${rows.length})</summary>`
      + `<p class="rd-note">Separate from English corroboration and story counts. Links open the original publisher.</p>`
      + `<ul class="rd-reg-list">${list}</ul></details>`;
  }

  /* ---------- panel chrome (DOM only) ---------- */
  const FOCUSABLE = 'a[href],button:not([disabled]),input,select,textarea,summary,[tabindex]:not([tabindex="-1"])';
  const panelApi = (() => {
    let el = null, bodyEl, titleEl, scopeEl, opener = null, onClose = null;
    const doc = () => (typeof document !== "undefined" ? document : null);
    function ensure() {
      const d = doc();
      if (!d) return null;
      if (el) return el;
      el = d.createElement("aside");
      el.id = "storyReader";
      el.className = "story-panel story-reader";
      el.hidden = true;
      el.setAttribute("role", "dialog");
      el.setAttribute("aria-labelledby", "storyReaderTitle");
      el.tabIndex = -1;
      el.innerHTML = '<header class="rd-head"><span class="rd-grab" aria-hidden="true"></span><div class="rd-head-row"><button type="button" class="btn sm" data-rd-back hidden>← Back</button><p class="rd-scope" id="storyReaderScope"></p>'
        + '<div class="rd-head-actions"><span class="rd-position"></span><button type="button" class="btn sm" data-rd-step="-1" aria-label="Previous story" title="Previous story [">\u2039</button>'
        + '<button type="button" class="btn sm" data-rd-step="1" aria-label="Next story" title="Next story ]">\u203a</button>'
        + '<button type="button" class="btn sm" id="storyReaderClose" aria-label="Close story reader">Close</button></div></div>'
        + '<h2 id="storyReaderTitle" tabindex="-1" dir="auto">Loading story</h2></header><div class="rd-body" id="storyReaderBody"></div>';
      d.body.append(el);
      matchMedia("(min-width:1200px)").addEventListener("change", () => {
        if (el.hidden) return;
        syncSheet();
        if (isSheet() && !el.contains(d.activeElement)) titleEl.focus({preventScroll: true});
      });
      bodyEl = el.querySelector("#storyReaderBody");
      titleEl = el.querySelector("#storyReaderTitle");
      scopeEl = el.querySelector("#storyReaderScope");
      // Follow the section in view during both keyboard jumps and ordinary scrolling.
      bodyEl.addEventListener("scroll", () => {
        const nav = bodyEl.querySelector(".rd-jumps");
        if (!nav) return;
        const sections = [...nav.children];
        const top = nav.getBoundingClientRect().bottom + 22;
        let current = sections[0];
        for (const button of sections) {
          const section = d.getElementById(button.dataset.rdJump);
          if (section?.getClientRects().length && section.getBoundingClientRect().top < top) current = button;
        }
        if (bodyEl.scrollHeight - bodyEl.clientHeight - bodyEl.scrollTop < 2)
          current = sections[sections.length - 1];
        for (const button of sections) {
          if (button === current) button.setAttribute("aria-current", "location");
          else button.removeAttribute("aria-current");
        }
      }, {passive: true});
      el.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          e.stopPropagation(); e.preventDefault();
          const menu = bodyEl.querySelector(".event-more[open]");
          if (menu) { menu.open = false; menu.querySelector("summary").focus(); }
          else if (onClose) onClose();
          return;
        }
        if (e.key !== "Tab" || !isSheet()) return;
        const f = [...el.querySelectorAll(FOCUSABLE)].filter((n) => n.getClientRects().length && !n.closest("[hidden]"));
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && (d.activeElement === first || d.activeElement === el || d.activeElement === titleEl)) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && d.activeElement === last) { e.preventDefault(); first.focus(); }
      });
      el.querySelector("#storyReaderClose").addEventListener("click", () => { if (onClose) onClose(); });
      /* Phone sheet: drag the header down to dismiss (the Close button and Esc stay the keyboard routes). */
      const head = el.querySelector(".rd-head");
      let startY = null, dy = 0;
      head.addEventListener("touchstart", (e) => { startY = isSheet() && e.touches.length === 1 ? e.touches[0].clientY : null; dy = 0; }, { passive: true });
      head.addEventListener("touchmove", (e) => {
        if (startY === null) return;
        dy = Math.max(0, e.touches[0].clientY - startY);
        el.style.transform = dy ? `translateY(${dy}px)` : "";
      }, { passive: true });
      const release = () => {
        if (startY === null) return;
        const close = dy > 90;
        startY = null; dy = 0;
        el.style.transform = "";
        if (close && onClose) onClose();
      };
      head.addEventListener("touchend", release);
      head.addEventListener("touchcancel", release);
      return el;
    }
    /* Below 1200 px the reader is a full-screen sheet: modal, background inert, focus trapped. */
    const isSheet = () => typeof matchMedia !== "undefined" && !matchMedia("(min-width:1200px)").matches;
    function show({ origin, close }) {
      const node = ensure();
      if (!node) return null;
      onClose = close;
      if (node.hidden || origin) setOpener(origin || doc().activeElement);
      node.hidden = false;
      doc().documentElement.classList.add("reader-open");
      syncSheet();
      return node;
    }
    function syncSheet() {
      el.setAttribute("aria-modal", isSheet() ? "true" : "false");
      doc().documentElement.classList.toggle("reader-sheet", isSheet());
      setInert(isSheet());
    }
    function setInert(on) {
      for (const sel of ["main", ".terminal-bar", "header.terminal-bar", "#mobileNav", "#mtabs", "footer"]) {
        for (const n of doc().querySelectorAll(sel)) { if (n.contains(el)) continue; if (on) n.setAttribute("inert", ""); else n.removeAttribute("inert"); }
      }
    }
    function setOpener(node) {
      opener?.removeAttribute("data-reader-active");
      opener = node;
      if (opener?.matches("a[href]")) opener.setAttribute("data-reader-active", "");
    }
    function hide() {
      if (!el || el.hidden) return false;
      el.hidden = true;
      opener?.removeAttribute("data-reader-active");
      doc().documentElement.classList.remove("reader-open", "reader-sheet");
      setInert(false);
      // A message shown in the sheet, such as Undo, outlasts it.
      doc().body.append(...el.querySelectorAll(":scope > .toast"));
      bodyEl.replaceChildren();
      return true;
    }
    function returnFocus(fallback) {
      // The list may have been redrawn while the story was open: the same link in its new row is the way back.
      const usable = (n) => n && n.isConnected && n.getClientRects().length;
      const href = opener?.getAttribute?.("href");
      const twin = !usable(opener) && href ? [...doc().querySelectorAll(".view:not([hidden]) a[href]")].find((a) => a.getAttribute("href") === href && usable(a)) : null;
      const target = usable(opener) ? opener : twin || fallback;
      opener = null;
      if (target) target.focus({ preventScroll: true });
    }
    return {
      ensure, show, hide, returnFocus, isOpen: () => !!el && !el.hidden, isSheet,
      body: () => { ensure(); return bodyEl; }, title: () => { ensure(); return titleEl; }, scope: () => { ensure(); return scopeEl; },
      node: () => el, setOpener, opener: () => opener,
    };
  })();

  /* Timeline toggle: one delegated listener for both containers. */
  if (typeof document !== "undefined") {
    document.addEventListener("click", (e) => {
      const b = e.target.closest && e.target.closest("[data-rd-tl]");
      if (!b) return;
      const sec = b.closest(".rd-timeline");
      if (!sec) return;
      sec.querySelector(".rd-tl").dataset.mode = b.dataset.rdTl;
      sec.querySelectorAll("[data-rd-tl]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    });
  }

  return { milestones, sourceKind, exploreHtml, addsOnly, incidentStories, relatedStories, supportedNote, activity, activityHtml, scorecardHtml, currentAssessment, assessmentHtml, regionalHtml, timelineHtml, impactHtml, evidenceHtml, countsHtml, typeMix, panel: panelApi, KIND_LABEL, TYPE_LABEL };
});
