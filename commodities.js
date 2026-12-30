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
  const categories={all:"All prices",energy:"Energy",food:"Food",softs:"Coffee, cocoa & sugar",metals:"Metals",fertiliser:"Fertiliser",rates:"Dollar rates",fx:"Currencies"};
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
  /* Markets sets every period side by side, so no period has to be chosen before a move can be read. */
  const PERIODS=[["1","1D"],["7","1W"],["30","1M"],["ytd","YTD"],["365","1Y"]];
  /* A period that no row can show is left out. */
  const shownPeriods=(rows,full)=>PERIODS.slice(0,full?5:3).filter(([p])=>rows.some(r=>r.moves?.[p]!=null));
  /* What each column is measured from. A sentence about a column carries that column's class, so it goes when the column does. */
  window.menaPeriodNote=(rows,full,{monthly=false,quoted=false}={})=>{
    const names=shownPeriods(rows,full).filter(([p])=>["7","30"].includes(p)).map(([,name])=>name),has=p=>shownPeriods(rows,full).some(([q])=>q===p);
    return `Since the war compares with the last ${quoted?"price":"close"} on or before 27 Feb 2026${monthly?", or with the January average for a monthly price":""}.`+
      (has("1")?` <span class="n-p1">1D is the change on the previous close.</span>`:"")+
      (names.length?` <span class="n-wide">${window.MenaAnswers.words(names)} ${names.length===1?"compares":"compare"} with the last ${quoted?"price":"close"} at least that long ago.</span><span class="n-phone">1${has("30")?"M":"W"} compares with the last ${quoted?"price":"close"} at least that long ago.</span>`:"")+
      (has("365")?` <span class="n-p365">1Y compares with the last ${quoted?"price":"close"} at least a year ago.</span>`:"")+
      (has("ytd")?` <span class="n-pytd">YTD compares with the last ${quoted?"price":"close"} of the year before.</span>`:"");
  };
  window.menaMarketTable=(first,rows,{full=false,empty="",caption="",date=""}={})=>{
    /* A phone keeps four columns, so a cell across the row is split after the fourth. */
    const periods=shownPeriods(rows,full),spare=periods.length+(full?1:0),none='<span class="mute">–</span>';
    /* A rate moves in basis points, so it has no bar beside the percentages. */
    const scale=Math.max(.01,...rows.map(r=>r.rate?0:Math.abs(r.move||0)));
    const change=(v,r,digits=1)=>{
      if(v==null||!Number.isFinite(v))return none;
      const size=r.rate?Math.abs(Math.round(v))+" bp":Math.abs(v).toFixed(digits)+"%",flat=!parseFloat(size);
      return `<span class="${r.neutral||flat?"":v<0?"pct-neg":"pct-pos"}">${flat?"":v>0?"+":"−"}${size}</span>`;
    };
    let group="";
    const line=r=>{
      const head=r.group&&r.group!==group?`${group?"</tbody><tbody>":""}<tr class="mkt-group"><th scope="rowgroup" colspan="4">${r.group}</th><td class="mkt-rest" colspan="${spare}"></td></tr>`:"";
      group=r.group||group;
      if(r.missing)return head+`<tr><th scope="row">${r.name}</th><td colspan="3" class="mute">Unavailable</td><td class="mkt-rest" colspan="${spare}"></td></tr>`;
      const on=r.date&&r.date!==date?r.date:"";   // the panel's own date is not repeated in a row
      return head+`<tr><th scope="row">${r.name}${r.sub?` <small>${r.sub}</small>`:""}</th>
        <td class="num mkt-before"${r.beforeTitle?` title="${r.beforeTitle}"`:""}>${r.before?`${full&&r.beforeDate?`<small>${r.beforeDate}</small> `:""}${r.before}`:none}</td>
        <td class="num mkt-now"><b>${r.now}</b>${on||r.age?`<small class="mkt-day">${on}${r.age?`${on?", ":""}<span class="age-badge">${r.age}</span>`:""}</small>`:""}</td>
        <td class="num mkt-move">${r.move==null?none:r.rate?change(r.move,r):`<i class="mk-bar" aria-hidden="true" data-side="${r.move<0?"loss":"gain"}"${r.neutral?" data-neutral":""} style="--move:${(50*Math.abs(r.move)/scale).toFixed(1)}%"></i>${change(r.move,r)}`}</td>
        ${periods.map(([p])=>`<td class="num mkt-p${p}">${change(r.moves?.[p],r,p==="1"?2:1)}</td>`).join("")}
        ${full?`<td class="mkt-when">${r.when}</td>`:""}</tr>`;
    };
    return (caption?`<caption class="watch-sr">${caption}</caption>`:"")+`<thead><tr><th scope="col">${first}</th><th scope="col" class="num mkt-before">Before the war</th><th scope="col" class="num mkt-now">Latest</th><th scope="col" class="num mkt-move">Since the war</th>${periods.map(([p,name])=>`<th scope="col" class="num mkt-p${p}">${name}</th>`).join("")}${full?'<th scope="col" class="mkt-when">Latest reading</th>':""}</tr></thead><tbody>${rows.map(line).join("")||`<tr><td class="empty" colspan="4">${empty}</td></tr>`}</tbody>`;
  };
  // The reading that speaks for each group on its button, so a reader sees what is inside before opening it.
  const leads={energy:["brent","Brent"],food:["wheat","Wheat"],softs:["cocoa","Cocoa"],metals:["gold","Gold"],fertiliser:["urea","Urea"],rates:["fed-upper","Fed rate"],fx:["egp","EGP per $"]};
  window.startMenaCommodities=({getJson,esc,link,chart})=>{
    const table=document.getElementById("mkCom");
    const filter=document.getElementById("commodityFilter");
    const panel=document.getElementById("marketCommodities");
    const event=document.getElementById("marketEventStudy");
    const study=document.getElementById("marketStudyResults");
    const studyDate=document.getElementById("marketStudyDate");
    const basisNote=document.getElementById("commodityBasis");
    const {comparison,dateStamp,eventStudy}=MenaObservations;
    studyDate.max=new Date().toISOString().slice(0,10);
    let rows=[], loading, loadedAt=0, activeRoute="";
    const {observations,baseline}=window.MenaMarketChart;
    let quotes={};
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
      }).finally(()=>{loading=null;render()});
      return loading;
    }
    const date=(day,row)=>shortDate(day,row.monthly);
    // The day and the time of a quote must be in one time zone: at 21:00 UTC it is already tomorrow in Dubai.
    const dubai=at=>new Date(at*1000).toLocaleString("en-GB",{day:"numeric",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit",timeZone:"Asia/Dubai"}).replace(","," ·")+" Dubai";
    // Monthly observations are dated on the first of the period they cover.
    function ageLabel(row,last,now) {
      // A quote that has stopped moving is a closed market: the row gives its time instead of a warning.
      if(row.live){const status=MenaObservations.quoteStatus(row.live,+now);return status==="Stale"?"":status}
      const asOf=new Date(last[0]);
      const months=(now.getUTCFullYear()-asOf.getUTCFullYear())*12+now.getUTCMonth()-asOf.getUTCMonth();
      const days=Math.floor((now-asOf)/864e5);
      const age=row.monthly ? (months>1 ? months+" months old" : "") : (days>3 ? days+" days old" : "");
      return [row.status==="retained"?"Retained":"",age].filter(Boolean).join(" · ");
    }
    /* What kind of price a row holds. A quote, a settlement, a spot price and a monthly mean are not interchangeable. */
    const basisOf=row=>row.live?"Futures, delayed":row.type==="Futures"?"Futures daily close":row.type||(row.monthly?"Monthly average":"Daily reading");
    const liveBasis=row=>row.live&&row.type!=="Futures"?row.type+", delayed":basisOf(row);
    /* A price before and after is written to the same number of decimals, so the two can be read down the column. */
    const decimals=(...values)=>{const n=Math.max(...values.map(v=>(format.format(v).split(".")[1]||"").length),Math.max(...values)<1?3:0),f=new Intl.NumberFormat("en-GB",{minimumFractionDigits:n,maximumFractionDigits:n});return v=>f.format(v)};
    const recent=(row,now)=>row.monthly||now-dateStamp(row.points.at(-1)[0])<5*864e5;
    const clockOf=at=>new Date(at*1000).toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit",timeZone:"Asia/Dubai"});
    /* A quote has a time, so its day is the day in Dubai, as in the panel's own date; a close keeps its trading day. */
    const shortDay=row=>new Intl.DateTimeFormat("en-GB",{day:row.monthly?undefined:"numeric",month:"short",timeZone:row.live?"Asia/Dubai":"UTC"}).format(row.live?row.live.at*1000:new Date(row.points.at(-1)[0]+"T00:00:00Z")).replace(" ","\u00a0");
    /* The prices that speak for the Gulf: its own crude, what it sells, what it eats, and the dollar its pegs follow. */
    const LEAD=["brent","dubai-crude","wti","ttf","jkm","gold","aluminium","wheat","urea","fed-upper","egp","try"];
    /* The changes a row can honestly show: a rolling change needs a reading of the last few days, and a change to a new
       futures contract is not a day's move. */
    function movesOf(row,now) {
      const fresh=row.status!=="retained"&&recent(row,now);
      const at=period=>fresh?comparison(row,period):null;
      return {...Object.fromEntries(["7","30","ytd","365"].map(period=>[period,at(period)?.change??null])),
        "1":fresh&&!row.monthly?MenaObservations.dayMove(row,+now):null};
    }
    const sinceWar=row=>row.points.length?comparison({...row,prewar:baseline(row)},"war")?.change??null:null;
    function tableRow(row,now,full,newest="",clock=0) {
      if(!row.points.length)return {name:esc(row.name),missing:true};
      const last=row.points.at(-1),was=baseline(row),estimate=row.labels?.[last[0]],write=decimals(...(was?[was[1],last[1]]:[last[1]]));
      const age=ageLabel(row,last,now).replace(/^Retained/,"last check failed");
      const contract=row.live?.contract?MenaObservations.contractLabel(row.live):row.sources[last[0]]?.contract||"";
      const url=row.live?window.menaFuturesUrl(row.quote,row.live):row.sources[last[0]]?.url||row.sourceUrl||row.url;
      const source=row.sourceLabel==="World Bank Pink Sheet"?"World Bank":(row.sourceLabel||row.source||"Source unavailable").replace(/ · USD inferred.*$/,"");
      return {name:`<button type="button" class="market-name" data-commodity-chart="${row.id}">${esc(row.name)}</button>`,
        sub:esc(row.unit)+(full?(contract?", "+esc(contract):"")+`<span class="mkt-src"> · ${link(url,source)}</span>`:""),
        before:was?write(was[1]):"",beforeDate:was&&was[0]!=="2026-02-27"?esc(shortDay({points:[was],monthly:row.monthly})):"",beforeTitle:was?esc(date(was[0],row)):"No reading before the war",
        now:estimate?esc(estimate):write(last[1]),date:(row.live&&shortDay(row)===newest&&clock-row.live.at>=900?"at "+clockOf(row.live.at):shortDay(row))+(estimate?" est.":""),age,
        when:`<span class="basis">${esc(liveBasis(row))}</span> <small>${row.live?dubai(row.live.at).replace(/ \d{4}(?= )/,""):shortDay(row)}${estimate?", estimate":""}${age?`, <span class="age-badge">${age}</span>`:""}</small>`,
        move:sinceWar(row),moves:movesOf(row,now),rate:row.rate,neutral:row.rate||groups.fx.includes(row.id)};
    }
    function render() {
      const short=panel.closest("[data-market]")?.dataset.market!=="commodities",now=new Date();
      for(const control of panel.querySelectorAll(".market-comparisons [data-commodity-chart]")){
        const pair=comparisons[control.dataset.commodityChart];
        control.disabled=!pair?.every(id=>rows.some(row=>row.id===id&&row.points.length));
      }
      // The Markets table is drawn when that page is open; Today has its own short list.
      if(!window.menaLater?.("markets",render)){
        const keys=short?LEAD:groups[filter.value]||ids,titled=!short&&!groups[filter.value];
        const shown=keys.map(id=>rows.find(row=>row.id===id)||(softNames[id]&&rows.length?{name:softNames[id],points:[]}:null)).filter(Boolean);
        /* Currencies trade all day, so they set the time only when nothing else is shown. */
        const quoted=shown.filter(row=>row.live),futures=quoted.filter(row=>!groups.fx.includes(row.id));
        const at=Math.max(0,...(futures.length?futures:quoted).map(row=>row.live.at)),newest=shown.filter(row=>row.points.length).map(row=>row.points.at(-1)[0]).sort().at(-1);
        document.getElementById("commodityDate").textContent=at?(futures.length?"Latest futures price ":"Latest price ")+dubai(at).replace(" ·",",").replace(/ \d{4},/,","):newest?"To "+shortDate(newest):"";
        const panelDay=at?shortDay({live:{at}}):newest?shortDay({points:[[newest]]}):"";
        const lines=shown.map(row=>({...tableRow(row,now,!short,panelDay,at),group:titled?esc(categories[Object.keys(groups).find(key=>groups[key].includes(row.id))]):""}));
        basisNote.innerHTML="A price more than 15 minutes older than the time above shows its own time or date. A dash means no price recent enough, or often enough, to compare. "+window.menaPeriodNote(lines,!short,{quoted:true,monthly:shown.some(row=>row.monthly)})+(shown.some(row=>row.rate)?" Rates move in basis points (bp).":"")+
          (shown.some(row=>row.labels?.[row.points.at(-1)?.[0]])?" An estimated price is not compared.":"")+
          (shown.some(row=>/USD inferred/.test(row.sourceLabel))?" Dubai crude and Asian LNG: the dollar unit is inferred from earlier closes.":"");
        const html=window.menaMarketTable("Price",lines,
          {full:!short,caption:"Prices before the war and now, with the change over each period",date:panelDay,
            empty:'Commodity data unavailable. <button type="button" class="btn sm" data-commodity-retry>Retry</button>'});
        if(table.dataset.html!==html){
          const held=table.contains(document.activeElement)?document.activeElement.dataset.commodityChart:null;
          table.innerHTML=html;table.dataset.html=html;
          if(held)table.querySelector(`[data-commodity-chart="${held}"]`)?.focus({preventScroll:true});
        }
        if(event.open)renderStudy();
      }
      renderToday();
      document.dispatchEvent(new Event("mena:prices"));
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
      const missing=quiet.length?`<p class="note" data-study-missing>No comparable reading: ${quiet.map(({row,result})=>esc(row.name)).join(", ")}. There is no close near that date, or none before it.</p>`:"";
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
    event.addEventListener("toggle",()=>{if(event.open)load().then(renderStudy)});
    studyDate.addEventListener("change",renderStudy);
    window.addEventListener("mena:equity-closes",()=>{if(event.open&&!study.closest("[hidden]"))renderStudy()});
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
      const now=new Date(),change=row=>row?sinceWar(row):null;
      const words=(row,move)=>move==null?"":(move>0?"+":move<0?"−":"")+(row.rate?Math.abs(Math.round(move))+" bp":Math.abs(move).toFixed(1)+"%");
      for(const [key,[id,name]] of Object.entries(leads)){
        const row=rows.find(r=>r.id===id),move=change(row);
        preview(key,move==null?"":name+" "+words(row,move)+(!row.live&&ageLabel(row,row.points.at(-1),now)?" to "+shortDay(row):""));
      }
      if(!group)return;
      const html=window.menaPriceTable("Benchmark",groups[group].map(id=>rows.find(row=>row.id===id)).filter(row=>row?.points.length).map(row=>{
        const last=row.points.at(-1),was=baseline(row),age=ageLabel(row,last,now),estimate=row.labels?.[last[0]],write=decimals(...(was?[was[1],last[1]]:[last[1]]));
        const neutral=row.rate||groups.fx.includes(row.id);
        const session=movesOf(row,now)["1"];
        return {name:`<button type="button" class="market-name" data-commodity-chart="${row.id}" title="${esc(row.sourceLabel||row.source||"")}">${esc(row.name)}</button> <small>${esc(row.unit)}</small>`,
          before:was?write(was[1]):"",beforeTitle:was?esc(date(was[0],row)):"No reading before the war",
          now:estimate?esc(estimate):write(last[1]),move:change(row),rate:row.rate,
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
      applyQuotes,preview,render,
      /* The daily prices behind the one-sentence titles. A price more than a few days old answers nothing about now, so it is left out. */
      facts() {
        const now=new Date(),short={ttf:"Dutch gas",jkm:"Asian LNG",brent:"Brent"};
        return rows.filter(row=>row.points.length&&!row.monthly&&row.type!=="Spot"&&recent(row,now)).map(row=>{
          const moves=movesOf(row,now);
          return {id:row.id,name:short[row.id]||row.name,group:Object.keys(groups).find(key=>groups[key].includes(row.id)),price:row.points.at(-1)[1],move:sinceWar(row),day:moves["1"],week:moves["7"],month:moves["30"]};
        });
      },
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
