(() => {
  "use strict";
  // Exposure: how far each country depends on the straits, side by side, with the reasons, dated shipping data and news behind it.
  // Each input retains its own timestamp. No derived exposure enters the published risk grade.
  // Mounts into #exposureMount (created by the shell); no-ops when it is absent.
  const SEL_KEY = "menaExposure.v1", WATCH_KEY = "menaWatchlist.v1";
  const CHOKES = [["hormuz","Hormuz"],["babelmandeb","Bab el-Mandeb"],["suez","Suez Canal"]];
  let oil,bypass,flows,regional,calendarFeed,quotes;
  const WIN72 = 72 * 3600e3;
  let mount = null, desk = null, feed = null, loading = null, loadError = false, sel = null, wired = false;

  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const safeUrl = raw => { try { const u = new URL(raw); return u.protocol === "https:" || u.protocol === "http:" ? u.href : ""; } catch { return ""; } };
  const lsGet = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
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
    hormuz:["Strait of Hormuz","Few ships does not mean no exports: pipelines and hidden tankers carry some. Importers pay more for freight and energy.","iran"],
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
  const ladderTone={Open:"var(--good)",Conditional:"var(--amber)",Restricted:"var(--bad)",Closed:"var(--bad)"};
  /** The first cell of a row that opens: an arrow, then the name. The row below it stays open through a refresh. */
  const opened=new Set();
  const opener=(id,name,what)=>`<button type="button" class="ex-open" data-open="${esc(id)}" aria-expanded="${opened.has(id)}" aria-controls="ex-${esc(id)}" aria-label="${esc(what)} ${esc(name)}"></button>`;
  const more=(id,span,html)=>`<tr class="ex-more" id="ex-${esc(id)}" data-more="${esc(id)}"${opened.has(id)?"":" hidden"}><td class="ex-detail" colspan="${span}">${html}</td></tr>`;
  function routeSection(){
    const snap=snapshot(), reviewed=[], failed=flows?.ok===false;
    const rows=routes().map(id=>{
      const [name,channel,set]=routeInfo[id], point=snap?.chokepoints?.[id];
      const state=MenaCountryRisk.routeReading(snap,id), ship=strait(id), share=ship&&ship.usual>0?Math.round(ship.current/ship.usual*100):null;
      const diversion=id==="hormuz"?null:arr(arr(bypass?.groups).find(g=>g?.around==="Red Sea and Suez")?.routes)
        .find(r=>r?.name===(id==="suez"?"SUMED Pipeline":"Cape of Good Hope"));
      const sources=arr(point?.criteria).map(r=>link(r?.url,r?.t)).filter(Boolean);
      const stories=wireRows().filter(({it})=>routeTerms[id].test([it.title,...arr(it.entities)].join(" ")));
      if(state.value)reviewed.push(state.stamp);
      return `<tr class="ex-route" data-route="${id}"><th scope="row">${opener(id,name,"Evidence and news on")}${esc(name)}</th>
        <td><b data-ladder="${state.value?esc(point.ladder):""}">${state.value?esc(point.ladder):"Unavailable"}</b>${state.reason?`<small>${esc(state.reason)}</small>`:""}</td>
        <td>${ship?`${share==null?`${ship.current} ships`:`<b>${share}%</b> <small>${ship.current} ships, usually ${Math.round(ship.usual)}</small>`}${bar(share,ladderTone[state.value?point.ladder:""])}`:'<span class="mute">Unavailable</span>'}</td>
        <td class="ex-acts"><a href="#scenarios?set=${set}">${set==="iran"?"Iran":"Red Sea"} scenarios</a>${state.value?` <button type="button" class="ex-chip" data-route-alert="choke:${id}" aria-label="Set alert for ${esc(name)}">Set alert</button>`:""}</td></tr>
        ${more(id,4,`${point?.figure&&state.value?`<p>${esc(point.figure)}</p>`:""}
        <p>${esc(channel)}</p>
        ${sources.length?`<ul class="ex-evidence">${sources.map(s=>`<li>${s}</li>`).join("")}</ul>`:""}
        ${diversion?`<p><b>${esc(diversion.name)}</b>, ${esc(diversion.carries)}, ${date(diversion.asOf)}. ${esc(diversion.limit)} ${arr(diversion.sources).map(r=>link(r?.[1],r?.[0])).join(" · ")}</p>`:""}
        <h3>${stories.length?`${stories.length} ${stories.length===1?"story":"stories"} naming it in 72 hours`:"No story names it in the last 72 hours"}</h3>${stories.length?storyList(stories):""}`)}`;
    }).join("");
    const obs=MenaObservations.evaluate(MenaObservations.futures(MenaObservations.quote(null,quotes?.BZ)));
    const quote=Number.isFinite(obs.value)?`${obs.usable?"Delayed":esc(MenaObservations.shownStatus(obs.status))} · ${obs.value.toFixed(2)} USD/bbl · ${date(obs.observedAt)}`:"Unavailable";
    const years=unique(routes().map(id=>strait(id)?.usualYear).filter(Boolean)).sort(), at=reviewed.sort((a,b)=>parseDate(a)-parseDate(b)).at(-1);
    return `<section class="ex-sec card an-p ex-path"><div class="ch"><h2>${routes().length===1?"The strait":"The straits"}</h2><small>${at?`Status reviewed ${date(at)}`:"Status review unavailable"}</small><a class="more" href="#markets/chokepoints">All shipping measures</a></div>
      <table class="ex-straits an-table"><thead><tr><th scope="col">Strait</th><th scope="col">Status</th><th scope="col">Ships, of a usual week</th><th scope="col"><span class="watch-sr">Actions</span></th></tr></thead><tbody>${rows}</tbody></table>
      <p class="ex-note">${flows?.through?`Ships with signals on, week to ${esc(sd(flows.through))}, against ${years.length>1?years.map(y=>`${y} for ${(window.MenaAnswers?.words||(x=>x.join(" and ")))(routes().filter(id=>strait(id)?.usualYear===y).map(id=>({hormuz:"Hormuz",babelmandeb:"Bab el-Mandeb",suez:"Suez"})[id]))}`).join(", "):years[0]||"a usual year"}, ${link("https://portwatch.imf.org/","IMF PortWatch")}. It misses ships with signals off and counts ships, not cargo.${failed?" Its latest check failed, so these are the last good figures.":""}`:"Ship counts are unavailable."}</p>
      <details class="ex-market"><summary>Brent futures · ${quote}</summary>
      <p>${esc(obs.source)}. A higher futures price alone does not show that a state earns more: compare it with what was loaded.</p>
      <a href="#markets/commodities">Energy prices</a> · <a href="#markets/breakevens">Fiscal assumptions</a> · <a href="#markets/indices">Equities</a></details></section>`;
  }
  function channelText(p,k){
    const ev=p?.exposureEvidence?.[k], label=k==="hormuz"?"Hormuz":k==="redsea"?"Red Sea exposure":"A higher oil price";
    const refs=arr(ev?.refs).map(r=>link(r?.url,r?.publisher||r?.title||"Source")).filter(Boolean);
    const basis=ev?ev.basisAt:p?.assessedAt||p?.asOf;
    let text=p?.exposure?.[k];
    if(ev?.status==="withdrawn")text="Source withdrawn pending review";
    else if(!text||ev?.status==="unavailable")text="No assessment";
    else if(!Number.isFinite(parseDate(basis))||parseDate(basis)>Date.now()||
      Date.now()-parseDate(basis)>30*864e5)text="Profile unavailable for current use";
    const known=RATING[/^([a-z]+):/i.exec(text)?.[1]?.toLowerCase()], word=known&&k!=="hormuz"?", "+known[0].toLowerCase():"";   // the table's own word; the strait's columns are figures, so it has none
    text=String(text).replace(/\s*\(prior judgment unchanged\)/gi,"").replace(known?/^[a-z]+:\s*/i:/^$/,"").replace(/^./,x=>x.toUpperCase());
    return `<div><b>${label}${word}.</b> ${esc(text)}${ev?.status==="carried"?" · Carried forward · "+date(ev.basisAt):""}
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
    return `<div class="ex-note ex-stamp">${prov(stamp,"profiles")}</div>
      ${p?.profileNotice?`<p class="ex-note">${esc(p.profileNotice)}</p>`:""}
      ${keys.map(k=>channelText(p,k)).join("")}
      ${keys.some(k=>p?.exposure?.[k]&&!arr(p.exposureEvidence?.[k]?.refs).length)?'<small>Our judgment. At least one of these lines has no source of its own.</small>':""}
      ${baseline(c.id)}
      ${valid?`<details><summary>Drivers and watch points</summary>
      ${arr(p.whatMoves).map(w=>`<p><b>${esc(w?.driver)}</b> · ${esc(w?.sensitivity)} sensitivity<br>${esc(w?.why)}</p>`).join("")}
      ${arr(p.watch).map(w=>`<p>${esc(w)}</p>`).join("")}
      <small>Profile sources cover the wider assessment.</small>${refs.map(l=>`<p>${l}</p>`).join("")}</details>`:""}
      ${recent.length?`<details><summary>${recent.length} ${recent.length===1?"report":"reports"} since that review, last 72 hours</summary>${storyList(recent)}</details>`:""}`;
  }
  // ----- selection -----
  function watchlist() { const w = lsGet(WATCH_KEY); return w && typeof w === "object" ? w : {}; }
  const GCC = ["AE", "SA", "QA", "KW", "OM", "BH"], GULF = [...GCC, "IQ", "IR"];
  const hidden = () => !!mount?.closest("[hidden]");
  function normalize(input){
    return {
      countries:unique(arr(input.countries).map(x=>String(x).toUpperCase()).filter(id=>/^[A-Z]{2}$/.test(id))),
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
    lsSet(SEL_KEY, {countries:sel.countries,chokes:sel.chokes});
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
  const RATING={high:["High","bad"],medium:["Medium","amber"],low:["Low","good"],none:["None","good"],hurt:["Loses","bad"],mixed:["Mixed","amber"],benefits:["Gains","good"]};
  function rating(p,k){
    const ev=p?.exposureEvidence?.[k], basis=parseDate(ev?ev.basisAt:p?.assessedAt||p?.asOf), text=p?.exposure?.[k];
    if(!text||["withdrawn","unavailable"].includes(ev?.status)||!(basis<=Date.now())||Date.now()-basis>30*864e5)return '<span class="mute">Not assessed</span>';
    const known=RATING[/^([a-z]+):/i.exec(text)?.[1]?.toLowerCase()];
    return known?`<span class="ex-word" data-tone="${known[1]}">${known[0]}</span>`:'<span class="mute">See reasons</span>';
  }
  const wayTone=way=>/^(none|almost none|not viable)$/i.test(way)?"bad":/^not needed$/i.test(way)?"good":"amber";
  function countryTable(cs, profs) {
    const files={oil,flows}, rows=cs.map(c=>({c,p:profs[c.id],gulf:window.MenaGulfNow?.exposure?.(c.id,files)||null}));
    // Least able to avoid the strait first, then by how much oil it sent through it.
    const RED=["High","Medium","Low","None"], red0=p=>{const i=RED.findIndex(w=>rating(p,"redsea").includes(`>${w}<`));return i<0?9:i};
    rows.sort(routes().includes("hormuz")?(a,b)=>(a.gulf?.rank??9)-(b.gulf?.rank??9)||(b.gulf?.oil||0)-(a.gulf?.oil||0):(a,b)=>red0(a.p)-red0(b.p));
    // What the way round can take, from the route file.
    const way0=arr(arr(bypass?.groups).find(g=>g?.around==="Strait of Hormuz")?.routes), PIPE={SA:/about ([\d.]+) of it for export/.exec(way0.find(r=>r.carries==="Saudi crude")?.capacity||"")?.[1],AE:/([\d.]+) mb\/d$/.exec(way0.find(r=>r.carries==="UAE crude")?.capacity||"")?.[1]};
    for(const id in PIPE)PIPE[id]=PIPE[id]?`up to ${PIPE[id]} mb/d`:"";
    const top=Math.max(1,...arr(oil?.countries).map(c=>c.total)), hormuz=routes().includes("hormuz"), red=routes().some(id=>id!=="hormuz");
    const gone='<span class="mute">Unavailable</span>', portsKnown=parseDate(flows?.ports?.through)<=Date.now()&&Date.now()-parseDate(flows?.ports?.through)<21*864e5;
    const heads=[["Country"],["Risk level now","Level"],...(hormuz?[[`Oil sent through Hormuz, ${oil?.year||"2025"}`,"Oil sent"],["Port calls inside it, of usual","Ports"],["Way round it","Way round"]]:[]),...(red?[["Red Sea exposure","Red Sea"]]:[]),["Effect of a higher oil price","Oil price"]];
    const judged=heads.length-(hormuz?5:2), span=heads.length-(phone.matches?judged:0);   // a phone hides the judgment columns
    const body=rows.map(({c,p,gulf})=>{
      const level=window.menaCountryLevel?.(c.id), lng=/(\d+)% of its LNG/.exec(arr(oil?.countries).find(x=>x?.id===c.id)?.lng||"")?.[1];
      const inGulf=GULF.includes(c.id), away="<span class=\"mute\">Not on the Gulf</span>";
      const cells=[level?`<b class="ex-lv" style="background:var(--lv${level.n});color:var(--lv${level.n}-ink)" title="${esc(level.title)}">${level.n}</b><span class="ex-wide"> ${esc(level.word)}</span>`:'<span class="mute" title="Not assessed: reports exist, but the last review could not rate them"><span class="ex-wide">Not assessed</span><span class="ex-brief" aria-hidden="true">–</span><span class="sr-only">Not assessed</span></span>',
        ...(hormuz?[!inGulf?'<span class="mute">None</span>':!gulf||!arr(oil?.countries).length?gone:gulf.oil?`<span class="ex-fig"><span>${gulf.oil.toFixed(1)}<span class="ex-wide"> mb/d</span></span>${bar(gulf.oil/top*100,"var(--data)")}</span>${lng?`<small><span class="ex-wide">and ${lng}% of its LNG</span><span class="ex-brief">${lng}% of LNG</span></small>`:""}`:'<span class="mute">None</span>',
          !inGulf?away:!gulf||!portsKnown?gone:gulf.ports==null?`<span class="mute"><span class="ex-wide">${c.id==="OM"?"Ports are outside":"Not tracked"}</span><span class="ex-brief">–</span></span>`:`<span class="ex-fig" title="${esc(gulf.detail)}"><span>${gulf.ports}%</span>${bar(gulf.ports)}</span>`,
          inGulf&&gulf?`<span class="ex-word" data-tone="${wayTone(gulf.way)}">${esc(gulf.way.replace(/ pipeline$/,""))}<span class="ex-wide">${/ pipeline$/.test(gulf.way)?" pipeline":""}</span></span>${PIPE[c.id]?`<small><span class="ex-wide">${PIPE[c.id]}</span></small>`:""}`:inGulf?gone:'<span class="mute">Not needed</span>']:[]),
        ...(red?[rating(p,"redsea")]:[]),rating(p,"oilPrice")];
      return `<tr data-country="${esc(c.id)}"><th scope="row">${opener(c.id,c.name,"Reasons, sources and news on")}<a href="#scorecards/${esc(c.id)}">${esc(c.name)}</a></th>${cells.map((x,i)=>`<td${i>(hormuz?3:0)?' class="ex-judged"':""}>${x}</td>`).join("")}</tr>
        ${more(c.id,span,exposureCell(c,p))}`;
    }).join("");
    const port=rows.find(r=>r.gulf?.through)?.gulf.through;
    return `<div class="ex-scroll"><table class="ex-table an-table"><thead><tr>${heads.map(([long,brief],i)=>`<th scope="col"${i>(hormuz?4:1)?' class="ex-judged"':""}>${brief?`<span class="ex-wide">${esc(long)}</span><span class="ex-brief">${esc(brief)}</span>`:esc(long)}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>
      <p class="ex-note">${hormuz&&oil?.year?`Oil: million barrels a day in ${esc(oil.year)}, before the war, IEA. `:""}${hormuz&&port?`Ports: calls in the week to ${esc(port)}, against ${esc(flows?.ports?.year||"")}, IMF PortWatch. <span class="ex-brief">A dash means no tracked port inside. LNG: the share of its exports that crosses Hormuz. </span>`:""}<span class="ex-judged-note">A higher oil price: whether it outweighs lost sales and war costs.</span></p>`;
  }
  function countrySection(chosen,all,missing,profs,canWatch){
    const stamps=chosen.map(c=>profs[c.id]?.assessedAt||profs[c.id]?.asOf).filter(d=>Number.isFinite(parseDate(d))).sort((a,b)=>parseDate(a)-parseDate(b)), old=window.MenaProv?.stale("profiles",stamps[0])==="dated";
    const open=filtersOpen||!chosen.length;
    return `<section class="ex-sec card an-p" data-desk="scores" data-prov="automated"><div class="ch"><h2>Country by country</h2>
        <small class="ex-judged-note">${stamps.length?`Last two columns judged ${esc(sd(stamps[0]))}${old?", now out of date":""}. Automated, no human review`:"No current judgments"}</small>
        <button type="button" class="ex-chip" data-ex-act="filter" aria-expanded="${open}" aria-controls="exFilters">Choose countries</button></div>
      <div class="ex-filters ex-body" id="exFilters"${open?"":" hidden"}>
      <p class="ex-scope" role="status">Showing ${chosen.length ? esc(chosen.map(c => c.name).join(", ")) : "no countries"}, ${sel.chokes.length?esc(CHOKES.filter(([id])=>sel.chokes.includes(id)).map(([,n])=>n).join(", ")):"all straits"}</p>
      <div class="ex-head">
        <button type="button" class="ex-chip" data-ex-act="gulf">All Gulf</button>
        <button type="button" class="ex-chip" data-ex-act="gcc">GCC</button>
        <button type="button" class="ex-chip" data-ex-act="watch"${canWatch ? "" : " disabled"} title="${canWatch ? "Use countries and straits from your watchlist" : "No matching watchlist entries"}">Use my watchlist</button>
        <button type="button" class="ex-chip" data-ex-act="clear"${sel.countries.length||sel.chokes.length ? "" : ' aria-disabled="true"'}>Clear</button></div>
      ${chips("Countries", "countries", all.map(c => [c.id, c.name]), sel.countries)}
      ${chips("Straits", "chokes", CHOKES, sel.chokes)}
      ${missing.length ? `<p class="ex-note" role="status">No profile for ${esc(missing.join(", "))}.</p>` : ""}</div>
      ${chosen.length?countryTable(chosen,profs):'<p class="ex-note ex-empty">Choose one or more countries to compare them.</p>'}</section>`;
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
  const ago=t=>{const m=Math.max(1,Math.round((Date.now()-t)/6e4));return m<60?m+"m":m<2880?Math.round(m/60)+"h":Math.round(m/1440)+"d"};
  function storyList(list){
    const rows=list.map(({it,t,hit})=>`<li><a href="${MenaStoryLinks.storyHref(it.eventId)}">${esc(it.title)}</a>
      <small>${esc(window.MenaGulfNow?.trust(it)[0]||it.evidence?.label||"Reported")}${hit?" · "+esc(hit.join(", ")):""} · <time datetime="${new Date(t).toISOString()}">${ago(t)}</time></small></li>`);
    return `<ul class="ex-list">${rows.slice(0,5).join("")}</ul>`+(rows.length>5?`<details><summary>Show ${rows.length-5} more</summary><ul class="ex-list">${rows.slice(5).join("")}</ul></details>`:"");
  }
  function eventSection(cs){
    const list=wireRows().filter(({it})=>/^(Energy|Shipping|Sanctions|Negotiations)$/.test(it.tag)||it.tag==="Conflict"&&Number(it.severity)>=3||Number(it.severity)>=4).map(r=>({...r,hit:cs.filter(c=>arr(r.it.countries).includes(c.id)).map(c=>c.name)})).filter(r=>r.hit.length);
    return `<section class="ex-sec ex-wire card an-p"><div class="ch"><h2>News on these countries</h2><small>${list.length} in 72 hours</small><a class="more" href="#wires">All news</a></div>
      ${list.length?storyList(list):'<p class="ex-note">No matching stories in the available data.</p>'}
      <p class="ex-note">${wireHealth()}. Energy, shipping, sanctions, talks and serious conflict, newest first. A report counts when it names a country, so some are reactions from abroad.</p></section>`;
  }
  function triggerSection(cs,profs){
    const today=new Date(Date.now()+4*3600e3).toISOString().slice(0,10);
    // A date belongs here when its title names a chosen country or strait, or when it is filed under the theatre a chosen country sits in.
    const HOME={AE:"gulf",SA:"gulf",QA:"gulf",KW:"gulf",OM:"gulf",BH:"gulf",IQ:"iraq",IR:"iran",YE:"redsea",LB:"lebanon",SY:"lebanon",IL:"levant",SD:"sudan",TR:"turkey",LY:"libya",EG:"nile"};
    const near=new Set(cs.map(c=>HOME[c.id]).filter(Boolean)), seen=new Set(), list=[];
    const calendar=row("events","upcoming");
    const entries=[...arr(calendarFeed?.items),...arr(regional),...arr(calendar?.items),
      ...scenarioSets().flatMap(set=>arr(set.keyDates).map(k=>({...k,title:k?.label,source:set.title})))];
    for(const item of entries){
      if(!item?.title||!/^\d{4}-\d\d-\d\d$/.test(item.date)||!Number.isFinite(parseDate(item.date))||
        new Date(parseDate(item.date)).toISOString().slice(0,10)!==item.date||(item.endDate||item.date)<today||
        parseDate(item.date)>parseDate(today)+30*864e5||["cancelled","canceled"].includes(item.status))continue;
      const hits=cs.filter(c=>nameHit(item.title,c,profs[c.id])).map(c=>c.name);
      const route=routes().find(id=>routeTerms[id].test(item.title));
      const why=hits.length?hits.join(", "):route?routeInfo[route][0]:near.has(item.theatre)?window.MenaTaxonomy?.short(item.theatre)||"Region":"";
      if(why)list.push({...item,why});
    }
    // A weekly release is listed once, at its next date.
    const rows=list.sort((a,b)=>a.date.localeCompare(b.date)).filter(o=>{const key=o.title.toLowerCase().trim();return !seen.has(key)&&seen.add(key)});
    const line=o=>`<li><time datetime="${esc(o.date)}">${esc(sd(o.date))}</time><span>${link(o.url,o.title)||esc(o.title)}
      <small>${["confirmed","scheduled"].includes(o.status)?"":esc((o.status||"Date to verify").replace(/^./,x=>x.toUpperCase()))+" · "}${esc(o.why)}</small></span></li>`;
    return `<section class="ex-sec card an-p" data-desk="events"><div class="ch"><h2>Dates to check</h2><small>Next 30 days</small><a class="more" href="#markets/calendar">Full calendar</a></div>
      ${rows.length?`<ul class="ex-list ex-dates">${rows.slice(0,6).map(line).join("")}</ul>${rows.length>6?`<details><summary>Show ${rows.length-6} more</summary><ul class="ex-list ex-dates">${rows.slice(6).map(line).join("")}</ul></details>`:""}`:'<p class="ex-note">No matching dates in available calendars.</p>'}
      ${calendarFeed?.checkedAt&&Array.isArray(regional)?"":'<p class="ex-note">Part of the calendar is unavailable.</p>'}</section>`;
  }

  function chips(label, group, items, active) {
    return `<div class="ex-pick" role="group" aria-label="${esc(label)}"><span class="ex-lab">${esc(label)}</span>${items.map(([id, name]) =>
      `<button type="button" class="ex-chip" data-ex="${group}" data-id="${esc(id)}" aria-pressed="${active.includes(id)}">${esc(name)}</button>`).join("")}</div>`;
  }
  // The same disclosure after a redraw: its row and its words, without counts and dates that move.
  const detailKey=el=>[el.closest("[data-more]")?.dataset.more||el.closest("section")?.querySelector("h2")?.textContent,el.textContent.replace(/\d+/g,"")].join("|");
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
    const expanded=new Set([...mount.querySelectorAll("details[open]>summary")].map(detailKey));
    const at=mount.contains(document.activeElement)?document.activeElement:null, key=at&&["data-open","data-ex-act","data-id","data-route-alert","href"].filter(a=>at.hasAttribute(a)).map(a=>`[${a}="${CSS.escape(at.getAttribute(a))}"]`)[0];
    const ship=strait("hormuz"), share=ship?.usual>0?Math.round(ship.current/ship.usual*100):null;
    document.getElementById("exposureTitle").textContent=window.MenaAnswers?.exposure(GULF.map(id=>window.MenaGulfNow?.exposure?.(id,{oil,flows})))||"Exposure";
    document.getElementById("exposureSub").textContent=ship?`${ship.current} ships with signals on crossed Hormuz in the week to ${sd(flows.through)}${share==null?"":`, ${share}% of a usual week in ${ship.usualYear}`}. IMF PortWatch and IEA.`:"";
    mount.innerHTML = `<div class="ex" data-ex-root>${countrySection(chosen,all,missing,profs,canWatch)}${routeSection()}${chosen.length?`<div class="ex-pair">${eventSection(chosen)}${triggerSection(chosen,profs)}</div>`:""}</div>`;
    for(const el of mount.querySelectorAll("details>summary"))if(expanded.has(detailKey(el)))el.parentElement.open=true;
    if(key)[...mount.querySelectorAll(key)].find(el=>el.getClientRects().length)?.focus({preventScroll:true});   // a refresh leaves the keyboard where it was
  }
  let filtersOpen=false;
  const phone=matchMedia("(max-width:599px)");
  phone.addEventListener("change",()=>{if(desk&&!hidden())render()});
  function onClick(e) {
    const act = e.target.closest("[data-ex-act]");
    const arrow=e.target.closest("[data-open]");
    if(arrow&&mount.contains(arrow)){
      const id=arrow.dataset.open, open=!opened.has(id);
      opened[open?"add":"delete"](id);
      arrow.setAttribute("aria-expanded",String(open)); document.getElementById("ex-"+id).hidden=!open; return;
    }
    if (act && mount.contains(act)) {
      if (act.dataset.exAct === "filter") { filtersOpen=act.getAttribute("aria-expanded")!=="true"; act.setAttribute("aria-expanded",String(filtersOpen)); mount.querySelector("#exFilters").hidden=!filtersOpen; return; }
      if (act.dataset.exAct === "gulf") sel.countries=GULF.slice();
      else if (act.dataset.exAct === "gcc") sel.countries=GCC.slice();
      else if (act.dataset.exAct === "clear") sel = {countries: [], chokes: []};
      else if (act.dataset.exAct === "watch") sel=normalize(watchlist());
      filtersOpen=true; save(); render(); return;
    }
    const b = e.target.closest("[data-ex]");
    if (!b || !mount.contains(b)) return;
    sel.isDefault = false;
    const list = sel[b.dataset.ex], i = list.indexOf(b.dataset.id);
    if (i >= 0) list.splice(i, 1); else list.push(b.dataset.id);
    filtersOpen=true;
    save(); render();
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
      if(CHOKES.some(([key])=>key===route)||route==="redsea"){sel.chokes=normalize({chokes:[route]}).chokes;sel.chokes.forEach(key=>opened.add(key))}
      if(/^[A-Z]{2}$/.test(id||"")){
        sel.countries=[id]; opened.add(id);   // a link about one country or strait shows its reasons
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
