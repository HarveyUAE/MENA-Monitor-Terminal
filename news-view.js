/* News view: the DOM side of the News tab (command bar, theatre rail, story list, URL sync). The rules live in news-state.js
   and the card markup in story-card.js. index.html creates one instance with MenaNewsView.create(env), passing the page
   helpers it owns (data accessors, read and saved sets, the story card builder). Nothing here reads page globals, so the
   module can load before the page script. Interactions patch one row or repaint only the News list; only data changes
   also repaint the Today panels (index.html). */
(function () {
  "use strict";
  const NS = window.MenaNewsState;
  const SL_SHOWN = 6;
  const RAIL_SHOWN = 4;
  const narrowQuery = () => window.matchMedia && window.matchMedia("(max-width:760px)").matches;
  const pageSize = () => (narrowQuery() ? 30 : NS.PAGE);

  function create(env) {
    const { $, esc, store, TM, topicLabel, terminalFlow } = env;
    let state = NS.defaultState();
    let headline = Boolean(store.get("menaHeadlineMode", false));
    let routeMode = null; // the explicit mode in the current URL, if any
    let cap = pageSize();
    let kbdIdx = -1;
    let railOpen = false;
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
      ["tag", s => s.tag !== "All", s => topicLabel(s.tag), { tag: "All" }],
      ["country", s => s.country !== "all", s => env.countryName(s.country), { country: "all" }],
      ["label", s => s.label !== "all", s => s.label + " sources", { label: "all" }],
      ["multi", s => s.multi, () => "Several independent outlets", { multi: false }],
      ["primaryOnly", s => s.primaryOnly, () => "Has a primary record", { primaryOnly: false }],
      ["hideAgg", s => s.hideAgg, () => "Aggregators hidden", { hideAgg: false }],
    ];
    /* Facet filters only: triage and search are visible in the bar, theatre in the rail. */
    const facetCount = s => FACETS.filter(f => f[1](s)).length;
    function syncFilters() {
      initFilters();
      // Signal ranks stories, so it applies to Stories only; the Wire lists everything, newest update first.
      const shown = headline && state.triage === "signal" ? "all" : state.triage;
      $("nTriage").querySelectorAll("[data-triage]").forEach(b => {
        b.setAttribute("aria-pressed", String(b.dataset.triage === shown));
        if (b.dataset.triage === "signal") { b.disabled = headline; b.title = headline ? "Signal applies to Stories. The Wire lists every story." : "Severity 3 and up, plus severity 2 carried by two or more outlets"; }
      });
      if ($("nctry").value !== state.country) $("nctry").value = state.country;
      $("ntag").value = state.tag;
      $("nlab").value = state.label;
      $("nevid").value = state.multi ? "multi" : state.primaryOnly ? "primary" : "any";
      $("nHideAgg").checked = state.hideAgg;
      if ($("nq").value !== state.q) $("nq").value = state.q;
      const n = facetCount(state);
      $("nfilToggle").textContent = n ? `Filters (${n})` : "Filters";
      $("newsSaved").toggleAttribute("aria-current", state.triage === "saved");
      if (state.triage === "saved") $("newsSaved").setAttribute("aria-current", "page");
      renderActive();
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
    function regionMenu(reports) {
      const counts = NS.theatreCounts(reports, state.theatre);
      const daily = NS.dailyByTheatre(env.getNews(), Date.now());
      const rows = counts.map(([key, n], i) => {
        const name = key === "all" ? "All MENA" : TM[key]?.[1] || "Other";
        const extra = i > RAIL_SHOWN && key !== state.theatre;
        const spark = key === "all" ? "" : MenaStoryCard.sparkline(daily[key], `${name}: reports per day, last 7 days`);
        return `<button type="button" class="${extra ? "rail-extra" : ""}" data-region="${esc(key)}" aria-pressed="${key === state.theatre}"><span>${esc(name)}</span>${spark}<b>${n}</b></button>`;
      });
      const hidden = counts.filter(([key], i) => i > RAIL_SHOWN && key !== state.theatre).length;
      const more = hidden ? `<button type="button" class="rail-more" data-rail-more aria-expanded="${railOpen}">${railOpen ? "Fewer theatres" : `${hidden} more theatres`}</button>` : "";
      const html = `<span>Theatres</span>${rows.join("")}${more}`;
      wireRegions.classList.toggle("open", railOpen);
      if (wireRegions.dataset.signature !== html + railOpen) {
        wireRegions.innerHTML = html;
        wireRegions.dataset.signature = html + railOpen;
      }
    }

    // Bound the request to the five visible leads. Only the choice of rows can
    // come back from the model. All visible words and links stay source-bound.
    function bindPanelDigest(events) {
      const panel = $("panelDigest"), button = $("summarizePanel"), body = $("panelReadout");
      const feedData = env.getFeed();
      const rows = events.slice(0, 5).map(({ lead: x }) => {
        const preview = env.publisherPreview(x) ? feedData.publisherPreviews[x.sourceId][2] : "";
        const update = env.reportUpdate(x) && env.approvedNews(x);
        return { title: x.title, source: x.source, url: x.url, t: x.t, version: x.sourceVersion,
          text: update?.text || preview || "", kind: update?.kind === "reviewed-claim" ? "Reviewed update" : update ? "Publisher excerpt" : preview ? "Publisher preview" : "Headline" };
      }).filter(x => env.safeUrl(x.url));
      /* The button keeps its place from the first paint; with fewer than two leads it is only disabled, so the list below never jumps. */
      if (rows.length < 2) { panel.signature = ""; panel.controller?.abort(); body.hidden = true; body.replaceChildren(); button.disabled = true; button.setAttribute("aria-expanded", "false"); return; }
      const signature = JSON.stringify(rows);
      if (panel.signature === signature) return;
      panel.signature = signature;
      panel.controller?.abort();
      body.hidden = true; body.replaceChildren(); button.disabled = false;
      button.textContent = "Top stories"; button.setAttribute("aria-expanded", "false");
      button.onclick = async () => {
        if (!body.hidden) {
          body.hidden = true; button.textContent = "Top stories"; button.setAttribute("aria-expanded", "false"); return;
        }
        const controller = panel.controller = new AbortController();
        const count = Math.min(3, rows.length);
        const fresh = () => panel.signature === signature && panel.controller === controller;
        button.disabled = true; button.textContent = "Summarising…";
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
            return `<p><a href="${esc(row.url)}" target="_blank" rel="noopener">${esc(row.title)}</a><br>${row.text ? esc(row.text) + "<br>" : ""}<small class="mute">${esc(row.source)} · ${esc(row.kind)}</small></p>`;
          }).join("");
        body.hidden = false; button.disabled = false; button.textContent = "Close summary"; button.setAttribute("aria-expanded", "true");
      };
    }

    /* ---------- render ---------- */
    function deps() {
      const feedData = env.getFeed();
      return {
        isRead: env.isRead, isSaved: env.isSaved, publisherPreview: env.publisherPreview, reportUpdate: env.reportUpdate,
        approvedNews: env.approvedNews, inCtry: env.inCtry, topicOf: env.topicOf, eventPrimaryRecords: env.eventPrimaryRecords,
        broadEvents: new Set((feedData?.events || []).filter(e => e.publisherCoverage?.label === "Multiple families").map(e => e.eventId).filter(Boolean)),
        events: env.filteredEvents, storylines: window.MenaStorylines, visibleEventUpdate: env.visibleEventUpdate,
        sameIncident: window.MenaEvents?.sameIncident,
      };
    }
    /* Repaints the News list and its controls. It never touches the Today panels: index.html does that when data changes. */
    function render({ reset = false } = {}) {
      if (reset) cap = pageSize();
      syncFilters();
      const live = headline, news = env.getNews();
      const saved = state.triage === "saved";
      $("newsBriefingMode").setAttribute("aria-pressed", String(!live && !saved));
      $("newsHeadlineMode").setAttribute("aria-pressed", String(live && !saved));
      feed.dataset.newsMode = live ? "live" : "briefings";
      const model = NS.buildStories({ news, state, live, cap, narrow: true, deps: deps() });
      regionMenu(model.pool);
      kbdIdx = -1;
      $("newsCount").textContent = model.count.text;
      $("newsCount").title = model.count.title;
      const { cl, shown, groups, leadRows } = model;
      const moreRow = shown.length < cl.length ? `<li class="more-row"><button class="btn sm" id="newsMore" type="button">Show ${Math.min(pageSize(), cl.length - shown.length)} more</button><span class="mute">${shown.length} of ${cl.length} stories shown</span></li>` : "";
      bindPanelDigest(live ? [] : groups ? leadRows : shown);
      const slBody = g => {
        const remaining = g.events.filter(event => !leadRows.includes(event));
        if (!remaining.length) return "";
        const rows = slOpen.has(g.storyline.id) ? remaining : remaining.slice(0, SL_SHOWN), rest = remaining.length - rows.length;
        return `<li class="sl-head" data-storyline="${esc(g.storyline.id)}"><h3>${esc(g.storyline.name)}</h3><span class="mute">${remaining.length}</span></li>`
          + rows.map(c => env.card(c, "row")).join("") + (rest > 0 ? `<li class="sl-more"><button type="button" class="btn sm" data-sl-more="${esc(g.storyline.id)}">Show ${rest} more in ${esc(g.storyline.name)}</button></li>` : "");
      };
      const lead = leadRows.length ? `<li class="sl-head"><h3>Top developments</h3></li>${leadRows.map(c => env.card(c, "lead")).join("")}` : "";
      const publicRow = model.withPublicRow ? '<li id="newsPublic" hidden></li>' : "";
      let body;
      if (groups) body = lead + groups.map(slBody).join("") + publicRow;
      else if (live) {
        // Wire: one row per story, newest update first. The divider marks what arrived since the last visit.
        let sawNew = false, divided = false;
        body = shown.map(c => {
          const fresh = env.isNewStory(c);
          let pre = "";
          if (fresh) sawNew = true;
          else if (sawNew && !divided) { divided = true; pre = `<li class="sc-divider" role="separator"><span>Earlier than your last visit</span></li>`; }
          return pre + env.card(c, "wire");
        }).join("") + moreRow;
      } else body = shown.map(c => env.card(c, "row")).join("") + moreRow;
      const opened = reset ? new Set() : new Set([...feed.querySelectorAll("details[open]")].map(d => d.closest("li")?.dataset.newsKey));
      terminalFlow.updateList(feed, cl.length ? body : `<li class="empty">${model.empty}</li>`, { reset });
      if (publicRow) document.dispatchEvent(new Event("mena:news-public"));
      for (const d of feed.querySelectorAll("details")) d.open = opened.has(d.closest("li")?.dataset.newsKey);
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
        if (read) li.querySelector(".sc-newdot")?.remove();
        const star = li.querySelector("[data-save]");
        if (star) {
          star.textContent = saved ? "\u2605" : "\u2606";
          star.title = saved ? "Remove from saved" : "Save story";
          star.setAttribute("aria-label", star.title);
          star.setAttribute("aria-pressed", String(saved));
        }
      }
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
      if (env.getNews().length) render({ reset: !position }); else syncFilters();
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
      if (e.target.closest("[data-rail-more]")) {
        railOpen = !railOpen;
        render();
        wireRegions.querySelector("[data-rail-more]")?.focus({ preventScroll: true });
        return;
      }
      const b = e.target.closest("[data-region]");
      if (!b) return;
      apply({ theatre: b.dataset.region });
      const current = wireRegions.querySelector('[aria-pressed="true"]');
      current?.focus({ preventScroll: true });
      current?.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (feed.getBoundingClientRect().top < 50) feed.scrollIntoView({ block: "start" });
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
    $("nq").addEventListener("input", e => apply({ q: e.target.value }, { push: false }));
    $("nfilBody").addEventListener("change", e => {
      const id = e.target.id;
      if (id === "ntag") apply({ tag: e.target.value });
      else if (id === "nlab") apply({ label: e.target.value });
      else if (id === "nctry") apply({ country: e.target.value });
      else if (id === "nevid") apply({ multi: e.target.value === "multi", primaryOnly: e.target.value === "primary" });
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
      const news = env.getNews();
      const x = sv.dataset.wireUrl ? news.find(item => item.url === sv.dataset.wireUrl) : news[+sv.dataset.save];
      if (!x) return;
      const on = env.toggleSaved(x);
      if (sv.closest(".story-reader")) { sv.textContent = on ? "Saved" : "Save"; sv.setAttribute("aria-pressed", String(on)); }
      env.toast(on ? "Saved story" : "Removed from saved");
      patchRow(x);
    });

    /* ---------- keyboard ---------- */
    function moveFocus(dir) {
      const items = [...document.querySelectorAll("#feed>.sc")];
      if (!items.length) return;
      items.forEach(el => el.classList.remove("kbd-focus"));
      kbdIdx = Math.max(0, Math.min(items.length - 1, kbdIdx < 0 ? 0 : kbdIdx + dir));
      const el = items[kbdIdx];
      el.classList.add("kbd-focus");
      el.scrollIntoView({ block: "nearest" });
      el.querySelector(".sc-title")?.focus({ preventScroll: true });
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
