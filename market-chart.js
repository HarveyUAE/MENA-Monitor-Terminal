(() => {
  "use strict";

  const DAY = 86400000;
  const PREWAR = "2026-02-27";
  const dates = value=>Date.parse(/^\d{4}-\d\d$/.test(value)?value+"-01":value);
  const iso = number=>new Date(number).toISOString().slice(0,10);
  const price = value=>new Intl.NumberFormat("en-GB",{maximumFractionDigits:2}).format(value);
  const colors=["var(--data)","var(--amber)"];
  const ranges=[["war","Pre-war"],["30","1M"],["90","3M"],["365","1Y"],["all","All"]];

  function observations(values) {
    const rows=new Map();
    for (const point of Array.isArray(values)?values:[]) {
      if (Array.isArray(point) && Number.isFinite(dates(point[0])) &&
        point[1]!==null && point[1]!=="" && Number.isFinite(Number(point[1]))) {
        rows.set(point[0],Number(point[1]));
      }
    }
    return [...rows].sort(([a],[b])=>dates(a)-dates(b));
  }
  function baseline(series) {
    if (series.monthly) return series.points.find(([day])=>day.slice(0,7)==="2026-01");
    return series.points.filter(([day])=>dates(day)<=dates(PREWAR) && dates(day)>=dates(PREWAR)-14*DAY).at(-1);
  }

  window.MenaMarketChart={baseline,observations,start};

  function start({esc,openDrawer,saveFile,chartPng,toast,formatDate}) {
    const drawer=document.getElementById("drawer");
    const moneyLabel=(day,monthly)=>formatDate(monthly?day.slice(0,7):day);
    let current=null;

    function open(series,{range="war",day,back}={}) {
      const list=series.map(row=>({...row,points:observations(row.points)}));
      if (!list.length) return;
      const stamps=list.flatMap(row=>row.points.map(([date])=>dates(date)));
      const latest=stamps.length?Math.max(...stamps):Date.now();
      const earliest=stamps.length?Math.min(...stamps):latest;
      const title=list.map(row=>row.name).join(" / ");
      const eventDay=dates(day);
      const allowed=Number.isFinite(eventDay)&&list.every(row=>!row.monthly)?[...ranges,["event","Event"]]:ranges;
      const comparison=list.length>1;
      current={list,title,latest,earliest,eventDay,back,allowed,range:allowed.some(([id])=>id===range)?range:"war",
        view:"chart", scale:comparison && !list.every(row=>row.unit===list[0].unit)?"indexed":"value"};
      const chartMarkup=`<h2 id="drT" class="rt">${esc(title)}</h2>
        <div class="market-chart-controls">
          <div><label for="marketChartRange">Range</label><select id="marketChartRange" class="btn sm">${[...allowed,["custom","Custom"]].map(([value,label])=>
            `<option value="${value}"${value===current.range?" selected":""}>${label}</option>`).join("")}</select></div>
          <div><label for="marketChartScale">Scale</label><select id="marketChartScale" class="btn sm"><option value="value"${current.scale==="indexed"?" disabled":""}>Value</option><option value="indexed"${current.scale==="indexed"?" selected":""}>Indexed to 100</option><option value="change">% change</option></select></div>
          <div><label for="marketChartView">Display</label><select id="marketChartView" class="btn sm"><option value="chart">Chart</option><option value="table">Table</option></select></div>
          <button type="button" class="btn sm" id="marketChartCsv">CSV</button>
          <button type="button" class="btn sm" id="marketChartPng">PNG</button>
        </div>
        <div class="market-chart-controls" id="marketChartCustom" hidden>
          <div><label for="marketChartStart">From</label><input id="marketChartStart" type="date" value="${iso(earliest)}"></div>
          <div><label for="marketChartEnd">To</label><input id="marketChartEnd" type="date" value="${iso(latest)}"></div>
        </div>
        <div id="marketChartBody"></div><p class="note" id="marketChartBasis"></p>
        <ul class="market-chart-sources">${list.map(row=>`<li>${esc(row.name)} · ${row.url?.startsWith("https://")?`<a href="${esc(row.url)}" target="_blank" rel="noopener">${esc(row.source||"Source")}</a>`:esc(row.source||"Source unavailable")}${row.note?" · "+esc(row.note):""}</li>`).join("")}</ul>
        ${/^#event\/(situation|wire)\//.test(back||"")?`<a class="btn sm" href="${esc(back)}">Back to coverage</a>`:""}`;
      openDrawer("Market chart",chartMarkup,true);
      paint();
    }

    function selected() {
      const {list,range,latest,earliest,eventDay,scale}=current;
      const from=range==="war"?dates(PREWAR):range==="all"?earliest:range==="event"?eventDay-10*DAY:
        range==="custom"?dates(document.getElementById("marketChartStart").value):latest-Number(range)*DAY;
      const to=range==="event"?eventDay+7*DAY:range==="custom"?dates(document.getElementById("marketChartEnd").value):latest;
      return list.map(row=>{
        const prewar=range==="war"?baseline(row):null;
        const points=row.points.filter(([date])=>dates(date)>=(prewar?dates(prewar[0]):from) && dates(date)<=to);
        const base=prewar || (range==="war"?null:points[0]);
        const transformed=scale==="value"?points:base && base[1]>0 ? points.map(([day,value])=>
          [day,scale==="change"?(value/base[1]-1)*100:value/base[1]*100]):[];
        return {...row,base,shown:transformed};
      });
    }

    function lineChart(series,unit) {
      const all=series.flatMap(row=>row.shown);
      if (!all.length) return '<p class="empty">No observations in this range or no valid baseline.</p>';
      const ts=all.map(([day])=>dates(day)), values=all.map(([,value])=>value);
      const eventRange=current.range==="event";
      const start=eventRange?current.eventDay-10*DAY:Math.min(...ts);
      const end=eventRange?current.eventDay+7*DAY:Math.max(...ts);
      const low=Math.min(...values), high=Math.max(...values);
      const margin=(high-low)*.12 || Math.max(Math.abs(high)*.05,1);
      const width=Math.max(300,Math.min(620,document.getElementById("marketChartBody").clientWidth)), height=235;
      const left=59,right=width-20;
      const x=t=>left+(right-left)*(t-start)/(end-start||DAY);
      const y=v=>16+(high+margin-v)/(high-low+2*margin)*175;
      const grid=Array.from({length:5},(_,i)=>{
        const tick=low-margin+(high-low+2*margin)*i/4, at=y(tick);
        return `<line x1="${left}" x2="${right}" y1="${at}" y2="${at}" stroke="var(--line)"/><text x="${left-6}" y="${at+4}" text-anchor="end">${esc(price(tick))}</text>`;
      }).join("");
      const paths=series.map((row,i)=>{
        if(!row.shown.length)return "";
        const dots=row.shown.map(([day,value])=>[x(dates(day)),y(value)]);
        const points=dots.map(([px,py])=>px.toFixed(1)+","+py.toFixed(1)).join(" ");
        const annotations=row.shown.length>90?[row.shown.length-1]:row.shown.map((_,n)=>n);
        return `<polyline points="${points}" fill="none" stroke="${colors[i]}" stroke-width="2.4"${row.sparse?' stroke-dasharray="4 4"':""}/>
          ${annotations.map(n=>`<circle cx="${dots[n][0]}" cy="${dots[n][1]}" r="3" fill="${colors[i]}"><title>${esc(moneyLabel(row.shown[n][0],row.monthly))} · ${esc(price(row.shown[n][1]))}</title></circle>`).join("")}`;
      }).join("");
      const event=current.eventDay;
      const marker=Number.isFinite(event)&&event>=start&&event<=end?
        `<line x1="${x(event)}" x2="${x(event)}" y1="10" y2="191" stroke="var(--mute)" stroke-dasharray="4 4"><title>Event date</title></line>`:"";
      const monthly=series.every(row=>row.monthly);
      return `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(current.title+" history, "+unit)}" xmlns="http://www.w3.org/2000/svg">
        <g fill="var(--mute)" font-family="monospace" font-size="12">${grid}${paths}${marker}
          <text x="${left}" y="212">${esc(moneyLabel(iso(start),monthly))}</text>
          ${end>start?`<text x="${right}" y="212" text-anchor="end">${esc(moneyLabel(iso(end),monthly))}</text>`:""}
          <text x="${left}" y="230">${esc(unit)}</text></g></svg>`;
    }

    function table(series,unit) {
      const rows=series.flatMap(row=>row.shown.map(([date,value])=>({date,value,row}))).sort((a,b)=>dates(b.date)-dates(a.date));
      return rows.length?`<div class="scroll market-chart-table" role="region" tabindex="0" aria-label="Observations">
        <table class="t"><thead><tr><th>Date</th><th>Series</th><th>${esc(unit)}</th></tr></thead>
        <tbody>${rows.map(({date,value,row})=>`<tr><td>${esc(moneyLabel(date,row.monthly))}</td><td>${esc(row.name)}</td><td class="num">${esc(price(value))}</td></tr>`).join("")}</tbody></table></div>`:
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
      const basis=current.range==="war"||scale!=="value"?series.map(row=>row.base?
        `${row.name}: ${moneyLabel(row.base[0],row.monthly)}`:`${row.name}: baseline unavailable`).join(" · "):"";
      body.innerHTML=legend+(current.view==="chart"?lineChart(series,unit):table(series,unit));
      document.getElementById("marketChartBasis").textContent=(basis?"Baseline · "+basis+". ":"")+
        (series.some(row=>row.sparse)?"Dashed lines connect selected observations.":"");
    }

    drawer.addEventListener("change",event=>{
      if (!current) return;
      const fields={marketChartRange:"range",marketChartScale:"scale",marketChartView:"view"};
      const key=fields[event.target.id];
      if (key) current[key]=event.target.value;
      if (key || ["marketChartStart","marketChartEnd"].includes(event.target.id)) paint();
    });

    drawer.addEventListener("click",event=>{
      const button=event.target.closest("#marketChartCsv,#marketChartPng");
      if (!button || !current) return;
      const {title,scale}=current,rows=selected();
      const csvCell=value=>'"'+String(value??"").replace(/"/g,'""')+'"';
      if (button.id==="marketChartCsv") {
        const lines=rows.flatMap(row=>row.shown.map(([day,value])=>
          [day,row.name,scale==="value"?row.unit:scale,value.toFixed(4),row.source,row.url].map(csvCell).join(",")));
        saveFile("mena-market-history.csv",new Blob(["date,series,unit,value,source,source_url\n"+lines.join("\n")+"\n"],{type:"text/csv"}));
        return;
      }
      if (current.view==="table") {
        current.view="chart";
        document.getElementById("marketChartView").value="chart";
        paint();
      }
      const last=rows.flatMap(row=>row.shown.slice(-1)).sort(([a],[b])=>dates(b)-dates(a))[0];
      chartPng(document.getElementById("marketChartBody"),title,"Source: "+[...new Set(rows.map(row=>row.source))].join(" / "),
        last?formatDate(last[0]):"").catch(()=>toast("Could not export the chart"));
    });

    return {open};
  }
})();
