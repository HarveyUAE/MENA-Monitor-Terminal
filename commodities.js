(() => {
  "use strict";

  const groups={
    energy:["brent","wti","dubai-crude","ttf","japan-lng","henry-hub","thermal-coal"],
    food:["wheat","maize","rice","soybeans","palm-oil","sugar","coffee","cocoa"],
    metals:["gold","silver","copper","aluminium","iron-ore","nickel"],
    fertiliser:["urea","phosphate"],
    rates:["fed-upper","iorb","sofr"],
  };
  const categories={all:"All",energy:"Energy",food:"Food",metals:"Metals",rates:"Dollar rates"};
  // Gulf pegs: the UAE central bank anchors its base rate to IORB; other pegged banks follow Fed decisions.
  const notes={"japan-lng":"Landed imports; latest two monthly figures are estimates.",
    "iorb":"The UAE central bank anchors its base rate to this rate.",
    "fed-upper":"Gulf central banks with dollar pegs usually move with the Fed."};
  const comparisons={compare:["brent","wti"],gas:["ttf","japan-lng"]};
  const ids=Object.values(groups).flat();
  const format=new Intl.NumberFormat("en-GB",{maximumFractionDigits:2});
  const routeFor=(id,day,back)=>"#markets/chart/"+id+(day?"/"+day+(back?"/"+encodeURIComponent(back):""):"");
  const shortDate=(day,monthly=false)=>new Intl.DateTimeFormat("en-GB",{
    day:monthly?undefined:"numeric",month:"short",year:"numeric",timeZone:"UTC",
  }).format(new Date(day+"T00:00:00Z"));

  window.startMenaCommodities=({getJson,esc,chart})=>{
    const tbody=document.getElementById("commodityRows");
    const filter=document.getElementById("commodityFilter");
    const panel=document.getElementById("marketCommodities");
    let rows=[], loading, loadedAt=0, activeRoute="";
    const {observations,baseline}=window.MenaMarketChart;
    document.getElementById("marketCommoditiesTitle").textContent="Spot, monthly averages & rates";
    const board=document.createElement("section");
    board.className="card c12 futures-board";
    board.setAttribute("aria-label","Energy and gold futures");
    document.querySelector(".market-tape").before(board);
    const history=document.createElement("details");
    history.innerHTML="<summary style=\"cursor:pointer;padding:10px;font-size:12px\">Dated snapshots · spot oil, shipping, FX and growth</summary>";
    const tape=document.getElementById("tape");
    tape.before(history);history.append(tape);
    document.getElementById("marketEquitiesTitle").textContent="Regional indices · dated closes";
    const contracts={BZ:"Brent",CL:"WTI",GC:"Gold"};
    let quotes={};
    const FUTURES_NOTE="Futures reflect traded contracts. EIA spot prices below are published several days later.";
    const pendingTile=symbol=>`<a class="futures-pending" aria-disabled="true"><b>${contracts[symbol]} <small>USD/${symbol==="GC"?"oz":"bbl"}</small></b>
        <span class="num">— <strong>&nbsp;</strong></span>
        <svg viewBox="0 0 100 32" aria-hidden="true"></svg>
        <small>Loading quote…</small></a>`;
    /* The board draws at once with placeholder tiles of the same shape, so the quotes fill space that is already held and the cards below never jump. */
    const drawBoard=(pending=false)=>{
      board.innerHTML='<div class="ch"><h2>Futures</h2><small>Yahoo Finance · delayed · session change</small></div><div class="futures-strip"'+(pending?' aria-busy="true"':'')+'>'+Object.keys(contracts).map(symbol=>pending?pendingTile(symbol):quoteTile(symbol)).join("")+'</div><p class="futures-note">'+FUTURES_NOTE+'</p>';
    };
    drawBoard(true);
    function quoteTile(symbol) {
      const q=quotes[symbol];
      const url="https://finance.yahoo.com/quote/"+symbol+"%3DF/";
      const name=contracts[symbol];
      if(!Number.isFinite(q?.price)||!Number.isFinite(q.at)||q.at<=0||q.at*1000>Date.now()+120000)
        return '<a href="'+url+'" target="_blank" rel="noopener">'+name+' · Check source ↗</a>';
      const stamp=new Date(q.at*1000);
      const delayed=q.retained||Date.now()-stamp.getTime()>3600000;
      const time=stamp.toISOString().slice(11,16)+" UTC";
      const trend=Array.isArray(q.trend)?q.trend.filter(Number.isFinite):[];
      const low=Math.min(...trend),span=Math.max(...trend)-low;
      const points=trend.map((value,i)=>[100*i/Math.max(1,trend.length-1),span?29-26*(value-low)/span:16].join(",")).join(" ");
      const move=Number.isFinite(q.change)?(q.change>0?"+":"")+q.change.toFixed(2)+"%":"—";
      return `<a target="_blank" rel="noopener" href="${url}" data-move="${Math.sign(q.change)}">
        <b>${name} <small>USD/${symbol==="GC"?"oz":"bbl"}</small></b>
        <span class="num">${q.price.toLocaleString("en-GB",{minimumFractionDigits:2,maximumFractionDigits:2})} <strong>${move}</strong></span>
        <svg viewBox="0 0 100 32" aria-hidden="true"><polyline points="${points}" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>
        <small>${delayed?"Last available · ":""}${esc(shortDate(stamp.toISOString().slice(0,10)))} · ${time} ↗</small></a>`;
    }
    async function refreshBoard() {
      if(document.hidden||!["#markets","#markets/"].includes(location.hash))return;
      try {
        const data=await window.menaSiteJson("data/market-quotes.json",{maxAgeMs:60000});
        for(const symbol of Object.keys(contracts)){
          const next=data?.[symbol],last=quotes[symbol];
          if(Number.isFinite(next?.price)&&next.price>0&&Number.isFinite(next.at)&&next.at>0&&next.at*1000<=Date.now()+120000&&(!last||next.at>=last.at))quotes[symbol]=next;
          else if(last)quotes[symbol]={...last,retained:true};
        }
      } catch { for(const key of Object.keys(quotes))quotes[key]={...quotes[key],retained:true}; }
      drawBoard();
    }
    document.addEventListener("mena:view",refreshBoard);
    document.addEventListener("visibilitychange",refreshBoard);
    setInterval(refreshBoard,120000);
    refreshBoard();
    function load() {
      if (loading) return loading;
      if (Date.now()-loadedAt<300000) return Promise.resolve(rows);
      loading=getJson("data/commodities.json",true).then(data=>{
        if(data?.version===1 && Array.isArray(data.series)) {
          rows=data.series.filter(row=>ids.includes(row?.id)).map(row=>({
            ...row,name:["brent","wti"].includes(row.id)?row.title+" spot":row.title,monthly:row.frequency==="Monthly",
            points:observations(row.observations),
            url:row.seriesUrl || row.sourceUrl,
            rate:row.unit==="%",
            note:notes[row.id]||row.type,
          }));
          loadedAt=Date.now();
        }
        return rows;
      }).finally(()=>{loading=null;render()});
      return loading;
    }
    const date=(day,row)=>shortDate(day,row.monthly);
    // The latest move against the previous observation: one day for daily series, one month for monthly averages.
    function step(row) {
      const p=row.points, a=p.at(-2), b=p.at(-1);
      if(!a||!b||!(a[1]>0)) return "";
      const d=row.rate?Math.round((b[1]-a[1])*100):(b[1]/a[1]-1)*100;
      if(!row.rate&&Math.abs(d)<0.05) return row.monthly?" · flat m/m":" · flat d/d";
      const text=row.rate?(d>0?"+":"")+d+" bp":(d>0?"+":"\u2212")+Math.abs(d).toFixed(1)+"%";
      return ` · <span class="step" data-direction="${d>0?"up":d<0?"down":""}">${text} ${row.monthly?"m/m":"d/d"}</span>`;
    }
    // A daily price more than three days old gets an amber badge, since readers take it as today's.
    function stale(row,last) {
      if(row.monthly||!last) return "";
      const days=Math.floor((Date.now()-Date.parse(last[0]+"T00:00:00Z"))/864e5);
      return days>3?` <span class="age-badge" title="Latest published observation">${days} days old</span>`:"";
    }
    function render() {
      const focus=["brent","wti","dubai-crude","ttf","japan-lng","gold","wheat","fed-upper","sofr"];
      const keys=focus.filter(id=>filter.value==="all" || groups[filter.value]?.includes(id));
      const list=keys.map(id=>rows.find(row=>row.id===id)).filter(Boolean);
      const html=list.length?list.map(row=>{
        const last=row.points.at(-1), before=baseline(row);
        // Rates move in basis points; a percent change of a rate would mislead.
        const change=last&&before?(row.rate?Math.round((last[1]-before[1])*100):before[1]>0?(last[1]/before[1]-1)*100:null):null;
        const value=change===null?"—":(change>0?"+":"")+(row.rate?change+" bp":change.toFixed(1)+"%");
        return `<tr><th scope="row"><button type="button" class="market-name" data-commodity-chart="${row.id}">${esc(row.name)}</button>
          <small>${esc(row.unit)}</small></th>
          <td class="num">${last?format.format(last[1]):"—"}${last?`<small>${esc(date(last[0],row))}${row.monthly?" avg":""}${row.status==="retained"?" · retained":""}${step(row)}${stale(row,last)}</small>`:""}</td>
          <td class="num" data-direction="${change===null?"":change>0?"up":change<0?"down":""}">${value}
          ${before?`<small>${esc(date(before[0],row))}</small>`:""}</td></tr>`;
      }).join(""):'<tr><td colspan="3" class="empty">Commodity data unavailable. <button type="button" class="btn sm" data-commodity-retry>Retry</button></td></tr>';
      if(tbody.innerHTML!==html)tbody.innerHTML=html;
    }
    function show(id,day,back,mark) {
      const keys=Object.hasOwn(comparisons,id)?comparisons[id]:[id];
      const series=keys.map(key=>rows.find(row=>row.id===key)).filter(Boolean);
      if(series.length) chart.open(series,{range:day&&series.every(row=>!row.monthly)?"event":"war",day,back,mark,aside:window.menaMarketNews?.(keys)||""});
    }
    async function enter() {
      const hash=location.hash;
      const parts=hash.slice(1).split("/");
      if(!["markets","commodities","sources"].includes(parts[0])) {activeRoute="";return}
      await load();
      if(hash!==location.hash || hash===activeRoute)return;
      activeRoute=hash;
      const route=parts[0]==="commodities"?parts.slice(1):parts[1]==="chart"?parts.slice(2):[];
      if(!route[0])return;
      let back="";
      try {back=decodeURIComponent(route[2]||"")} catch {}
      show(route[0],route[1],back);
    }
    filter.innerHTML=Object.entries(categories).map(([key,value])=>`<option value="${key}">${value}</option>`).join("");
    filter.addEventListener("change",render);
    panel.addEventListener("click",async event=>{
      const button=event.target.closest("[data-commodity-chart],[data-commodity-retry]");
      if(!button)return;
      await load();
      if(button.dataset.commodityChart)show(button.dataset.commodityChart);
    });
    document.addEventListener("mena:view",enter);
    enter();
    return {
      async open(id,opts) {await load();show(id,undefined,undefined,opts?.mark);},
      async latest(id) {
        await load();
        const row=rows.find(series=>series.id===id),point=row?.points.at(-1);
        if(!point)return null;
        return {point,points:row.points,title:row.title,type:row.type,unit:row.unit,sourceLabel:row.sourceLabel||row.source,url:row.url,checkedAt:row.checkedAt,status:row.status==="retained"?"Last successful data retained":
          Date.now()-Date.parse(point[0])>7*86400000?"Delayed observation":"Latest published observation"};
      },
      async eventContext(day,back,topic) {
        await load();
        if(!Number.isFinite(Date.parse(day)))return "";
        if(topic==="food") {
          const wheat=rows.find(row=>row.id==="wheat");
          const last=wheat?.points.filter(([month])=>month.slice(0,7)<day.slice(0,7)).at(-1);
          return `<p>${last?`Wheat before the event month · ${format.format(last[1])} USD/metric ton · ${shortDate(last[0],true)}`:"Wheat observation unavailable."}</p>
            <a class="btn sm" href="${esc(routeFor("wheat",day,back))}">Wheat chart</a>`;
        }
        const target=Date.parse(day),interval=86400000;
        const points=rows.filter(row=>["brent","wti"].includes(row.id)).map(row=>{
          const prior=row.points.filter(([d])=>Date.parse(d)<target && Date.parse(d)>=target-10*interval).at(-1);
          const after=row.points.find(([d])=>Date.parse(d)>=target && Date.parse(d)<=target+7*interval);
          const last=after || prior;
          const change=after&&prior&&prior[1]>0?(after[1]/prior[1]-1)*100:null;
          return `<li><a href="${esc(routeFor(row.id,day,back))}">${esc(row.name)}</a>
            <span>${last?`${format.format(last[1])} USD/bbl · ${shortDate(last[0])}${after?"":" · before event"}`:"No observation in the window"}${change===null?"":` · ${change>0?"+":""}${change.toFixed(2)}% vs. ${shortDate(prior[0])}`}</span></li>`;
        }).join("");
        return `<ul class="price-context-list">${points}</ul>
          <a class="btn sm" href="${esc(routeFor("compare",day,back))}">Compare oil</a>
          <a class="btn sm" href="${esc(routeFor("gas",day,back))}">Monthly gas charts</a>`;
      },
    };
  };
})();
