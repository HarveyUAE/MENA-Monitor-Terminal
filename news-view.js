/* News view: the DOM side of the News tab (command bar, theatre rail, story list, URL sync). The rules live in news-state.js
   and the card markup in story-card.js. index.html creates one instance with MenaNewsView.create(env), passing the page
   helpers it owns (data accessors, read and saved sets, the story card builder). Nothing here reads page globals, so the
   module can load before the page script. Interactions patch one row or repaint only the News list; only data changes
   also repaint the Today panels (index.html). */
(function () {
  "use strict";
  const NS = window.MenaNewsState;
  const SL_SHOWN = 4;
  const narrowQuery = () => window.matchMedia && window.matchMedia("(max-width:839px)").matches;
  const pageSize = () => (narrowQuery() ? 30 : NS.PAGE);

  function create(env) {
    const { $, esc, store, TM, topicLabel, terminalFlow } = env;
    let state = NS.defaultState();
    let headline = Boolean(store.get("menaHeadlineMode", false));
    let routeMode = null; // the explicit mode in the current URL, if any
    let cap = pageSize();
    let selKey = null; // data-news-key of the selected card; survives repaints
    let lastModel = null;
    const slOpen = new Set();
    const wireRegions = $("wireRegions"), feed = $("feed");

    /* ---------- URL ---------- */
    const hash = () => NS.serialiseNewsRoute(state, { mode: routeMode });
    const onNews = () => env.curView() === "wires";
    /* Keep the address in step with the filters. Discrete choices add a history entry so Back undoes them; typing
       only replaces the entry. */
    function syncUrl(push) {
      if (!onNews()) return;
      const next = hash();
      if (next === location.hash) return;
      if (push) terminalFlow.pushRoute(next);
      else terminalFlow.replaceCurrent(next);
    }
    function apply(patch, { push = true, reset = true } = {}) {
      Object.assign(state, patch);
      syncUrl(push);
      render({ reset });
    }

    const coverage = window.MenaNewsCoverage.create(env, next => {
      routeMode = "wire";
      headline = true;
      apply(next);
      // Move to the result without raising a phone keyboard over it.
      const target = feed.querySelector(".sc-title") || $("nfilToggle");
      target.focus({preventScroll:true});
      $("newsActive").scrollIntoView({block:"nearest"});
    });

    /* ---------- command bar ---------- */
    function initFilters() {
      const bar = $("nfilBody");
      if (!bar || bar.dataset.ready === "1") return;
      bar.dataset.ready = "1";
      $("ntag").innerHTML = NS.TAGS.map(t => `<option value="${t}">${t === "All" ? "All topics" : esc(topicLabel(t))}</option>`).join("");
      $("nctry").innerHTML = env.ctryOpts(state.country);
      $("nlab").innerHTML = `<option value="all">All source types</option>${NS.SOURCE_TYPES.map(l => `<option value="${l}">${l}</option>`).join("")}`;
    }
    const FACETS = [
      ["hours", s => s.hours, s => s.start ? window.MenaNewsCoverage.range(s.start, s.hours) :
        s.hours === 1 ? "Last hour" : "Last " + s.hours + " hours", { hours: 0, start: 0 }],
      ["exp", s => s.exp === "gulf", () => "Gulf states and the straits", { exp: "all" }],
      ["lens", s => s.lens === "energy", () => "Energy and shipping", { lens: "" }],
      ["confirmedOnly", s => s.confirmedOnly, () => "Confirmed only", { confirmedOnly: false }],
      ["tag", s => s.tag !== "All", s => topicLabel(s.tag), { tag: "All" }],
      ["country", s => s.country !== "all", s => env.countryName(s.country), { country: "all" }],
      ["label", s => s.label !== "all", s => s.label + " sources", { label: "all" }],
      ["multi", s => s.multi, () => "Several independent outlets", { multi: false }],
      ["primaryOnly", s => s.primaryOnly, () => "Has a primary record", { primaryOnly: false }],
      ["hideAgg", s => s.hideAgg, () => "Google News relays hidden", { hideAgg: false }],
    ];
    /* Facet filters only: triage and search are visible in the bar, theatre in the rail. */
    const facetCount = s => FACETS.filter(f => f[1](s)).length;
    function syncFilters() {
      initFilters();
      // Signal ranks stories, so it applies to Stories only; the Wire lists everything, newest update first.
      const shown = headline && state.triage === "signal" ? "all" : state.triage;
      $("nTriage").querySelectorAll("[data-triage]").forEach(b => {
        b.setAttribute("aria-pressed", String(b.dataset.triage === shown));
        if (b.dataset.triage === "signal") { b.disabled = headline; b.title = headline ? "Signal applies to Stories. The Wire lists every story." : "Signal includes serious reports and recent decisions. Check the evidence label on each story."; }
      });
      $("nGulf").checked = state.exp === "gulf";
      $("nEnergy").checked = state.lens === "energy";
      if ($("nctry").value !== state.country) $("nctry").value = state.country;
      const hours = $("nHours");
      hours.querySelector('[value="fixed"]')?.remove();
      if (state.start) hours.add(new Option("Selected interval", "fixed"));
      hours.value = state.start ? "fixed" : String(state.hours);
      $("ntag").value = state.tag;
      $("nlab").value = state.label;
      $("nevid").value = state.confirmedOnly ? "confirmed" : state.multi ? "multi" : state.primaryOnly ? "primary" : "any";
      $("nHideAgg").checked = state.hideAgg;
      const query = state.q.trim();
      $("newsArchive").hidden = query.length < 3 || query.length > 100 || query.split(/\s+/).length > 8 ||
        !env.askWorker() || !!env.getFeed()?.curatedOnly;
      if ($("nq").value !== state.q) $("nq").value = state.q;
      const n = facetCount(state);
      $("nfilToggle").textContent = n ? `Filters (${n})` : "Filters";
      $("newsSaved").toggleAttribute("aria-current", state.triage === "saved");
      if (state.triage === "saved") $("newsSaved").setAttribute("aria-current", "page");
      renderActive();
      if (searchBox && searchBox.open) renderSearches();
    }
    /* Active filters as removable chips, plus the links that go with a chosen theatre. */
    function renderActive() {
      const box = $("newsActive");
      const chips = [];
      if (state.theatre !== "all") chips.push(["theatre", TM[state.theatre]?.[1] || state.theatre]);
      for (const [key, on, label] of FACETS) if (on(state)) chips.push([key, label(state)]);
      if (state.triage === "tier1") chips.push(["triage", "Top sources"]);
      if (state.triage === "saved") chips.push(["triage", "Saved"]);
      const th = state.theatre !== "all" ? state.theatre : "";
      const guide = th ? env.theatreGuideHref(th) : "";
      const topic = th === "redsea" || th === "hormuz" ? th : state.tag === "Sanctions" ? "sanctions" : "";
      const links = (topic ? `<a class="news-link" href="#situation/${topic}/7d">${esc(({ redsea: "Red Sea", hormuz: "Hormuz", sanctions: "Sanctions" })[topic])} timeline</a>` : "")
        + (th && TM[th] ? `<a class="news-link" href="#theatres/${esc(th)}/news">News timeline</a>` : "")
        + (guide ? `<a class="news-link" href="${esc(guide)}">Theatre guide</a>` : "")
        + (state.triage === "saved" ? `<a class="news-link" id="nSavedBriefings" href="#following/saved">Saved briefings</a>` : "");
      box.hidden = !chips.length;
      box.innerHTML = chips.length
        ? chips.map(([key, label]) => `<button type="button" class="news-chip" data-clear="${esc(key)}" aria-label="${esc("Remove filter: " + label)}">${esc(label)} <span aria-hidden="true">\u00d7</span></button>`).join("")
          + `<button type="button" class="news-clear" data-clear="all">Clear all</button>${links}`
        : "";
    }
    const clearPatch = key => key === "theatre" ? { theatre: "all" } : key === "triage" ? { triage: "signal" }
      : Object.assign({}, ...FACETS.filter(f => f[0] === key).map(f => f[3]));

    /* ---------- rail ---------- */
    const signalRows = rows => {
      const SL = window.MenaStorylines;
      return SL ? SL.group(SL.signal(rows)).flatMap(g => g.events) : rows;
    };
    /* The last 48 hours, one line a theatre. Each mark is a story at the time of its last new fact: larger and warmer when more
       serious, filled when confirmed. The line is also the theatre filter, so the picture and the control are one thing.
       The scale is a square root, so the last few hours, where most stories are, get most of the line; the ticks say so. */
    const SPAN = 48 * 36e5, TICKS = [[99, "Older"], [24, "24h"], [12, "12h"], [6, "6h"], [2, "2h"], [0, "Now"]];
    const at = age => age < SPAN ? 100 - 88 * Math.sqrt(age / SPAN) : 0;   // the left end holds what is older
    const factAt = c => Date.parse(c.ranked?.newFactAt || "") || Math.max(...c.items.map(x => Date.parse(x.t) || 0));
    function regionMenu(rows, eventTheatre, grouped) {
      const listed = state.triage === "signal" && !headline ? (grouped || signalRows(rows)) : rows;
      const now = Date.now(), lanes = new Map();
      for (const c of listed) { const id = eventTheatre(c); if (id) (lanes.get(id) || lanes.set(id, []).get(id)).push(c); }
      if (state.theatre !== "all" && !lanes.has(state.theatre)) lanes.set(state.theatre, []);
      const lane = list => {
        const last = [-99, -99, -99];
        return `<span class="news-lane" aria-hidden="true">${list.map(c => ({ c, age: now - factAt(c) })).filter(({ age }) => age >= 0).sort((a, b) => b.age - a.age).map(({ c, age }, i) => {
          const x = age < SPAN ? at(age) : Math.floor(i / 3) % 3 * 3, sev = Number(c.ranked?.severity) || window.MenaStorylines?.severity(c) || 0;
          // Stories close in time sit above and below the line instead of on top of each other.
          let row = age < SPAN ? last.findIndex(end => x - end > 5) : i % 3; if (row < 0) row = last.indexOf(Math.min(...last));
          last[row] = x;
          return `<i data-dot="${esc(env.itemKey(c.lead))}" data-s="${sev >= 4 ? 4 : sev >= 3 ? 3 : 1}"${lastModel?.isConfirmed(c) ? " data-ok" : ""} style="--x:${x.toFixed(1)}%;--y:${[0, -1, 1][row]}"></i>`;
        }).join("")}</span>`;
      };
      const axis = `<span class="lane-axis" aria-hidden="true">${TICKS.map(([h, text]) => `<span style="--x:${at(h * 36e5).toFixed(1)}%">${text}</span>`).join("")}</span>`;
      const button = (key, list) => {
        const n = list.length;
        return `<button type="button" data-region="${esc(key)}" aria-pressed="${key === state.theatre}"><span>${esc(key === "all" ? "All theatres" : window.MenaTaxonomy.short(key, TM[key]?.[1] || "Other"))}</span>${key === "all" ? "" : lane(list)}<b aria-hidden="true">${n}</b><span class="sc-readsr">${n} ${n === 1 ? "story" : "stories"}</span></button>`;
      };
      const order = [...lanes].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
      // Marks creep with the clock; redraw when the picture would look different, not at every repaint.
      const draw = (el, html) => {
        const signature = html.replace(/--x:([\d.]+)%/g, (_, x) => Math.round(x));
        if (el.dataset.signature !== signature) { el.innerHTML = html; el.dataset.signature = signature; }
      };
      draw(wireRegions, button("all", listed) + order.map(([key, list]) => button(key, list)).join("") + axis);
      // Without room for a line each, one line shows the theatre chosen above it.
      draw($("laneOne"), lane(state.theatre === "all" ? listed : lanes.get(state.theatre)) + axis);
    }
    /* Pointing at a mark names its story and lights its row; pointing at a row lights its mark. */
    const readout = $("laneReadout"), rail = wireRegions.closest(".news-rail"), LANE_KEY = readout.innerHTML;
    let litKey = "";
    function light(key, from) {
      if (key === litKey) return;
      litKey = key;
      for (const el of rail.querySelectorAll("i.on")) el.classList.remove("on");
      for (const el of feed.querySelectorAll(".sc.lit")) el.classList.remove("lit");
      const dot = !key ? null : rail.querySelector(`#wireRegions [data-dot="${CSS.escape(key)}"]`), row = !key ? null : feed.querySelector(`.sc[data-news-key="${CSS.escape(key)}"]`);
      dot?.classList.add("on");
      if (from === "lane") row?.classList.add("lit");
      const c = dot && lastModel?.theatreRows.find(c => env.itemKey(c.lead) === key);
      if (!c) { readout.innerHTML = LANE_KEY; return; }
      const m = env.relatedModel(c);
      readout.textContent = `${window.MenaAnswers?.notice(m.title, m.notice)?.title || m.title} (${window.MenaStoryCard.fmtAge(m.news || m.time)}, ${window.MenaStoryCard.evidenceShort(m.evidence, m.reports).text.replace(/^[A-Z](?=[a-z])/, x => x.toLowerCase())})`;
    }
    rail.addEventListener("pointerover", e => { if (e.pointerType !== "touch") light(e.target.closest("[data-dot]")?.dataset.dot || "", "lane"); });
    rail.addEventListener("pointerleave", () => light("", "lane"));
    feed.addEventListener("pointerover", e => { if (e.pointerType !== "touch") light(e.target.closest(".sc")?.dataset.newsKey || "", "row"); });
    feed.addEventListener("pointerleave", () => light("", "row"));

    // Bound the request to the five visible leads. Only the choice of rows can
    // come back from the model. All visible words and links stay source-bound.
    function bindPanelDigest(events) {
      const panel = $("panelDigest"), button = $("summarizePanel"), body = $("panelReadout");
      const feedData = env.getFeed();
      const rows = window.MenaStoryModel.distinct(events, 5).map(c => {
        const x = c.lead;
        const raw = env.publisherPreview(x) ? feedData.publisherPreviews[x.sourceId][2] : "";
        const preview = window.MenaStorySummary?.publisherText(raw) ?? raw;
        const update = env.reportUpdate(x) && env.approvedNews(x);
        return { key: c.ranked?.eventId || x.url, title: x.title, source: x.source, url: x.url, t: x.t, version: x.sourceVersion,
          text: update?.text || preview || "", kind: update?.kind === "reviewed-claim" ? "Reviewed update" : update ? "Publisher excerpt" : preview ? "Publisher preview" : "Headline" };
      }).filter(x => env.safeUrl(x.url));
      /* The button keeps its place from the first paint; with fewer than two leads it is only disabled, so the list below never jumps. */
      if (rows.length < 2) { panel.signature = ""; panel.controller?.abort(); body.hidden = true; body.replaceChildren(); button.disabled = true; button.textContent = "Pick three to read"; button.setAttribute("aria-expanded", "false"); return; }
      const signature = JSON.stringify(rows);
      if (panel.signature === signature) return;
      panel.signature = signature;
      panel.controller?.abort();
      body.hidden = true; body.replaceChildren(); button.disabled = false;
      button.textContent = "Pick three to read"; button.setAttribute("aria-expanded", "false");
      button.onclick = async () => {
        if (!body.hidden) {
          body.hidden = true; button.textContent = "Pick three to read"; button.setAttribute("aria-expanded", "false"); return;
        }
        const controller = panel.controller = new AbortController();
        const count = Math.min(3, rows.length);
        const fresh = () => panel.signature === signature && panel.controller === controller;
        button.disabled = true; button.textContent = "Selecting…";
        const valid = ids => Array.isArray(ids) && ids.length === count && new Set(ids).size === count && ids.every(i => Number.isInteger(i) && i >= 1 && i <= rows.length);
        let ids, model = false;
        const timer = setTimeout(() => controller.abort(), 12000);
        try {
          const cached = panel.cached;
          if (cached?.signature === signature && Date.now() - cached.time < 600000 && valid(cached.ids)) {
            ids = cached.ids; model = cached.model;
          } else if (env.askWorker() && rows.length > count) {
            const records = rows.map(({ title, source, text }) => ({ title, source, snippet: text.slice(0, 400) }));
            const result = await env.workerSample("", { parts: { mode: "panel", records }, signal: controller.signal });
            const selected = JSON.parse(result.text.trim());
            if (valid(selected) && !result.truncated) { ids = selected; model = true; }
          }
        } catch {} finally { clearTimeout(timer); }
        if (!fresh()) return;
        ids ??= rows.slice(0, count).map((_, i) => i + 1);
        if (panel.cached?.signature !== signature || Date.now() - panel.cached.time >= 600000)
          panel.cached = { signature, ids, time: Date.now(), model };
        body.innerHTML = `<small class="mute">${model ? "AI selection" : "In panel order"} · ${count} of ${rows.length} reports</small>` +
          ids.map(id => {
            const row = rows[id - 1];
            return `<p><a href="${esc(storyHref(row.key))}">${esc(row.title)}</a><br>${row.text ? esc(row.text) + "<br>" : ""}<small class="mute"><a href="${esc(row.url)}" target="_blank" rel="noopener">${esc(row.source)}</a> · ${esc(row.kind)}</small></p>`;
          }).join("");
        body.hidden = false; button.disabled = false; button.textContent = "Close summary"; button.setAttribute("aria-expanded", "true");
      };
    }

    /* ---------- render ---------- */
    /* offWire: copies of saved stories (Saved only), listed as stories of their own beside the wire's. */
    function deps(offWire = []) {
      const feedData = env.getFeed();
      const events = !offWire.length ? env.filteredEvents : rows => {
        const included = new Set(rows);
        return [...env.filteredEvents(rows), ...offWire.flatMap(story => {
          const match = story.items.filter(x => included.has(x));
          return match.length ? [{ ...story, matchCount: match.length, matchItems: match, lead: included.has(story.lead) ? story.lead : match[0] }] : [];
        })];
      };
      return {
        now: Date.now(), isRead: env.isRead, isSaved: env.isSaved, publisherPreview: env.publisherPreview, reportUpdate: env.reportUpdate,
        approvedNews: env.approvedNews, inCtry: env.inCtry, topicOf: env.topicOf, eventPrimaryRecords: env.eventPrimaryRecords,
        broadEvents: new Set((feedData?.events || []).filter(e => e.publisherCoverage?.label === "Multiple families").map(e => e.eventId).filter(Boolean)),
        events, storylines: window.MenaStorylines, visibleEventUpdate: env.visibleEventUpdate,
        balanceLeads: window.MenaEvents?.balanceLeads, currentDevelopment: window.MenaEvents?.currentDevelopment, relatedGroups: window.MenaEvents?.relatedGroups, sameIncident: window.MenaEvents?.sameIncident, eventTheatre: env.eventTheatre,
      };
    }
    /* Repaints the News list and its controls. It never touches the Today panels: index.html does that when data changes. */
    function render({ reset = false } = {}) {
      // Hidden, only the unread count on the News tab shows. enter() draws the list when the page opens.
      if (!onNews()) { undrawn = true; updateBadge(); return; }
      undrawn = false;
      const t0 = performance.now();
      try { paint({ reset }); } finally {
        /* One sample per repaint (kept to the last 40), read by tests/robustness_smoke.mjs: budget 16 ms for a 60-story page. */
        const log = (window.menaPerf = window.menaPerf || { render: [] }).render;
        log.push({ ms: performance.now() - t0, cards: feed.querySelectorAll(":scope > .sc").length });
        if (log.length > 40) log.shift();
      }
    }
    // Index this edition once per paint. A possible match remains a separate
    // story in the list, even when the two headlines share every search term.
    function incidentIndex() {
      const snapshot = env.getFeed(), index = new Map();
      if (snapshot?.curatedOnly || snapshot?.coverage?.servedStale || !Array.isArray(snapshot?.incidentLinks) || !snapshot.incidentLinks.length) return index;
      // Bind explanations to the lead the collector compared. Search may
      // select a different report in a cluster, even on another subject.
      const titles = new Map((snapshot.events || []).map(e=>[e.key,e.title]));
      for (const row of snapshot.items || []) {
        if (row.eventKey && !titles.has(row.eventKey)) titles.set(row.eventKey,row.title);
      }
      const events = new Map();
      for (const cluster of env.getClusters()) {
        const key = cluster.lead.eventKey;
        if (!key || !titles.has(key)) continue;
        const lead = cluster.items.find(row=>row.title===titles.get(key));
        if (lead) events.set(key,{...cluster,lead});
      }
      for (const link of snapshot.incidentLinks) {
        if (!["matched","possible"].includes(link?.kind) || !Array.isArray(link.keys) ||
            typeof link.reason !== "string" || !link.reason) continue;
        const peers = [...new Set(link.keys)].filter(key=>events.has(key));
        for (const key of peers) {
          const others = peers.filter(k=>k!==key).map(k=>events.get(k));
          if (others.length) index.set(key,{link,others,title:titles.get(key)});
        }
      }
      return index;
    }
    function relatedLinks(c, index, variant) {
      function render(other) {
        const m = env.relatedModel(other);
        const source = m.outlets.join(" · ") || m.lead;
        const status = m.evidence ? window.MenaStoryCard.evidenceShort(m.evidence,m.reports).text : "Verification unavailable";
        const href = window.MenaStoryCard.link(m.href || m.url);
        const link = href ? `<a href="${esc(href)}" data-wire-url="${esc(m.localKey || m.url)}">${esc(m.title)}</a>` : esc(m.title);
        return `<div>${link}<small>${esc(source)} · <time datetime="${esc(m.time)}" title="${esc(m.time)}">${esc(window.MenaStoryCard.fmtAge(m.time))}</time> · ${esc(status)}</small></div>`;
      }
      const match = index.get(c.lead.eventKey);
      const incident = match?.title === c.lead.title ? match : null;
      let html = "";
      if (incident) {
        const {link,others} = incident;
        const label = link.kind==="matched" ? "Same incident" : "Possible match";
        html = `<details class="related-reports sc-incident" data-match="${link.kind}">
          <summary>${label} · Compare ${others.length+1} headlines</summary>
          <small>${esc(link.reason)}${link.ai===true ? " · AI-assisted" : ""} · Evidence counted separately</small>
          ${others.map(render).join("")}</details>`;
      }
      const links = (c.related || []).filter(other=>!incident?.link.keys.includes(other.lead.eventKey));
      if (links.length) html += `<details class="related-reports"><summary>${links.length} related ${links.length === 1 ? "story" : "stories"}</summary>${links.map(render).join("")}</details>`;
      if (state.triage === "signal" && !headline && c.ranked) {
        const why = window.MenaStorylines?.editorial?.(c);
        const disputed = /disputed|contested|conflicting/.test(c.ranked.evidence?.status || "");
        if (disputed) html += '<span class="mute" style="font-size:14px">Accounts differ. Check the original reports.</span>';
        if (variant === "lead" && why && !disputed) html += '<span class="mute" style="font-size:14px">' + esc(why) + '</span>';
      }
      return html;
    }

    function paint({ reset = false } = {}) {
      if (reset) {
        // Reset before updating filters so the browser can lay out the new
        // controls, cards and accessibility attributes together.
        feed.scrollTop = 0;
        cap = pageSize();
      }
      syncFilters();
      coverage.refresh();
      const live = headline, saved = state.triage === "saved";
      const offWire = saved ? env.keptStories() : [], news = [...env.getNews(), ...offWire.flatMap(story => story.items)];
      $("newsBriefingMode").setAttribute("aria-pressed", String(!live && !saved));
      $("newsHeadlineMode").setAttribute("aria-pressed", String(live && !saved));
      feed.dataset.newsMode = live ? "live" : "briefings";
      const model = NS.buildStories({ news, state, live, cap, narrow: true, deps: deps(offWire) });
      lastModel = model;
      const note = saved ? "Saved stories · Your bookmarks in this browser" :
        live ? "Every story by latest update" :
        model.signalOn ? "Top developments and latest decisions" :
        "All matching stories";
      if ($("newsModeNote").textContent !== note) $("newsModeNote").textContent = note;
      const incidents = incidentIndex();
      // One line of context serves one story: the second of two leads on Hormuz does not repeat the first one's figure.
      const leadCards = rows => { const said = new Set(); return rows.map(c => { const id = c.ranked?.note?.id, again = id && said.has(id); said.add(id); return card(c, "lead", null, again); }).join(""); };
      // A row does not name its theatre again under a heading that has just named it.
      const card = (c, variant, g, again) => env.card(c, variant, {context: !again, cls: g && g.storyline.name.includes(env.theatreName(model.eventTheatre(c))) ? "sc-home" : "", detail: c.kept ? keptNote(c) : relatedLinks(c, incidents, variant)});
      showTitle(model, live, saved);
      $("newsCount").textContent = model.count.text;
      $("newsCount").title = model.count.title;
      const { cl, shown, groups, leadRows, nextRows = [] } = model;
      const moreRow = shown.length < cl.length ? `<li class="more-row"><button class="btn sm" id="newsMore" type="button">Show ${Math.min(pageSize(), cl.length - shown.length)} more</button><span class="mute">${shown.length} of ${cl.length} stories shown</span></li>` : "";
      bindPanelDigest(live ? [] : groups ? leadRows : shown);
      $("summarizePanel").hidden = live;
      const slBody = g => {
        const remaining = g.events.filter(event => !leadRows.includes(event) && !nextRows.includes(event));
        if (!remaining.length) return "";
        const rows = slOpen.has(g.storyline.id) || remaining.length === SL_SHOWN + 1 ? remaining : remaining.slice(0, SL_SHOWN), rest = remaining.length - rows.length;
        return `<li class="sl-head" data-storyline="${esc(g.storyline.id)}"><h3>${esc(g.storyline.name)}</h3><span class="mute">${remaining.length}</span><span class="mute sl-unread" data-sl-unread="${esc(g.storyline.id)}">${unreadNote(remaining)}</span></li>`
          + withDivider(rows.map(c => [c, card(c, "row", g)])) + (rest > 0 ? `<li class="sl-more"><button type="button" class="btn sm" data-sl-more="${esc(g.storyline.id)}">Show ${rest} more in ${esc(g.storyline.name)}</button></li>` : "");
      };
      const lead = leadRows.length ? `<li class="sl-head"><h3>Top developments</h3><span class="mute sl-unread" data-sl-unread="lead">${unreadNote(leadRows)}</span></li>${leadCards(leadRows)}` : "";
      const publicRow = model.withPublicRow ? '<li id="newsPublic" hidden></li>' : "";
      let body;
      if (groups) {
        const more = nextRows.length ? '<li class="sl-head"><h3>Also developing</h3></li>' + nextRows.map(c => card(c, "row")).join("") : "";
        const queries = leadRows.map(c => {
          const terms = (c.lead.title || "").match(/[\p{L}]{4,}/gu)?.filter(t => !/^(says|said|after|with|from|into|over|that|amid|their|report|more|reports|against|while|under|about)$/i.test(t)).slice(0,3).join(" ");
          return terms && terms.length <= 100 ? '<button type="button" class="sc-act-btn" data-archive-query="' + esc(terms) + '">'+esc(terms)+'</button>' : "";
        }).join(" ");
        const history = queries && env.askWorker() && !env.getFeed()?.curatedOnly
          ? '<li class="sl-more"><details class="related-reports"><summary>Earlier coverage · Search seven days</summary><p>Search by headline keywords. Results may include other events.</p>' + queries + '</details></li>' : "";
        const shortcuts = model.withPublicRow && NS.same(state, NS.defaultState()) ? coverage.shortcuts(news) : "";
        body = lead + history + more + shortcuts + groups.map(slBody).join("") + publicRow;
      }
      else if (saved) {
        const first = shown.findIndex(c => c.kept);
        body = shown.map((c, i) => (i === first ? `<li class="sc-divider" role="separator"><span>No longer on the wire</span></li>` : "") + card(c, live ? "wire" : "row")).join("") + moreRow;
      } else if (live) {
        // Wire: one row per story, newest update first. The divider marks what arrived since the last visit.
        let sawNew = false, divided = false;
        body = shown.map(c => {
          const fresh = env.isNewStory(c);
          let pre = "";
          if (fresh) sawNew = true;
          else if (sawNew && !divided) { divided = true; pre = `<li class="sc-divider" role="separator"><span>Earlier than your last visit</span></li>`; }
          return pre + card(c, "wire");
        }).join("") + moreRow;
      } else body = withDivider(shown.map(c => [c, card(c, "row")])) + moreRow;
      // Incident comparisons and related stories expand independently, including after a repaint.
      const expansion = d => d.closest("li")?.dataset.newsKey + "|" + d.className;
      const opened = reset ? new Set() : new Set([...feed.querySelectorAll("details[open]")].map(expansion));
      /* Signal's hidden stories are counted at the foot of the list, so the filter never hides material silently. */
      const hiddenNote = groups && model.hiddenBySignal > 0 && cl.length
        ? `<li class="sc-hidden-note"><span>Signal hides ${model.hiddenBySignal} lower-severity ${model.hiddenBySignal === 1 ? "story" : "stories"}.</span> <button type="button" class="btn sm" data-empty-act="triage-all">Show them</button></li>` : "";
      const emptyRow = `<li class="empty"><span>${esc(window.menaNoDatabase && !model.count.text ? "Data is temporarily unavailable. Reload the page to try again." : model.empty)}</span>${model.emptyAction ? ` <button type="button" class="btn sm" data-empty-act="${model.emptyAction.key}">${esc(model.emptyAction.label)}</button>` : ""}</li>`;
      /* Saved with nothing to show needs no filters or coverage around it: say what the page is for and lead back. */
      const bareSaved = saved && !cl.length && news.length > 0 && !facetCount(state) && state.theatre === "all" && !state.q.trim();
      feed.closest(".news-desk").toggleAttribute("data-saved-empty", bareSaved);
      // Stories saved before the terminal kept copies left nothing behind but an ID.
      const lost = saved && news.length ? env.lostSaved() : 0;
      const lostNote = lost ? `${lost === 1 ? "One story" : lost + " stories"} you saved earlier left the wire before the terminal kept copies, so ${lost === 1 ? "it" : "they"} can't be shown.` : "";
      const forgetBtn = lost ? `<button type="button" class="btn sm" data-empty-act="saved-forget">Remove ${lost === 1 ? "it" : "them"} from Saved</button>` : "";
      const lostRow = lost ? `<li class="sc-hidden-note"><span>${lostNote}</span> ${forgetBtn}</li>` : "";
      const savedRow = `<li class="empty saved-empty">
        <p>Select the star on any story, or press <kbd>s</kbd>, to keep it here, even after it leaves the wire. They are not sent anywhere.</p>
        ${lost ? `<p>${lostNote} ${forgetBtn}</p>` : ""}
        <p class="saved-actions"><a class="btn sm" href="#wires">Browse stories</a><a class="btn sm" href="#following/saved">Saved briefings</a></p></li>`;
      if (bareSaved) $("newsTitle").textContent = `No saved stories ${lost ? "to show" : "yet"}.`;
      terminalFlow.updateList(feed, cl.length ? body + hiddenNote + lostRow : bareSaved ? savedRow : emptyRow, { reset, scrollReset: reset });
      if (publicRow) document.dispatchEvent(new Event("mena:news-public"));
      for (const d of feed.querySelectorAll("details")) d.open = opened.has(expansion(d));
      semantics(cl.length > shown.length || !!feed.querySelector(".sl-more"));
      refreshUnread(model.railSignal);
    }

    /* The title says what the list below holds, whatever the filters; the line under it says how the list was chosen. */
    const clock = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Dubai" });
    function showTitle(model, live, saved) {
      const A = window.MenaAnswers;
      const rows = model.cl.map(c => ({ place: env.theatreName(model.eventTheatre(c)), confirmed: model.isConfirmed(c), serious: (Number(c.ranked?.severity) || window.MenaStorylines?.severity(c) || 0) >= 4, kept: !!c.kept,
        at: Math.max(...(c.matchItems || c.items).map(x => Date.parse(x.t) || 0)) }));
      const place = state.theatre === "all" ? "" : env.theatreName(state.theatre), narrowed = !!(facetCount(state) || state.q.trim() || state.triage === "unread");
      const title = saved ? A.saved(rows) : live ? A.wire(rows, { now: Date.now(), clock: at => clock.format(at) + " Dubai", place, narrowed }) : A.news(rows, { place, narrowed });
      const sub = !title ? "" : saved ? "Kept in this browser only." : live ? "Every story, newest update first. Stories ranks them instead." :
        model.signalOn ? "" : state.triage === "unread" ? "Stories you have not opened yet." : "Every story that matches, most serious first.";
      if ($("newsTitle").textContent !== (title || "News")) $("newsTitle").textContent = title || "News";
      if ($("newsSub").textContent !== sub) $("newsSub").textContent = sub;
    }
    /* Stories mode: "Earlier than your last visit" divides new stories from old ones inside a block that holds both.
       pairs: [[story, html]...]. The Wire builds the same divider itself because it is one flat list. */
    function withDivider(pairs) {
      let sawNew = false, divided = false;
      return pairs.map(([c, html]) => {
        const fresh = env.isNewStory(c);
        if (fresh) sawNew = true;
        else if (sawNew && !divided && pairs.some(([x]) => env.isNewStory(x))) { divided = true; return DIVIDER + html; }
        return html;
      }).join("");
    }
    const keptNote = c => `<p class="sc-kept">Copy ${c.kept.at ? `saved ${esc(env.day(c.kept.at))}` : "kept in this browser"}. It no longer updates.</p>`;
    const DIVIDER = `<li class="sc-divider" role="separator"><span>Earlier than your last visit</span></li>`;
    const unreadNote = events => { const n = events.filter(c => !env.isRead(c.lead)).length; return n ? `${n} unread` : ""; };

    /* The list is a feed of articles: position and size are announced, the selection is aria-current, and headings and
       dividers are presentational so a screen reader walks story to story. total is unknown while more stories can load. */
    function semantics(more) {
      const cards = cardList();
      feed.setAttribute("role", "feed");
      feed.setAttribute("aria-busy", "false");
      /* A feed owns only articles: storyline headings, "show more" rows and notes are articles named by their own text; the divider is
         visual only and its words travel as hidden text on the card that follows it (axe: aria-required-children). */
      for (const li of feed.children) {
        if (li.classList.contains("sc")) continue;
        if (li.classList.contains("sc-divider")) {
          li.setAttribute("aria-hidden", "true");
          li.removeAttribute("role");
          const next = li.nextElementSibling, h = next && next.querySelector(".sc-h");
          if (h && !h.querySelector(":scope > .sc-divsr")) h.insertAdjacentHTML("afterbegin", '<span class="sr sc-divsr">Earlier than your last visit. </span>');
          continue;
        }
        li.setAttribute("role", "article");
        const name = li.querySelector("h3") || li;
        if (!li.hasAttribute("aria-label")) li.setAttribute("aria-label", (name.textContent || "").replace(/\s+/g, " ").trim().slice(0, 120));
      }
      cards.forEach((c, i) => {
        c.setAttribute("role", "article");
        c.setAttribute("aria-posinset", String(i + 1));
        c.setAttribute("aria-setsize", more ? "-1" : String(cards.length));
        const h = c.querySelector(".sc-title");
        if (h) { h.id = h.id || "sct-" + i; c.setAttribute("aria-labelledby", h.id); }
        if (c.dataset.newsKey === selKey) c.setAttribute("aria-current", "true");
        else c.removeAttribute("aria-current");
        syncReadText(c);
      });
      const sel = cards.find(c => c.dataset.newsKey === selKey);
      if (!sel) selKey = null;
    }
    /* Read state is also text, not only a dimmed row. */
    function syncReadText(li) {
      const h = li.querySelector(".sc-h");
      if (!h) return;
      const has = h.querySelector(":scope > .sc-readsr");
      if (li.classList.contains("read") && !has) h.insertAdjacentHTML("afterbegin", '<span class="sr sc-readsr">Read. </span>');
      else if (!li.classList.contains("read") && has) has.remove();
    }
    /* Counts that follow read state: the storyline headings, the navigation badge, Mark visible read. */
    let badgeMemo = null;
    let undrawn = false; // a repaint was asked for while the page was hidden
    function refreshUnread(grouped) {
      if (!lastModel) return;
      regionMenu(lastModel.theatreRows, lastModel.eventTheatre, grouped);
      if (lastModel.groups) for (const g of lastModel.groups) {
        const el = feed.querySelector(`[data-sl-unread="${CSS.escape(g.storyline.id)}"]`);
        const remaining = lastModel.leadRows ? g.events.filter(event => !lastModel.leadRows.includes(event) && !lastModel.nextRows?.includes(event)) : g.events;
        if (el) el.textContent = unreadNote(remaining);
      }
      const lead = feed.querySelector('[data-sl-unread="lead"]');
      if (lead && lastModel.leadRows) lead.textContent = unreadNote(lastModel.leadRows);
      updateBadge();
      const markBtn = $("nMarkRead");
      if (markBtn) {
        const n = unreadVisible().length;
        markBtn.disabled = !n;
        markBtn.setAttribute("aria-label", n ? `Mark visible read: ${n} unread ${n === 1 ? "story" : "stories"}` : "Mark visible read: no unread stories in view");
      }
    }
    /* Unread Signal stories: the number on the News tab. Cached per wire and read-set so a repaint does not recluster. */
    function updateBadge() {
      const news = env.getNews();
      if (!news.length || !env.setBadge) return;
      const memo = `${news.length}|${env.readVersion ? env.readVersion() : 0}`, groups = env.feedVersion ? env.feedVersion() : null;
      if (badgeMemo && badgeMemo.key === memo && badgeMemo.news === news && badgeMemo.groups === groups) { env.setBadge(badgeMemo.n); return; }
      const m = NS.buildStories({ news, state: NS.defaultState(), live: false, cap: 1e9, narrow: false, deps: deps() });
      const n = m.cl.filter(c => !env.isRead(c.lead)).length;
      badgeMemo = { key: memo, news, groups, n };
      env.setBadge(n);
    }

    /* Read and saved change one row, not the list: patch the class, the new dot and the star. When the active
       triage would now drop the row (Unread, Saved) the list is repainted instead. */
    function patchRow(x) {
      if (!x || !onNews()) return;
      if ((state.triage === "unread" && env.isRead(x)) || (state.triage === "saved" && !env.isSaved(x))) { render(); return; }
      const key = env.itemKey(x), saved = env.isSaved(x), read = env.isRead(x);
      for (const li of feed.querySelectorAll("li[data-news-key]")) {
        if (li.dataset.newsKey !== key) continue;
        li.classList.toggle("read", read);
        if (read) li.querySelector(".sc-newdot, .sc-new")?.remove();
        syncReadText(li);
        const star = li.querySelector("[data-save]");
        if (star) {
          star.textContent = saved ? "\u2605" : "\u2606";
          star.title = saved ? "Remove from saved" : "Save story";
          star.setAttribute("aria-label", star.title);
          star.setAttribute("aria-pressed", String(saved));
        }
      }
      refreshUnread();
    }

    /* ---------- routing ---------- */
    /* Called by route() when the News view is shown, and on back and forward: the URL is the state. */
    function enter({ position = null, staying = false } = {}) {
      const parsed = NS.parseNewsRoute(location.hash);
      if (!parsed) return;
      // Opening or closing the story reader changes the address, not the list: leave the list (and its scroll) alone.
      const sameList = staying && parsed.mode === routeMode && NS.same(parsed.state, state) && feed.children.length > 0;
      state = parsed.state;
      routeMode = parsed.mode;
      if (sameList) return;
      if (parsed.mode) headline = parsed.mode === "wire";
      if (env.getNews().length || undrawn) render({ reset: !position }); else syncFilters();
    }
    function selectMode(live) {
      const wasSaved = state.triage === "saved";
      if (live === headline && routeMode === (live ? "wire" : "stories") && !wasSaved) return;
      // Pin the mode we are leaving into the current entry so Back returns to it, then add the new one.
      if (routeMode === null) { routeMode = headline ? "wire" : "stories"; syncUrl(false); }
      headline = live;
      store.set("menaHeadlineMode", headline);
      routeMode = live ? "wire" : "stories";
      if (wasSaved) state.triage = "signal";
      syncUrl(true);
      render({ reset: true });
    }

    /* ---------- events ---------- */
    $("newsBriefingMode").addEventListener("click", () => selectMode(false));
    $("newsHeadlineMode").addEventListener("click", () => selectMode(true));
    document.querySelectorAll("[data-news-return]").forEach(link => link.addEventListener("click", e => {
      // The link itself navigates to #wires; only the preferred mode is set here.
      if (!e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) { headline = link.dataset.newsReturn === "live"; store.set("menaHeadlineMode", headline); }
    }));
    wireRegions.addEventListener("click", e => {
      // A mark opens its story. Keyboard and touch readers have the same stories in the list beside it.
      const dot = e.pointerType !== "touch" && e.detail && e.target.closest("[data-dot]");
      const story = dot && lastModel?.theatreRows.find(c => env.itemKey(c.lead) === dot.dataset.dot), href = story && env.relatedModel(story).href;
      if (href) { location.hash = href; return; }
      const b = e.target.closest("[data-region]");
      if (!b) return;
      apply({ theatre: b.dataset.region });
      const current = wireRegions.querySelector('[aria-pressed="true"]');
      current?.focus({ preventScroll: true });
      current?.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (feed.getBoundingClientRect().top < 50) feed.scrollIntoView({ block: "start" });
    });
    feed.addEventListener("click", e => {
      const original = e.target.closest("[data-open-originals]");
      if (original) return coverage.openOriginals(original);
      const historyButton = e.target.closest("[data-archive-query]");
      if (historyButton) {
        if (env.askWorker() && !env.getFeed()?.curatedOnly) env.searchHistory(historyButton.dataset.archiveQuery);
        return;
      }
      const act = e.target.closest("[data-empty-act]");
      if (!act) return;
      if (act.dataset.emptyAct === "triage-all") apply({ triage: "all" });
      else if (act.dataset.emptyAct === "saved-forget") { env.forgetLost(); render(); }
      else if (act.dataset.emptyAct === "saved") apply({ ...NS.defaultState(), triage: "saved" });
      else apply({ ...NS.defaultState(), triage: state.triage === "saved" ? "signal" : state.triage === "unread" ? "unread" : "signal" });
    });
    $("nTriage").addEventListener("click", e => {
      const tr = e.target.closest("[data-triage]");
      if (tr) apply({ triage: tr.dataset.triage });
    });
    $("newsActive").addEventListener("click", e => {
      const b = e.target.closest("[data-clear]");
      if (!b) return;
      if (b.dataset.clear === "all") apply({ ...NS.defaultState(), triage: state.triage === "saved" ? "signal" : state.triage, q: state.q });
      else apply(clearPatch(b.dataset.clear));
    });
    $("newsArchive").addEventListener("click", () => env.searchHistory(state.q.trim()));
    $("summarizePanel").addEventListener("click", () => { $("nMore").open = false; });   // the answer opens above the list
    $("nq").addEventListener("input", e => apply({ q: e.target.value }, { push: false }));
    $("nfilBody").addEventListener("change", e => {
      const id = e.target.id;
      if (id === "nHours") apply({hours: Number(e.target.value) || 0, start: 0});
      else if (id === "nGulf") apply({ exp: e.target.checked ? "gulf" : "all" });
      else if (id === "nEnergy") apply({ lens: e.target.checked ? "energy" : "" });
      else if (id === "ntag") apply({ tag: e.target.value });
      else if (id === "nlab") apply({ label: e.target.value });
      else if (id === "nctry") apply({ country: e.target.value });
      else if (id === "nevid") apply({ confirmedOnly: e.target.value === "confirmed", multi: e.target.value === "multi", primaryOnly: e.target.value === "primary" });
      else if (id === "nHideAgg") apply({ hideAgg: e.target.checked });
    });
    $("nfilToggle").addEventListener("click", e => {
      const body = $("nfilBody"), open = !body.classList.contains("open");
      body.classList.toggle("open", open);
      e.currentTarget.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("click", e => {
      const sl = e.target.closest("[data-sl-more]");
      if (sl) { slOpen.add(sl.dataset.slMore); render(); return; }
      if (e.target.closest("#newsMore")) { cap += pageSize(); render(); }
    });
    document.addEventListener("click", e => {
      const sv = e.target.closest("[data-save]");
      if (!sv) return;
      e.stopPropagation();
      const news = env.getNews(), url = sv.dataset.wireUrl;
      const x = url ? news.find(item => item.url === url) || env.savedCopy(url)?.lead : news[+sv.dataset.save];
      if (!x) return;
      const show = () => {
        const on = env.isSaved(x);
        for (const b of document.querySelectorAll(".story-reader [data-save]")) if (b.dataset.wireUrl === url) { b.textContent = on ? "Saved" : "Save"; b.setAttribute("aria-pressed", String(on)); }
        if (state.triage === "saved" && onNews()) render(); else patchRow(x);
      };
      const { on, undo, stored } = env.toggleSaved(x);
      show();
      if (on) env.toast(stored ? "Saved story" : "Saved, but this browser has no room for a copy. The story will go when it leaves the wire.");
      // Off the wire, the copy is the only one there is.
      else env.toastUndo("Removed from saved.", () => { undo(); show(); });
    });

    /* ---------- keyboard ---------- */
    const cardList = () => [...feed.querySelectorAll(":scope > .sc")];
    const reportOf = card => { const key = card && card.dataset.newsKey; return key ? env.getNews().find(x => env.itemKey(x) === key) || env.savedCopy(key)?.lead : null; };
    const selected = () => cardList().find(c => c.dataset.newsKey === selKey) || null;
    function select(card, { focus = true } = {}) {
      for (const c of feed.querySelectorAll(":scope > .sc[aria-current]")) c.removeAttribute("aria-current");
      selKey = card ? card.dataset.newsKey : null;
      if (!card) return;
      card.setAttribute("aria-current", "true");
      if (focus) {
        card.scrollIntoView({ block: "nearest" });
        (card.querySelector(".sc-title") || card).focus({ preventScroll: true });
      }
    }
    function moveFocus(dir) {
      const cards = cardList();
      if (!cards.length) return;
      const at = cards.findIndex(c => c.dataset.newsKey === selKey);
      select(cards[at < 0 ? 0 : Math.max(0, Math.min(cards.length - 1, at + dir))]);
    }
    const unreadVisible = () => cardList().filter(c => !c.classList.contains("read")).map(reportOf).filter(Boolean);

    /* Mark stories read or unread in one write, then patch the rows. Undo restores the previous state. */
    function setRead(reports, read) {
      if (!reports.length) return;
      (read ? env.markRead : env.markUnread)(reports);
      if (state.triage === "unread" || state.triage === "saved") { render(); return; }
      for (const x of reports) patchRow(x);
    }
    function markVisibleRead() {
      const rows = unreadVisible();
      if (!rows.length) { env.toast("Nothing unread in view"); return; }
      setRead(rows, true);
      env.toastUndo(`Marked ${rows.length} ${rows.length === 1 ? "story" : "stories"} read.`, () => { setRead(rows, false); });
    }
    function markAboveRead() {
      const cards = cardList(), at = cards.findIndex(c => c.dataset.newsKey === selKey);
      if (at < 0) { env.toast("Select a story first (j or k)"); return; }
      const rows = cards.slice(0, at).filter(c => !c.classList.contains("read")).map(reportOf).filter(Boolean);
      if (!rows.length) { env.toast("Nothing unread above"); return; }
      setRead(rows, true);
      env.toastUndo(`Marked ${rows.length} ${rows.length === 1 ? "story" : "stories"} above read.`, () => { setRead(rows, false); });
    }
    /* Mark the selected story read and move to the next one (the Unread list drops the row, so the same position is the next story). */
    function readAndAdvance() {
      const cards = cardList(), at = cards.findIndex(c => c.dataset.newsKey === selKey);
      if (at < 0) { moveFocus(1); return; }
      const x = reportOf(cards[at]);
      if (x && !env.isRead(x)) setRead([x], true);
      const next = cardList();
      const keyNow = next[at] && next[at].dataset.newsKey;
      const target = keyNow === selKey ? next[at + 1] : next[at];
      if (target) select(target); else select(next[Math.min(at, next.length - 1)]);
    }
    function toggleRead() {
      const card = selected(), x = reportOf(card);
      if (!x) return;
      const was = env.isRead(x);
      setRead([x], !was);
      env.toast(was ? "Marked unread" : "Marked read");
      const again = cardList().find(c => c.dataset.newsKey === selKey);
      if (again) select(again);
    }
    const press = (selector, card = selected()) => { const el = card && card.querySelector(selector); if (el) { el.click(); return true; } return false; };
    /* f follows (or unfollows) the selected story's theatre, the same rule as the reader's Follow button. */
    function followSelected() {
      const card = selected(), WLS = window.MenaWatchlist;
      if (!card) { env.toast("Select a story first (j or k)"); return; }
      if (!WLS) { env.toast("Watchlist is not available"); return; }
      const key = card.dataset.newsKey;
      const story = lastModel && lastModel.cl.find(c => env.itemKey(c.lead) === key);
      const report = reportOf(card);
      const theatre = (story && env.eventTheatre ? env.eventTheatre(story) : null) || report?.theatre;
      if (!theatre || !TM[theatre]) { env.toast("This story has no theatre to follow"); return; }
      const on = WLS.toggle("theatres", theatre);
      WLS.syncFollow?.();
      const label = WLS.label ? WLS.label("theatres", theatre) : TM[theatre][1];
      document.dispatchEvent(new CustomEvent("mena:follow-toggled", { detail: { group: "theatres", value: theatre, on, label } }));
      env.toast(on ? `Following ${label}` : `Stopped following ${label}`);
    }
    /* g then t moves focus to the theatre rail; g then s opens Saved. g then c stays the global change-log shortcut. */
    let chordG = 0;
    function goChord(k) {
      if (k === "t") {
        const b = wireRegions.querySelector('[aria-pressed="true"]') || wireRegions.querySelector("button");
        if (b) b.focus(); else env.toast("No theatres to browse yet");
        return true;
      }
      if (k === "s") { apply({ triage: "saved" }); return true; }
      return false;
    }

    function onKey(e) {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || !onNews()) return;
      const t = e.target, tag = (t.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select" || t.isContentEditable) return;
      if (env.modalOpen && env.modalOpen()) return;
      if (document.documentElement.classList.contains("reader-sheet") && document.querySelector("#storyReader:not([hidden])")) return;
      if (e.key === "/") { e.preventDefault(); if (!$("nq").getClientRects().length) $("nfilToggle").click(); $("nq").focus(); $("nq").select(); return; }
      if (!env.singleKeys()) return;
      const k = e.key.length === 1 && /[a-z]/i.test(e.key) ? (e.shiftKey ? e.key.toUpperCase() : e.key.toLowerCase()) : e.key;
      const onButton = tag === "button" || tag === "summary" || tag === "a";
      const chord = chordG && Date.now() - chordG < 1200;
      chordG = k === "g" ? Date.now() : 0;
      if (chord && goChord(k)) { e.preventDefault(); return; }
      switch (k) {
        case "j": e.preventDefault(); moveFocus(1); return;
        case "k": e.preventDefault(); moveFocus(-1); return;
        case "o": if (!press(".sc-title")) return; e.preventDefault(); return;
        case "Enter": // a focused link or button keeps its own Enter; elsewhere Enter opens the selected story
          if (onButton || !selected()) return;
          e.preventDefault(); press(".sc-title"); return;
        case "s": if (!selected()) return; e.preventDefault(); press("[data-save]"); return;
        case "f": e.preventDefault(); followSelected(); return;
        case "m": case "x": e.preventDefault(); readAndAdvance(); return; // in News m marks read; the Map tab is a click or Shift+M on a story away
        case "u": if (env.reviewUndoActive && env.reviewUndoActive()) return; if (!selected()) return; e.preventDefault(); toggleRead(); return;
        case "v": if (!selected()) return; e.preventDefault(); press(".publisher-link"); return;
        case "M": if (!selected()) return; e.preventDefault(); press(".sc-map"); return;
        case "A": e.preventDefault(); markVisibleRead(); return;
        case "B": e.preventDefault(); markAboveRead(); return;
        default:
      }
    }
    document.addEventListener("keydown", onKey);
    // Tabbing or clicking into a story selects it, so j, k, s and m continue from where you are.
    feed.addEventListener("focusin", e => { const c = e.target.closest && e.target.closest(".sc"); if (c && c.parentElement === feed && c.dataset.newsKey !== selKey) select(c, { focus: false }); });
    $("nMarkRead")?.addEventListener("click", markVisibleRead);
    /* The "more" menu holds the two secondary actions (mark visible read, saved searches): Esc, an outside click or choosing an action closes it. */
    const more = $("nMore");
    if (more) {
      more.addEventListener("keydown", e => { if (e.key === "Escape" && more.open) { e.preventDefault(); e.stopPropagation(); more.open = false; more.querySelector("summary").focus(); } });
      document.addEventListener("click", e => { if (more.open && !e.composedPath().includes(more)) more.open = false; });
      more.addEventListener("click", e => { if (e.target.closest("#nMarkRead, .news-search-open")) more.open = false; });
    }

    /* ---------- saved searches ---------- */
    const SS = () => window.MenaSavedSearches, WL = () => window.MenaWatchlist;
    const searchBox = $("nSearches");
    let autoName = "";
    const suggestion = () => SS().suggestName(state, { theatre: id => TM[id]?.[1] || id, country: env.countryName, topic: topicLabel });
    function renderSearches() {
      if (!searchBox || !WL()) return;
      const list = WL().searches();
      $("nSearchCount").textContent = list.length ? ` (${list.length})` : "";
      const here = SS().queryOf(NS, state);
      $("nSearchList").innerHTML = list.length ? list.map(row => `<li><a class="news-search-open" href="${esc(SS().hrefOf(row))}"${row.query === here ? ' aria-current="page"' : ""}>${esc(row.name)}</a>`
        + `<button type="button" class="news-search-alert" data-search-alert="${esc(row.name)}" aria-pressed="${row.alert}" title="${row.alert ? "Alert on: matching stories show as Watchlist hits. Select to turn off." : "Alert off. Select to flag matching stories as Watchlist hits."}">${row.alert ? "Alert on" : "Alert off"}</button>`
        + `<button type="button" class="news-search-del" data-search-del="${esc(row.name)}" aria-label="${esc("Remove saved search " + row.name)}">\u00d7</button></li>`).join("")
        : '<li class="mute">No saved searches yet. Set filters, name them and save.</li>';
    }
    function openSearches() {
      const input = $("nSearchName");
      if (!input.value || input.value === autoName) { autoName = suggestion(); input.value = autoName; }
      $("nSearchMsg").textContent = "";
      renderSearches();
    }
    if (searchBox) {
      searchBox.addEventListener("toggle", () => { if (searchBox.open) openSearches(); });
      searchBox.addEventListener("keydown", e => { if (e.key === "Escape" && searchBox.open) { e.preventDefault(); e.stopPropagation(); searchBox.open = false; searchBox.querySelector("summary").focus(); } });
      document.addEventListener("click", e => { if (searchBox.open && !e.composedPath().includes(searchBox)) searchBox.open = false; });
      $("nSearchForm").addEventListener("submit", e => {
        e.preventDefault();
        const msg = $("nSearchMsg"), query = SS().queryOf(NS, state);
        if (!query) { msg.textContent = "Set a filter first: a theatre, topic, country, source type or search words."; return; }
        const r = WL().saveSearch($("nSearchName").value, query, $("nSearchAlert").checked);
        if (!r.ok) { msg.textContent = r.reason; return; }
        msg.textContent = `Saved "${r.name}"${$("nSearchAlert").checked ? ", with an alert" : ""}.`;
        autoName = ""; $("nSearchName").value = ""; $("nSearchAlert").checked = false;
        renderSearches();
      });
      searchBox.addEventListener("click", e => {
        const al = e.target.closest("[data-search-alert]");
        if (al) { WL().setSearchAlert(al.dataset.searchAlert, al.getAttribute("aria-pressed") !== "true"); $("nSearchList").querySelector(`[data-search-alert="${CSS.escape(al.dataset.searchAlert)}"]`)?.focus(); return; }
        const del = e.target.closest("[data-search-del]");
        if (del) { WL().removeSearch(del.dataset.searchDel); $("nSearchMsg").textContent = `Removed "${del.dataset.searchDel}".`; return; }
        if (e.target.closest(".news-search-open")) searchBox.open = false;
      });
      document.addEventListener("mena:watchlist", renderSearches);
    }

    /* Filters set from outside (the command bar). Returns the route to open. */
    function setFilters(patch) {
      state = { ...NS.defaultState(), ...patch };
      routeMode = null;
      render({ reset: true });
      return hash();
    }

    /* The address that opens a story over the current list, keeping the filters so Back and Esc return to the same list. */
    const storyHref = key => NS.serialiseNewsRoute(state, { mode: routeMode, story: key });
    return { render, enter, patchRow, storyHref, moveFocus, setFilters, hash, state: () => ({ ...state }), mode: () => headline ? "wire" : "stories" };
  }

  window.MenaNewsView = { create };
})();
