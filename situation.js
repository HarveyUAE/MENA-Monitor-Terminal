(() => {
  "use strict";
  const scopeNames = {hormuz:"Strait of Hormuz", redsea:"Red Sea and Suez", sanctions:"Gulf sanctions"};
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
    tag.src = "implications.js?v=20261210d";
    tag.onerror = () => tag.remove();
    document.head.append(tag);
  };
  const voiceText = text => window.MenaImplications?.voice ? window.MenaImplications.voice(text) : String(text ?? "");
  const scopePositions = {hormuz:[56.3,26.3], redsea:[39.5,19], sanctions:[49.2,31]};
  const windows = {"24h":24, "72h":72, "7d":168};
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
    const $check = byId("sitCheck"), $map = byId("sitMap"), $mapPanel = byId("sitMapPanel");
    const $riskCheck = byId("riskCheck"), $watchWindow = byId("watchWindow"), $watchScopes = byId("watchScopes");
    let watchScope = "all";
    const followingActive = () => location.hash.split("/")[0]==="#following" && location.hash!=="#following/saved";
    const homeActive = () => document.querySelector('.view[data-view="overview"]:not([hidden])');
    const target = document.querySelector('meta[name="situation-endpoint"]')?.content;
    let snapshot, geo, assessments={}, nextLoad, loading, lastAttempt = 0, loadFailed = false, selected;
    const locationState = () => {
      const [view, rawScope, rawWindow, id] = location.hash.slice(1).split("/");
      return {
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
      const available = new Set(ev.reports.map(row=>row.id));
      const fields = [cached?.what,cached?.why,cached?.watch];
      if (cached?.evidenceVersion===ev.evidenceVersion && Number.isFinite(Date.parse(cached.generatedAt)) &&
          fields.every(line=>typeof line?.text==="string" && line.text.length<=450 &&
            Array.isArray(line.refs) && line.refs.every(ref=>available.has(ref))) && cached.what.refs.length) {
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
    function drawMap() {
      if (!$mapPanel.open || !$map.clientWidth) return;
      const canvas = byId("sitCanvas");
      const width = $map.clientWidth, height = $map.clientHeight, ratio = Math.min(window.devicePixelRatio || 1,2);
      canvas.width = width * ratio;
      canvas.height = height * ratio;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.scale(ratio,ratio);
      const outline = getComputedStyle(byId("sitStatus")).color;
      ctx.fillStyle = getComputedStyle($mapPanel).backgroundColor;
      ctx.strokeStyle = outline;
      ctx.lineWidth = .65;
      geo?.forEach(country => {
        country.p.forEach(polygon => {
          ctx.beginPath();
          polygon.forEach(ring => {
            ring.forEach(([lon,lat],i) => {
              const [x,y] = place(lon,lat);
              if (i === 0) ctx.moveTo(x*width,y*height); else ctx.lineTo(x*width,y*height);
            });
            ctx.closePath();
          });
          ctx.fill("evenodd");
          ctx.stroke();
        });
      });
      if (geo) {
        ctx.font = "600 11px " + getComputedStyle(canvas).fontFamily;
        ctx.textAlign = "center";
        ctx.fillStyle = outline;
        const labels = [["Egypt",30,27],["Saudi Arabia",45,22],["Iran",54,33],["Oman",58,20],["Yemen",48,15]];
        for (const [label,lon,lat] of labels) {
          const [x,y] = place(lon,lat);
          ctx.fillText(label,x*width,y*height);
        }
      }
      $map.querySelectorAll("button[data-sit-map]").forEach(button => {
        const [x,y] = place(...scopePositions[button.dataset.sitMap]);
        button.style.left = `${x*100}%`;
        button.style.top = `${y*100}%`;
      });
    }
    function coverage(scope) {
      const relevant = Object.values(snapshot?.sources || {}).filter(info => scope === "all" || info.scopes.includes(scope));
      const healthy = relevant.filter(info=>info.status==="ok");
      const primaryFeeds = relevant.filter(info=>info.kind==="official");
      const age = Date.now()-Date.parse(snapshot?.checkedAt);
      const delayed = age>20*6e4;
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
      return {relevant, limited, down:snapshot ? relevant.length>0 && healthy.length===0 : loadFailed, text:snapshot ?
        `${limited?"Limited coverage: "+reasons.join(", "):"Coverage checked"} · ${healthy.length}/${relevant.length} feeds · ${date(snapshot.checkedAt)}` :
        loadFailed ? "Coverage unavailable" : "Checking coverage…"};
    }
    function showCoverage(element, {limited, down}) {
      /* Feed counts and check times are not shown; only a total outage says anything. */
      element.dataset.level = limited ? "limited" : "normal";
      element.textContent = down ? "Developments unavailable" : "";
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
      const health = coverage(watchScope);
      showCoverage(byId("riskCoverage"), health);
      $riskCheck.disabled = Boolean(loading);
      $riskCheck.textContent = loading ? "Refreshing…" : "Refresh";
      const range = $watchWindow.value;
      byId("watchSituation").href = hashFor(watchScope, range);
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
      rendering(byId("riskEvents"), events.length ? `<ul class="watch-event-list">${events.map(ev => {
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
      const health = coverage(state.scope);
      const {relevant, limited} = health;
      const status=byId("sitStatus");
      status.dataset.level=limited?"limited":"normal";
      status.textContent=snapshot && !relevant.length ? "No feeds for this scope" : health.text;
      byId("sitSources").setAttribute("aria-expanded",String(byId("sitCoverage").parentElement.open));
      $check.disabled = Boolean(loading);
      $check.textContent = loading ? "Checking…" : "Check now";

      const events = filtered(state);
      const current = events.find(ev=>ev.id===(state.id || selected)) || events[0];
      selected = current?.id;
      byId("sitCount").textContent = snapshot ? `${events.length} ${events.length===1?"event":"events"}` : "";
      window.MenaTerminalFlow.updateList($list, events.length ? events.map(ev=> {
        const lead=primary(ev);
        return `<a class="sit-row" data-news-key="${esc(ev.id)}" href="${window.MenaBriefings.situationHref(ev.id)}" data-sit-event="${esc(ev.id)}" aria-current="${ev.id===selected}">
          <span class="sit-row-title">${sourceTitle(lead || ev)}</span>
          <span class="sit-meta"><span>${esc(scopeNames[ev.scope])}</span><span>${ev.clockLabel==="Notice record created"?"Notice ":""}${esc(date(ev.publishedAt,ev.precision))}</span>
          ${evidenceLabel[ev.status] ? `<span class="sit-evidence-label">${esc(evidenceLabel[ev.status])}</span>` : ""}${ev.reports.length>1 ? `<span>${ev.reports.length} records</span>` : ""}</span>
        </a>`;
      }).join("") : `<p class="empty">${snapshot ? limited ? "No matching events in the available coverage." : "No matching events in this window." : loadFailed ? "The event snapshot is unavailable." : "Loading developments…"}</p>`);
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
      $map.querySelectorAll("[data-sit-map]").forEach(button=>button.setAttribute("aria-pressed",
        String(button.dataset.sitMap === (state.scope === "all" ? current?.scope : state.scope))));
      if (state.id) location.replace(window.MenaBriefings.situationHref(state.id));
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
      if (situationActive && !$mapPanel.dataset.initialized) {
        $mapPanel.dataset.initialized="true";
        if (matchMedia("(max-width:760px)").matches) $mapPanel.open=false;
      }
      if (situationActive && !geo) (window.menaSiteJson?.("mena-geo.json",{maxAgeMs:36e5}) ?? dataRequest("mena-geo.json")).then(data => {geo=data;drawMap();}).catch(()=>{});
      render();
      renderHormuz();
      if (scopeChanged) filterWatch(true);
      if (!snapshot || Date.now()-lastAttempt>300000) refresh();
      if (!nextLoad) nextLoad=setInterval(()=>{if (!document.hidden) refresh();},300000);
    }

    new ResizeObserver(drawMap).observe($map);
    $mapPanel.addEventListener("toggle",drawMap);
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
    $riskCheck.addEventListener("click",()=>{
      refresh();
      byId("mapRefresh").click();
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
    $map.addEventListener("click",e=>{
      const marker=e.target.closest("[data-sit-map]");
      if (!marker) return;
      $scope.value=marker.dataset.sitMap;
      filterChanged();
    });
    $list.addEventListener("click", event=>{
      const link=event.target.closest("[data-sit-event]");
      if (link) selected=link.dataset.sitEvent;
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
