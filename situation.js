(() => {
  "use strict";
  const scopeNames = {hormuz:"Strait of Hormuz", redsea:"Red Sea and Suez", sanctions:"Gulf sanctions"};
  const scenarioCoverage = {
    hormuz:{id:"iran", indicators:/\bhormuz\b|\bbrent\b/i},
    redsea:{id:"redsea", indicators:/\btransits?\b|\bloadings\b|\bcontainer service\b/i},
  };
  const scopePositions = {hormuz:[56.3,26.3], redsea:[39.5,19], sanctions:[49.2,31]};
  const windows = {"24h":24, "72h":72, "7d":168};
  const evidenceLabel = {official:"Official record", corroborated:"Multiple identified origins", multiple:"Multiple publications", single:"Single publication"};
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

  window.startMenaSituation = ({openDrawer, copyText, desk, refreshEditorial, newsItemAllowed, reportNewsLink}) => {
    const $scope = byId("sitScope"), $window = byId("sitWindow"), $list = byId("sitList");
    const $check = byId("sitCheck"), $map = byId("sitMap"), $mapPanel = byId("sitMapPanel");
    const $riskCheck = byId("riskCheck"), $watchWindow = byId("watchWindow"), $watchScopes = byId("watchScopes");
    let watchScope = "all";
    const homeActive = () => document.querySelector('.view[data-view="overview"]:not([hidden])');
    const target = document.querySelector('meta[name="situation-endpoint"]')?.content;
    let snapshot, geo, assessments={}, nextLoad, loading, lastAttempt = 0, loadFailed = false, selected, opened;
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
    // A cluster's summary can depend on any of its reports. Hold the cluster until it can be rebuilt.
    const eventAllowed = ev => ev.reports.every(newsItemAllowed);
    const visibleEvents = () => (snapshot?.events || []).filter(eventAllowed);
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
    const insightFor = ev => {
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
    const methodLabel = a => a?.method!=="ai-assisted" ? "Source brief" : "AI-assisted analysis";
    const preparedText = a => {
      if (!a) return "";
      return [
        Number.isFinite(Date.parse(a.generatedAt)) ? `Prepared ${date(a.generatedAt)}` : "",
        a.model ? String(a.model).split("/").pop().replace(/:free$/,"") : "",
        a.method === "ai-assisted" ? "Human review pending" : "",
      ].filter(Boolean).join(" · ");
    };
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
    function scenarioWatch(scope) {
      const coverage = scenarioCoverage[scope];
      const scenario = coverage && window.menaScenarioSnapshot?.()?.[coverage.id];
      if (!Array.isArray(scenario?.indicators)) return "";
      const items = scenario.indicators.filter(row=>typeof row?.name === "string" &&
        coverage.indicators.test(row.name) && typeof row.threshold === "string" && row.threshold.trim() &&
        validUrl(row.source)).slice(0,3);
      if (!items.length) return "";
      const context = [scenario.title,scenario.asOf ? "Assessed "+scenario.asOf : "",scenario.review?.status?.replace("Awaiting human peer review","Human review pending")]
        .filter(Boolean).map(esc).join(" · ");
      return `<section class="bsec"><h3>What to watch next</h3>
        ${context ? `<p class="sit-meta">${context}</p>` : ""}
        <ul class="rel">${items.map(row=>`<li>
          <strong>${esc(row.name)}</strong>
          <div>${esc(row.threshold)}</div>
          <div class="sit-meta">${evidenceLink("Indicator source",row.source)}</div>
        </li>`).join("")}</ul></section>`;
    }
    const assessmentText = (ev, full) => {
      const a = insightFor(ev);
      if (!a?.what) return '<p class="mute">Assessment unavailable for this event.</p>';
      const lead = primary(ev), observation = ev.scope === "hormuz" && desk()?.transits?.sources || [];
      let html = [["What changed", a.what], ["Why it matters", a.why], ["What to watch", a.watch]]
        .filter(([,line]) => line?.text)
        .map(([label,line]) => {
          const language = label === "What changed" && lead?.language === "ar" && a.method !== "ai-assisted" ? ' lang="ar" dir="rtl"' : "";
          const refs = refLinks(line.refs,ev);
          return `<p><strong class="sit-label">${esc(label)}</strong><span${language}>${esc(line.text)}</span>${refs ? ` <small>${refs}</small>` : ""}</p>`;
        }).join("");
      if (observation.length && full) {
        html += `<div class="sit-observations"><strong>Transit context from the desk</strong><ul>${observation.slice(0,3).map(row=>
          `<li>${evidenceLink(row.source,row.url)} · ${esc(row.value)} ${esc(row.unit)} · ${esc(row.scope)}</li>`).join("")}</ul>
          <p class="mute">Observation periods and vessel coverage differ by source.</p></div>`;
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
        ctx.font = "600 12px system-ui,sans-serif";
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
      const limited = delayed || loadFailed || feedGap;
      // Say why coverage is limited: a stale snapshot and a failed feed need different responses.
      const ageText = mins => mins<90 ? `${mins} min` : `${Math.round(mins/60)} h`;
      const reasons = [
        missingPrimary.length ? `${missingPrimary.map(info=>info.name).join(", ")} unavailable` :
          feedGap ? `${relevant.length-healthy.length} feed${relevant.length-healthy.length===1?"":"s"} unavailable` : "",
        delayed ? `snapshot ${ageText(Math.round(age/6e4))} old` : "",
        loadFailed ? "latest check failed" : "",
      ].filter(Boolean);
      return {relevant, limited, text:snapshot ?
        `${limited?"Limited coverage: "+reasons.join(", "):"Coverage checked"} · ${healthy.length}/${relevant.length} feeds · ${date(snapshot.checkedAt)}` :
        loadFailed ? "Coverage unavailable" : "Checking coverage…"};
    }
    function showCoverage(element, {limited, text}) {
      element.dataset.level = limited ? "limited" : "normal";
      element.textContent = text;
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
      const assessed = snapshot?.updated || snapshot?.asOf;
      const overdue = Date.now() - Date.parse(assessed) > 7 * 36e5;
      rendering(panel, corridor ? `
        <p><strong>Desk status · ${esc(corridor.ladder || corridor.status || "Unavailable")}</strong> · Assessed ${esc(date(assessed, assessed?.length === 10 ? "day" : undefined))}${overdue ? " · assessment overdue" : ""}</p>
        ${corridor.figure ? `<p>${esc(corridor.figure)}</p>` : ""}
        <details${expanded?" open":""}><summary>Transit observations and sources</summary>
        ${latest ? `<p>Latest status on record · ${esc(date(latest.d, "day"))} · ${esc(latest.level)}. ${esc(latest.why || "")} ${latest.url ? evidenceLink("Source", latest.url) : ""}</p>` : ""}
        <p class="risk-transit-note">Observation periods and vessel classes differ. A like-for-like daily change is unavailable.</p>
        ${transits.length ? `<ul class="sit-sources">${transits.slice(0,3).map(row => `<li>${evidenceLink(row.source,row.url)} · ${esc(row.value)} ${esc(row.unit)} · ${esc(row.scope)}</li>`).join("")}</ul>` : '<p class="mute">Dated transit observations unavailable.</p>'}
        </details>
        <p><a href="#theatres/hormuz">Read the Hormuz outlook</a></p>` : '<p class="mute">The desk’s corridor assessment is unavailable.</p>');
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
        return `<li><a href="${hashFor(ev.scope,range,ev.id)}" data-watch-event="${esc(ev.id)}" class="watch-event">
          <span class="watch-event-title">${sourceTitle(lead || ev)}</span>
          <span class="watch-event-meta"><span class="watch-evidence" data-evidence="${esc(ev.status)}">${esc(evidenceLabel[ev.status] || "Report")}</span><span>${esc(lead?.publisher || scopeNames[ev.scope])}</span>
          <time>${esc(date(ev.publishedAt,ev.precision))}</time></span></a></li>`;
      }).join("")}</ul>` : `<p class="empty">${snapshot ? health.limited ? "No matching developments in the available coverage." : "No developments found in the selected window." : loadFailed ? "Developments could not be loaded." : "Loading developments…"}</p>`);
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
      showCoverage(byId("sitStatus"), health);
      $check.disabled = Boolean(loading);
      $check.textContent = loading ? "Checking…" : "Check now";

      const events = filtered(state);
      const current = events.find(ev=>ev.id===(state.id || selected)) || events[0];
      selected = current?.id;
      byId("sitCount").textContent = snapshot ? `${events.length} ${events.length===1?"event":"events"}` : "";
      rendering($list, events.length ? events.map(ev=> {
        const lead=primary(ev);
        return `<button class="sit-row" type="button" data-sit-event="${esc(ev.id)}" aria-current="${ev.id===selected}">
          <span class="sit-row-title">${sourceTitle(lead || ev)}</span>
          <span class="sit-meta"><span>${esc(scopeNames[ev.scope])}</span><span>${ev.clockLabel==="Notice record created"?"Notice ":""}${esc(date(ev.publishedAt,ev.precision))}</span>
          <span class="sit-evidence-label">${esc(evidenceLabel[ev.status])}</span><span>${ev.reports.length} linked ${ev.reports.length===1?"record":"records"}</span></span>
        </button>`;
      }).join("") : `<p class="empty">${snapshot ? limited ? "No matching events in the available coverage." : "No matching events in this window." : loadFailed ? "The event snapshot is unavailable." : "Loading developments…"}</p>`);
      const a=current && insightFor(current);
      byId("sitInsightAge").textContent = a ? methodLabel(a) : "";
      rendering(byId("sitInsight"), current ? `<div class="sit-meta" style="margin:0 0 .55rem">${esc(preparedText(a))}</div>
        ${assessmentText(current,false)}<button class="btn sm" data-sit-event="${esc(current.id)}">Open evidence</button>` :
        '<p class="mute">Select a development to see its evidence and implications.</p>');
      rendering(byId("sitCoverage"), relevant.length ? `<ul class="sit-sources">${relevant.map(info=>
        `<li>${evidenceLink(info.name,info.url)} · ${esc(sourceLabels[info.status])}
        <div class="sit-meta">${info.lastSuccessAt ? "Last success "+esc(date(info.lastSuccessAt)) : "No successful check yet"}</div></li>`).join("")}</ul>` :
        '<p class="mute">Source coverage is unavailable.</p>');
      $map.querySelectorAll("[data-sit-map]").forEach(button=>button.setAttribute("aria-pressed",
        String(button.dataset.sitMap === (state.scope === "all" ? current?.scope : state.scope))));
      if (state.id && !opened && snapshot) {
        if (current?.id === state.id) showEvent(current,false);
        else if (!visibleEvents().some(ev=>ev.id===state.id)) {
          rendering(byId("sitInsight"), '<p class="mute">This event is outside the retained history. Select another development to continue.</p>');
        }
      }
    }
    function showEvent(event, push) {
      if (!eventAllowed(event)) return;
      let state = locationState();
      if (push) {
        selected=event.id;
        history.pushState({situationEvent:event.id},"",hashFor(state.scope,state.window,event.id));
      }
      opened=event.id;
      state=locationState();
      const href = new URL(hashFor(state.active ? state.scope : event.scope,state.active ? state.window : $watchWindow.value,event.id),location.href).href;
      const a=insightFor(event), prepared=preparedText(a);
      const reports = [...event.reports].sort((l,r)=>Date.parse(r.publishedAt)-Date.parse(l.publishedAt));
      openDrawer("Event evidence", `<div class="sit-meta"><span>${esc(scopeNames[event.scope])}</span>
        <span class="sit-evidence-label">${esc(evidenceLabel[event.status])}</span></div>
        <h2 class="rt" id="drT">${sourceTitle(primary(event) || event)}</h2>
        <p class="sit-meta">${eventClocks(event)}</p>
        <section class="bsec sit-drawer-lead"><h3>${a ? esc(methodLabel(a)) : "Assessment"}</h3>
          ${prepared ? `<p class="sit-meta">${esc(prepared)}</p>` : ""}
          <div class="sit-assessment">${assessmentText(event,true)}</div>
        </section>
        ${scenarioWatch(event.scope)}
        <section class="bsec"><h3>Reporting timeline</h3><ul class="rel sit-event-reports">${reports.map(row=>
          `<li>${evidenceLink(row.title,row.url)}<div class="sit-meta">${esc(row.publisher)} · ${row.clockLabel==="Notice record created"?"Notice created ":"Published "}${evidenceTime(row.publishedAt,row.precision) || "Time unavailable"}
          ${row.kind==="official" ? " · Official record" : row.origin ? " · Origin "+esc(row.origin) : ""}</div>
          ${row.eventAt ? `<p class="note">Incident time reported by UKMTO ${esc(date(row.eventAt))}</p>` : ""}
          ${row.excerpt ? `<p class="note"${row.language==="ar"?' lang="ar" dir="rtl"':""}>${esc(row.excerpt)}</p>` : ""}</li>`).join("")}</ul></section>
        <div class="acts2"><button class="btn" id="sitCopyLink" type="button">Copy event link</button>
        ${reportNewsLink(primary(event)?.title || event.title,href)}
        <a class="btn" href="${event.scope==="sanctions"?"#wires":"#theatres/"+event.scope}">${event.scope==="sanctions"?"Open wires":"Open theatre context"}</a></div>`,true);
      byId("sitCopyLink").addEventListener("click",()=>copyText(href));
      if (push) {
        $list.querySelectorAll("[aria-current]").forEach(button => button.setAttribute("aria-current",String(button.dataset.sitEvent===event.id)));
      }
    }
    async function refresh() {
      if (loading) return loading;
      lastAttempt=Date.now();
      loading=(async()=>{
        const cache = dataRequest("data/situation-assessments.json").then(data=>{
          if (data?.version===1 && data.entries && typeof data.entries==="object") assessments=data.entries;
        }).catch(()=>{});
        const results=await Promise.allSettled([dataRequest("data/situation.json"),...(validUrl(target)?[dataRequest(target)]:[])]);
        const candidates=results.flatMap(result=>result.status==="fulfilled" && result.value?.version===1 &&
          Array.isArray(result.value.events) && result.value.sources ? [result.value] : []);
        candidates.sort((a,b)=>Date.parse(b.checkedAt)-Date.parse(a.checkedAt));
        await Promise.all([cache,refreshEditorial()]);
        loadFailed=!candidates.length;
        if (candidates[0] && (!snapshot || Date.parse(candidates[0].checkedAt)>=Date.parse(snapshot.checkedAt))) snapshot=candidates[0];
      })();
      render();
      try {await loading;} finally {loading=null;render();}
    }
    function filterChanged() {
      selected=null;
      history.replaceState(null,"",hashFor($scope.value,$window.value));
      render();
    }
    function enter() {
      const situationActive = locationState().active;
      if (!situationActive && !homeActive()) {
        clearInterval(nextLoad);
        nextLoad=null;
        return;
      }
      if (situationActive && !$mapPanel.dataset.initialized) {
        $mapPanel.dataset.initialized="true";
        if (matchMedia("(max-width:760px)").matches) $mapPanel.open=false;
      }
      if (situationActive && !geo) dataRequest("mena-geo.json").then(data => {geo=data;drawMap();}).catch(()=>{});
      render();
      renderHormuz();
      if (!snapshot || Date.now()-lastAttempt>300000) refresh();
      if (!nextLoad) nextLoad=setInterval(()=>{if (!document.hidden) refresh();},300000);
    }

    new ResizeObserver(drawMap).observe($map);
    $mapPanel.addEventListener("toggle",drawMap);
    $scope.addEventListener("change",filterChanged);
    $window.addEventListener("change",filterChanged);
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
      watchScope = button.dataset.watchScope;
      $watchScopes.querySelectorAll("button").forEach(control=>control.setAttribute("aria-pressed",String(control===button)));
      if (watchScope === "sanctions") $watchWindow.value = "7d";
      filterWatch(true);
    });
    byId("riskEvents").addEventListener("click",event=>{
      const link = event.target.closest("[data-watch-event]");
      if (!link || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
      const result = visibleEvents().find(row=>row.id===link.dataset.watchEvent);
      if (!result) return;
      event.preventDefault();
      showEvent(result,false);
    });
    document.addEventListener("mena:desk-updated",renderHormuz);
    document.addEventListener("mena:editorial-updated",render);
    $map.addEventListener("click",e=>{
      const marker=e.target.closest("[data-sit-map]");
      if (!marker) return;
      $scope.value=marker.dataset.sitMap;
      filterChanged();
    });
    document.addEventListener("click",e=>{
      const button=e.target.closest("[data-sit-event]");
      if (!button) return;
      const ev=visibleEvents().find(x=>x.id===button.dataset.sitEvent);
      if (ev) showEvent(ev,true);
    });
    document.addEventListener("situation:closed",event=>{
      const id=opened;
      opened=null;
      if (event.detail?.navigating) return;
      const state=locationState();
      if (id && state.id===id) {
        if (history.state?.situationEvent===id) history.back();
        else history.replaceState(null,"",hashFor(state.scope,state.window));
      }
    });
    addEventListener("hashchange",enter);
    document.addEventListener("visibilitychange",()=>{
      if (!document.hidden && (locationState().active || homeActive()) && Date.now()-lastAttempt>=300000) refresh();
    });
    enter();
  };
})();
