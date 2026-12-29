(() => {
  "use strict";
  // Exposure: how far each country depends on the straits, side by side, with the reasons, dated shipping data and news behind it.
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
  /** The week's ships through a strait, or null when the count is missing or over two weeks old. */
  function strait(id){
    const row=arr(flows?.rows).find(x=>x?.name===routeInfo[id][0]), at=parseDate(flows?.through);
    return Number.isInteger(row?.current)&&row.current>=0&&at<=Date.now()&&Date.now()-at<14*864e5?row:null;
  }
  const bar=(pc,tone)=>pc==null?"":`<i class="ex-meter" aria-hidden="true" style="--w:${Math.min(100,Math.max(0,pc))}%;--c:${tone||(pc<34?"var(--bad)":pc<67?"var(--amber)":"var(--good)")}"></i>`;
  function routeSection(){
    const snap=snapshot();
    const cards=routes().map(id=>{
      const [name,channel,set]=routeInfo[id], point=snap?.chokepoints?.[id];
      const state=MenaCountryRisk.routeReading(snap,id), ship=strait(id), share=ship&&ship.usual>0?Math.round(ship.current/ship.usual*100):null;
      const diversion=id==="hormuz"?null:arr(arr(bypass?.groups).find(g=>g?.around==="Red Sea and Suez")?.routes)
        .find(r=>r?.name===(id==="suez"?"SUMED Pipeline":"Cape of Good Hope"));
      const sources=arr(point?.criteria).map(r=>link(r?.url,r?.t)).filter(Boolean);
      const stories=wireRows().filter(({it})=>routeTerms[id].test([it.title,...arr(it.entities)].join(" ")));
      return `<article class="ex-route card an-p" data-route="${id}">
        <div class="ch"><h2>${esc(name)}</h2><strong data-ladder="${state.value?esc(point.ladder):""}">${state.value?esc(point.ladder):"Unavailable"}</strong></div>
        <div class="ex-body"><p class="ex-share">${ship?`<b>${share==null?ship.current:share+"%"}</b> ${share==null?"ships with signals on":`of ${esc(ship.usualYear)} ships`}${bar(share)}<small>${ship.current} ships with signals on, week to ${esc(sd(flows.through))}${flows.ok===false?". The latest check of this source failed":""}</small>`:"Weekly transits unavailable."}</p>
        <p>${esc(channel)}</p>
        <small>${state.reason?esc(state.reason):"Status reviewed"} ${date(state.stamp)}</small>
        <div class="ex-line"><a href="#scenarios?set=${set}">${set==="iran"?"Iran":"Red Sea"} scenarios</a>
        ${state.value?`<button class="ex-chip" data-route-alert="choke:${id}" aria-label="Set alert for ${esc(name)}">Set alert</button>`:""}</div>
        <details><summary>Evidence and news (${stories.length})</summary>
        ${point?.figure&&state.value?`<p>${esc(point.figure)}</p>`:""}
        ${sources.length?`<ul>${sources.map(x=>`<li>${x}</li>`).join("")}</ul>`:"No direct route references."}
        ${diversion?`<p><b>${esc(diversion.name)}</b> · ${esc(diversion.carries)} · ${date(diversion.asOf)}<br>${esc(diversion.limit)} ${arr(diversion.sources).map(r=>link(r?.[1],r?.[0])).join(" · ")}</p>`:""}
        <p>${wireHealth()} · Route mentions, past 72 hours</p>${storyList(stories)}</details></div>
      </article>`;
    }).join("");
    const obs=MenaObservations.evaluate(MenaObservations.futures(MenaObservations.quote(null,quotes?.BZ)));
    const quote=Number.isFinite(obs.value)?`${obs.usable?"Delayed":esc(obs.status)} · ${obs.value.toFixed(2)} USD/bbl · ${date(obs.observedAt)}`:"Unavailable";
    return `<div class="ex-path"><div class="ex-routes">${cards}</div><p class="ex-note">${link("https://portwatch.imf.org/","IMF PortWatch")} misses ships with transmitters off, and counts ships, not cargo. <a href="#markets/chokepoints">All shipping measures</a></p>
      <details class="ex-market"><summary>Brent futures · ${quote}</summary>
      <p>${esc(obs.source)}. Compare the benchmark with actual export loadings or import costs. A higher futures price alone cannot establish a revenue gain.</p>
      <a href="#markets/commodities">Energy prices</a> · <a href="#markets/breakevens">Fiscal assumptions</a> · <a href="#markets/indices">Equities</a></details></div>`;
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
  // ----- selection -----
  function watchlist() { const w = lsGet(WATCH_KEY); return w && typeof w === "object" ? w : {}; }
  const GCC = ["AE", "SA", "QA", "KW", "OM", "BH"], GULF = [...GCC, "IQ", "IR"];
  const hidden = () => !!mount?.closest("[hidden]");
  function normalize(input){
    return {
      countries:unique(arr(input.countries).map(x=>String(x).toUpperCase()).filter(id=>/^[A-Z]{2}$/.test(id))),
      sectors:unique(arr(input.sectors).filter(s=>SECTORS.includes(s))),
      chokes:unique(arr(input.chokes||input.chokepoints).flatMap(k=>k==="redsea"?["babelmandeb","suez"]:[k]).filter(k=>CHOKES.some(([id])=>id===k)))
    };
  }
  function ensureSel() {
    // The Gulf default is applied once the view is actually showing, so a hidden mount does no work.
    if (sel?.pendingDefault && !hidden()) { sel.countries = GULF.slice(); sel.isDefault = true; delete sel.pendingDefault; }
    if (sel) return sel;
    const saved = lsGet(SEL_KEY);
    const w = watchlist();
    if (saved && typeof saved === "object" && Array.isArray(saved.countries)) {
      sel=normalize(saved);
    } else {
      sel=normalize(w);
      // Nothing stored and no watchlist countries: show the eight Gulf countries so the first paint is the table, not an empty hint.
      if (!sel.countries.length) { if (hidden()) sel.pendingDefault = true; else { sel.countries = GULF.slice(); sel.isDefault = true; } }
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
  /** The first word of a profile judgment is its rating; the rest is the reason, shown when the row is opened. */
  function rating(p,k){
    const ev=p?.exposureEvidence?.[k], basis=parseDate(ev?ev.basisAt:p?.assessedAt||p?.asOf), text=p?.exposure?.[k];
    if(!text||["withdrawn","unavailable"].includes(ev?.status)||!(basis<=Date.now())||Date.now()-basis>30*864e5)return '<span class="mute">Not assessed</span>';
    const word=/^([a-z]+):/i.exec(text)?.[1]?.toLowerCase(), tone=({high:"bad",hurt:"bad",medium:"amber",mixed:"amber",low:"good",none:"good",benefits:"good"})[word];
    return word?`<span class="ex-word" data-tone="${tone||""}">${esc(word==="hurt"?"Hurts":word[0].toUpperCase()+word.slice(1))}</span>`:'<span class="mute">See reasons</span>';
  }
  function countryTable(cs, profs) {
    const files={oil,flows}, rows=cs.map(c=>({c,p:profs[c.id],gulf:window.MenaGulfNow?.exposure?.(c.id,files)||null}));
    // Least able to avoid the strait first, then by how much oil it sent through it.
    rows.sort((a,b)=>(a.gulf?.rank??9)-(b.gulf?.rank??9)||(b.gulf?.oil||0)-(a.gulf?.oil||0));
    const top=Math.max(1,...arr(oil?.countries).map(c=>c.total)), hormuz=routes().includes("hormuz"), red=routes().some(id=>id!=="hormuz");
    const heads=["Country","Risk level now",...(hormuz?["Hormuz exposure","Oil sent through it","Port calls, of usual","Way round"]:[]),...(red?["Red Sea exposure"]:[]),"Effect of dear oil"];
    const body=rows.map(({c,p,gulf})=>{
      const level=window.menaCountryLevel?.(c.id);
      const cells=[level?`<b class="ex-lv" style="background:var(--lv${level.n});color:var(--lv${level.n}-ink)" title="${esc(level.title)}">${level.n}</b> ${esc(level.word)}`:'<span class="mute">Not rated</span>',
        ...(hormuz?[rating(p,"hormuz"),gulf?.oil?`${gulf.oil.toFixed(1)} mb/d${bar(gulf.oil/top*100,"var(--data)")}`:'<span class="mute">None</span>',
          gulf?.ports==null?'<span class="mute">None tracked</span>':`<span title="${esc(gulf.detail)}">${gulf.ports}%</span>${bar(gulf.ports)}`,gulf?esc(gulf.way):'<span class="mute">Not on the Gulf</span>']:[]),
        ...(red?[rating(p,"redsea")]:[]),rating(p,"oilPrice")];
      const news=wireRows().filter(({t,it})=>arr(it.countries).includes(c.id)).length;
      return `<tr data-country="${esc(c.id)}"><th scope="row"><a href="#scorecards/${esc(c.id)}">${esc(c.name)}</a></th>${cells.map((x,i)=>`<td data-l="${esc(heads[i+1])}">${x}</td>`).join("")}</tr>
        <tr class="ex-more" data-more="${esc(c.id)}"><td class="ex-detail" colspan="${heads.length}"><details><summary>Reasons, sources and ${news} ${news===1?"story":"stories"} on ${esc(c.name)}</summary>${exposureCell(c,p)}</details></td></tr>`;
    }).join("");
    const port=rows.find(r=>r.gulf?.through)?.gulf.through;
    return `<section class="ex-sec card an-p" data-desk="scores" data-prov="automated"><div class="ch"><h2>Country by country</h2><small>Judgments are automated, no human review</small></div>
      <div class="ex-scroll"><table class="ex-table an-table"><thead><tr>${heads.map(h=>`<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>
      <p class="ex-note">${oil?.year?`Oil: million barrels a day in ${esc(oil.year)}, before the war, IEA. `:""}${port?`Port calls inside the strait: week to ${esc(port)}, against ${esc(flows?.ports?.year||"")}, IMF PortWatch.`:""}</p></section>`;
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
      <small>${date(new Date(t).toISOString())} · ${esc(window.MenaGulfNow?.trust(it)[0]||it.evidence?.label||"Reported")}${hit?" · "+esc(hit.join(", ")):""}</small></li>`);
    return `<ul class="ex-list">${rows.slice(0,5).join("")}</ul>`+(rows.length>5?`<details><summary>Show ${rows.length-5} more</summary><ul class="ex-list">${rows.slice(5).join("")}</ul></details>`:"");
  }
  function eventSection(cs){
    const list=wireRows().map(r=>({...r,hit:cs.filter(c=>arr(r.it.countries).includes(c.id)).map(c=>c.name)})).filter(r=>r.hit.length);
    return `<section class="ex-sec ex-wire card an-p"><div class="ch"><h2>News on these countries</h2><small>${list.length} in 72 hours</small></div>
      <p class="ex-note">${wireHealth()}. Newest first. A country is listed when a report names it, so some are reactions from abroad.</p>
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
      const hits=cs.filter(c=>nameHit(title,c,profs[c.id])).map(c=>c.name);
      const route=routes().find(id=>routeTerms[id].test(title));
      const why=hits.length?hits.join(", "):route?routeInfo[route][0]:
        selected.has(item.theatre)?window.MenaTaxonomy?.short(item.theatre)||"Region":"";
      if(!why)continue;
      seen.add(key);
      list.push({...item,why});
    }
    const rows=list.sort((a,b)=>a.date.localeCompare(b.date)).slice(0,8).map(o=>`<li>${date(o.date)} · ${["confirmed","scheduled"].includes(o.status)?"":esc(o.status||"Date to verify")+" · "}${link(o.url,o.title)||esc(o.title)}
      <small>${esc(o.source||"Desk calendar")} · ${esc(o.why)}</small></li>`).join("");
    return `<section class="ex-sec card an-p" data-desk="events"><div class="ch"><h2>Dates to check</h2><small>Next 30 days</small></div>
      <p class="ex-note">${calendarFeed?.checkedAt?"Calendar checked "+date(calendarFeed.checkedAt):"Calendar check unavailable"}${!Array.isArray(regional)?" · regional data unavailable":""} · <a href="#markets/calendar">Full calendar</a></p>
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
    const canWatch=wc.length||w.chokes.length;
    const body = chosen.length ? countryTable(chosen,profs)+`<div class="ex-pair">${eventSection(chosen)}${triggerSection(chosen,profs)}</div>`
      : `<p class="mute ex-empty">Select one or more countries${wc.length ? ", or use your watchlist," : ""} to see exposure.</p>`;
    const expanded=new Set([...mount.querySelectorAll("details[open]>summary")].map(detailKey));
    const ship=strait("hormuz"), share=ship?.usual>0?Math.round(ship.current/ship.usual*100):undefined;
    document.getElementById("exposureTitle").textContent=window.MenaAnswers?.exposure(GULF.map(id=>window.MenaGulfNow?.exposure?.(id,{oil,flows})),share)||"Exposure";
    document.getElementById("exposureSub").textContent=ship?`Ships in the week to ${sd(flows.through)}, against ${ship.usualYear}. IMF PortWatch and IEA.`:"";
    mount.innerHTML = `<div class="ex" data-ex-root>${routeSection()}${body}
      <details class="ex-filters card dcard"${filtersOpen?" open":""}><summary class="ch"><h2>Choose countries and straits</h2><small class="ex-scope" role="status">Showing ${chosen.length ? esc(chosen.map(c => c.name).join(", ")) : "no countries"}, ${sel.chokes.length?esc(CHOKES.filter(([id])=>sel.chokes.includes(id)).map(([,n])=>n).join(", ")):"all straits"}</small></summary><div class="ex-body">
      <div class="ex-head">
        <button type="button" class="ex-chip" data-ex-act="gcc">GCC</button>
        <button type="button" class="ex-chip" data-ex-act="watch"${canWatch ? "" : " disabled"} title="${canWatch ? "Use countries and straits from your watchlist" : "No matching watchlist entries"}">Use my watchlist</button>
        <button type="button" class="ex-chip" data-ex-act="clear"${sel.countries.length||sel.chokes.length ? "" : " disabled"}>Clear</button></div>
      ${chips("Countries", "countries", all.map(c => [c.id, c.name]), sel.countries)}
      ${chips("Straits", "chokes", CHOKES, sel.chokes)}
      <p class="ex-note">What each scenario would mean for banks, deals, currencies and sovereigns is on <a href="#scenarios">Scenarios</a>, in "What each outcome would mean, by sector".</p>
      ${missing.length ? `<p class="ex-note" role="status">No profile for ${esc(missing.join(", "))}.</p>` : ""}</div></details></div>`;
    for(const el of mount.querySelectorAll("details>summary"))if(expanded.has(detailKey(el)))el.parentElement.open=true;
  }
  let filtersOpen=false;
  function onClick(e) {
    const act = e.target.closest("[data-ex-act]");
    if(e.target.closest(".ex-filters > summary")){filtersOpen=!mount.querySelector(".ex-filters").open;return}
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


  function init() {
    mount = document.getElementById("exposureMount");
    if (!mount) return false;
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
