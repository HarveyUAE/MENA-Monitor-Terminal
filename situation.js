(() => {
  "use strict";
  const scopeNames = Object.fromEntries(["hormuz", "redsea", "sanctions"].map(id => [id, window.MenaTaxonomy.scopeLabel(id)]));
  // Every indicator of the matching scenario set is listed (not a keyword subset); implications.js
  // does the per-event matching. Sanctions records link to the Iran set only when they name Iran.
  const scenarioCoverage = {
    hormuz:{id:"iran", indicators:/./},
    redsea:{id:"redsea", indicators:/./},
    sanctions:{id:"iran", indicators:/./, when:/\b(?:iran|iranian|irgc|hormuz|tehran)\b/i},
  };
  const ensureImplications = () => {
    if (window.MenaImplications || document.querySelector('script[src^="implications.js"]')) return;
    const tag = document.createElement("script");
    tag.src = "implications.js?v=20261216e";
    tag.onerror = () => tag.remove();
    document.head.append(tag);
  };
  const voiceText = text => window.MenaImplications?.voice ? window.MenaImplications.voice(text) : String(text ?? "");
  /* Two outlets on one incident can be two entries here. Entries of the same topic within a day whose titles share four particular
     words are shown together and called likely, so that nobody counts them twice; neither is dropped. Live blogs and official
     notices, which have their own numbers, are left alone. */
  const PLAIN = new Set("after amid with from over near into that this says said more than been have were their three seven eight nine four five first second another attack attacks attacked strike strikes struck iran iranian hormuz strait houthi houthis saudi shipping ships ship vessel vessels gulf region week year report reports source sources".split(" "));
  const particular = title => new Set((String(title).toLowerCase().match(/[a-z]{4,}/g) || []).map(w => w.replace(/s$/, "")).filter(w => !PLAIN.has(w) && !PLAIN.has(w + "s")));
  // One ship and two ships are two attacks, and so is "another". A plural without a number says nothing.
  const NUMBERS = {one:1, two:2, three:3, four:4, five:5, six:6, seven:7, eight:8, nine:9, ten:10};
  const ships = title => {
    const text = String(title).toLowerCase(), said = /\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten) (?:[a-z-]+ ){0,2}(?:tankers?|ships?|vessels?)\b/.exec(text);
    if (said) return NUMBERS[said[1]] || Number(said[1]);
    return /\b(?:tanker|ship|vessel)\b/.test(text) && !/\b(?:tankers|ships|vessels)\b/.test(text) ? 1 : 0;
  };
  const ordinal = title => /\b(?:second|third|fourth|fifth|sixth)\b/i.exec(title)?.[0].toLowerCase();
  const waters = title => {
    const place = /\boff (?:the )?(?:coast of )?([A-Z]\w+)/.exec(title)?.[1];
    return place === "Basra" ? "Iraq" : place;
  };
  const differ = (read, a, b) => Boolean(read(a) && read(b) && read(a) !== read(b));
  const apart = (a, b) => /\b(?:another|more)\b/i.test(a + " " + b) || differ(ships, a, b) || differ(ordinal, a, b) || differ(waters, a, b);
  function repeats(events) {
    const kept = [], under = new Map();
    for (const event of events) {
      const own = particular(event.title), at = Date.parse(event.publishedAt);
      const open = event.reports?.[0]?.kind !== "official" && event.precision !== "day" && !/\blive\b/i.test(event.title);
      const lead = open && kept.find(k => k.open && k.event.scope === event.scope && Math.abs(k.at - at) < 864e5 && !apart(k.event.title, event.title) && [...own].filter(w => k.own.has(w)).length > 3);
      if (lead) under.get(lead.event.id).push(event);
      else { kept.push({event, own, at, open}); under.set(event.id, []); }
    }
    return {kept: kept.map(k => k.event), under};
  }
  window.MenaSituationRepeats = repeats;
  const windows = {"1h":1, "6h":6, "24h":24, "48h":48, "72h":72, "7d":168};
  const evidenceLabel = {official:"Official record"};
  const sourceLabels = {ok:"Checked", retained:"Previous data retained", unavailable:"Unavailable"};
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const dateFormat = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"});
  const dayFormat = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", year:"numeric", timeZone:"UTC"});
  const date = (value, precision) => {
    const time = Date.parse(value);
    if (!Number.isFinite(time)) return "Time unavailable";
    return precision === "day" ? dayFormat.format(time) : dateFormat.format(time) + " Dubai";
  };
  const evidenceTime = (value, precision) => {
    const time = Date.parse(value);
    if (!Number.isFinite(time)) return "";
    const iso = new Date(time).toISOString();
    const datetime = precision === "day" ? iso.slice(0,10) : iso;
    return `<time datetime="${datetime}">${esc(date(value,precision))}</time>`;
  };
  const validUrl = raw => {
    try {
      const url = new URL(raw);
      return url.protocol === "https:" && !url.username && !url.password ? url.href : "";
    } catch { return ""; }
  };
  const place = (lon, lat) => [(lon - 27) / 40, (39 - lat) / 32];
  const byId = id => document.getElementById(id);
  const dataRequest = async url => {
    const response = await fetch(url, {signal:AbortSignal.timeout(9000), cache:"no-cache", credentials:"omit"});
    if (!response.ok) throw Error("Snapshot unavailable");
    return response.json();
  };
  const rendered = new WeakMap();
  const rendering = (el, html) => {
    if (rendered.get(el) === html) return;
    rendered.set(el,html);
    el.innerHTML = html;
  };

  window.startMenaSituation = ({desk, preferPublishedNews, getSiteJson, publishedWire=()=>null}) => {
    const $scope = byId("sitScope"), $window = byId("sitWindow"), $list = byId("sitList");
    const $check = byId("sitCheck");
    const $riskCheck = byId("riskCheck"), $watchWindow = byId("watchWindow"), $watchScopes = byId("watchScopes");
    let watchScope = "all";
    const followingActive = () => location.hash.split("/")[0]==="#following" && location.hash!=="#following/saved";
    const homeActive = () => document.querySelector('.view[data-view="overview"]:not([hidden])');
    const target = document.querySelector('meta[name="situation-endpoint"]')?.content;
    let snapshot, assessments={}, nextLoad, loading, lastAttempt = 0, loadFailed = false, selected, atDone = "";
    const locationState = () => {
      const [path, query = ""] = location.hash.slice(1).split("?");
      const [view, rawScope, rawWindow, id] = path.split("/");
      const at = Date.parse(new URLSearchParams(query).get("at") || "");
      return {
        at:Number.isFinite(at) ? at : null,
        active:view === "situation",
        scope:Object.hasOwn(scopeNames,rawScope) ? rawScope : "all",
        window:Object.hasOwn(windows,rawWindow) ? rawWindow : "7d",
        id:/^[a-f0-9]{20}$/.test(id || "") ? id : null,
      };
    };
    const hashFor = (scope, range, id) => "#situation/" + scope + "/" + range + (id ? "/" + id : "");
    const evidenceLink = (title, url) => validUrl(url) ?
      `<a href="${esc(validUrl(url))}" target="_blank" rel="noopener">${esc(title)}</a>` : esc(title);
    const visibleEvents = () => snapshot?.events || [];
    const eventByUrls = (urls,curatedOnly) => {
      if (curatedOnly && !snapshot?.curatedOnly) return undefined;
      const keys=new Set(urls.map(validUrl).filter(Boolean));
      return visibleEvents().find(event=>event.reports.some(row=>keys.has(validUrl(row.url))));
    };
    const filtered = state => visibleEvents().filter(ev => {
      const earliest = Date.now() - windows[state.window] * 36e5;
      const latest = Date.parse(ev.materialReportAt || ev.latestReportAt);
      return (state.scope === "all" || ev.scope === state.scope) &&
        (latest >= earliest || ev.precision === "day" && latest + 24*36e5 > earliest);
    });
    const sourceTitle = row => `<span${row.language==="ar"?' lang="ar" dir="rtl"':""}>${esc(row.title)}</span>`;
    const primary = ev => ev.reports.find(row => row.id === ev.leadId);
    const refLinks = (ids, ev) => (ids || []).map(id => ev.reports.find(row=>row.id===id))
      .filter(Boolean).map(row => evidenceLink(row.publisher, row.url)).join(" · ");
    const insightFor = (ev, wire=publishedWire()) => {
      const approved = window.MenaNewsEvidence?.fromReports?.(wire,ev.reports);
      if (approved) {
        const evidence = window.MenaNewsEvidence;
        return {...ev.insight, method:"approved-wire", what:{
          text:evidence.update(approved).text, citations:evidence.citations(approved), refs:[],
        }};
      }
      const cached = assessments[ev.id];
      if (window.MenaDataHealth.currentAssessment(ev,cached)) {
        return {...cached,method:"ai-assisted"};
      }
      return ev.insight;
    };
    // Drafts written by the open-model workflow carry the model that answered; curated ones do not.
    // Everything here is machine-made; say so rather than leaving the reader to infer a human desk.
    const methodLabel = a => a?.method==="approved-wire" ? "Reviewed source update" :
      a?.method!=="ai-assisted" ? "Automated source brief" : "Automated · AI-assisted analysis";
    const preparedText = a => {
      if (!a) return "";
      return [
        Number.isFinite(Date.parse(a.generatedAt)) ? `Prepared ${date(a.generatedAt)}` : "",
        a.model ? String(a.model).split("/").pop().replace(/:free$/,"") : "",
      ].filter(Boolean).join(" · ");
    };
    const provChip = () => ""; // visible provenance chips are retired; see Methodology
    function eventClocks(event) {
      const material = Date.parse(event.materialReportAt);
      const leadTime = Date.parse(event.publishedAt);
      const firstTracked = Date.parse(event.firstSeenAt);
      const materialReport = event.reports.find(row=>Date.parse(row.publishedAt) === material);
      const clocks = [
        [event.clockLabel === "Notice record created" ? "Lead notice created" : "Lead report published",event.publishedAt,event.precision],
        ["Latest material report",material !== leadTime ? event.materialReportAt : null,materialReport?.precision || "day"],
        ["First tracked",event.firstSeenAt],
        ["Evidence updated",Date.parse(event.updatedAt) !== firstTracked ? event.updatedAt : null],
      ];
      return clocks.map(([label,value,precision])=>{
        const time = evidenceTime(value,precision);
        return time ? `<span><strong>${label}</strong> ${time}</span>` : "";
      }).filter(Boolean).join("<span aria-hidden=\"true\">·</span>");
    }
    function scenarioWatch(event) {
      const scope = event.scope;
      const coverage = scenarioCoverage[scope];
      const eventText = [event.title,...event.reports.map(row=>row.title)].join(" ");
      const scenario = coverage && (!coverage.when || coverage.when.test(eventText)) && window.menaScenarioSnapshot?.()?.[coverage.id];
      if (!Array.isArray(scenario?.indicators)) return "";
      const items = scenario.indicators.filter(row=>typeof row?.name === "string" &&
        coverage.indicators.test(row.name) && typeof row.threshold === "string" && row.threshold.trim() &&
        validUrl(row.source)).sort((a,b)=>({red:0,amber:1,green:2}[a.status]??3)-({red:0,amber:1,green:2}[b.status]??3)).slice(0,8);
      if (!items.length) return "";
      const chip = window.MenaImplications?.chip ? window.MenaImplications.chip(scenario.asOf) : "";
      const context = [esc(voiceText(scenario.title)),scenario.asOf && !chip ? "Assessed "+esc(scenario.asOf) : "",chip].filter(Boolean).join(" · ");
      return `<section class="bsec event-block"><h2>Scenario indicators</h2>
        ${context ? `<p class="sit-meta">${context}</p>` : ""}
        <ul class="rel">${items.map(row=>`<li>
          <strong>${esc(row.name)}</strong>${row.status ? ` <span class="impl-dot" data-status="${esc(row.status)}" title="Indicator status: ${esc(row.status)}"></span>` : ""}
          <div>${esc(row.threshold)}</div>
          <div class="sit-meta">${evidenceLink("Indicator source",row.source)}</div>
        </li>`).join("")}</ul></section>`;
    }
    const assessmentText = (ev, full, wire) => {
      const a = insightFor(ev,wire);
      if (!a?.what) return '<p class="mute">Assessment unavailable for this event.</p>';
      const lead = primary(ev), observation = ev.scope === "hormuz" && desk()?.transits?.sources || [];
      const refsFor = line => {
        const refs = Array.isArray(line.citations) ? line.citations.map(source=>evidenceLink(source.publisher,source.url)).join(" · ")
          : refLinks(line.refs,ev);
        return refs ? ` <small>${refs}</small>` : "";
      };
      const para = (label, line) => {
        const language = label === "What changed" && lead?.language === "ar" && a.method === "source-brief" ? ' lang="ar" dir="rtl"' : "";
        return `<p><strong class="sit-label">${label}</strong><span${language}>${esc(line.text)}</span>${refsFor(line)}</p>`;
      };
      let html;
      if (full) {
        // Event page: the two lines a reader needs first; "What to watch" becomes one meta line.
        html = [["What changed", a.what], ["Why it matters", a.why]].filter(([,line]) => line?.text).map(([label,line]) => para(label,line)).join("");
        if (a.watch?.text) html += `<p class="sit-watch"><span class="sit-label">Watch</span> ${esc(a.watch.text)}${refsFor(a.watch)}</p>`;
      } else {
        html = [["What changed", a.what], ["Why it matters", a.why], ["What to watch", a.watch]]
          .filter(([,line]) => line?.text).map(([label,line]) => para(label,line)).join("");
      }
      if (observation.length && full) {
        html += `<details class="sit-observations"><summary>Transit data</summary><ul>${observation.slice(0,3).map(row=>
          `<li>${evidenceLink(row.source,row.url)} · ${esc(row.value)} ${esc(row.unit)} · ${esc(row.scope)}</li>`).join("")}</ul>
          <p class="mute">Observation periods and vessel coverage differ by source.</p></details>`;
      }
      return html;
    };
    function coverage(scope) {
      const relevant = Object.values(snapshot?.sources || {}).filter(info => scope === "all" || info.scopes.includes(scope));
      const healthy = relevant.filter(info=>info.status==="ok");
      const primaryFeeds = relevant.filter(info=>info.kind==="official");
      const age = Date.now()-Date.parse(snapshot?.checkedAt);
      const delayed = age>30*6e4; // saved with the headlines every 15 minutes, plus the length of that job
      const missingPrimary = primaryFeeds.filter(info=>info.status!=="ok");
      const feedGap = healthy.length!==relevant.length;
      const limited = delayed || loadFailed || feedGap || !relevant.length;
      // Say why coverage is limited: a stale snapshot and a failed feed need different responses.
      const ageText = mins => mins<90 ? `${mins} min` : `${Math.round(mins/60)} h`;
      const reasons = [
        missingPrimary.length ? `${missingPrimary.map(info=>info.name).join(", ")} unavailable` :
          feedGap ? `${relevant.length-healthy.length} feed${relevant.length-healthy.length===1?"":"s"} unavailable` : "",
        delayed ? `snapshot ${ageText(Math.round(age/6e4))} old` : "",
        loadFailed ? "latest check failed" : "",
      ].filter(Boolean);
      const sanctions = scope === "all" || scope === "sanctions" ? window.MenaDataHealth.sanctions(snapshot,loadFailed) : "";
      return {relevant, limited:limited || Boolean(sanctions), sanctions, down:snapshot ? relevant.length>0 && healthy.length===0 : loadFailed, text:snapshot ?
        `${limited?"Limited coverage: "+reasons.join(", "):"Coverage checked"} · ${healthy.length}/${relevant.length} feeds · ${date(snapshot.checkedAt)}` :
        loadFailed ? "Coverage unavailable" : "Checking coverage…"};
    }
    function showCoverage(element, {limited, down, sanctions}) {
      element.dataset.level = limited ? "limited" : "normal";
      element.textContent = [down ? "Developments unavailable" : "",sanctions].filter(Boolean).join(" · ");
      const wrap = element.parentElement;
      if (wrap?.classList.contains("watch-feed-meta")) wrap.hidden = !element.textContent;
    }
    function renderHormuz() {
      const panel = byId("riskHormuz");
      if (!panel) return;
      const expanded = Boolean(panel.querySelector("details")?.open);
      const snapshot = desk();
      const corridor = snapshot?.chokepoints?.hormuz;
      const history = [...(corridor?.history || [])].sort((a,b) => String(b.d).localeCompare(String(a.d)));
      const latest = history[0];
      const transits = (snapshot?.transits?.sources || []).filter(row => row.value && row.unit && validUrl(row.url));
      rendering(panel, corridor ? `
        <p><strong>Status: ${esc(corridor.ladder || corridor.status || "Unavailable")}</strong></p>
        ${corridor.figure ? `<p>${esc(corridor.figure)}</p>` : ""}
        <details${expanded?" open":""}><summary>Transit observations and sources</summary>
        ${latest ? `<p>Latest status on record · ${esc(date(latest.d, "day"))} · ${esc(latest.level)}. ${esc(latest.why || "")} ${latest.url ? evidenceLink("Source", latest.url) : ""}</p>` : ""}
        <p class="risk-transit-note">Observation periods and vessel classes differ. A like-for-like daily change is unavailable.</p>
        ${transits.length ? `<ul class="sit-sources">${transits.slice(0,3).map(row => `<li>${evidenceLink(row.source,row.url)} · ${esc(row.value)} ${esc(row.unit)} · ${esc(row.scope)}</li>`).join("")}</ul>` : '<p class="mute">Dated transit observations unavailable.</p>'}
        </details>
        <p><a href="#theatres/hormuz">Read the Hormuz outlook</a></p>` : '<p class="mute">The automated corridor assessment is unavailable.</p>');
    }
    function renderHome() {
      if (!homeActive()) return;
      const riskEventsEl = byId("riskEvents");
      const health = coverage(watchScope);
      if (!riskEventsEl) return;
      if (byId("riskCoverage")) showCoverage(byId("riskCoverage"), health);
      if ($riskCheck) {
        $riskCheck.disabled = Boolean(loading);
        $riskCheck.textContent = loading ? "Refreshing…" : "Refresh";
      }
      const range = $watchWindow.value;
      if (byId("watchSituation")) byId("watchSituation").href = hashFor(watchScope, range);
      const strength = {official:3, corroborated:2, multiple:1, single:0};
      const recent = filtered({scope:watchScope, window:range})
        .sort((a,b) => Date.parse(b.materialReportAt || b.latestReportAt) - Date.parse(a.materialReportAt || a.latestReportAt));
      // Keep the highest-quality recent record in each scope on the first screen.
      const priority = new Map();
      for (const event of recent) {
        const existing = priority.get(event.scope);
        if (!existing || (strength[event.status] ?? 0) > (strength[existing.status] ?? 0)) priority.set(event.scope, event);
      }
      const events = [...new Set([...priority.values(), ...recent])].slice(0,7);
      rendering(riskEventsEl, events.length ? `<ul class="watch-event-list">${events.map(ev => {
        const lead = primary(ev);
        return `<li><a href="${window.MenaBriefings.situationHref(ev.id)}" data-watch-event="${esc(ev.id)}" class="watch-event">
          <span class="watch-event-title">${sourceTitle(lead || ev)}</span>
          <span class="watch-event-meta">${evidenceLabel[ev.status] ? `<span class="watch-evidence" data-evidence="${esc(ev.status)}">${esc(evidenceLabel[ev.status])}</span>` : ""}<span>${esc(lead?.publisher || scopeNames[ev.scope])}</span>
          <time>${esc(date(ev.publishedAt,ev.precision))}</time></span></a></li>`;
      }).join("")}</ul>` : `<p class="empty">${snapshot ? health.limited ? "No matching developments in the available coverage." : "No developments found in the selected window." : loadFailed ? "Developments could not be loaded." : "Loading developments…"}</p>`);
    }
    const watchHash = () => {
      const [view, scope] = location.hash.slice(1).split("/");
      return view === "overview" && Object.hasOwn(scopeNames,scope) ? scope : "all";
    };
    function setWatchScope(scope) {
      watchScope = scope;
      $watchScopes.querySelectorAll("[data-watch-scope]").forEach(control=>control.setAttribute("aria-pressed",String(control.dataset.watchScope===scope)));
    }
    function syncScopeFromHash() {
      if (location.hash.split("/")[0] !== "#overview" || location.hash.split("/")[1] === "live-tv") return false;
      const scope = watchHash();
      if (scope === watchScope) return false;
      setWatchScope(scope);
      return true;
    }
    function filterWatch(recenter) {
      renderHome();
      document.dispatchEvent(new CustomEvent("mena:watch-filter",{detail:{scope:watchScope,window:$watchWindow.value,recenter}}));
    }
    function render() {
      renderHome();
      const state = locationState();
      if (!state.active) return;
      $scope.value=state.scope;
      $window.value=state.window;
      // The map and News links follow the scope: a topic that is a theatre centres the map on it and filters News to it.
      const theatre = window.MenaTaxonomy.data.scopes[state.scope]?.theatre;
      const places = theatre && window.MenaTaxonomy.theatre(theatre);
      byId("timelineMap").href = places ? `#map/${state.window}/${places.map.layer}/${places.map.lat},${places.map.lon},${places.map.zoom}` : "#map/"+state.window;
      byId("timelineNews").href = theatre ? "#wires?theatre="+theatre : state.scope==="sanctions" ? "#wires?topic=Sanctions" : "#wires";
      const health = coverage(state.scope);
      const {relevant, limited} = health;
      const status=byId("sitStatus");
      status.dataset.level=limited?"limited":"normal";
      status.textContent=snapshot && !relevant.length ? "No feeds for this scope" : health.text;
      const warning=byId("sitSanctionsWarning");
      warning.textContent=health.sanctions;
      warning.hidden=!health.sanctions;
      byId("sitSources").setAttribute("aria-expanded",String(byId("sitCoverage").parentElement.open));
      $check.disabled = Boolean(loading);
      $check.textContent = loading ? "Checking…" : "Check now";

      const activity=ev=>ev.materialReportAt || ev.latestReportAt || ev.publishedAt;
      const events = filtered(state).sort((a,b)=>Date.parse(activity(b))-Date.parse(activity(a)));
      // #situation/<scope>/<window>?at=<time>: open at the development nearest a story's first report, once per link.
      let landing = null;
      if (state.at && atDone !== location.hash && events.length) {
        landing = events.reduce((best, ev) => Math.abs(Date.parse(activity(ev)) - state.at) < Math.abs(Date.parse(activity(best)) - state.at) ? ev : best);
        selected = landing.id;
        atDone = location.hash;
      }
      const current = events.find(ev=>ev.id===(state.id || selected)) || events[0];
      selected = current?.id;
      const {kept, under} = repeats(events), again = events.length - kept.length;
      byId("sitCount").textContent = snapshot ? `${events.length} ${events.length===1?"entry":"entries"}${again ? `, ${again} likely the same incident as another` : ""}` : "";
      let lastDay;
      window.MenaTerminalFlow.updateList($list, events.length ? kept.map(ev=> {
        const stamp=date(activity(ev),ev.precision);
        const updated=Date.parse(activity(ev))>Date.parse(ev.publishedAt);
        const day=stamp.split(",")[0];
        const heading=lastDay===day?"":'<h3 class="sit-day">'+esc(day)+'</h3>';
        lastDay=day;
        const lead=primary(ev);
        return heading+`<a class="sit-row" data-news-key="${esc(ev.id)}" href="${window.MenaBriefings.situationHref(ev.id)}" data-sit-event="${esc(ev.id)}" aria-current="${ev.id===selected}">
          <span class="sit-row-title">${sourceTitle(lead || ev)}</span>
          <span class="sit-meta">${state.scope==="all"?`<span>${esc(scopeNames[ev.scope])}</span>`:""}<span>${updated?"Updated ":ev.clockLabel==="Notice record created"?"Notice ":""}${esc(stamp.split(", ")[1]||"Date only")}</span>
          ${evidenceLabel[ev.status] ? `<span class="sit-evidence-label">${esc(evidenceLabel[ev.status])}</span>` : ""}${ev.reports.length>1 ? `<span>${ev.reports.length} records</span>` : ""}</span>
        </a>`+under.get(ev.id).map(other => `<a class="sit-row sit-same" data-news-key="${esc(other.id)}" href="${window.MenaBriefings.situationHref(other.id)}" data-sit-event="${esc(other.id)}" aria-current="${other.id===selected}">
          <span class="sit-meta"><span>Likely the same incident</span><span>${esc(date(activity(other),other.precision).split(", ")[1]||"Date only")}</span></span>
          <span class="sit-row-title">${sourceTitle(primary(other) || other)}</span></a>`).join("");
      }).join("") : `<p class="empty">${snapshot ? limited ? "No matching events in the available coverage." : "No matching events in this window." : loadFailed ? "The event snapshot is unavailable." : "Loading developments…"}</p>`);
      if (landing) setTimeout(() => $list.querySelector(`[data-sit-event="${CSS.escape(landing.id)}"]`)?.scrollIntoView({block:"center"}), 60);
      byId("sitJump").hidden=!current;
      byId("sitInsightAge").textContent = "";
      rendering(byId("sitInsight"), current ? `${assessmentText(current,false)}<div class="impl-slot" data-impl-event="${esc(current.id)}"></div><a class="btn sm" href="${window.MenaBriefings.situationHref(current.id)}">Full coverage</a>` :
        '<p class="mute">Select a development to see its evidence and implications.</p>');
      const slot = current && byId("sitInsight").querySelector("[data-impl-event]");
      if (slot && !slot._implInput) {
        ensureImplications();
        window.MenaImplications?.fill(slot, implInput(current), {compact:true});
      }
      rendering(byId("sitCoverage"), relevant.length ? `<ul class="sit-sources">${relevant.map(info=>
        `<li>${evidenceLink(info.name,info.url)} · ${esc(sourceLabels[info.status])}
        <div class="sit-meta">${info.lastSuccessAt ? "Last success "+esc(date(info.lastSuccessAt)) : "No successful check yet"}</div></li>`).join("")}</ul>` :
        '<p class="mute">Source coverage is unavailable.</p>');
      if (state.id && current) selected = current.id;
    }
    function implInput(event, wire) {
      return {
        kind:"situation", scope:event.scope, title:event.title,
        text:event.reports.map(row=>[row.title,row.excerpt].filter(Boolean).join(". ")).join(" ").slice(0,4000),
        reports:Object.fromEntries(event.reports.map(row=>[row.id,{publisher:row.publisher,url:row.url}])),
        assessment:insightFor(event,wire),
      };
    }
    function describe(event, wire) {
      const a=insightFor(event,wire);
      return {
        title:event.title, language:primary(event)?.language, scope:scopeNames[event.scope],
        clocks:eventClocks(event),
        // One provenance chip; the method label, preparation date and model id live in its tooltip.
        provChip:a ? provChip(a) : "",
        analysis:`<div class="sit-assessment">${assessmentText(event,true,wire)}</div>`,
        context:scenarioWatch(event),
        implInput:implInput(event,wire),
      };
    }
    async function refresh() {
      if (loading) return loading;
      lastAttempt=Date.now();
      loading=(async()=>{
        const cache = getSiteJson("data/situation-assessments.json",true).then(data=>{
          if (data?.version===1 && data.entries && typeof data.entries==="object") assessments=data.entries;
        }).catch(()=>{});
        const local=getSiteJson("data/situation.json",true);
        const publishedOnly=await preferPublishedNews();
        const results=await Promise.allSettled([local,...(!publishedOnly&&validUrl(target)?[dataRequest(target)]:[])]);
        const candidates=results.flatMap(result=>result.status==="fulfilled" && result.value?.version===1 &&
          Number.isFinite(Date.parse(result.value.checkedAt)) &&
          Array.isArray(result.value.events) && result.value.sources && (!publishedOnly || result.value.curatedOnly) ? [result.value] : []);
        candidates.sort((a,b)=>Date.parse(b.checkedAt)-Date.parse(a.checkedAt));
        await cache;
        loadFailed=!candidates.length;
        if (publishedOnly&&!snapshot?.curatedOnly) snapshot=null;
        if (candidates[0] && (!snapshot || Date.parse(candidates[0].checkedAt)>=Date.parse(snapshot.checkedAt))) snapshot={...candidates[0],events:candidates[0].events.flatMap(window.MenaEnglish.event)};
      })();
      render();
      try {await loading;} finally {
        loading=null;
        render();
        document.dispatchEvent(new Event("mena:situation-updated"));
      }
    }
    function filterChanged() {
      selected=null;
      window.MenaTerminalFlow.replaceCurrent(hashFor($scope.value,$window.value));
      render();
    }
    function enter() {
      const scopeChanged = syncScopeFromHash();
      const situationActive = locationState().active;
      if (!situationActive && !homeActive() && !followingActive()) {
        clearInterval(nextLoad);
        nextLoad=null;
        return;
      }
      render();
      renderHormuz();
      if (scopeChanged) filterWatch(true);
      if (!snapshot || Date.now()-lastAttempt>300000) refresh();
      if (!nextLoad) nextLoad=setInterval(()=>{if (!document.hidden) refresh();},300000);
    }

    $scope.addEventListener("change",filterChanged);
    $window.addEventListener("change",filterChanged);
    const coveragePanel=byId("sitCoverage").parentElement;
    byId("sitSources").addEventListener("click",()=>{coveragePanel.open=!coveragePanel.open;});
    coveragePanel.addEventListener("toggle",()=>byId("sitSources").setAttribute("aria-expanded",String(coveragePanel.open)));
    byId("sitJump").addEventListener("click",()=>{
      const title=byId("sitInsightTitle");
      title.tabIndex=-1;
      title.focus({preventScroll:true});
      title.scrollIntoView({block:"center"});
    });
    $check.addEventListener("click",refresh);
    $riskCheck?.addEventListener("click",()=>{
      refresh();
      byId("mapRefresh")?.click();
      document.querySelector("#wireStatus [data-check-wire]")?.click();
    });
    $watchWindow.addEventListener("change",()=>filterWatch(false));
    $watchScopes.addEventListener("click",event=>{
      const button = event.target.closest("[data-watch-scope]");
      if (!button || button.dataset.watchScope === watchScope) return;
      setWatchScope(button.dataset.watchScope);
      if (location.hash.split("/")[0] === "#overview" || !location.hash)
        window.MenaTerminalFlow.replaceCurrent(watchScope === "all" ? "#overview" : "#overview/" + watchScope);
      filterWatch(true);
    });
    document.addEventListener("mena:desk-updated",renderHormuz);
    document.addEventListener("mena:feed-updated",()=>{if(locationState().active)render()});
    document.addEventListener("mena:implications-ready",()=>{if (locationState().active) render();});
    $list.addEventListener("click", event=>{
      const link=event.target.closest("[data-sit-event]");
      if (!link) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
        selected=link.dataset.sitEvent;
        return;
      }
      event.preventDefault();
      selected=link.dataset.sitEvent;
      render();
      const panel=byId("sitInsight");
      if (panel && innerWidth < 840) panel.scrollIntoView({block:"start", behavior:"smooth"});
    });
    addEventListener("hashchange",enter);
    document.addEventListener("visibilitychange",()=>{
      if (!document.hidden && (locationState().active || homeActive() || followingActive()) && Date.now()-lastAttempt>=300000) refresh();
    });
    enter();
    // map.js loads after this file; replay a restored scope once its listener exists.
    if (watchScope !== "all") document.addEventListener("DOMContentLoaded",()=>filterWatch(true),{once:true});
    return {
      load:()=>!snapshot || Date.now()-lastAttempt>300000 ? refresh() : loading || Promise.resolve(),
      byId:(id,curatedOnly)=>!curatedOnly || snapshot?.curatedOnly ?
        visibleEvents().find(event=>event.id===id) : undefined,
      byUrls:eventByUrls,
      whyForReport:(url,curatedOnly)=>{
        const event=eventByUrls([url],curatedOnly);
        if(!event)return null;
        const why=insightFor(event)?.why;
        const report=event.reports.find(row=>validUrl(row.url)===validUrl(url));
        return {scope:event.scope,text:why?.refs?.includes(report?.id) ? why.text : ""};
      },
      describe, refresh,
      health:()=>window.MenaDataHealth.situation(snapshot,assessments,loadFailed),
      following:scope=>{
        const health=coverage(scope);
        return {
          coverage:health.text, limited:health.limited, failed:loadFailed, checkedAt:snapshot?.checkedAt,
          events:filtered({scope,window:"7d"}).map(event=>{
            const lead=primary(event);
            const material=event.reports.find(row=>row.publishedAt===event.materialReportAt);
            return {
              id:event.id, title:event.title, language:lead?.language, publisher:lead?.publisher,
              evidence:evidenceLabel[event.status] || "",
              timeLabel:event.clockLabel==="Notice record created"?"Notice created":"Published",
              time:date(event.publishedAt,event.precision),
              firstSeenAt:event.firstSeenAt, updatedAt:event.updatedAt, materialReportAt:event.materialReportAt,
              material:material && {title:material.title,publisher:material.publisher,language:material.language},
            };
          }),
        };
      },
    };
  };
})();
