/* News state: the filters, the route grammar and the story pipeline of the News tab, with no DOM.
   The view (news-view.js) owns the page; everything here is a pure function of its arguments so it can be tested in node.
   Route grammar (parsed by parseNewsRoute, written by serialiseNewsRoute):
     #wires                                  default view (stories, or the reader's saved preference)
     #wires/stories | #wires/wire            an explicit mode
     #wires/saved                            the saved triage
     #wires?theatre=hormuz&topic=Energy&country=IR&q=tanker&triage=unread&src=wire&noagg=1&primary=1&multi=1
     #wires/story/<eventId or encoded report url>[?filters]   the Story reader over the list; the filters keep the list in place
   Triage (signal, all, tier1, unread, saved) is a filter and never a mode. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaNewsState = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const TAGS = ["All", "Conflict", "Shipping", "Energy", "Sanctions", "Markets", "Negotiations", "Politics", "Humanitarian"];
  const TRIAGES = ["signal", "all", "tier1", "unread", "saved"];
  const SOURCE_TYPES = ["wire", "global", "regional", "business", "official", "analysis", "aggregator", "state", "partisan"];
  const MODES = ["stories", "wire"];
  const PAGE = 60;
  const ID = /^[A-Za-z0-9_-]{1,40}$/;

  const defaultState = () => ({
    tag: "All", theatre: "all", label: "all", country: "all", triage: "signal", q: "", hours: 0, start: 0,
    hideAgg: false, primaryOnly: false, multi: false, exp: "all", lens: "", confirmedOnly: false,
  });
  const clone = state => ({ ...defaultState(), ...state });
  const same = (a, b) => Object.keys(defaultState()).every(key => a[key] === b[key]);

  /* The number of filters that differ from the default, as shown on the Filters button. */
  function activeCount(state) {
    return [state.multi, state.confirmedOnly, state.exp !== "all", state.lens !== "",
      state.tag !== "All", state.theatre !== "all", state.label !== "all", state.country !== "all",
      state.triage !== "signal", state.hours, state.hideAgg, state.primaryOnly, state.q.trim().length > 0].filter(Boolean).length;
  }

  /* "#wires/saved?theatre=hormuz" -> {state, mode} or null when the hash is not a News route. mode is "stories",
     "wire" or null (no explicit mode). Unknown or malformed values fall back to the default for that filter. */
  function parseNewsRoute(hash) {
    const raw = String(hash || "").replace(/^#/, "");
    const cut = raw.indexOf("?");
    const path = (cut < 0 ? raw : raw.slice(0, cut)).split("/");
    if (path[0] !== "wires") return null;
    const params = new URLSearchParams(cut < 0 ? "" : raw.slice(cut + 1));
    const state = defaultState();
    const hours = Number(params.get("hours")), start = Number(params.get("start"));
    if ([1, 6, 24, 72].includes(hours) || ([3, 12].includes(hours) && Number.isSafeInteger(start) && start > 0 && start < 1e13)) {
      state.hours = hours;
      if (Number.isSafeInteger(start) && start > 0 && start < 1e13) state.start = start;
    }
    const topic = params.get("topic");
    if (topic && TAGS.includes(topic)) state.tag = topic;
    const theatre = params.get("theatre");
    if (theatre && ID.test(theatre)) state.theatre = theatre;
    const country = params.get("country");
    if (country && ID.test(country)) state.country = country.toUpperCase();
    const src = params.get("src");
    if (src && SOURCE_TYPES.includes(src)) state.label = src;
    const triage = params.get("triage");
    if (triage && TRIAGES.includes(triage)) state.triage = triage;
    state.q = (params.get("q") || "").slice(0, 120);
    state.hideAgg = params.get("noagg") === "1";
    state.primaryOnly = params.get("primary") === "1";
    state.multi = params.get("multi") === "1";
    if (params.get("exp") === "gulf") state.exp = "gulf";
    if (params.get("lens") === "energy") state.lens = "energy";
    state.confirmedOnly = params.get("ev") === "confirmed";
    let mode = null, story = null;
    if (path[1] === "saved") state.triage = "saved";
    else if (MODES.includes(path[1])) mode = path[1];
    else if (path[1] === "story" && path[2]) {
      try { story = decodeURIComponent(path[2]).slice(0, 2000); } catch { story = null; }
      if (MODES.includes(params.get("mode"))) mode = params.get("mode");
    }
    return { state, mode, story };
  }

  /* The inverse of parseNewsRoute. Defaults are left out, so the default state is exactly "#wires". */
  function serialiseNewsRoute(state, { mode = null, story = null } = {}) {
    const s = clone(state);
    const params = new URLSearchParams();
    if (s.theatre !== "all") params.set("theatre", s.theatre);
    if (s.tag !== "All") params.set("topic", s.tag);
    if (s.country !== "all") params.set("country", s.country);
    if (s.label !== "all") params.set("src", s.label);
    if (s.triage !== "signal" && s.triage !== "saved") params.set("triage", s.triage);
    if (s.hours) {
      params.set("hours", s.hours);
      if (s.start) params.set("start", s.start);
    }
    if (s.q.trim()) params.set("q", s.q.trim());
    if (s.hideAgg) params.set("noagg", "1");
    if (s.primaryOnly) params.set("primary", "1");
    if (s.multi) params.set("multi", "1");
    if (s.exp === "gulf") params.set("exp", "gulf");
    if (s.lens === "energy") params.set("lens", "energy");
    if (s.confirmedOnly) params.set("ev", "confirmed");
    if (story) {
      if (s.triage === "saved") params.set("triage", "saved");
      if (MODES.includes(mode)) params.set("mode", mode);
    }
    const path = story ? "/story/" + encodeURIComponent(story) : s.triage === "saved" ? "/saved" : MODES.includes(mode) ? "/" + mode : "";
    const query = params.toString();
    return "#wires" + path + (query ? "?" + query : "");
  }

  /* One report against the filters. deps: isRead, isSaved, publisherPreview, reportUpdate, approvedNews, inCtry,
     topicOf, broadEvents (Set of eventIds). */
  function matches(x, state, deps) {
    const q = state.q.trim().toLowerCase();
    if (state.hours) {
      const end = state.start ? state.start + state.hours * 36e5 : (deps.now ?? Date.now()) + 1;
      const t = Date.parse(x.t);
      if (!(t >= end - state.hours * 36e5 && t < end)) return false;
    }
    if (state.multi && !deps.broadEvents.has(x.eventId)) return false;
    if (state.triage === "tier1" && !/^[AB]/.test(String(x.grade || ""))) return false;
    if (state.triage === "unread" && deps.isRead(x)) return false;
    if (state.triage === "saved" && !deps.isSaved(x)) return false;
    if (state.hideAgg && (x.label || "") === "aggregator") return false;
    if (state.tag !== "All" && deps.topicOf(x.tag) !== state.tag) return false;
    if (state.label !== "all" && (x.label || "") !== state.label) return false;
    if (!deps.inCtry(x, state.country)) return false;
    if (q && !(x.title + " " + (deps.approvedNews(x)?.text || "") + " " + (x.source || "")).toLowerCase().includes(q)) return false;
    return true;
  }

  /* Reports per theatre for the rail, most active first. The selected theatre stays listed at zero. */
  function theatreCounts(reports, selected) {
    const counts = new Map();
    for (const x of reports) if (x.theatre) counts.set(x.theatre, (counts.get(x.theatre) || 0) + 1);
    if (selected !== "all" && !counts.has(selected)) counts.set(selected, 0);
    return [["all", reports.length], ...[...counts].sort((a, b) => b[1] - a[1])];
  }

  /* The same count for the rail, taken from stories: a story counts under its event theatre (the one its card names), so
     the number beside a theatre equals the reports in the stories the filter then lists. rows: clustered stories. */
  function theatreCountsByEvent(rows, selected, eventTheatre) {
    const counts = new Map();
    let total = 0;
    for (const c of rows) {
      const id = eventTheatre(c), n = c.matchCount ?? c.items.length;
      total += n;
      if (id) counts.set(id, (counts.get(id) || 0) + n);
    }
    if (selected !== "all" && !counts.has(selected)) counts.set(selected, 0);
    return [["all", total], ...[...counts].sort((a, b) => b[1] - a[1])];
  }

  /* The theatre a story card names: the event's theatre, else its lead report's. */
  const defaultEventTheatre = c => (c.ranked && c.ranked.theatre) || (c.lead && c.lead.theatre) || "";

  /* Reports in the last seven days per theatre (the "7-day activity" chips). */
  function activityByTheatre(news, now) {
    const since = now - 7 * 864e5, counts = {};
    for (const x of news) if (new Date(x.t) > since) counts[x.theatre] = (counts[x.theatre] || 0) + 1;
    return Object.entries(counts).sort((a, b) => b[1] - a[1]);
  }

  /* Reports per theatre per day for the last seven days (oldest first), for the rail sparklines. */
  function dailyByTheatre(news, now) {
    const day = 864e5, out = {};
    for (const x of news) {
      const age = Math.floor((now - Date.parse(x.t)) / day);
      if (!x.theatre || !(age >= 0 && age < 7)) continue;
      (out[x.theatre] = out[x.theatre] || new Array(7).fill(0))[6 - age]++;
    }
    return out;
  }

  /* Filter, cluster, group and rank. Returns a view model; the view only turns it into HTML.
     input: {news, state, live (Wire mode), cap, narrow, deps}
     deps adds to matches(): events(reports) -> clustered events, storylines (MenaStorylines), eventPrimaryRecords,
     visibleEventUpdate(event) -> truthy when a reviewed update shows, sameIncident(a, b).
     Stories mode groups by storyline and ranks. Wire mode lists the same stories, one row each, by latest update. */
  function buildStories({ news, state, live, cap = PAGE, narrow = false, deps }) {
    const pool = news.filter(x => matches(x, state, deps));
    const SL = deps.storylines;
    const signalOn = state.triage === "signal" && !live && !!SL;
    // The theatre filter applies to stories, by the event theatre the card shows, never to the report-level theatre.
    const eventTheatre = deps.eventTheatre || defaultEventTheatre;
    const allRows = deps.events(pool);
    const rows = state.theatre === "all" ? allRows : allRows.filter(c => eventTheatre(c) === state.theatre);
    // filteredEvents deliberately retains the complete cluster for the reader.
    // Only count the reports that passed the active filters.
    const included = new Set(pool);
    const isConfirmed = c => {
      const ev = c.ranked?.evidence;
      if (!ev || ev.partisanOnly || ev.status === "disputed" || (ev.contestChecked && ev.status !== "confirmed")) return false;
      return Boolean(ev.official || (ev.status === "confirmed" && Number(ev.independentCount ?? ev.newsrooms) >= 2));
    };
    let cl = rows.filter(c => {
      if (state.primaryOnly && !deps.eventPrimaryRecords(c).length) return false;
      if (state.confirmedOnly && !isConfirmed(c)) return false;
      if (state.exp === "gulf" && c.ranked?.exposure !== "gulf-direct" && !["gulf", "hormuz"].includes(eventTheatre(c))) return false;
      if (state.lens === "energy" && !["Energy", "Shipping"].includes(deps.topicOf(c.lead?.tag))
          && !["hormuz", "redsea"].includes(eventTheatre(c))) return false;
      return true;
    });
    const L = (state.theatre === "all" && state.exp === "all" && !state.lens && !state.confirmedOnly && !state.primaryOnly)
      ? pool : cl.flatMap(c => c.items.filter(x => included.has(x)));
    const updated = c => Math.max(...(c.matchItems || c.items).map(x => Date.parse(x.t) || 0));
    const beforeSignal = cl.length;
    if (signalOn) cl = SL.signal(cl);
    const hiddenBySignal = signalOn ? beforeSignal - cl.length : 0;
    if (live) cl = cl.slice().sort((a, b) => updated(b) - updated(a));
    // Copies of saved stories the wire has dropped follow the ones it still carries.
    if (state.triage === "saved") cl = cl.slice().sort((a, b) => Number(!!a.kept) - Number(!!b.kept));
    let groups = signalOn ? SL.group(cl) : null;
    if (groups) cl = groups.flatMap(g => g.events);
    // Group only after applying filters and ranking. Each linked story keeps
    // its own reader and evidence. Never aggregate independent-source counts.
    const bundles = state.triage === "saved" ? null : deps.relatedGroups?.(cl, c => c.items);
    if (bundles && bundles.length < cl.length) {
      const primary = new Map(bundles.map(({first,related}) => [first, related.length ? {...first, related} : first]));
      cl = [...primary.values()];
      if (groups) groups = groups.map(g => ({...g, events:g.events.map(c => primary.get(c)).filter(Boolean)})).filter(g => g.events.length);
    }
    const shown = narrow ? cl.slice(0, cap) : cl;
    const score = c => Number(c.ranked?.score) || SL.severity(c);
    const hasUpdate = c => Number(!!deps.visibleEventUpdate(c));
    const rankedLeads = groups ? [...cl].sort((a, b) => score(b) - score(a) || hasUpdate(b) - hasUpdate(a) || Date.parse(b.lead.t) - Date.parse(a.lead.t)) : [];
    // Diversify only the lead slots. Other coverage stays in its storyline.
    const candidates = [], incidents = [];
    for (const candidate of rankedLeads) {
      // Only the lead slots expire. Full stories, search and wire keep the older reporting.
      const row = candidate.ranked || candidate.lead;
      if (row.digestEligible === false || (deps.currentDevelopment &&
          !deps.currentDevelopment({...row, last:row.last ?? candidate.lead.t}, deps.now))) continue;
      // A secondary headline may identify the location omitted by the lead.
      const incident = { ...candidate.lead, theatre: eventTheatre(candidate), incidentTitles: candidate.items.map(x => x.title) };
      if (incidents.some(other => deps.sameIncident?.(incident, other))) continue;
      incidents.push(incident);
      candidates.push(candidate);
      if (candidates.length === 10) break;
    }
    const leadRows = deps.balanceLeads?.(candidates, 5, deps.now) || candidates.slice(0, 5);
    const q = state.q.trim();
    const unfiltered = state.theatre === "all" && state.tag === "All" && state.label === "all" && state.country === "all" &&
      !q && !state.hours && !state.multi && !state.hideAgg && !state.primaryOnly &&
      state.exp === "all" && !state.lens && !state.confirmedOnly;
    const num = n => n.toLocaleString("en-GB");
    const stories = n => `${num(n)} ${n === 1 ? "story" : "stories"}`, reports = n => `${num(n)} ${n === 1 ? "report" : "reports"}`;
    const count = {
      text: news.length ? `${stories(cl.length)} from ${reports(L.length)}` : "",
      title: "Reports about the same development are grouped into one story" + (signalOn ? "; Signal hides lower-severity stories." : "."),
    };
    /* An empty list says why it is empty and offers the one change that fills it. action: what the button does. */
    const nFilters = activeCount({ ...state, triage: "signal" });
    let empty, emptyAction = null;
    if (!news.length) empty = "The wire fills at the next refresh. Stories appear here as soon as outlets publish.";
    else if (state.triage === "saved") { empty = "No saved stories match these filters."; emptyAction = nFilters || q ? { key: "saved", label: "Show all saved" } : null; }
    else if (signalOn && hiddenBySignal > 0) {
      empty = `Signal hides ${stories(hiddenBySignal)} of lower severity that match these filters.`;
      emptyAction = { key: "triage-all", label: "Show them" };
    } else if (state.multi) { empty = "No stories carried by several independent outlets match."; emptyAction = { key: "clear", label: "Any evidence" }; }
    else if (state.primaryOnly) { empty = "No stories with a linked primary record match these filters."; emptyAction = { key: "clear", label: "Clear filters" }; }
    else if (state.triage === "unread") { empty = "You have read every story that matches. New reports will show here as unread."; emptyAction = nFilters ? { key: "clear", label: "Clear filters" } : { key: "triage-all", label: "Show all stories" }; }
    else { empty = "No stories match the current filters."; emptyAction = nFilters || q ? { key: "clear", label: "Clear filters" } : null; }
    return { live, signalOn, pool, L, cl, shown, groups, leadRows, count, empty, emptyAction, hiddenBySignal, theatreRows: allRows, eventTheatre, isConfirmed,
      withPublicRow: !!(groups && leadRows.length && unfiltered) };
  }

  return { TAGS, TRIAGES, SOURCE_TYPES, MODES, PAGE, defaultState, clone, same, activeCount, parseNewsRoute,
    serialiseNewsRoute, matches, theatreCounts, theatreCountsByEvent, defaultEventTheatre, activityByTheatre, dailyByTheatre, buildStories };
});
