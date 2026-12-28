(() => {
  "use strict";
  // Exposure lens: pick countries, sectors and chokepoints, get the score and its change, the profile
  // exposure fields, per-case impacts, dated shipping data, historical baselines and wire events.
  // Each input retains its own timestamp. No derived exposure enters the published risk grade.
  // Mounts into #exposureMount (created by the shell); no-ops when it is absent.
  const SEL_KEY = "menaExposure.v1", WATCH_KEY = "menaWatchlist.v1";
  const SECTORS = ["Banks", "Deals", "FX", "Sovereigns"];
  const CHOKES = [["hormuz","Hormuz"],["babelmandeb","Bab el-Mandeb"],["suez","Suez Canal"]];
  let oil,bypass,flows,regional,calendarFeed,quotes;
  const WIN72 = 72 * 3600e3;
  let mount = null, desk = null, feed = null, loading = null, loadError = false, sel = null, wired = false;

  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const safeUrl = raw => { try { const u = new URL(raw); return u.protocol === "https:" || u.protocol === "http:" ? u.href : ""; } catch { return ""; } };
  const lsGet = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
  const num = v => Number.isFinite(Number(v)) && v !== null && v !== "" ? Number(v) : null;
  const re = term => new RegExp("(^|[^a-z0-9])" + String(term).replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "([^a-z0-9]|$)", "i");
  const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const short = ms => Number.isFinite(ms) ? `${new Date(ms).getUTCDate()} ${MONTHS[new Date(ms).getUTCMonth()]}` : "";
  // Desk dates arrive as "29 Nov 2026" or ISO strings.
  const parseDate = value => {
    const m=String(value||"").match(/^(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})$/);
    if(!m)return Date.parse(value||"");
    const month=MONTHS.findIndex(x=>x.toLowerCase()===m[2].toLowerCase());
    return month<0?NaN:Date.UTC(+m[3],month,+m[1]);
  };
  const sd = d => short(parseDate(d)) || String(d || "");


  // ----- provenance (shared helper when present, plain text otherwise) -----
  function prov(date,key) {
    const dated=window.MenaProv?.stale(key,date)==="dated";
    return `<span class="assessment-date${dated?" dated":""}">${esc(window.MenaProv?.assessment(key,date)||"Date unavailable")}</span>`;
  }

  // ----- data -----
  const siteJson = (path, maxAgeMs) => {
    if (typeof window.menaSiteJson === "function") return window.menaSiteJson(path, {maxAgeMs});
    return fetch(path, {cache:"no-cache"}).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
  };
  function load() {
    if (loading) return loading;
    const files=["desk","feed","hormuz-exposure","bypass-routes","portwatch","calendar","calendar-regional","market-quotes"];
    loading = Promise.allSettled(files.map(name=>siteJson("data/"+name+".json",60000))).then(results=>{
      [desk,feed,oil,bypass,flows,calendarFeed,regional,quotes]=results.map(r=>r.status==="fulfilled"?r.value:null);
      loadError = !desk?.cols;
    }).finally(()=>{ loading=null; });
    return loading;
  }
  const col = (name) => arr(desk?.cols?.[name]).filter(r=>Array.isArray(r)&&r[1]);
  function scorecard() {
    const cards = col("scorecards");
    return MenaCountryRisk.validRelease(Array.isArray(cards) && cards.find(row => row?.[0] === "latest")?.[1]);
  }
  const profiles = () => MenaCountryRisk.profileViews(col("profiles"));
  const scenarioSets = () => col("scenarios").map(([id, s]) => ({...s,id}));

  const arr = v => Array.isArray(v) ? v : [];
  const unique = values => [...new Set(values)];
  const date = stamp => esc(window.MenaProv.fmtFull(stamp) || "Date unavailable");
  const link = (url,title) => safeUrl(url) ? `<a href="${esc(safeUrl(url))}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>` : "";
  const row = (name,id) => col(name).find(r=>r[0]===id)?.[1];
  const snapshot = () => row("snapshot","latest");
  const routes = () => sel.chokes.length ? sel.chokes : CHOKES.map(([id])=>id);
  const routeInfo = {
    hormuz:["Strait of Hormuz","Check loadings and usable pipeline access before inferring export losses. Importers face freight and energy costs.","iran"],
    babelmandeb:["Bab el-Mandeb Strait","Check diversions, freight and insurance. A voyage from Yanbu to Asia may still depend on the southern Red Sea.","redsea"],
    suez:["Suez Canal","Check transit receipts and vessel mix for Egypt. An open canal can still lose traffic to Cape diversions.","redsea"]
  };
  const routeTerms={hormuz:/\bHormuz\b/i,babelmandeb:/\bBab[ -](?:al|el)[ -]Mand[ae]b\b/i,suez:/\bSuez(?: Canal)?\b/i};
  function routeSection(){
    const snap=snapshot();
    const cards=routes().map(id=>{
      const [name,channel,set]=routeInfo[id], point=snap?.chokepoints?.[id];
      const state=MenaCountryRisk.routeReading(snap,id);
      const observation=arr(flows?.rows).find(x=>x?.name===name);
      const available=Number.isInteger(observation?.current) && observation.current>=0 && parseDate(flows?.through)<=Date.now() && Date.now()-parseDate(flows.through)<14*864e5;
      const diversion=id==="hormuz"?null:arr(arr(bypass?.groups).find(g=>g?.around==="Red Sea and Suez")?.routes)
        .find(r=>r?.name===(id==="suez"?"SUMED Pipeline":"Cape of Good Hope"));
      const sources=arr(point?.criteria).map(r=>link(r?.url,r?.t)).filter(Boolean);
      const stories=wireRows().filter(({it})=>routeTerms[id].test([it.title,...arr(it.entities)].join(" ")));
      return `<article class="ex-route" data-route="${id}">
        <div class="ex-line"><b>${esc(name)}</b><strong data-ladder="${state.value?esc(point.ladder):""}">${state.value?esc(point.ladder):"Unavailable"}</strong></div>
        <div class="ex-note">${state.reason?esc(state.reason):"Reviewed"} · ${date(state.stamp)}</div>
        <p>${available?`<b>${observation.current}</b> ships with signals on, week to ${date(flows.through)}${observation.usual>0?`, ${Math.round(observation.current/observation.usual*100)}% of ${esc(observation.usualYear)}`:""}${flows.ok===false?". The latest check of this source failed":""}`:"Weekly transits unavailable"}</p>
        <p>${esc(channel)}</p>
        <div class="ex-line"><a href="#scenarios?set=${set}">${set==="iran"?"Iran":"Red Sea"} scenarios →</a>
        ${state.value?`<button class="ex-chip" data-route-alert="choke:${id}" aria-label="Set alert for ${esc(name)}">Set alert</button>`:""}</div>
        <details><summary>Evidence and route news (${stories.length})</summary>
        ${point?.figure&&state.value?`<p>${esc(point.figure)}</p>`:""}
        ${sources.length?`<ul>${sources.map(x=>`<li>${x}</li>`).join("")}</ul>`:"No direct route references."}
        ${diversion?`<p><b>${esc(diversion.name)}</b> · ${esc(diversion.carries)} · ${date(diversion.asOf)}<br>${esc(diversion.limit)} ${arr(diversion.sources).map(r=>link(r?.[1],r?.[0])).join(" · ")}</p>`:""}
        <p>${wireHealth()} · Route mentions, past 72 hours</p>${storyList(stories)}</details>
      </article>`;
    }).join("");
    const obs=MenaObservations.evaluate(MenaObservations.futures(MenaObservations.quote(null,quotes?.BZ)));
    const quote=Number.isFinite(obs.value)?`${obs.usable?"Delayed":esc(obs.status)} · ${obs.value.toFixed(2)} USD/bbl · ${date(obs.observedAt)}`:"Unavailable";
    return `<div class="ex-path"><div class="ex-line"><h3>Route conditions</h3><a href="#markets/chokepoints">Compare shipping measures →</a></div>
    <div class="ex-routes">${cards}</div><p class="ex-note">${link("https://portwatch.imf.org/","IMF PortWatch")} counts can miss vessels with transmitters off. Counts measure traffic, not cargo volume. Route alerts track the reviewed status on a four-step scale.</p>
      <details class="ex-market"><summary>Brent futures · ${quote}</summary>
      <p>${esc(obs.source)}. Compare the benchmark with actual export loadings or import costs. A higher futures price alone cannot establish a revenue gain.</p>
      <a href="#markets/commodities">Energy prices →</a> · <a href="#markets/breakevens">Fiscal assumptions →</a> · <a href="#markets/indices">Equities →</a></details></div>`;
  }
  function channelText(p,k){
    const ev=p?.exposureEvidence?.[k], label=k==="hormuz"?"Hormuz":k==="redsea"?"Red Sea corridor":"Oil price";
    const refs=arr(ev?.refs).map(r=>link(r?.url,r?.publisher||r?.title||"Source")).filter(Boolean);
    const basis=ev?ev.basisAt:p?.assessedAt||p?.asOf;
    let text=p?.exposure?.[k];
    if(ev?.status==="withdrawn")text="Source withdrawn pending review";
    else if(!text||ev?.status==="unavailable")text="No assessment";
    else if(!Number.isFinite(parseDate(basis))||parseDate(basis)>Date.now()||
      Date.now()-parseDate(basis)>30*864e5)text="Profile unavailable for current use";
    return `<div><b>${label}</b> ${esc(text)}${ev?.status==="carried"?" · Carried forward · "+date(ev.basisAt):""}
      ${refs.length&&["carried","cited"].includes(ev?.status)?`<small>${date(ev.supportedOn)} · ${refs.join(" · ")}</small>`:""}</div>`;
  }
  function baseline(id){
    if(!routes().includes("hormuz"))return "";
    const record=arr(oil?.countries).find(c=>c?.id===id);
    if(!(Number.isFinite(record?.total)&&record.total>=0&&oil.unit==="mb/d"&&Number.isInteger(oil.year)&&safeUrl(oil.source?.url)))return "";
    const route=arr(arr(bypass?.groups).find(g=>g?.around==="Strait of Hormuz")?.routes)
      .find(r=>r.carries===({SA:"Saudi crude",AE:"UAE crude",IQ:"Iraqi crude",IR:"Iranian crude"})[id]);
    return `<details><summary>${oil.year} oil via Hormuz · ${record.total.toFixed(2)} mb/d</summary>
      <p>${link(oil.source.url,oil.source.title)} · Million barrels per day of crude and products. Historical baseline only.</p>
      ${record.lng?`<p>LNG · ${esc(record.lng)}</p>`:""}
      ${route?`<p>${esc(route.name)} · ${esc(route.carries)} · capacity ${esc(route.capacity)}. Reported ${date(route.asOf)} · ${esc(route.now)}. ${esc(route.limit)}</p>
      ${arr(route.sources).map(r=>link(r?.[1],r?.[0])).join(" · ")}`:"<p>No alternate capacity verified here.</p>"}</details>`;
  }
  function exposureCell(c,p){
    const stamp=p?.assessedAt||p?.asOf;
    const keys=unique(routes().map(id=>id==="hormuz"?"hormuz":"redsea").concat("oilPrice"));
    const refs=arr(p?.sources).map(r=>link(r?.url,r?.t||"Source")).filter(Boolean);
    const recent=wireRows().filter(({t,it})=>t>parseDate(stamp)&&arr(it.countries).includes(c.id));
    const valid=arr(p?.whatMoves).length||arr(p?.watch).length||refs.length;
    return `<div class="ex-note">Profile · ${prov(stamp,"profiles")}</div>
      ${p?.profileNotice?`<p class="ex-note">${esc(p.profileNotice)}</p>`:""}
      ${keys.map(k=>channelText(p,k)).join("")}
      ${keys.some(k=>p?.exposure?.[k]&&!arr(p.exposureEvidence?.[k]?.refs).length)?'<small>Profile judgment · one or more channels lack a direct citation.</small>':""}
      ${baseline(c.id)}
      ${valid?`<details><summary>Drivers and watch points</summary>
      ${arr(p.whatMoves).map(w=>`<p><b>${esc(w?.driver)}</b> · ${esc(w?.sensitivity)} sensitivity<br>${esc(w?.why)}</p>`).join("")}
      ${arr(p.watch).map(w=>`<p>${esc(w)}</p>`).join("")}
      <small>Profile sources cover the wider assessment.</small>${refs.map(l=>`<p>${l}</p>`).join("")}</details>`:""}
      ${recent.length?`<details><summary>${recent.length} linked since profile review · 72h wire</summary>${storyList(recent)}</details>`:""}`;
  }
  // Compare releases by assessment day. Rounding differences on the same day
  // must never create a change or move the reference date.
  function previous(set, read) {
    const asOf=parseDate(set.asOf);
    if(!Number.isFinite(asOf))return null;
    const day=Math.floor(asOf/86400000);
    let base=null;
    for(const row of arr(set.history)){
      if(!row?.p||Object.keys(row.p).length!==set.cases.length||
        !set.cases.every(c=>Number.isFinite(row.p[c.id])&&row.p[c.id]>=0&&row.p[c.id]<=100)||
        Math.abs(Object.values(row.p).reduce((a,b)=>a+b,0)-100)>1e-6)continue;
      const at=parseDate(row.d),value=num(read(row));
      if(value!=null&&Math.floor(at/86400000)<day&&(!base||at>base.at))base={at,value,since:row.d};
    }
    return base;
  }
  // ----- selection -----
  function watchlist() { const w = lsGet(WATCH_KEY); return w && typeof w === "object" ? w : {}; }
  const GCC = ["AE", "SA", "QA", "KW", "OM", "BH"];
  const hidden = () => !!mount?.closest("[hidden]");
  function normalize(input){
    return {
      countries:unique(arr(input.countries).map(x=>String(x).toUpperCase()).filter(id=>/^[A-Z]{2}$/.test(id))),
      sectors:unique(arr(input.sectors).filter(s=>SECTORS.includes(s))),
      chokes:unique(arr(input.chokes||input.chokepoints).flatMap(k=>k==="redsea"?["babelmandeb","suez"]:[k]).filter(k=>CHOKES.some(([id])=>id===k)))
    };
  }
  function ensureSel() {
    // The GCC default is applied once the view is actually showing, so a hidden mount does no work.
    if (sel?.pendingDefault && !hidden()) { sel.countries = GCC.slice(); sel.isDefault = true; delete sel.pendingDefault; }
    if (sel) return sel;
    const saved = lsGet(SEL_KEY);
    const w = watchlist();
    if (saved && typeof saved === "object" && Array.isArray(saved.countries)) {
      sel=normalize(saved);
    } else {
      sel=normalize(w);
      // Nothing stored and no watchlist countries: show the GCC six so the first paint is the table, not an empty hint.
      if (!sel.countries.length) { if (hidden()) sel.pendingDefault = true; else { sel.countries = GCC.slice(); sel.isDefault = true; } }
    }
    return sel;
  }
  function save(){
    lsSet(SEL_KEY, {countries:sel.countries,sectors:sel.sectors,chokes:sel.chokes});
    if(location.hash.startsWith("#exposure?")){
      history.replaceState(history.state,"","#exposure");
      lastHash="#exposure";
    }
  }

  // ----- sections -----
  function nameHit(text, c, profile) {
    const terms = [c.name, ...arr(profile?.keywords)].filter(t => t && String(t).length > 2);
    return terms.some(t => re(t).test(text));
  }
  function countryTable(cs, sc, profs) {
    const hasHistory=cs.some(c=>sc&&MenaCountryRisk.change(sc,c));
    const rows = cs.map(c => {
      const p = profs[c.id], now = MenaCountryRisk.score(sc,c), d = sc&&MenaCountryRisk.change(sc,c);
      const dTxt = d == null ? `<span class="mute" title="Needs at least two dated observations">n/a</span>`
        : d.delta === 0 ? `<span class="mute">0.0 since ${esc(sd(d.since))}</span>`
        : `<span class="${d.delta > 0 ? "up" : "dn"}" title="Higher score means more risk">${d.delta > 0 ? "▲ +" : "▼ "}${d.delta.toFixed(1)}</span> <span class="mute">since ${esc(sd(d.since))}</span>`;
      const dimTxt = MenaCountryRisk.dimensions(sc).map(k => num(c[k]) == null ? "" : `<span class="ex-dim" title="${MenaCountryRisk.label(c[k])}">${esc(MenaCountryRisk.names[k]||k)} <b>${esc(c[k])}</b></span>`).join("");
      return `<tr><th scope="row"><a href="#scorecards/${esc(c.id)}">${esc(c.name)}</a></th>
        <td class="n" title="${MenaCountryRisk.label(now)}">${now == null ? "n/a" : now.toFixed(1)}</td>${hasHistory?`<td class="ex-change">${dTxt}</td>`:""}
        <td class="dims"><div class="ex-dims">${dimTxt}</div></td>
        <td class="ex-detail">${exposureCell(c,p)}</td></tr>`;
    }).join("");
    return `<section class="ex-sec" data-desk="scores" data-prov="automated"><h3>Country exposure · scores ${prov(sc?.asOf, "scores")}</h3>
      <div class="ex-scroll"><table class="ex-table"><thead><tr><th>Country</th><th class="n">Score / 10</th>${hasHistory?"<th>Change</th>":""}<th>Dimensions, each / 10</th><th>Exposure</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
  }
  function caseDelta(set, c) {
    const base=previous(set,row=>row.p?.[c.id]);
    return base&&num(c.prob)!=null?{delta:c.prob-base.value,since:base.since}:null;
  }
  function scenarioSection(cs, profs) {
    const sectors = sel.sectors.length ? sel.sectors : SECTORS;
    const focus=new Set(routes().map(id=>routeInfo[id][2]));
    const sets = scenarioSets().filter(set=>focus.has(set.id));
    if (!sets.length) return `<section class="ex-sec"><h3>Scenario impacts, region-wide</h3><p class="mute">Scenario data unavailable.</p></section>`;
    const html = sets.map(set => {
      const stamp=set.assessedAt||set.asOf, oddsAge=Date.now()-parseDate(stamp), textAge=Date.now()-parseDate(set.textAssessedAt);
      const casesList=arr(set.cases);
      const valid=casesList.length===3&&["base","esc","settle"].every(id=>casesList.some(c=>c?.id===id))&&casesList.every(c=>c?.id&&c.name&&Number.isFinite(c.prob)&&c.prob>=0&&c.prob<=100)&&
        new Set(casesList.map(c=>c.id)).size===casesList.length&&Math.abs(casesList.reduce((a,c)=>a+c.prob,0)-100)<1e-6;
      const impactOk=textAge>=0&&textAge<=7*864e5;
      const head=`<h4><a href="#scenarios?set=${esc(set.id)}">${esc(set.title||set.id)} →</a> ${esc(set.horizon)} ${esc(window.scenarioCondition?.(set))}</h4>
        <p class="ex-note">Odds · ${date(stamp)} · Impact text · ${date(set.textAssessedAt)}${impactOk?"":" · Outdated or undated impacts withheld"}</p>`;
      if(!valid||!(oddsAge>=0&&oddsAge<=48*3600e3))return `<div class="ex-set">${head}<p>${oddsAge>48*3600e3?"Outdated forecast":"Forecast unavailable"}</p></div>`;
      const cases = [...casesList].sort((a, b) => (b.prob || 0) - (a.prob || 0));
      const rows = cases.map(c => {
        const d = caseDelta(set, c);
        const dTxt = d == null || d.delta === 0 ? "" : `<span class="${d.delta > 0 ? "up" : "dn"}">${d.delta > 0 ? "+" : ""}${d.delta} ${Math.abs(d.delta) === 1 ? "pt" : "pts"} since ${esc(sd(d.since))}</span>`;
        const cells = !impactOk?"":sectors.map(s => {
          const text = c.impact?.[s];
          if (!text) return `<div><b>${esc(s)}</b> <span class="mute">Not covered in this case</span></div>`;
          const hits = cs.filter(k => re(k.name).test(text));
          return `<div><b>${esc(s)}</b> ${esc(text)}${hits.length ? ` <span class="ex-hit">Mentions ${hits.map(h => esc(h.name)).join(", ")}</span>` : ""}</div>`;
        }).join("");
        return `<li><div class="ex-case"><span class="ex-bar" style="--w:${Math.max(0, Math.min(100, c.prob || 0))}%"></span><b>${esc(c.name)}</b> <span class="n">${esc(c.prob)}%</span> ${dTxt}</div>${cells}</li>`;
      }).join("");
      return `<div class="ex-set">${head}<ol class="ex-cases">${rows}</ol></div>`;
    }).join("");
    return `<section class="ex-sec" data-desk="scenarios" data-prov="automated"><h3>Scenario impacts, region-wide</h3>
      <p class="ex-note">Written for the region, so the text is the same whichever countries you select. Passages that mention a selected country are marked. Showing ${sel.sectors.length ? esc(sel.sectors.join(", ")) : "all sectors"}. These describe what each case would do. They are not forecasts.</p>${html}</section>`;
  }
  function wireHealth(){
    if(!Array.isArray(feed?.events))return "Wire unavailable";
    const checked=feed.lastSuccessfulCheck||feed.updated;
    const elapsed=Date.now()-parseDate(checked);
    const limited=!feed.events.length||!(elapsed>=0&&elapsed<=1200000)||feed.coverage?.servedStale||["partial","unavailable"].includes(feed.coverage?.state);
    return (limited?"Limited coverage":"Wire checked")+" · "+date(checked);
  }
  function wireRows(){
    const now=Date.now();
    return arr(feed?.events).map(it=>({it,t:Date.parse(it?.newFactAt||it?.first)}))
      .filter(({it,t})=>it?.title&&it.digestEligible!==false&&MenaStoryLinks.storyHref(it.eventId)&&t>=now-WIN72&&t<=now)
      .sort((a,b)=>b.t-a.t);
  }
  function storyList(list){
    const rows=list.map(({it,t,hit})=>`<li><a href="${MenaStoryLinks.storyHref(it.eventId)}">${esc(it.title)}</a>
      <small>${date(new Date(t).toISOString())} · ${esc(it.evidence?.label||"Reported")}${hit?" · "+esc(hit.join(", ")):""}</small></li>`);
    return `<ul class="ex-list">${rows.slice(0,5).join("")}</ul>`+(rows.length>5?`<details><summary>Show ${rows.length-5} more</summary><ul class="ex-list">${rows.slice(5).join("")}</ul></details>`:"");
  }
  function eventSection(cs){
    const list=wireRows().map(r=>({...r,hit:cs.filter(c=>arr(r.it.countries).includes(c.id)).map(c=>c.id)})).filter(r=>r.hit.length);
    return `<section class="ex-sec ex-wire"><h3>Country-linked stories · ${list.length} in 72h</h3>
      <p class="ex-note">${wireHealth()}. Latest new facts on the available wire. Country tags include reactions abroad. Reports may overlap.</p>
      ${list.length?storyList(list):"<p>No matching stories in the available data.</p>"}</section>`;
  }
  function triggerSection(cs,profs){
    const today=new Date(Date.now()+4*3600e3).toISOString().slice(0,10);
    const selected=new Set(cs.flatMap(c=>arr(profs[c.id]?.conflictProximity).map(x=>x?.theatre)));
    const seen=new Set(), list=[];
    const calendar=row("events","upcoming");
    const entries=[...arr(regional),...arr(calendarFeed?.items),...arr(calendar?.items),
      ...scenarioSets().flatMap(set=>arr(set.keyDates).map(k=>({...k,title:k?.label,source:set.title})))];
    for(const item of entries){
      if(!item?.title||!/^\d{4}-\d\d-\d\d$/.test(item.date)||!Number.isFinite(parseDate(item.date))||
        new Date(parseDate(item.date)).toISOString().slice(0,10)!==item.date||(item.endDate||item.date)<today||
        parseDate(item.date)>parseDate(today)+30*864e5||["cancelled","canceled"].includes(item.status))continue;
      const title=item.title, key=item.date+title.toLowerCase().trim();
      if(seen.has(key))continue;
      const hits=cs.filter(c=>nameHit(title,c,profs[c.id])).map(c=>c.id);
      const route=routes().find(id=>routeTerms[id].test(title));
      const why=hits.length?"Country match · "+hits.join(", "):route?routeInfo[route][0]:
        selected.has(item.theatre)?"Regional · "+item.theatre:"";
      if(!why)continue;
      seen.add(key);
      list.push({...item,why});
    }
    const rows=list.sort((a,b)=>a.date.localeCompare(b.date)).slice(0,8).map(o=>`<li>${date(o.date)} · ${esc(o.status||"Date to verify")} · ${link(o.url,o.title)||esc(o.title)}
      <small>${esc(o.source||"Desk calendar")} · ${esc(o.why)}</small></li>`).join("");
    return `<section class="ex-sec" data-desk="events"><h3>Upcoming checks · 30 days</h3>
      <p class="ex-note">${calendarFeed?.checkedAt?"Calendar checked "+date(calendarFeed.checkedAt):"Calendar check unavailable"}${!Array.isArray(regional)?" · regional data unavailable":""} · <a href="#markets/calendar">Full calendar →</a></p>
      ${rows?`<ul class="ex-list">${rows}</ul>`:"No matching dates in available calendars."}</section>`;
  }

  function chips(label, group, items, active) {
    return `<div class="ex-pick" role="group" aria-label="${esc(label)}"><span class="ex-lab">${esc(label)}</span>${items.map(([id, name]) =>
      `<button type="button" class="ex-chip" data-ex="${group}" data-id="${esc(id)}" aria-pressed="${active.includes(id)}">${esc(name)}</button>`).join("")}</div>`;
  }
  const detailKey=el=>[el.closest("[data-route]")?.dataset.route,el.closest("tr")?.querySelector("th")?.textContent,el.textContent].join("|");
  function render() {
    if (!mount) return;
    ensureSel();
    if (loading && !desk) { mount.innerHTML = `<p class="mute">Loading exposure data…</p>`; return; }
    if(!desk&&!loadError){mount.textContent="Loading exposure data…";return;}
    lastRenderedHash=location.hash;
    const sc = scorecard();
    if(loadError){mount.innerHTML='<p class="mute">Desk unavailable. Retry Exposure when data returns.</p>';return}
    const profs=profiles();
    const cards=arr(sc?.countries);
    const all=[...cards,...Object.values(profs).filter(p=>!cards.some(c=>c.id===p.id)).map(p=>({id:p.id,name:p.name||p.id}))];
    const chosen=sel.countries.map(id=>all.find(c=>c.id===id)).filter(Boolean);
    const missing=sel.countries.filter(id=>!cards.some(c=>c.id===id));
    const w=normalize(watchlist()), wc=w.countries.filter(id=>all.some(c=>c.id===id));
    const canWatch=wc.length||w.chokes.length||w.sectors.length;
    const body = chosen.length ? countryTable(chosen,sc,profs)+eventSection(chosen)+scenarioSection(chosen,profs)+triggerSection(chosen,profs)
      : `<p class="mute ex-empty">Select one or more countries${wc.length ? ", or use your watchlist," : ""} to see exposure.</p>`+scenarioSection([],profs);
    const expanded=new Set([...mount.querySelectorAll("details[open]>summary")].map(detailKey));
    mount.innerHTML = `<div class="ex" data-ex-root>
      <div class="ex-filters"><div class="ex-head"><h2 class="watch-sr">Selection</h2><p class="ex-scope" role="status"><b>Showing</b> ${chosen.length ? esc(chosen.map(c => c.name).join(", ")) : "no countries"} · ${sel.sectors.length ? esc(sel.sectors.join(", ")) : "all sectors"} · ${sel.chokes.length ? esc(CHOKES.filter(c => sel.chokes.includes(c[0])).map(c => c[1]).join(" and ")) + " exposure" : "all routes"}</p>
        <button type="button" class="ex-chip" data-ex-act="gcc">GCC</button>
        <button type="button" class="ex-chip" data-ex-act="watch"${canWatch ? "" : " disabled"} title="${canWatch ? "Use countries, sectors and routes from watchlist" : "No matching watchlist entries"}">Use my watchlist</button>
        <button type="button" class="ex-chip" data-ex-act="clear"${sel.countries.length||sel.sectors.length||sel.chokes.length ? "" : " disabled"}>Clear</button></div>
      ${chips("Countries", "countries", all.map(c => [c.id, c.name]), sel.countries)}
      ${chips("Sectors", "sectors", SECTORS.map(s => [s, s]), sel.sectors)}
      ${chips("Chokepoints", "chokes", CHOKES, sel.chokes)}
      <details class="ex-note"><summary>How selections work</summary>Countries set the score table, the wire and the dated triggers. Sectors set which scenario impacts are listed. Routes select shipping checks and relevant scenarios. Bab el-Mandeb and Suez share the broader Red Sea profile. These judgments do not change country scores.</details></div>
      ${missing.length ? `<p class="ex-note" role="status">Risk scores unavailable for ${esc(missing.join(", "))}.</p>` : ""}
      ${routeSection()}${body}</div>`;
    for(const el of mount.querySelectorAll("details>summary"))if(expanded.has(detailKey(el)))el.parentElement.open=true;
  }
  function onClick(e) {
    const act = e.target.closest("[data-ex-act]");
    if (act && mount.contains(act)) {
      if (act.dataset.exAct === "gcc") sel.countries=GCC.slice();
      else if (act.dataset.exAct === "clear") sel = {countries: [], sectors: [], chokes: []};
      else if (act.dataset.exAct === "watch") sel=normalize(watchlist());
      save(); render(); return;
    }
    const b = e.target.closest("[data-ex]");
    if (!b || !mount.contains(b)) return;
    sel.isDefault = false;
    const list = sel[b.dataset.ex], i = list.indexOf(b.dataset.id);
    if (i >= 0) list.splice(i, 1); else list.push(b.dataset.id);
    save(); render();
    mount.querySelector(`[data-ex="${b.dataset.ex}"][data-id="${CSS.escape(b.dataset.id)}"]`)?.focus();
  }

  const CSS_TEXT = `
.ex-path{margin:16px 0}
.ex-line{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px}
.ex-routes{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,275px),1fr));gap:12px;margin:8px 0}
.ex-route{padding:12px;border:1px solid var(--line);border-radius:8px;background:var(--panel);min-width:0}
.ex-route p{margin:8px 0;line-height:1.4}
.ex-route strong{color:var(--data)}
.ex-route details,.ex-detail details{border-top:1px solid var(--line);margin-top:8px}
.ex summary{cursor:pointer;color:var(--data);padding:6px 0}
.ex small{display:block;color:var(--mute);font-size:var(--fs-sm)}
.ex .ex-detail>div{margin-bottom:4px}
.ex .ex-detail,.ex .ex-route,.ex .ex-list{overflow-wrap:anywhere;white-space:normal}
.ex{font-size:var(--fs-md,14px);color:var(--ink)}
.ex-head{display:flex;flex-wrap:wrap;align-items:center;gap:8px 8px;margin-bottom:var(--sp-2,8px)}.ex-head h2{margin:0;font-size:var(--fs-lg,16px);margin-right:4px}
.ex-pick{display:flex;flex-wrap:wrap;align-items:center;gap:4px;margin:4px 0}.ex-lab{min-width:84px;color:var(--mute);font-size:var(--fs-sm,12px)}
.ex-chip{min-height:28px;padding:0 8px;border:1px solid var(--line);border-radius:var(--radius,8px);background:var(--panel);color:var(--ink);font:inherit;font-size:var(--fs-sm,12px);cursor:pointer}
.ex-chip[aria-pressed="true"]{background:color-mix(in srgb,var(--data) 14%,var(--panel));border-color:var(--data);color:var(--data)}
.ex-chip:disabled{opacity:.5;cursor:default}
.ex-sec{margin-top:var(--sp-4,16px)}.ex-sec h3{margin:0 0 6px;font-size:var(--fs-md,14px);display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.ex-set h4{margin:8px 0 4px;font-size:var(--fs-sm,12px);display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.ex-scroll{overflow-x:auto}.ex-table{border-collapse:collapse;width:100%;min-width:640px}
.ex-table th,.ex-table td{padding:4px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-weight:400}
.ex-table thead th{font-size:var(--fs-xs,11px);color:var(--mute);font-weight:500;white-space:nowrap}.ex-table tbody th{font-weight:600;white-space:nowrap}
.ex .n{font-variant-numeric:tabular-nums;font-family:var(--font-data,var(--font-mono,ui-monospace,monospace));font-size:var(--fs-sm,12px)}.ex-table td.n,.ex-table th.n{text-align:right}
.ex .up{color:var(--bad)}.ex .down{color:var(--data)}.ex .mute{color:var(--mute)}.ex .dims{font-size:var(--fs-sm,12px);color:var(--mute)}
.ex-cases,.ex-list{list-style:none;margin:0;padding:0}.ex-cases>li{padding:6px 0;border-bottom:1px solid var(--line)}
.ex-case{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:4px;position:relative}
.ex-bar{display:inline-block;width:60px;height:6px;border-radius:var(--radius,8px);background:linear-gradient(90deg,var(--amber) var(--w),var(--line) var(--w))}
.ex-cases>li>div:not(.ex-case){margin:2px 0 0 0;line-height:1.35}.ex-hit{color:var(--amber);font-size:var(--fs-sm,12px)}
.ex-list li{padding:4px 0;border-bottom:1px solid var(--line);line-height:1.35}.ex .g{font-family:var(--font-data,var(--font-mono,ui-monospace,monospace));font-size:var(--fs-xs,11px);color:var(--mute)}
.ex-prov{display:inline-block;padding:0 8px;border:1px solid var(--line);border-radius:var(--radius,8px);font-size:var(--fs-xs,11px);font-weight:400;color:var(--mute);line-height:18px;white-space:nowrap}
.ex-prov.dated{color:var(--amber);border-color:var(--amber)}
.ex-scope{margin:0;flex:1 1 60%;font-size:var(--fs-md,14px)}.ex-dims{display:grid;grid-template-columns:repeat(3,max-content);gap:0 12px}.ex-dim{white-space:nowrap}.ex-dim b{color:var(--ink);font-family:var(--font-data)}
.ex-note{margin:6px 0 0;font-size:var(--fs-sm,12px);color:var(--mute);line-height:1.35}.ex-empty{padding:12px 0}
@media (pointer:coarse){.ex-chip{min-height:44px;padding:0 12px}}
@media (max-width:599px){.ex-lab{flex:1 0 100%}}`;

  function init() {
    mount = document.getElementById("exposureMount");
    if (!mount) return false;
    if (!document.getElementById("exposureStyle")) { const s = document.createElement("style"); s.id = "exposureStyle"; s.textContent = CSS_TEXT; document.head.appendChild(s); }
    if (!wired) {
      wired = true;
      mount.addEventListener("click", onClick);
      document.addEventListener("mena:desk-updated", () => { if (mount?.isConnected && !hidden()) refresh(); });
      document.addEventListener("mena:watchlist", () => { if (mount?.isConnected && !lsGet(SEL_KEY)) { sel = null; render(); } else if (mount?.isConnected) render(); });
      document.addEventListener("mena:view", () => { const m = document.getElementById("exposureMount"); if (m && m !== mount) { mount = m; mount.addEventListener("click", onClick); } if (mount) refresh(); });
    }
    refresh();
    return true;
  }
  let lastHash="",lastRenderedHash="";
  function refresh() {
    if (!mount || hidden()) { lastHash=""; return; }
    if(location.hash!==lastHash){
      lastHash=location.hash;
      const params=new URLSearchParams(lastHash.split("?")[1]||"");
      const route=params.get("route"),id=params.get("country");
      ensureSel();
      if(CHOKES.some(([key])=>key===route)||route==="redsea")sel.chokes=normalize({chokes:[route]}).chokes;
      if(/^[A-Z]{2}$/.test(id||"")){
        sel.countries=[id];
        if(!route)sel.chokes=[];
      }
    }
    if(!desk||lastRenderedHash!==lastHash)render();
    load().then(()=>{if(!hidden())render()});
  }
  window.MenaExposure = {refresh, select(ids) { ensureSel(); delete sel.pendingDefault; sel.countries = [...ids]; save(); if(!hidden())render(); }};

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
  // The shell may inject the mount after this script runs.
  window.addEventListener("load", () => { if (!mount) init(); });
})();
