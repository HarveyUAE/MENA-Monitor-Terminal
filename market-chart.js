(() => {
  "use strict";

  const DAY = 86400000;
  const PREWAR = "2026-02-27";
  const MONTH_OFFSETS = {"30":1,"90":3,"365":12};
  const dates = value=>Date.parse(/^\d{4}-\d\d$/.test(value)?value+"-01":value);
  const iso = number=>new Date(number).toISOString().slice(0,10);
  const price = value=>new Intl.NumberFormat("en-GB",{maximumFractionDigits:2}).format(value);
  const colors=["var(--data)","var(--amber)"];
  const ranges=[["war","Pre-war"],["30","1M"],["90","3M"],["365","1Y"],["all","All"]];

  function observations(values) {
    const rows=new Map();
    for (const point of Array.isArray(values)?values:[]) {
      if (Array.isArray(point) && Number.isFinite(dates(point[0])) &&
        typeof point[0]==="string" && /^\d{4}-\d\d(?:-\d\d)?$/.test(point[0]) &&
        iso(dates(point[0])).startsWith(point[0]) &&
        (typeof point[1]==="number"||typeof point[1]==="string"&&/^[+-]?\d+(?:\.\d+)?$/.test(point[1].trim())) && Number.isFinite(Number(point[1]))) {
        rows.set(point[0],Number(point[1]));
      }
    }
    return [...rows].sort(([a],[b])=>dates(a)-dates(b));
  }
  function baseline(series) {
    if (Object.hasOwn(series,"prewar")) return series.prewar;
    if (series.monthly) return series.points.find(([day])=>day.slice(0,7)==="2026-01");
    return series.points.filter(([day])=>dates(day)<=dates(PREWAR) && dates(day)>=dates(PREWAR)-14*DAY).at(-1);
  }

  // The spark stores numeric plotting coordinates. Preserve the published
  // wording separately so a bound or range never becomes an exact return.
  function snapshot(row) {
    const points=observations(row.spark), last=points.at(-1);
    if (!last) return null;
    const [day,value]=last, quote=String(row.value??"").trim();
    const labels={...row.labels};
    const range=quote.match(/^(\d+(?:\.\d+)?)\s*[–—-]\s*(\d+(?:\.\d+)?)$/);
    if (range) {
      const mid=(Number(range[1])+Number(range[2]))/2;
      if (Math.abs(mid-value)>0.001) return null;
      labels[day]=quote+" (est. midpoint "+price(value)+")";
    } else if (/^[~≈<>≤≥]|\+$/.test(quote)) {
      labels[day]=quote;
    }
    return {name:row.label,unit:row.unit,points,sparse:true,labels,
      source:row.source,url:row.url,note:[row.delta,row.note].filter(Boolean).join(" · ")};
  }
  window.MenaMarketChart={baseline,observations,snapshot,start};

  function start({esc,openDrawer,saveFile,chartPng,toast,formatDate}) {
    const drawer=document.getElementById("drawer");
    const moneyLabel=(day,monthly)=>formatDate(monthly?day.slice(0,7):day);
    const label=(row,day,value)=>row.labels?.[day]??price(value);
    let current=null;

    function open(series,{range="war",day,back,mark,aside=""}={}) {
      const list=series.map(row=>({...row,points:observations(row.prewar?[...row.points,row.prewar]:row.points)}));
      const qualified=list.some(row=>Object.keys(row.labels||{}).length>0);
      if (!list.length) return;
      const stamps=list.flatMap(row=>row.points.map(([date])=>dates(date)));
      const latest=stamps.length?Math.max(...stamps):Date.now();
      const earliest=stamps.length?Math.min(...stamps):latest;
      const title=list.map(row=>row.name).join(" / ");
      const eventDay=dates(day);
      const allowed=Number.isFinite(eventDay)&&list.every(row=>!row.monthly)?[...ranges,["event","Event"]]:ranges;
      const comparison=list.length>1;
      const markTs=mark?dates(mark.date):NaN;
      const validMark=mark&&Number.isFinite(markTs)&&Number.isFinite(Number(mark.value))&&list.length===1&&!list[0].monthly?
        {...mark,value:Number(mark.value),ts:markTs}:null;
      current={list,title,qualified,latest,earliest,eventDay,back,allowed,mark:validMark,range:allowed.some(([id])=>id===range)?range:"war",
        view:"chart", scale:!qualified && comparison && !list.every(row=>row.unit===list[0].unit)?"indexed":"value"};
      const chartMarkup=`<h2 id="drT" class="rt">${esc(title)}</h2>
        <div class="market-chart-controls">
          <div><label for="marketChartRange">Range</label><select id="marketChartRange" class="btn sm">${[...allowed,["custom","Custom"]].map(([value,label])=>
            `<option value="${value}"${value===current.range?" selected":""}>${label}</option>`).join("")}</select></div>
          <div><label for="marketChartScale">Scale</label><select id="marketChartScale" class="btn sm"${qualified?" disabled":""}><option value="value"${current.scale==="indexed"?" disabled":""}>Value</option><option value="indexed"${current.scale==="indexed"?" selected":""}>Indexed to 100</option><option value="change">% change</option></select></div>
          <div><label for="marketChartView">Display</label><select id="marketChartView" class="btn sm"><option value="chart">Chart</option><option value="table">Table</option></select></div>
          <button type="button" class="btn sm" id="marketChartCsv">CSV</button>
          <button type="button" class="btn sm" id="marketChartPng">PNG</button>
        </div>
        <div class="market-chart-controls" id="marketChartCustom" hidden>
          <div><label for="marketChartStart">From</label><input id="marketChartStart" type="date" value="${iso(earliest)}"></div>
          <div><label for="marketChartEnd">To</label><input id="marketChartEnd" type="date" value="${iso(latest)}"></div>
        </div>
        <div id="marketChartBody"></div><p class="note" id="marketChartBasis"></p>
        <ul class="market-chart-sources">${list.map(row=>`<li>${esc(row.name)} · ${row.url?.startsWith("https://")?`<a href="${esc(row.url)}" target="_blank" rel="noopener">${esc(row.source||"Source")}</a>`:esc(row.source||"Source unavailable")}${row.note?" · "+esc(row.note):""}</li>`).join("")}${validMark?`<li>${esc(validMark.label||"Marked value")} · ${esc(price(validMark.value))} · ${esc(formatDate(validMark.date))}${validMark.source?" · "+esc(validMark.source):""}</li>`:""}</ul>
        ${/^#event\/(situation|wire)\//.test(back||"")?`<a class="btn sm" href="${esc(back)}" data-chart-coverage-return>Back to coverage</a>`:""}`;
      openDrawer("Market chart",chartMarkup+aside,true);
      paint();
    }

    function selected() {
      const {list,range,latest,earliest,eventDay,scale}=current;
      const from=range==="war"?dates(PREWAR):range==="all"?earliest:range==="event"?eventDay-10*DAY:
        range==="custom"?dates(document.getElementById("marketChartStart").value):latest-Number(range)*DAY;
      const to=range==="event"?eventDay+7*DAY:range==="custom"?dates(document.getElementById("marketChartEnd").value):latest;
      const mark=current.mark;
      const markShown=mark&&scale==="value"&&mark.ts>=from&&(range==="event"||range==="custom"?mark.ts<=to:true)?mark:null;
      // Use a common calendar window for monthly comparisons. A missing
      // reference month cannot be replaced by the next available price.
      const end=new Date(latest), months=MONTH_OFFSETS[range];
      const monthStart=months?Date.UTC(end.getUTCFullYear(),end.getUTCMonth()-months,1):null;
      const monthKey=months?iso(monthStart).slice(0,7):null;
      return list.map(row=>{
        const prewar=range==="war"?baseline(row):null;
        const monthlyPreset=row.monthly && monthKey!==null;
        const start=prewar?dates(prewar[0]):monthlyPreset?monthStart:from;
        const points=row.points.filter(([date])=>dates(date)>=start && dates(date)<=to);
        let base=range==="war"?prewar:points[0];
        if(monthlyPreset && base?.[0].slice(0,7)!==monthKey)base=null;
        const transformed=scale==="value"?points:base && base[1]>0 ? points.map(([day,value])=>
          [day,scale==="change"?(value/base[1]-1)*100:value/base[1]*100]):[];
        return {...row,base,shown:transformed,mark:markShown};
      });
    }

    // Nearest 1/2/5 step to span/count, so a 20-unit step is not skipped straight to 50.
    function niceStep(span,count) {
      const raw=span/count, mag=Math.pow(10,Math.floor(Math.log10(raw))), f=raw/mag;
      return (f<1.42?1:f<3.17?2:f<7.08?5:10)*mag;
    }
    // Always give the axis at least three labelled gridlines.
    function axisStep(bottom,top) {
      let step=niceStep(top-bottom,5);
      const count=s=>Math.floor(top/s+1e-9)-Math.ceil(bottom/s-1e-9)+1;
      for (let n=0;n<4&&count(step)<3;n++) {
        const mag=Math.pow(10,Math.floor(Math.log10(step))), f=Math.round(step/mag);
        step=f===5?2*mag:f===2?mag:mag/2*(f===1?1:1);
        if (f===1) step=mag/2;
      }
      return step;
    }
    let hover=null;

    function lineChart(series,unit) {
      hover=null;
      const all=series.flatMap(row=>row.shown);
      if (!all.length) return '<p class="empty">No observations in this range or no valid baseline.</p>';
      const marked=series.find(row=>row.mark)?.mark||null;
      const ts=all.map(([day])=>dates(day)), values=all.map(([,value])=>value);
      const monthly=series.every(row=>row.monthly);
      // Never reconstruct a full date from a month-only key on a mixed timeline.
      const periods=new Map(all.map(([day])=>[dates(day),day]));
      const axisDate=t=>moneyLabel(periods.get(t)||iso(t),monthly);
      const notes=series.flatMap(row=>row.shown.flatMap(([day])=>
        row.labels?.[day]?[(series.length>1?row.name+" · ":"")+moneyLabel(day,row.monthly)+" · "+row.labels[day]]:[]));
      if (marked) {ts.push(marked.ts);values.push(marked.value)}
      const eventRange=current.range==="event";
      const start=eventRange?current.eventDay-10*DAY:Math.min(...ts);
      const end=eventRange?current.eventDay+7*DAY:Math.max(...ts);
      const low=Math.min(...values), high=Math.max(...values);
      const margin=(high-low)*.12 || Math.max(Math.abs(high)*.05,1);
      const bottom=low-margin, top=high+margin;
      const width=Math.max(300,Math.min(620,document.getElementById("marketChartBody").clientWidth)), height=235+notes.length*17;
      const left=59,right=width-20;
      const x=t=>left+(right-left)*(t-start)/(end-start||DAY);
      const y=v=>16+(top-v)/(top-bottom)*175;
      const step=axisStep(bottom,top);
      const decimals=Math.min(4,Math.max(0,-Math.floor(Math.log10(step)+1e-9)));
      const tickFmt=new Intl.NumberFormat("en-GB",{minimumFractionDigits:decimals,maximumFractionDigits:decimals});
      const grid=[];
      for (let tick=Math.ceil(bottom/step-1e-9)*step;tick<=top+1e-9;tick+=step) {
        const at=y(tick);
        grid.push(`<line x1="${left}" x2="${right}" y1="${at}" y2="${at}" stroke="var(--line)"/><text x="${left-6}" y="${at+4}" text-anchor="end">${esc(tickFmt.format(Math.abs(tick)<step*1e-6?0:tick))}</text>`);
      }
      const tracks=[];
      const paths=series.map((row,i)=>{
        if(!row.shown.length)return "";
        const dots=row.shown.map(([day,value])=>[x(dates(day)),y(value)]);
        const points=dots.map(([px,py])=>px.toFixed(1)+","+py.toFixed(1)).join(" ");
        const annotations=row.shown.length>90?[row.shown.length-1]:row.shown.map((_,n)=>n);
        tracks.push({name:row.name,color:colors[i],monthly:row.monthly,pts:row.shown.map(([day,value],n)=>({t:dates(day),day,value,label:label(row,day,value),px:dots[n][0],py:dots[n][1]}))});
        return `<polyline points="${points}" fill="none" stroke="${colors[i]}" stroke-width="2.4"${row.sparse?' stroke-dasharray="4 4"':""}/>
          ${annotations.map(n=>`<circle cx="${dots[n][0]}" cy="${dots[n][1]}" r="3" fill="${colors[i]}"><title>${esc(moneyLabel(row.shown[n][0],row.monthly))} · ${esc(label(row,...row.shown[n]))}</title></circle>`).join("")}`;
      }).join("");
      let markSvg="";
      if (marked) {
        const mx=x(marked.ts), my=y(marked.value), lastRow=series.find(row=>row.mark).shown.at(-1);
        const lx=x(dates(lastRow[0])), ly=y(lastRow[1]);
        const mcolor=colors[1];
        markSvg=`<line x1="${lx}" y1="${ly}" x2="${mx}" y2="${my}" stroke="${mcolor}" stroke-width="2" stroke-dasharray="4 3"/>
          <circle cx="${mx}" cy="${my}" r="4.5" fill="var(--panel,#000)" stroke="${mcolor}" stroke-width="2"><title>${esc((marked.label||"Mark")+" · "+moneyLabel(marked.date,false)+" · "+price(marked.value))}</title></circle>`;
        tracks.push({name:marked.label||"Mark",color:mcolor,pts:[{t:marked.ts,day:marked.date,value:marked.value,px:mx,py:my}]});
      }
      const event=current.eventDay;
      const marker=Number.isFinite(event)&&event>=start&&event<=end?
        `<line x1="${x(event)}" x2="${x(event)}" y1="10" y2="191" stroke="var(--mute)" stroke-dasharray="4 4"><title>Event date</title></line>`:"";
      hover={tracks,start,end,left,right,width,height,x,monthly,
        stamps:[...new Set(tracks.flatMap(track=>track.pts.map(pt=>pt.t)))].sort((a,b)=>a-b),idx:-1};
      return `<svg viewBox="0 0 ${width} ${height}" role="img" tabindex="0" aria-label="${esc(current.title+" history, "+unit+". Use left and right arrow keys to read values.")}" xmlns="http://www.w3.org/2000/svg" style="touch-action:pan-y;outline-offset:2px">
        <g fill="var(--mute)" font-family="monospace" font-size="12">${grid.join("")}${paths}${markSvg}${marker}
          <text x="${left}" y="212">${esc(axisDate(start))}</text>
          ${end>start?`<text x="${right}" y="212" text-anchor="end">${esc(axisDate(end))}</text>`:""}
          <text x="${left}" y="230">${esc(unit)}</text>
          ${notes.map((note,i)=>`<text x="8" y="${248+i*17}" fill="var(--ink)">${esc(note)}</text>`).join("")}</g>
        <g class="mc-cross" data-export-hide pointer-events="none" visibility="hidden"></g></svg>
        <span class="mc-live" aria-live="polite" style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap"></span>`;
    }

    function bindHover() {
      const body=document.getElementById("marketChartBody");
      const svg=body&&body.querySelector("svg[tabindex]");
      if (!svg||!hover) return;
      const state=hover, cross=svg.querySelector(".mc-cross"), live=body.querySelector(".mc-live");
      const nearest=(track,t)=>{
        let best=track.pts[0];
        for (const pt of track.pts) if (Math.abs(pt.t-t)<Math.abs(best.t-t)) best=pt;
        return best;
      };
      const hide=()=>{cross.setAttribute("visibility","hidden");if(live)live.textContent=""};
      function show(t) {
        const picks=state.tracks.map(track=>({track,pt:nearest(track,t)}));
        const anchor=picks.reduce((a,b)=>Math.abs(a.pt.t-t)<=Math.abs(b.pt.t-t)?a:b).pt;
        const lines=[moneyLabel(anchor.day,state.monthly),...picks.map(({track,pt})=>
          `${picks.length>1?track.name+" ":""}${pt.label??price(pt.value)}${pt.t!==anchor.t?" ("+moneyLabel(pt.day,track.monthly)+")":""}`)];
        const w=Math.max(...lines.map(line=>line.length))*7.4+14, h=lines.length*15+8;
        const ax=anchor.px;
        const bx=Math.max(0,Math.min(state.width-w,ax>state.left+(state.right-state.left)*.55?ax-w-10:ax+10));
        const by=Math.max(4,Math.min(picks[0].pt.py-h/2,185-h));
        cross.innerHTML=`<line x1="${ax}" x2="${ax}" y1="10" y2="191" stroke="var(--mute)" stroke-width="1"/>
          ${picks.map(({track,pt})=>`<circle cx="${pt.px}" cy="${pt.py}" r="4.5" fill="${track.color}" stroke="var(--panel,#000)" stroke-width="1.5"/>`).join("")}
          <rect x="${bx}" y="${by}" width="${w}" height="${h}" rx="4" fill="var(--panel,#111)" stroke="var(--line)" opacity=".96"/>
          ${lines.map((line,i)=>`<text x="${bx+7}" y="${by+15+i*15}" font-family="monospace" font-size="12" fill="${i?picks[i-1].track.color:"var(--ink,#fff)"}">${esc(line)}</text>`).join("")}`;
        cross.setAttribute("visibility","visible");
        if (live) live.textContent=lines.join(", ");
      }
      const pointerTime=event=>{
        const box=svg.getBoundingClientRect();
        if (!box.width) return null;
        const px=(event.clientX-box.left)*state.width/box.width;
        const frac=Math.max(0,Math.min(1,(px-state.left)/(state.right-state.left)));
        return state.start+frac*(state.end-state.start||DAY);
      };
      const move=event=>{const t=pointerTime(event);if(t!==null){show(t);state.idx=-1}};
      svg.addEventListener("pointermove",move);
      svg.addEventListener("pointerdown",move);
      svg.addEventListener("pointerleave",event=>{if(event.pointerType!=="touch"&&document.activeElement!==svg)hide()});
      svg.addEventListener("blur",hide);
      svg.addEventListener("keydown",event=>{
        const keys={ArrowLeft:-1,ArrowRight:1,Home:"first",End:"last"};
        if (!(event.key in keys)||!state.stamps.length) return;
        event.preventDefault();
        const last=state.stamps.length-1;
        if (state.idx<0) state.idx=event.key==="ArrowLeft"||event.key==="End"?last:0;
        else if (keys[event.key]==="first") state.idx=0;
        else if (keys[event.key]==="last") state.idx=last;
        else state.idx=Math.max(0,Math.min(last,state.idx+keys[event.key]));
        show(state.stamps[state.idx]);
      });
    }

    function table(series,unit) {
      const rows=series.flatMap(row=>row.shown.map(([date,value])=>({date,value,row}))).sort((a,b)=>dates(b.date)-dates(a.date));
      return rows.length?`<div class="scroll market-chart-table" role="region" tabindex="0" aria-label="Observations">
        <table class="t"><thead><tr><th>Date</th><th>Series</th><th>${esc(unit)}</th></tr></thead>
        <tbody>${rows.map(({date,value,row})=>`<tr><td>${esc(moneyLabel(date,row.monthly))}</td><td>${esc(row.name)}</td><td class="num">${esc(label(row,date,value))}</td></tr>`).join("")}</tbody></table></div>`:
        '<p class="empty">No observations in this range or no valid baseline.</p>';
    }

    function paint() {
      const body=document.getElementById("marketChartBody");
      if (!body || !current) return;
      const series=selected(),scale=current.scale;
      const unit=scale==="value"?(series[0].unit||"Value"):scale==="change"?"% change":"Index (base = 100)";
      const some=series.some(row=>row.shown.length>0);
      document.getElementById("marketChartCustom").hidden=current.range!=="custom";
      document.getElementById("marketChartCsv").disabled=!some;
      document.getElementById("marketChartPng").disabled=!some;
      const legend=series.length>1?`<ul class="price-legend">${series.map((row,i)=>`<li><i style="--price-color:${colors[i]}"></i>${esc(row.name)}</li>`).join("")}</ul>`:"";
      const showBase=current.range==="war"||scale!=="value"||(MONTH_OFFSETS[current.range]&&series.some(row=>row.monthly));
      const basis=showBase?series.map(row=>row.base?
        `${row.name}: ${moneyLabel(row.base[0],row.monthly)}`:`${row.name}: baseline unavailable`).join(" · "):"";
      body.innerHTML=legend+(current.view==="chart"?lineChart(series,unit):table(series,unit));
      if (current.view==="chart") bindHover();
      const lastObs=series.flatMap(row=>row.shown.slice(-1)).sort(([a],[b])=>dates(b)-dates(a))[0];
      const lastNote=lastObs?"Last observation "+moneyLabel(lastObs[0],series.every(row=>row.monthly))+". ":"";
      const caveat=current.qualified?"Quoted bounds, estimates and ranges are shown as published. Returns unavailable. ":"";
      const markNote=series.some(row=>row.mark)?"Dashed point: "+(current.mark.label||"marked value")+" ("+formatDate(current.mark.date)+(current.mark.source?", "+current.mark.source:"")+"), not part of the published series. ":"";
      document.getElementById("marketChartBasis").textContent=lastNote+caveat+markNote+(basis?"Baseline · "+basis+". ":"")+
        (series.some(row=>row.sparse)?"Dashed lines connect selected observations.":"");
    }

    drawer.addEventListener("change",event=>{
      if (!current) return;
      const fields={marketChartRange:"range",marketChartScale:"scale",marketChartView:"view"};
      const key=fields[event.target.id];
      if (key==="scale" && current.qualified) return;
      if (key) current[key]=event.target.value;
      if (key || ["marketChartStart","marketChartEnd"].includes(event.target.id)) paint();
    });

    drawer.addEventListener("click",event=>{
      const button=event.target.closest("#marketChartCsv,#marketChartPng");
      if (!button || !current) return;
      const {title,scale}=current,rows=selected();
      const csvCell=value=>{let t=String(value??"");if(/^[=+\-@\t\r]/.test(t)&&!/^-?\d+(\.\d+)?$/.test(t))t="'"+t;return '"'+t.replace(/"/g,'""')+'"'};
      if (button.id==="marketChartCsv") {
        const lines=rows.flatMap(row=>row.shown.map(([day,value])=>
          [row.monthly?day.slice(0,7):day,row.name,scale==="value"?row.unit:scale,row.labels?.[day]??value.toFixed(4),
           row.sources?.[day]?.source??row.source,row.sources?.[day]?.url??row.url].map(csvCell).join(",")));
        saveFile("mena-market-history.csv",new Blob(["date,series,unit,value,source,source_url\n"+lines.join("\n")+"\n"],{type:"text/csv"}));
        return;
      }
      if (current.view==="table") {
        current.view="chart";
        document.getElementById("marketChartView").value="chart";
        paint();
      }
      document.querySelectorAll("#marketChartBody .mc-cross").forEach(g=>g.setAttribute("visibility","hidden"));
      const last=rows.flatMap(row=>row.shown.slice(-1)).sort(([a],[b])=>dates(b)-dates(a))[0];
      chartPng(document.getElementById("marketChartBody"),title,"Source: "+[...new Set(rows.map(row=>row.source))].join(" / "),
        last?moneyLabel(last[0],rows.every(row=>row.monthly)):"").catch(()=>toast("Could not export the chart"));
    });

    return {open};
  }
})();
