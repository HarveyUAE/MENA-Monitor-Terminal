(() => {
  "use strict";

  const groups={
    energy:["brent","wti","dubai-crude","ttf","jkm","henry-hub","japan-lng","thermal-coal","brent-spot","wti-spot"],
    food:["wheat","maize","rice","soybeans","palm-oil"],
    softs:["coffee","cocoa","sugar"],
    metals:["gold","silver","copper","aluminium","iron-ore","nickel"],
    fertiliser:["urea","phosphate"],
    rates:["fed-upper","iorb","sofr"],
    fx:["egp","try","ils"],
  };
  const categories={all:"All",energy:"Energy",food:"Food",softs:"Coffee, cocoa & sugar",metals:"Metals",fertiliser:"Fertiliser",rates:"Dollar rates",fx:"Currencies"};
  // Gulf pegs: the UAE central bank anchors its base rate to IORB; other pegged banks follow Fed decisions.
  const notes={"japan-lng":"Landed imports; latest two monthly figures are estimates.",
    "brent-spot":"Published by the EIA about a week late.","wti-spot":"Published by the EIA about a week late.",
    "iorb":"The UAE central bank anchors its base rate to this rate.",
    "fed-upper":"Gulf central banks with dollar pegs usually move with the Fed."};
  const comparisons={compare:["brent","wti"],gas:["ttf","jkm"]};
  const ids=Object.values(groups).flat();
  const softNames={coffee:"Arabica coffee",cocoa:"Cocoa",sugar:"World sugar"};
  const format=new Intl.NumberFormat("en-GB",{maximumFractionDigits:2});
  const routeFor=(id,day,back)=>"#markets/chart/"+id+(day?"/"+day+(back?"/"+encodeURIComponent(back):""):"");
  const shortDate=(day,monthly=false)=>new Intl.DateTimeFormat("en-GB",{
    day:monthly?undefined:"numeric",month:"short",year:"numeric",timeZone:"UTC",
  }).format(new Date(day+"T00:00:00Z"));

  // Both the Today tape and Markets must resolve the same futures contract.
  window.menaFuturesUrl=(symbol,q)=>"https://finance.yahoo.com/quote/"+encodeURIComponent(q?.symbol||symbol+"=F")+"/";
  /* One table for every group on Today: before the war, now, and the move between them. All bars share a zero and a scale. */
  window.menaPriceTable=(first,rows,empty,caption="")=>{
    const scale=Math.max(0.01,...rows.map(r=>Math.abs(r.move||0)));
    const move=r=>r.move==null?'<span class="mute">—</span>':`<i class="mk-bar" aria-hidden="true" data-side="${r.move<0?"loss":"gain"}"${r.neutral?" data-neutral":""} style="--move:${(50*Math.abs(r.move)/scale).toFixed(1)}%"></i><span class="t-data ${r.neutral?"":r.move<0?"pct-neg":r.move>0?"pct-pos":""}">${r.move>0?"+":r.move<0?"−":""}${r.rate?Math.abs(Math.round(r.move))+" bp":Math.abs(r.move).toFixed(1)+"%"}</span>`;
    const badge=r=>r.age?`<span class="age-badge">${r.age}</span> `:"";
    return (caption?`<caption class="watch-sr">${caption}</caption>`:"")+`<thead><tr><th scope="col">${first}</th><th scope="col" class="num">Before the war</th><th scope="col" class="num">Latest</th><th scope="col" class="num">Since the war</th><th scope="col" class="num mk-wide">1D</th><th scope="col" class="num mk-wide">Date</th></tr></thead><tbody>`+
      (rows.length?rows.map(r=>`<tr><th scope="row">${r.name}</th><td class="num mk-before" title="${r.beforeTitle||""}">${r.before?`${r.before}<span class="watch-sr"> on ${r.beforeTitle}</span>`:'<span class="mute">—</span>'}</td><td class="num mk-now">${r.now}<small class="mk-narrow">${badge(r)}${r.date}</small></td><td class="num mk-move">${move(r)}</td><td class="num mk-wide" title="${r.dayTitle||""}">${r.day||'<span class="mute">—</span>'}</td><td class="num mk-wide">${badge(r)}${r.date}</td></tr>`).join(""):`<tr><td class="empty" colspan="6">${empty}</td></tr>`)+"</tbody>";
  };
  // The reading that speaks for each group on its button, so a reader sees what is inside before opening it.
  const leads={energy:["brent","Brent"],food:["wheat","Wheat"],softs:["cocoa","Cocoa"],metals:["gold","Gold"],fertiliser:["urea","Urea"],rates:["fed-upper","Fed rate"],fx:["egp","EGP per $"]};
  window.startMenaCommodities=({getJson,esc,link,chart})=>{
    const tbody=document.getElementById("commodityRows");
    const filter=document.getElementById("commodityFilter");
    const panel=document.getElementById("marketCommodities");
    const period=document.getElementById("commodityPeriod");
    const study=document.getElementById("marketStudyResults");
    const studyDate=document.getElementById("marketStudyDate");
    const basisNote=document.getElementById("commodityBasis");
    const {horizons,comparison,dateStamp,eventStudy}=MenaObservations;
    for(const [id,label] of horizons)period.add(new Option(label,id));
    period.value="war";
    studyDate.max=new Date().toISOString().slice(0,10);
    let rows=[], loading, loadedAt=0, activeRoute="";
    const {observations,baseline}=window.MenaMarketChart;
    document.getElementById("marketCommoditiesTitle").textContent="Commodities & rates";
    const board=document.createElement("section");
    board.className="card c12 futures-board";
    board.setAttribute("aria-label","Energy and gold futures");
    document.querySelector(".market-tape").before(board);
    const history=document.createElement("details");
    history.innerHTML='<summary class="market-snapshots-summary">Dated snapshots · shipping, FX and growth</summary>';
    const tape=document.getElementById("tape");
    tape.before(history);history.append(tape);
    const contracts={BZ:"Brent",CL:"WTI",TTF:"Dutch gas",GC:"Gold"};
    const contractUnit={BZ:"USD/bbl",CL:"USD/bbl",TTF:"EUR/MWh",GC:"USD/troy oz"};
    let quotes={};
    // Keep futures moves separate from spot and monthly series. News links
    // search the wire by asset rather than attributing a move to a headline.
    const context=`<nav class="move-context" aria-label="Market context"><b>Follow the moves</b>
      <a href="#wires?q=oil">Oil news</a><a href="#markets/chart/compare">Brent vs WTI</a>
      <a href="#markets/breakevens">Fiscal breakevens</a><a href="#wires?q=gold">Gold news</a></nav>`;
    const pendingTile=symbol=>`<a class="futures-pending" aria-disabled="true"><b>${contracts[symbol]} <small>${contractUnit[symbol]}</small></b>
        <span class="num">— <strong>&nbsp;</strong></span>
        <svg viewBox="0 0 100 32" aria-hidden="true"></svg>
        <small class="futures-war">&nbsp;</small>
        <small>Loading quote…</small></a>`;
    /* The board draws at once with placeholder tiles of the same shape, so the quotes fill space that is already held and the cards below never jump. */
    const drawBoard=(pending=false)=>{
      board.innerHTML='<div class="ch"><h2>Delayed futures</h2><small>Yahoo Finance · session change · 24h trend</small></div><div class="futures-strip"'+(pending?' aria-busy="true"':'')+'>'+Object.keys(contracts).map(symbol=>pending?pendingTile(symbol):quoteTile(symbol)).join("")+'</div>'+context;
    };
    drawBoard(true);
    // Before the war beside the live price, from the same series the table below uses.
    function preWarLine(symbol,price) {
      const base=rows.find(row=>row.quote===symbol),was=base&&baseline(base);
      if(!was)return '<small class="futures-war">&nbsp;</small>';
      const move=(price/was[1]-1)*100;
      return `<small class="futures-war">${was[1].toLocaleString("en-GB",{minimumFractionDigits:2,maximumFractionDigits:2})} before the war, <b data-direction="${move>0?"up":"down"}">${move>0?"+":"−"}${Math.abs(move).toFixed(1)}%</b></small>`;
    }
    function quoteTile(symbol) {
      const q=quotes[symbol];
      const url=window.menaFuturesUrl(symbol,q);
      const name=contracts[symbol];
      if(!Number.isFinite(q?.price)||!Number.isFinite(q.at)||q.at<=0||q.at*1000>Date.now()+120000)
        return `<a href="${url}" target="_blank" rel="noopener"><b>${name}</b><span class="num">—</span><small>Unavailable · Check source</small></a>`;
      const delayed=MenaObservations.quoteStatus(q);
      const trend=Array.isArray(q.trend)?q.trend.filter(Number.isFinite):[];
      const low=Math.min(...trend),span=Math.max(...trend)-low;
      const points=trend.map((value,i)=>[100*i/Math.max(1,trend.length-1),span?29-26*(value-low)/span:16].join(",")).join(" ");
      const change=delayed?null:q.change;
      const move=Number.isFinite(change)?(change>0?"+":"")+change.toFixed(2)+"%":"—";
      return `<a target="_blank" rel="noopener" href="${url}" data-move="${Math.sign(change)}">
        <b>${name} <small>${contractUnit[symbol]}</small></b>
        <span class="num">${q.price.toLocaleString("en-GB",{minimumFractionDigits:2,maximumFractionDigits:2})} <strong>${move}</strong></span>
        <svg viewBox="0 0 100 32" aria-hidden="true">${delayed?"":`<polyline points="${points}" fill="none" stroke="currentColor" stroke-width="1.6"/>`}</svg>
        ${preWarLine(symbol,q.price)}
        <small>${delayed?`<span class="age-badge">${MenaObservations.shownStatus(delayed)}</span> · `:""}${q.contract?esc(MenaObservations.contractLabel(q))+" · ":""}${esc(dubai(q.at))}</small></a>`;
    }
    /* A row with a live contract ends on its delayed quote. The settled history stays separate for event studies, which
       must not measure a move from a price that is still changing. */
    function withLive(settled,q) {
      const usable=MenaObservations.quote(null,q),day=usable&&new Date(usable.at*1000).toISOString().slice(0,10);
      if(!usable||settled.length&&day<settled.at(-1)[0])return {points:settled,settled};
      return {points:[...settled.filter(([d])=>d<day),[day,usable.price]],settled,live:usable};
    }
    /* The futures quotes refresh more often than the price history. Putting each newer quote into its row keeps the
       ticker, the fiscal cards and the table on one reading. Returns true when a row changed. */
    function applyQuotes(live) {
      quotes=live;
      drawBoard();
      rows=rows.map(({live:previous,...row})=>({
        ...row,...withLive(row.settled,quotes[row.quote])
      }));
      // Recompute freshness even when the last trade hasn't changed.
      if(rows.length)render();
      return rows.length>0;
    }
    function historySources(row){
      const named=row.namedHistory;
      if(!named)return {};
      return Object.fromEntries(observations(row.observations).filter(([day])=>day>=named.from&&day<=named.through)
        .map(([day])=>[day,{source:"Yahoo Finance · "+named.contract,url:named.sourceUrl,contract:named.contract}]));
    }
    function dailyHistory(row){
      if(row.status!=null&&!["ok","fresh","retained"].includes(row.status))return [];
      const dated=observations(row.observations).filter(([day])=>dateStamp(day)<=Date.now());
      return dated.filter(([,value])=>row.type==="Spot"||row.unit==="%"||value>0);
    }
    function load() {
      if (loading) return loading;
      if (Date.now()-loadedAt<300000) return Promise.resolve(rows);
      loading=getJson("data/commodities.json",true).catch(()=>null).then(data=>{
        if(data?.version===1 && Array.isArray(data.series)) {
          rows=data.series.filter(row=>ids.includes(row?.id)).map(row=>({
            ...row,sources:historySources(row),name:row.title,monthly:row.frequency==="Monthly",
            ...withLive(dailyHistory(row),quotes[row.quote]),
            url:row.seriesUrl || row.sourceUrl,
            rate:row.unit==="%",
            note:notes[row.id]||row.type,
          }));
          // The two most recent Japan import averages are provisional.
          const lng=rows.find(row=>row.id==="japan-lng");
          if(lng)lng.labels=Object.fromEntries(lng.points.slice(-2).map(([date,value])=>[date,"~"+format.format(value)]));
          loadedAt=rows.length?Date.now():0;
        } else rows=rows.map(row=>({...row,status:"retained"}));
        return rows;
      }).finally(()=>{loading=null;if(Object.keys(quotes).length)drawBoard();render()});
      return loading;
    }
    const date=(day,row)=>shortDate(day,row.monthly);
    // The day and the time of a quote must be in one time zone: at 21:00 UTC it is already tomorrow in Dubai.
    const dubai=at=>new Date(at*1000).toLocaleString("en-GB",{day:"numeric",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit",timeZone:"Asia/Dubai"}).replace(","," ·")+" Dubai";
    // Monthly observations are dated on the first of the period they cover.
    function ageLabel(row,last,now) {
      if(row.live)return MenaObservations.shownStatus(MenaObservations.quoteStatus(row.live,+now));
      const asOf=new Date(last[0]);
      const months=(now.getUTCFullYear()-asOf.getUTCFullYear())*12+now.getUTCMonth()-asOf.getUTCMonth();
      const days=Math.floor((now-asOf)/864e5);
      const age=row.monthly ? (months>1 ? months+" months old" : "") : (days>3 ? days+" days old" : "");
      return [row.status==="retained"?"Retained":"",age].filter(Boolean).join(" · ");
    }
    /* What kind of price a row holds. A quote, a settlement, a spot price and a monthly mean are not interchangeable. */
    const basisOf=row=>row.live?"Futures, delayed":row.type==="Futures"?"Futures daily close":row.type||(row.monthly?"Monthly average":"Daily reading");
    const liveBasis=row=>row.live&&row.type!=="Futures"?row.type+", delayed":basisOf(row);
    function render() {
      const overview=panel.closest("[data-market]")?.dataset.market==="overview";
      if(filter.options.length)filter.options[0].textContent=overview?"Highlights":"All";
      const focus=["brent","wti","ttf","jkm","gold","wheat"];
      const keys=groups[filter.value] || (overview?focus:ids);
      for(const control of panel.querySelectorAll(".market-comparisons [data-commodity-chart]")){
        const pair=comparisons[control.dataset.commodityChart];
        control.disabled=!pair?.every(id=>rows.some(row=>row.id===id&&row.points.length));
      }
      const selected=horizons.find(([id])=>id===period.value)?.[1];
      basisNote.textContent=MenaObservations.periodNote(period.value,"reading")+
        (period.value==="war"?" Monthly averages compare with January 2026.":["1","7"].includes(period.value)?" Monthly averages have no change this short.":"")+
        " Interest rates move in basis points (bp).";
      tbody.closest("table").tHead.rows[0].cells[3].textContent=period.value==="war"?"vs pre-war":selected+" change";
      // The Markets table is drawn when that page is open; Today has its own short list.
      if(!window.menaLater?.("markets",render))renderRows(tbody,keys,period.value);
      renderToday();
      if(!study.closest("[hidden]"))renderStudy();
    }
    function renderRows(target,keys,selectedPeriod="war") {
      const now=new Date();
      const list=keys.map(id=>rows.find(row=>row.id===id) || (softNames[id]&&rows.length?{name:softNames[id],points:[]}:null)).filter(Boolean);
      const html=list.length?list.map(row=>{
        if(!row.points.length)return `<tr><th scope="row">${esc(row.name)}</th><td colspan="3" class="mute">Unavailable</td></tr>`;
        const last=row.points.at(-1);
        // Rates move in basis points; a percent change of a rate would mislead.
        const age=ageLabel(row,last,now);
        // A rolling change from an old reading misleads; a change from the fixed pre-war date stays true when dated.
        const was=baseline(row);
        const result=selectedPeriod!=="war"&&(row.status==="retained"||age)?null:comparison({...row,prewar:was},selectedPeriod);
        const session=!age&&selectedPeriod==="1"&&Number.isFinite(row.live?.change)?row.live.change:null;
        const change=session??(result?(row.rate?Math.round(result.change):result.change):null);
        const value=change===null?"—":(change>0?"+":"")+(row.rate?change+" bp":change.toFixed(1)+"%");
        return `<tr><th scope="row"><button type="button" class="market-name" data-commodity-chart="${row.id}">${esc(row.name)}</button>
          <small>${esc(row.unit)}${row.live?.contract?", "+esc(MenaObservations.contractLabel(row.live)):row.sources[last[0]]?", "+esc(row.sources[last[0]].contract):""} · ${link(row.live?window.menaFuturesUrl(row.quote,row.live):row.sources[last[0]]?.url || row.sourceUrl || row.url,row.sourceLabel==="World Bank Pink Sheet"?"World Bank":row.sourceLabel || row.source || "Source unavailable")}</small></th>
          <td class="num">${was?`${format.format(was[1])}<small>${esc(date(was[0],row))}</small>`:'<span class="mute">—</span>'}</td>
          <td class="num">${row.labels?.[last[0]]?esc(row.labels[last[0]])+" · estimate":format.format(last[1])}
          <small><span class="basis">${esc(liveBasis(row))}<span class="sep"> · </span></span>${row.live?dubai(row.live.at):esc(date(last[0],row))}${age?` · <span class="age-badge">${age}</span>`:""}</small></td>
          <td class="num" data-direction="${change===null||row.rate||groups.fx.includes(row.id)?"":change>0?"up":change<0?"down":""}">${value}
          ${session!==null?"<small>on the session</small>":result?`<small>vs ${esc(date(result.base[0],row))}</small>`:`<small>${row.labels?.[last[0]]?"Latest is an estimate":age?"Latest is old":row.monthly&&["1","7"].includes(selectedPeriod)?"Monthly data":"No earlier reading"}</small>`}</td></tr>`;
      }).join(""):'<tr><td colspan="4" class="empty">Commodity data unavailable. <button type="button" class="btn sm" data-commodity-retry>Retry</button></td></tr>';
      if(target.innerHTML!==html)target.innerHTML=html;
    }
    const oilSeries=()=>rows.filter(row=>comparisons.compare.includes(row.id)).map(row=>({...row,points:row.settled}));
    function studyTable(day,series,back){
      const dated=(row,point)=>{
        const src=row.sources?.[point[0]];
        return src?link(src.url,shortDate(point[0])):esc(shortDate(point[0]));
      };
      // Only instruments with a reading after the event earn a row, and only horizons that anyone reached earn a column.
      const studied=series.map(row=>({row,result:eventStudy(row,day)})).filter(entry=>entry.result);
      const moved=studied.filter(({result})=>result.results.some(Boolean));
      const quiet=studied.filter(({result})=>!result.results.some(Boolean));
      const horizonsShown=["Event day","Day +1","Day +7"].map((label,index)=>({label,index})).filter(({index})=>moved.some(({result})=>result.results[index]));
      const body=moved.map(({row,result})=>{
        const asset=back?`<a href="${esc(routeFor(row.id,day,back))}">${esc(row.name)}</a>`:esc(row.name);
        const observed=`${format.format(result.base[1])} ${esc(row.unit||"pts")}<small>${dated(row,result.base)}</small>`;
        return `<tr><th scope="row">${asset}<small>${link(row.url,row.sourceLabel||row.source||"Source unavailable")}${row.status==="retained"?" · retained":""}</small></th><td data-label="Before">${observed}</td>${horizonsShown.map(({label,index})=>{
          const reading=result.results[index];
          return reading?`<td data-label="${label}">${reading.change>0?"+":""}${reading.change.toFixed(2)}${row.rate?" bp":"%"}<small>${format.format(reading.point[1])} ${esc(row.unit||"pts")} · ${dated(row,reading.point)}</small></td>`:`<td data-label="${label}">No reading</td>`;
        }).join("")}</tr>`;
      }).join("");
      const missing=quiet.length?`<p class="note" data-study-missing>No comparable reading: ${quiet.map(({row,result})=>esc(row.name)+(result.base?" (no endpoint)":" (no baseline)")).join(", ")}.</p>`:"";
      return (body?`<div class="scroll market-study" tabindex="0" role="region" aria-label="Market observations around selected date"><table class="t">
        <thead><tr><th scope="col">Instrument</th><th scope="col">Before the event</th>${horizonsShown.map(({label})=>`<th scope="col">${label}</th>`).join("")}</tr></thead>
        <tbody>${body}</tbody></table></div>`:"")+missing||'<p class="mute">No daily observations available.</p>';
    }
    function renderStudy(){
      const day=studyDate.value;
      if(!Number.isFinite(dateStamp(day))||day>studyDate.max){
        study.textContent="Choose a valid date through today.";
        return;
      }
      const equities=window.menaVerifiedEquitySeries?.()||[];
      study.innerHTML=studyTable(day,[...oilSeries(),...equities])+
        '<p class="note">Daily oil closes and verified index closes only. Intraday prices, monthly benchmarks and unverified closes are excluded.</p>';
    }
    function show(id,day,back,mark) {
      const keys=Object.hasOwn(comparisons,id)?comparisons[id]:[id];
      const series=keys.map(key=>rows.find(row=>row.id===key)).filter(row=>row?.points.length);
      if(series.length!==keys.length)return;
      chart.open(series.map(row=>{
        const note=[row.note,ageLabel(row,row.points.at(-1),new Date())];
        const sources={...row.sources};
        const close=row.sources[row.settled.at(-1)?.[0]];
        if(close)note.push("Daily close: "+close.contract);
        if(row.live){
          const label=[liveBasis(row),MenaObservations.contractLabel(row.live),dubai(row.live.at)].filter(Boolean).join(" · ");
          note.push("Last point: "+label);
          sources[row.points.at(-1)[0]]={source:row.sourceLabel+" · "+label,url:window.menaFuturesUrl(row.quote,row.live)};
        }
        return {...row,sources,note:note.filter(Boolean).join(" · "),source:row.source?.replace("daily settlement","daily close")};
      }),{range:day&&series.every(row=>!row.monthly)?"event":"war",day,back,mark,aside:window.menaMarketNews?.(keys)||""});
    }
    async function enter() {
      const hash=location.hash;
      const parts=hash.slice(1).split("/");
      if(!["markets","commodities","sources"].includes(parts[0])) {activeRoute="";return}
      await load();
      if(hash!==location.hash || hash===activeRoute)return;
      render();
      activeRoute=hash;
      const route=parts[0]==="commodities"?parts.slice(1):parts[1]==="chart"?parts.slice(2):[];
      if(!route[0])return;
      let back="";
      try {back=decodeURIComponent(route[2]||"")} catch {}
      show(route[0],route[1],back);
    }
    filter.innerHTML=Object.entries(categories).map(([key,value])=>`<option value="${key}">${value}</option>`).join("");
    filter.addEventListener("change",render);
    period.addEventListener("change",render);
    studyDate.addEventListener("change",renderStudy);
    window.addEventListener("mena:equity-closes",()=>{if(!study.closest("[hidden]"))renderStudy()});
    panel.querySelector(".market-expand").addEventListener("click",()=>{filter.value="all"});
    // Both views use the same observation dates, price bases and chart drawer.
    const todayAsset=document.getElementById("todayAsset");
    const todayPrices=document.getElementById("todayPrices");
    let group="";const previews={};
    todayAsset.innerHTML=["",...Object.keys(groups)].map(key=>`<button type="button" data-group="${key}" aria-pressed="${!key}"><b>${key?esc(categories[key]):"Gulf &amp; Egypt stocks"}</b><small>&nbsp;</small></button>`).join("");
    function preview(key,text) {
      if(previews[key]===text)return;
      previews[key]=text;todayAsset.querySelector(`[data-group="${key}"] small`).textContent=text||"\u00a0";
    }
    /* Today's short list: the same readings and baselines as the Markets table, one line each. */
    function renderToday() {
      if(!rows.length&&!loadedAt&&!group)return;
      const now=new Date(),change=row=>row?.points.length?comparison({...row,prewar:baseline(row)},"war")?.change??null:null;
      const shortDay=row=>new Intl.DateTimeFormat("en-GB",{day:row.monthly?undefined:"numeric",month:"short",timeZone:"UTC"}).format(new Date(row.points.at(-1)[0]+"T00:00:00Z")).replace(" ","\u00a0");
      const words=(row,move)=>move==null?"":(move>0?"+":move<0?"−":"")+(row.rate?Math.abs(Math.round(move))+" bp":Math.abs(move).toFixed(1)+"%");
      for(const [key,[id,name]] of Object.entries(leads)){
        const row=rows.find(r=>r.id===id),move=change(row);
        preview(key,move==null?"":name+" "+words(row,move)+(!row.live&&ageLabel(row,row.points.at(-1),now)?" to "+shortDay(row):""));
      }
      if(!group)return;
      const html=window.menaPriceTable("Benchmark",groups[group].map(id=>rows.find(row=>row.id===id)).filter(row=>row?.points.length).map(row=>{
        const last=row.points.at(-1),was=baseline(row),age=ageLabel(row,last,now),estimate=row.labels?.[last[0]];
        const neutral=row.rate||groups.fx.includes(row.id);
        const session=age||row.monthly?null:row.live&&Number.isFinite(row.live.change)?row.live.change:comparison(row,"1")?.change??null;
        return {name:`<button type="button" class="market-name" data-commodity-chart="${row.id}" title="${esc(row.sourceLabel||row.source||"")}">${esc(row.name)}</button> <small>${esc(row.unit)}</small>`,
          before:was?format.format(was[1]):"",beforeTitle:was?esc(date(was[0],row)):"No reading before the war",
          now:estimate?esc(estimate):format.format(last[1]),move:change(row),rate:row.rate,
          day:session==null?"":`<span class="${neutral?"":session<0?"pct-neg":session>0?"pct-pos":""}">${session>0?"+":session<0?"−":""}${row.rate?Math.abs(Math.round(session))+" bp":Math.abs(session).toFixed(2)+"%"}</span>`,
          age,neutral,date:shortDay(row)+(estimate?" est.":"")};
      }),'Prices unavailable. <button type="button" class="btn sm" data-commodity-retry>Retry</button>',`${esc(categories[group])}: price before the war, latest price and the change between them`);
      if(todayPrices.dataset.html!==html){
        const held=todayPrices.contains(document.activeElement)?document.activeElement.dataset.commodityChart:null;
        todayPrices.innerHTML=html;todayPrices.dataset.html=html;
        if(held)todayPrices.querySelector(`[data-commodity-chart="${held}"]`)?.focus({preventScroll:true});
      }
    }
    todayAsset.addEventListener("click",async event=>{
      const button=event.target.closest("[data-group]");
      if(!button)return;
      const key=group=button.dataset.group;
      for(const other of todayAsset.children)other.setAttribute("aria-pressed",String(other===button));
      document.getElementById("todayMktNote").hidden=!!key;document.getElementById("gulfHours").hidden=!!key;
      document.getElementById("todayIdx").hidden=!!key;
      document.getElementById("todayBenchmarks").hidden=!key;
      document.getElementById("todayMarketLink").href=key?"#markets/commodities":"#markets/indices";
      if(!key){document.getElementById("todayMktSaid").textContent="Gulf and Egypt stocks shown";return}
      await load();
      if(group===key){renderToday();document.getElementById("todayMktSaid").textContent=categories[key]+" prices shown"}
    });
    async function onPriceClick(event){
      const button=event.target.closest("[data-commodity-chart],[data-commodity-retry]");
      if(!button)return;
      if(button.hasAttribute("data-commodity-retry")) loadedAt=0;
      await load();
      if(button.dataset.commodityChart)show(button.dataset.commodityChart);
    }
    panel.addEventListener("click",onPriceClick);
    todayPrices.addEventListener("click",onPriceClick);
    document.addEventListener("mena:view",enter);
    enter();
    return {
      applyQuotes,preview,
      async open(id,opts) {await load();show(id,undefined,undefined,opts?.mark);},
      async latest(id) {
        await load();
        const row=rows.find(series=>series.id===id),point=row?.points.at(-1);
        if(!point)return null;
        return {point,points:row.points,history:row.settled,closeSource:row.sources[row.settled.at(-1)?.[0]],settled:row.settled.at(-1)||null,live:row.live||null,title:row.title,type:row.type,unit:row.unit,sourceLabel:row.sourceLabel||row.source,url:row.url,checkedAt:row.checkedAt,retained:row.status==="retained",status:row.status==="retained"?"Last successful data retained":
          ageLabel(row,point,new Date())?"Delayed observation":"Latest published observation"};
      },
      async eventContext(day,back,topic) {
        await load();
        if(!Number.isFinite(Date.parse(day)))return "";
        if(topic==="food") {
          const wheat=rows.find(row=>row.id==="wheat");
          const last=wheat?.points.filter(([month])=>month.slice(0,7)<day.slice(0,7)).at(-1);
          return `<p>${last?`Wheat before the event month · ${format.format(last[1])} USD/metric ton · ${shortDate(last[0],wheat.monthly)}`:"Wheat observation unavailable."}</p>
            <a class="btn sm" href="${esc(routeFor("wheat",day,back))}">Wheat chart</a>`;
        }
        // Prices for a story's own day arrive later. Until one exists, offer the charts instead of a table of dashes.
        const series=oilSeries();
        const priced=series.some(row=>{const r=eventStudy(row,day);return r?.results.some(Boolean)});
        return `${priced?`<p class="note">Moves are measured from the last reading in the four days before the coverage date (UTC).</p>
          ${studyTable(day,series,back)}`:""}
          <a class="btn sm" href="${esc(routeFor("compare",day,back))}">Compare oil</a>
          <a class="btn sm" href="${esc(routeFor("gas",day,back))}">Gas charts</a>`;
      },
    };
  };
})();
