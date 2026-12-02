(() => {
  "use strict";

  const DAY = 864e5;
  const dateStamp = value => new Date(value).toISOString().slice(0,10);
  const dateValue = value => {
    const stamp = Date.parse(value + "T00:00:00Z");
    return Number.isFinite(stamp) && dateStamp(stamp) === value ? stamp : NaN;
  };
  const formatDate = new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", year:"numeric", timeZone:"UTC"
  });
  const months = new Intl.DateTimeFormat("en-GB", {month:"short", year:"numeric", timeZone:"UTC"});
  const colors = {brent:"#16804d", wti:"#bc6718", ttf:"#236dc0", "japan-lng":"#a24ea0", wheat:"#a46710"};
  const labels = {brent:"Brent crude", wti:"WTI crude", compare:"Brent and WTI",
    ttf:"Dutch TTF gas", "japan-lng":"Japan LNG imports", gas:"European gas and Japan LNG",
    wheat:"US hard red winter wheat"};
  const comparisons = {compare:["brent","wti"], gas:["ttf","japan-lng"]};
  const monthly = id => ["ttf","japan-lng","gas","wheat"].includes(id);
  const money = value => new Intl.NumberFormat("en-US", {style:"currency",currency:"USD"}).format(value);
  const ranges = {"1M":30, "3M":90, "1Y":365, "3Y":1098};
  const pathFor = (view, day, back) => "#commodities/" + view +
    (day ? "/" + day + (back ? "/" + encodeURIComponent(back) : "") : "");

  window.startMenaCommodities = ({getJson, esc, saveFile, chartPng}) => {
    const pane = document.getElementById("commodityBody");
    let prices, pending, loadedAt = 0, range = "3M";
    let style = "chart", routeKey = "", selection = [];
    const status = series => {
      if (!series?.observations.length) return "Unavailable";
      const last = dateValue(series.observations.at(-1)[0]);
      if (series.status === "retained") return "Last successful data retained";
      if (Date.now() - last > (series.frequency==="Monthly"?75:7)*DAY) return "Delayed observation";
      return "Latest published observation";
    };
    const checked = series => series.lastSuccessAt
      ? "Last successful check " + new Date(series.lastSuccessAt).toISOString().replace("T", " ").slice(0,16) + " UTC"
      : "No successful check yet";
    const labelDate = (value, isMonthly=false) => (isMonthly ? months : formatDate).format(dateValue(value));
    const current = () => {
      const [view, raw, day, rawBack] = location.hash.slice(1).split("/");
      let back = "";
      try {
        const decoded = decodeURIComponent(rawBack || "");
        if (/^#event\/(?:situation\/[a-f0-9]{20}|wire\/[^/]{1,6000})$/.test(decoded)) back = decoded;
      } catch {}
      return {active:view==="commodities", instrument:Object.hasOwn(labels,raw)?raw:"brent",
        day:Number.isFinite(dateValue(day))?day:null, back};
    };
    function load() {
      if (pending) return pending;
      if (prices && Date.now() - loadedAt < 5 * 60e3) return Promise.resolve(prices);
      pending = getJson("data/commodities.json",true).then(data => {
        if (data?.version===1 && Array.isArray(data.series)) {
          prices = data.series.filter(row => Object.hasOwn(colors,row?.id) && Array.isArray(row.observations))
            .map(row=>({...row, observations:row.observations.filter(point => Array.isArray(point) &&
              Number.isFinite(dateValue(point[0])) && Number.isFinite(point[1])).sort(([a],[b])=>a.localeCompare(b))}));
          loadedAt = Date.now();
        }
        return prices;
      }).finally(()=>{pending=null});
      return pending;
    }
    function visibleSeries(state) {
      const ids = Object.hasOwn(comparisons,state.instrument) ? comparisons[state.instrument] : [state.instrument];
      const list = prices.filter(series=>ids.includes(series.id));
      const end = Math.max(...list.flatMap(series => series.observations.slice(-1).map(([date])=>dateValue(date))));
      const focus = dateValue(state.day);
      const eventWindow = range==="Event";
      const start = eventWindow ? focus-10*DAY : end-ranges[range]*DAY;
      const until = eventWindow ? focus+7*DAY : end;
      return list.map(series=>({...series, points:series.observations.filter(([date])=>{
        const value = dateValue(date);
        return value >= start && value <= until;
      })}));
    }
    function lineChart(series, state) {
      const dates = series.flatMap(row=>row.points.map(([day])=>dateValue(day)));
      const period = monthly(state.instrument), unit = series[0]?.unit || "USD";
      if (!dates.length) return '<p class="empty">No published observations in this window.</p>';
      const values = series.flatMap(row=>row.points.map(([,value])=>value));
      const focused = dateValue(state.day);
      const eventWindow = range==="Event";
      const left = eventWindow ? focused-10*DAY : Math.min(...dates);
      const right = eventWindow ? focused+7*DAY : Math.max(...dates);
      const min = Math.min(...values), max = Math.max(...values);
      const pad = (max-min)*.12 || 1;
      const narrow = pane.clientWidth < 600;
      const width = narrow ? 420 : 820, height = 248;
      const x = date=>54+(width-76)*(date-left)/(right-left||DAY);
      const y = value=>20+180*(max+pad-value)/(max-min+2*pad);
      const grid = Array.from({length:5},(_,i)=>{
        const value=min-pad+(max-min+2*pad)*i/4, row=y(value);
        return `<line x1="54" x2="${width-22}" y1="${row}" y2="${row}" stroke="var(--line)"/><text x="47" y="${row+4}" text-anchor="end">${esc(money(value))}</text>`;
      }).join("");
      const lines = series.map(({id,points,title})=>{
        if (!points.length) return "";
        const path = points.map(([day,value])=>[x(dateValue(day)).toFixed(2),y(value).toFixed(2)]);
        const last = points.at(-1), [cx,cy] = path.at(-1);
        return `<polyline points="${path.map(pair=>pair.join(",")).join(" ")}" fill="none" stroke="${colors[id]}" stroke-width="2.5"/>
          <circle cx="${cx}" cy="${cy}" r="3" fill="${colors[id]}"><title>${esc(title)} · ${esc(labelDate(last[0],period))} · ${esc(money(last[1]))}</title></circle>`;
      }).join("");
      const marker = focused>=left && focused<=right
        ? `<line x1="${x(focused)}" x2="${x(focused)}" y1="16" y2="202" stroke="var(--mute)" stroke-dasharray="4 4"/><text x="${x(focused)}" y="14" text-anchor="middle">Event date</text>` : "";
      return `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(labels[state.instrument])} price history, ${esc(unit)}">
        <title>${esc(labels[state.instrument])} prices</title><g fill="var(--mute)" font-family="monospace" font-size="11">${grid}${lines}${marker}
        <text x="54" y="224">${esc(labelDate(dateStamp(left),period))}</text>
        ${right!==left?`<text x="${width-22}" y="224" text-anchor="end">${esc(labelDate(dateStamp(right),period))}</text>`:""}
        <text x="54" y="244">${esc(unit)}</text></g></svg>`;
    }
    function table(series) {
      const points = series.flatMap(row=>[...row.points].reverse().map(([day,value])=>[day,value,row]));
      points.sort(([a],[b])=>b.localeCompare(a));
      return points.length?`<div class="scroll" role="region" aria-label="Benchmark price observations" tabindex="0">
        <table class="t"><thead><tr><th scope="col">Observation date</th><th scope="col">Benchmark</th><th scope="col">${esc(series[0]?.unit || "Price")}</th></tr></thead>
        <tbody>${points.map(([day,value,row])=>`<tr><td>${esc(labelDate(day,row.frequency==="Monthly"))}</td><td>${esc(row.title)}</td><td class="num">${esc(money(value))}</td></tr>`).join("")}</tbody></table></div>`:
        '<p class="empty">No published observations in this window.</p>';
    }
    function render() {
      const state = current();
      if (!state.active) return;
      if (!prices) {
        pane.innerHTML = '<p class="empty" role="status">Benchmark history is temporarily unavailable. <button class="btn sm" type="button" data-price-retry>Retry</button></p>';
        return;
      }
      selection = visibleSeries(state);
      const hasPoints = selection.some(row=>row.points.length);
      const isMonthly = monthly(state.instrument);
      const options = state.day && !isMonthly ? [...Object.keys(ranges),"Event"] :
        Object.keys(ranges).filter(key=>!isMonthly || key!=="1M");
      const titleSuffix = isMonthly ? "monthly prices" : "spot prices";
      pane.innerHTML = `<div class="price-summary">
        ${prices.map(row=>{
          const last = row.observations.at(-1), prev = row.observations.at(-2);
          const period = row.frequency==="Monthly";
          const sourceLabel = row.sourceLabel || (period ? row.source : "EIA via FRED");
          const move = last && prev && prev[1] > 0 ? (last[1]-prev[1])/prev[1]*100 : null;
          return `<section class="card price-card" aria-labelledby="price-${row.id}"><div class="pad">
            <h2 id="price-${row.id}"><a href="${esc(pathFor(row.id,state.day,state.back))}">${esc(row.title)}</a></h2>
            <p class="price-value">${last?`<strong class="num">${esc(money(last[1]))}</strong> <span>${esc(row.unit)}</span>`:"—"}</p>
            <p class="price-meta">${last?`<time datetime="${last[0]}">${esc(labelDate(last[0],period))}</time> · `:""}${esc(status(row))}</p>
            <p class="price-meta">${move===null?"":`<span class="num ${move<0?"price-negative":"price-positive"}">${move>0?"+":""}${move.toFixed(2)}%</span> since previous observation · `}${period?"Monthly average":"Daily spot series"}</p>
            <p class="note"><a href="${esc(row.sourceUrl)}" target="_blank" rel="noopener">${esc(sourceLabel)}</a> · <a href="${esc(row.seriesUrl)}" target="_blank" rel="noopener">Source data</a>${row.released?` · Released ${esc(labelDate(row.released))}`:""} · ${esc(checked(row))}</p>
          </div></section>`;
        }).join("")}
      </div>
      <section class="card price-panel" aria-labelledby="priceChartTitle">
        <div class="pad">
          <h2 id="priceChartTitle">${esc(labels[state.instrument])} ${titleSuffix}</h2>
          <div class="price-controls">
            <nav class="price-options" aria-label="Benchmark">${Object.entries(labels).map(([id,label])=>
              `<a class="btn sm" href="${esc(pathFor(id,state.day,state.back))}"${id===state.instrument?' aria-current="page"':""}>${id==="compare"?"Compare oil":id==="gas"?"Compare gas":esc(label)}</a>`).join("")}</nav>
            <div class="price-options" role="group" aria-label="Date range">${options.map(key=>
              `<button class="btn sm" type="button" data-price-range="${key}" aria-pressed="${range===key}">${key==="Event"?"Event window":key}</button>`).join("")}</div>
            <div class="price-options" role="group" aria-label="View and export">
              <button class="btn sm" type="button" data-price-view="chart" aria-pressed="${style==="chart"}">Chart</button>
              <button class="btn sm" type="button" data-price-view="table" aria-pressed="${style==="table"}">Table</button>
              <button class="btn sm" type="button" data-price-export="csv" ${hasPoints?"":"disabled"}>↓ CSV</button>
              <button class="btn sm" type="button" data-price-export="png" ${hasPoints?"":"disabled"}>↓ PNG</button>
            </div>
          </div>
          <ul class="price-legend">${selection.map(row=>`<li><i style="--price-color:${colors[row.id]}"></i>${esc(row.title)}</li>`).join("")}</ul>
          <div id="commodityChart">${style==="table"?table(selection):lineChart(selection,state)}</div>
          <p class="note">${range==="Event"?`Window: 10 days before to 7 days after ${esc(labelDate(state.day))}. `:""}Chart and exports use published observations. Data availability follows each benchmark's publication calendar.</p>
          ${state.instrument==="japan-lng" || state.instrument==="gas"?'<p class="note">Japan LNG is the landed import price. The latest two monthly averages are estimates. It uses a different price basis from the Japan Korea Marker (JKM) spot assessment.</p>':""}
          ${state.back?`<a class="btn sm" href="${esc(state.back)}">Back to Full coverage</a>`:""}
          <a class="btn sm" href="#markets/breakevens">Exporter fiscal breakevens</a>
        </div>
      </section>`;
    }
    function enter() {
      const state = current();
      if (!state.active) return;
      const key = [state.day,state.back,monthly(state.instrument)].join("/");
      if (key!==routeKey) {
        range = state.day && !monthly(state.instrument)?"Event":monthly(state.instrument)?"1Y":"3M";
        routeKey=key;
      }
      if (prices) render();
      load().then(render);
    }
    const refreshControl = selector => {
      render();
      pane.querySelector(selector)?.focus({preventScroll:true});
    };
    pane.addEventListener("click", async event=>{
      const button = event.target.closest("button");
      if (!button) return;
      const {priceRange,priceView,priceExport} = button.dataset;
      if (button.hasAttribute("data-price-retry")) return enter();
      if (priceRange) {
        range=priceRange;
        return refreshControl(`[data-price-range="${range}"]`);
      }
      if (priceView) {
        style=priceView;
        return refreshControl(`[data-price-view="${style}"]`);
      }
      const instrument = current().instrument;
      if (priceExport==="csv") {
        const header="date,benchmark,series_type,unit,value,source\n";
        const rows=selection.flatMap(row=>row.points.map(([day,value])=>
          [day,row.title,row.type,row.unit,value,row.seriesUrl].join(","))).join("\n");
        return saveFile(`mena-${instrument}-prices.csv`,new Blob([header+rows+"\n"],{type:"text/csv"}));
      }
      if (priceExport==="png") {
        if (style!=="chart") {
          style="chart";
          refreshControl('[data-price-export="png"]');
        }
        const last=selection.flatMap(row=>row.points.slice(-1)).sort(([a],[b])=>b.localeCompare(a))[0];
        if(last) await chartPng(document.getElementById("commodityChart"),labels[instrument]+" prices",
          "Source: "+selection[0].source,labelDate(last[0],monthly(instrument)));
      }
    });
    let narrow = pane.clientWidth<600;
    new ResizeObserver(()=>{
      const next = pane.clientWidth<600;
      if (narrow!==next && current().active && prices && style==="chart") {
        const chart = document.getElementById("commodityChart");
        if (chart) chart.innerHTML=lineChart(selection,current());
      }
      narrow=next;
    }).observe(pane);
    document.addEventListener("mena:view",enter);
    enter();

    return {
      async latest(id) {
        await load();
        const row=prices?.find(series=>series.id===id);
        const point=row?.observations.at(-1);
        return point?{point,status:status(row)}:null;
      },
      async eventContext(day, back, topic) {
        await load();
        const date = dateValue(day);
        if (!Number.isFinite(date)) return "";
        if (topic==="food") {
          const wheat = prices?.find(row=>row.id==="wheat");
          const last = wheat?.observations.filter(([month])=>dateValue(month)<dateValue(day.slice(0,7)+"-01")).at(-1);
          return `<p>${last?`Last completed wheat observation before the event month: <strong class="num">${esc(money(last[1]))}</strong> USD per metric ton · ${esc(labelDate(last[0],true))}.`:"A wheat observation before the event month is unavailable."} US hard red winter wheat is a reference for import costs.</p>
            <a class="btn sm" href="${esc(pathFor("wheat",day,back))}">View wheat history</a>`;
        }
        const stateLink = pathFor("compare",day,back);
        const rows = (prices || []).filter(row=>row.frequency==="Daily" && row.observations.length).map(row=>{
          const before = row.observations.filter(([key])=>dateValue(key)<date && dateValue(key)>=date-10*DAY).at(-1);
          const after = row.observations.find(([key])=>dateValue(key)>=date && dateValue(key)<=date+7*DAY);
          const point = after || before;
          const change = after && before && before[1]>0 ? (after[1]-before[1])/before[1]*100 : null;
          const comparison = change===null?"":` · ${change>0?"+":""}${change.toFixed(2)}% vs. ${esc(labelDate(before[0]))}`;
          return `<li><a href="${esc(pathFor(row.id,day,back))}">${esc(row.title)}</a>
            <span>${point?`<strong class="num">${esc(money(point[1]))}</strong> USD/bbl · ${esc(labelDate(point[0]))}${comparison}`:"Observation unavailable in this window"}${point&&!after?" · before the event":""}</span></li>`;
        }).join("");
        return `<p>Reference prices around ${esc(labelDate(day))}. Changes compare the nearest published observation on or after the event date with the last one before it.</p>
          ${rows?`<ul class="price-context-list">${rows}</ul>`:'<p class="mute">Benchmark observations are temporarily unavailable.</p>'}
          <a class="btn sm" href="${esc(stateLink)}">Compare oil prices</a> <a class="btn sm" href="${esc(pathFor("gas",day,back))}">View monthly gas benchmarks</a>`;
      }
    };
  };
})();
