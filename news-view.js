/* News view: the DOM side of the News tab (controls, rail, list, URL sync). The rules live in news-state.js.
   index.html creates one instance with MenaNewsView.create(env), passing the page helpers it owns (data accessors,
   read and saved sets, card templates). Nothing here reads page globals, so the module can load before the page script.
   Interactions patch rows or repaint only the News list; only data changes also repaint the Today panels (index.html). */
(function () {
  "use strict";
  const NS = window.MenaNewsState;
  const SL_SHOWN = 6;

  function create(env) {
    const { $, esc, store, TM, T, topicLabel, terminalFlow } = env;
    let state = NS.defaultState();
    let headline = Boolean(store.get("menaHeadlineMode", false));
    let routeMode = null; // the explicit mode in the current URL, if any
    let cap = NS.PAGE;
    let kbdIdx = -1;
    const slOpen = new Set();
    const wireOrder = $("wireOrder"), wireRegions = $("wireRegions"), feed = $("feed");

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

    /* ---------- controls ---------- */
    function initFilters() {
      const box = $("nfil");
      if (!box || box.dataset.ready === "1") return;
      box.dataset.ready = "1";
      box.innerHTML = `<div style="display:flex;gap:5px;flex-wrap:wrap;width:100%;align-items:center">${[["signal", "Signal"], ["all", "Everything"], ["tier1", "Top sources"], ["unread", "Unread"], ["saved", "Saved"]].map(([k, l]) => `<button class="btn sm" data-triage="${k}" title="${k === "signal" ? "Severity 2 and up, grouped by storyline, duplicates folded" : ""}" aria-pressed="${state.triage === k}">${l}</button>`).join("")}<button class="btn sm" id="nHideAgg" aria-pressed="${state.hideAgg}" title="Hide Google News relays">Hide aggregators</button><button type="button" class="btn sm" id="nPrimaryOnly" aria-pressed="${state.primaryOnly}">Primary records</button><input id="nq" type="search" placeholder="Filter wire headlines…" aria-label="Filter wire headlines" value="${esc(state.q)}"><button class="btn sm" id="nReset" hidden>Reset</button><a class="btn sm" id="nSavedBriefings" href="#following/saved" hidden>Saved briefings</a></div><div style="display:flex;gap:5px;flex-wrap:wrap;width:100%;align-items:center">${NS.TAGS.map(t => `<button class="btn sm" data-tag="${t}" aria-pressed="${t === state.tag}">${t === "All" ? "All topics" : esc(topicLabel(t))}</button>`).join("")}<select class="btn sm" id="nctry" aria-label="Country">${env.ctryOpts(state.country)}</select><select class="btn sm" id="nlab" aria-label="Source type"><option value="all">All source types</option>${NS.SOURCE_TYPES.map(l => `<option value="${l}">${l}</option>`).join("")}</select><select class="btn sm" id="nth" aria-label="Filter by theatre"><option value="all">All theatres</option>${T.map(t => `<option value="${t[0]}">${t[1]}</option>`).join("")}</select></div>`;
    }
    function syncFilters() {
      initFilters();
      const box = $("nfil");
      if (!box) return;
      box.querySelectorAll("[data-triage]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.triage === state.triage)));
      box.querySelectorAll("[data-tag]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.tag === state.tag)));
      $("nPrimaryOnly").setAttribute("aria-pressed", String(state.primaryOnly));
      $("nSavedBriefings").hidden = state.triage !== "saved";
      const ha = $("nHideAgg");
      if (ha) ha.setAttribute("aria-pressed", String(state.hideAgg));
      if ($("nctry")) $("nctry").value = state.country;
      if ($("nlab")) $("nlab").value = state.label;
      if ($("nth")) $("nth").value = state.theatre;
      if ($("nq") && $("nq").value !== state.q) $("nq").value = state.q;
      $("breadthFilter").setAttribute("aria-pressed", String(state.multi));
      const activeN = NS.activeCount(state);
      if ($("nReset")) $("nReset").hidden = !activeN;
      const toggle = $("nfilToggle");
      if (toggle) toggle.textContent = activeN ? `Filters (${activeN})` : "Filters";
    }
    function syncSummaries() {
      const required = ["previews", "updates"].includes(wireOrder.value);
      const button = $("showSummaries");
      const visible = required || store.get("menaSummaries", env.density() !== "compact");
      button.hidden = required || wireOrder.hidden;
      button.setAttribute("aria-pressed", String(visible));
      feed.classList.toggle("scan", !visible && !wireOrder.hidden);
    }
    wireOrder.value = ["updates", "previews", "latest"].includes(store.get("menaWireOrder", "priority")) ? store.get("menaWireOrder") : "priority";

    /* ---------- rail, activity chips, AI panel ---------- */
    function regionMenu(reports) {
      const topic = state.theatre === "redsea" || state.theatre === "hormuz" ? state.theatre : state.tag === "Sanctions" ? "sanctions" : "";
      $("newsTimeline").href = topic ? "#situation/" + topic + "/7d" : "#situation";
      $("newsTimeline").textContent = ({ redsea: "Red Sea", hormuz: "Hormuz", sanctions: "Sanctions", "": "Situation" })[topic] + " timeline →";
      const html = "<span>Reports by theatre</span>" + NS.theatreCounts(reports, state.theatre).map(([key, n]) => {
        const name = key === "all" ? "All MENA" : TM[key]?.[1] || "Other";
        return `<button type="button" data-region="${esc(key)}" aria-pressed="${key === state.theatre}">${esc(name)} <b>${n}</b></button>`;
      }).join("");
      if (wireRegions.dataset.signature !== html) {
        wireRegions.innerHTML = html;
        wireRegions.dataset.signature = html;
      }
    }
    function activity() {
      const rows = NS.activityByTheatre(env.getNews(), Date.now());
      $("vel").innerHTML = rows.length
        ? `<span class="vel-label">7-day activity</span>${rows.slice(0, 6).map(([id, c]) => `<button type="button" class="btn sm vchip" data-velth="${esc(id)}" aria-pressed="${state.theatre === id}" title="Filter wire to ${esc(TM[id]?.[1] || id)}">${esc(TM[id]?.[1] || id)} <b>${c}</b></button>`).join("")}`
        : `<span class="vel-label">No items in the last 7 days</span>`;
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
      if (reset) cap = NS.PAGE;
      syncFilters();
      const live = headline, news = env.getNews();
      $("newsBriefingMode").setAttribute("aria-pressed", String(!live));
      $("newsHeadlineMode").setAttribute("aria-pressed", String(live));
      feed.dataset.newsMode = live ? "live" : "briefings";
      wireOrder.hidden = live; syncSummaries();
      const model = NS.buildStories({ news, state, live, order: wireOrder.value, cap, narrow: true, deps: deps() });
      regionMenu(model.pool);
      kbdIdx = -1;
      $("newsCount").textContent = model.count.text;
      $("newsCount").title = model.count.title;
      const { cl, shown, groups, leadRows, byReport } = model;
      const moreRow = shown.length < cl.length ? `<li class="more-row"><button class="btn" id="newsMore" type="button">Show ${Math.min(NS.PAGE, cl.length - shown.length)} more</button><span class="mute">${shown.length} of ${cl.length} ${byReport ? "reports" : "events"} shown</span></li>` : "";
      bindPanelDigest(live ? [] : groups ? leadRows : shown);
      const slBody = g => {
        const remaining = g.events.filter(event => !leadRows.includes(event));
        if (!remaining.length) return "";
        const rows = slOpen.has(g.storyline.id) ? remaining : remaining.slice(0, SL_SHOWN), rest = remaining.length - rows.length;
        return `<li class="sl-head" data-storyline="${esc(g.storyline.id)}"><h3>${esc(g.storyline.name)}</h3></li>`
          + rows.map(c => env.newsC(c, 1, true)).join("") + (rest > 0 ? `<li class="sl-more"><button type="button" class="btn sm" data-sl-more="${esc(g.storyline.id)}">Show ${rest} more in ${esc(g.storyline.name)}</button></li>` : "");
      };
      const lead = leadRows.length ? `<li class="sl-head"><h3>Top developments</h3></li>${leadRows.map(c => env.newsC(c, 1, true)).join("")}` : "";
      const publicRow = model.withPublicRow ? '<li id="newsPublic" hidden></li>' : "";
      const body = groups ? lead + publicRow + groups.map(slBody).join("") : shown.map(c => env.newsC(c, live ? 0 : 1, !live, live)).join("") + moreRow;
      const opened = reset ? new Set() : new Set([...feed.querySelectorAll("details.wire-sources[open]")].map(d => d.closest("li").dataset.newsKey));
      terminalFlow.updateList(feed, cl.length ? body : `<li class="empty">${model.empty}</li>`, { reset });
      if (publicRow) document.dispatchEvent(new Event("mena:news-public"));
      for (const d of feed.querySelectorAll("details.wire-sources")) d.open = opened.has(d.closest("li").dataset.newsKey);
      activity();
    }

    /* Read and saved change one row, not the list: patch the class, the New pill and the star. When the active
       triage would now drop the row (Unread, Saved) the list is repainted instead. */
    function patchRow(x) {
      if (!x || !onNews()) return;
      if ((state.triage === "unread" && env.isRead(x)) || (state.triage === "saved" && !env.isSaved(x))) { render(); return; }
      const key = env.itemKey(x), saved = env.isSaved(x), read = env.isRead(x);
      for (const li of feed.querySelectorAll("li[data-news-key]")) {
        if (li.dataset.newsKey !== key) continue;
        li.classList.toggle("read", read);
        if (read) for (const pill of li.querySelectorAll(".meta .pill")) if (pill.textContent === "New") pill.remove();
        const star = li.querySelector(".meta [data-save]");
        if (star) {
          star.textContent = saved ? "★ Saved" : "☆";
          star.title = saved ? "Remove bookmark" : "Save headline";
          star.setAttribute("aria-pressed", String(saved));
        }
      }
    }

    /* ---------- routing ---------- */
    /* Called by route() when the News view is shown, and on back and forward: the URL is the state. */
    function enter({ position = null } = {}) {
      const parsed = NS.parseNewsRoute(location.hash);
      if (!parsed) return;
      state = parsed.state;
      routeMode = parsed.mode;
      if (parsed.mode) headline = parsed.mode === "wire";
      if (env.getNews().length) render({ reset: !position }); else syncFilters();
    }
    function selectMode(live) {
      if (live === headline && routeMode === (live ? "wire" : "stories")) return;
      // Pin the mode we are leaving into the current entry so Back returns to it, then add the new one.
      if (routeMode === null) { routeMode = headline ? "wire" : "stories"; syncUrl(false); }
      headline = live;
      store.set("menaHeadlineMode", headline);
      routeMode = live ? "wire" : "stories";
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
    $("breadthFilter").addEventListener("click", () => apply({ multi: !state.multi }));
    $("showSummaries").addEventListener("click", () => {
      store.set("menaSummaries", $("showSummaries").getAttribute("aria-pressed") !== "true");
      syncSummaries();
    });
    wireOrder.addEventListener("change", () => { store.set("menaWireOrder", wireOrder.value); render({ reset: true }); });
    wireRegions.addEventListener("click", e => {
      const b = e.target.closest("[data-region]");
      if (!b) return;
      apply({ theatre: b.dataset.region });
      const current = wireRegions.querySelector('[aria-pressed="true"]');
      current?.focus({ preventScroll: true });
      current?.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (feed.getBoundingClientRect().top < 50) feed.scrollIntoView({ block: "start" });
    });
    $("vel").addEventListener("click", e => {
      const b = e.target.closest("[data-velth]");
      if (!b) return;
      apply({ theatre: state.theatre === b.dataset.velth ? "all" : b.dataset.velth });
    });
    $("nfil").addEventListener("click", e => {
      const tr = e.target.closest("[data-triage]");
      if (tr) { apply({ triage: tr.dataset.triage }); return; }
      if (e.target.closest("#nHideAgg")) { apply({ hideAgg: !state.hideAgg }); return; }
      if (e.target.closest("#nPrimaryOnly")) { apply({ primaryOnly: !state.primaryOnly }); return; }
      if (e.target.closest("#nReset")) { apply(NS.defaultState()); return; }
      const b = e.target.closest("[data-tag]");
      if (b) apply({ tag: b.dataset.tag });
    });
    $("nfil").addEventListener("input", e => { if (e.target.id === "nq") apply({ q: e.target.value }, { push: false }); });
    $("nfil").addEventListener("change", e => {
      if (e.target.id === "nth") apply({ theatre: e.target.value });
      else if (e.target.id === "nlab") apply({ label: e.target.value });
      else if (e.target.id === "nctry") apply({ country: e.target.value });
    });
    $("nfilToggle").addEventListener("click", e => {
      const body = $("nfilBody"), open = !body.classList.contains("open");
      body.classList.toggle("open", open);
      e.currentTarget.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("click", e => {
      const sl = e.target.closest("[data-sl-more]");
      if (sl) { slOpen.add(sl.dataset.slMore); render(); return; }
      if (e.target.closest("#newsMore")) { cap += NS.PAGE; render(); }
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
      env.toast(on ? "Saved headline" : "Removed from saved");
      patchRow(x);
    });

    /* ---------- keyboard ---------- */
    function moveFocus(dir) {
      const items = [...document.querySelectorAll("#feed>.item")];
      if (!items.length) return;
      items.forEach(el => el.classList.remove("kbd-focus"));
      kbdIdx = Math.max(0, Math.min(items.length - 1, kbdIdx < 0 ? 0 : kbdIdx + dir));
      const el = items[kbdIdx];
      el.classList.add("kbd-focus");
      el.scrollIntoView({ block: "nearest" });
      el.querySelector(".t")?.focus({ preventScroll: true });
    }

    /* Filters set from outside (the command bar). Returns the route to open. */
    function setFilters(patch) {
      state = { ...NS.defaultState(), ...patch };
      routeMode = null;
      render({ reset: true });
      return hash();
    }

    return { render, enter, patchRow, moveFocus, setFilters, hash, state: () => ({ ...state }), mode: () => headline ? "wire" : "stories" };
  }

  window.MenaNewsView = { create };
})();
