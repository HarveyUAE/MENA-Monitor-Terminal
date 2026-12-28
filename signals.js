/* Read only the published snapshot. Visiting the desk never contacts a social network. */
(() => {
  const byId = id => document.getElementById(id);
  const panel = document.querySelector('[data-view="signals"]');
  const search = byId("osSearch"), area = byId("osArea");
  const date = new Intl.DateTimeFormat("en-GB", {
    timeZone:"UTC", month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"
  });
  const stamp = time => Number.isFinite(Date.parse(time)) ? date.format(new Date(Date.parse(time)+4*36e5))+" Dubai" : "Unknown";
  const node = (tag, label, cls) => {
    const el = document.createElement(tag);
    if (label) el.textContent = label;
    if (cls) el.className = cls;
    return el;
  };
  function external(label, url, host) {
    try {
      const u = new URL(url);
      if (u.protocol === "https:" && !u.username && !u.password && (!host || u.host === host)) {
        const a = Object.assign(node("a", label), {href:u.href, target:"_blank", rel:"noopener noreferrer"});
        a.insertAdjacentHTML("beforeend", ' <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M3 13L13 3M4 3h9v9" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>');
        return a;
      }
    } catch {}
    return node("span", label);
  }
  const flow=window.MenaTerminalFlow;
  const back=byId("osBack");
  function updateBack(){
    const origin=flow.sourceReturn();
    back.hidden=!origin;
    if(!origin)return;
    back.href=origin.hash;
    back.textContent="Back to "+origin.label;
  }
  back.onclick=e=>{
    if(!flow.sourceReturn()||e.button!==0||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey)return;
    e.preventDefault();
    history.back();
  };
  document.addEventListener("mena:view",updateBack);
  updateBack();
  let data, pending, loadedAt = 0;
  const sources = new Map();
  const params = () => new URLSearchParams(location.hash.split("/")[1] || "");
  function update(key, value) {
    const q = params();
    if (value) q.set(key, value);
    else q.delete(key);
    flow.replaceCurrent("#signals"+(q.size ? "/"+q : ""));
    render();
  }
  const inWindow = row => {
    const age = Date.now() - Date.parse(row.at);
    return sources.has(row.source) && age >= -120000 && age <= 14*86400000;
  };
  const news = document.querySelector('[data-view="wires"]');
  function newsPreview(){
    const box=byId("newsPublic");
    if (!box || !data || news.hidden) return;
    const rows=data.items.filter(inWindow).sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));
    if (box._snapshot===data && box.dataset.count===String(rows.length)) return;
    box._snapshot=data;
    box.dataset.count=String(rows.length);
    box.replaceChildren();
    box.hidden=!rows.length;
    if (!rows.length) return;
    box.append(Object.assign(node("a","Open sources →"),{href:"#signals"}));
    for(const kind of ["web","social"]){
      const row=rows.find(r=>sources.get(r.source).kind===kind);
      if (!row) continue;
      const source=sources.get(row.source), item=node("div");
      item.append(node("small",source.name+" · "+(kind==="social"?"Bluesky lead":"Web report")+" · "+stamp(row.at)+(source.ok?"":" · Last available")),
        external(row.title,row.url,new URL(source.home).host));
      box.append(item);
    }
  }
  document.addEventListener("mena:news-public",newsPreview);
  function render() {
    newsPreview();
    if (panel.hidden) return;
    const q = params(), kind = q.get("type") || "", id = q.get("source");
    const region = q.get("area") || "";
    if (region && ![...area.options].some(o=>o.value===region)) area.add(new Option(region,region));
    area.value = region;
    search.value = q.get("q") || "";
    const term = search.value.trim().toLowerCase();
    byId("osTypes").value=kind;
    for (const button of byId("osSources").querySelectorAll("button"))
      button.setAttribute("aria-pressed", String(button.dataset.source === id));
    if (!data) return;
    const rows = data.items.filter(inWindow).filter(row => {
      const s = sources.get(row.source);
      return (!kind || kind === s.kind) && (!id || id === row.source) &&
        (!area.value || row.areas.includes(area.value)) &&
        [row.title,s.name,s.id,...row.areas].join(" ").toLowerCase().includes(term);
    });
    const selected = sources.get(id);
    byId("osCount").textContent = rows.length+" updates · "+(selected?.name || new Set(rows.map(r=>sources.get(r.source).name)).size+" publishers");
    const list = byId("osRows");
    list.replaceChildren();
    for (const row of rows) {
      const s = sources.get(row.source);
      const li = node("li"), meta = node("div", "", "os-meta");
      const time = node("time",stamp(row.at));
      time.dateTime = row.at;
      meta.append(node("strong",s.name),node("span",s.kind === "social" ? "Bluesky" : "Web report"),time);
      if (!s.ok) meta.append(node("span","Last available","os-warning"));
      const title = node("p");
      title.append(external(row.title,row.url,new URL(s.home).host));
      li.append(meta,title,node("small",row.areas.join(" · ")));
      list.append(li);
    }
    if (!rows.length) list.append(node("li","No matching updates in the last 14 days. Reset filters or open the publisher directly."));
  }
  function show(snapshot) {
    data = snapshot;
    sources.clear();
    const now = Date.now(), box = byId("osSources");
    box.replaceChildren();
    for (const s of data.sources) sources.set(s.id,s);
    const current = data.items.filter(inWindow);
    const areas = new Set(current.flatMap(row=>row.areas));
    area.replaceChildren(new Option("All areas",""), ...[...areas].sort().map(a=>new Option(a,a)));
    let healthy = 0;
    for (const s of data.sources) {
      const fresh = s.ok && now-Date.parse(s.checked) < 3*3600000;
      if (fresh) healthy++;
      const line = node("div","","os-source");
      const filter = node("button",s.name);
      filter.dataset.source = s.id;
      filter.append(node("b",String(current.filter(row=>row.source===s.id).length)));
      filter.onclick = () => {
        const active = filter.getAttribute("aria-pressed") === "true";
        flow.replaceCurrent("#signals");
        update("source",active ? "" : s.id);
        if (matchMedia("(max-width:839px)").matches) byId("osSearch").focus({preventScroll:true});
        panel.scrollIntoView({block:"start"});
      };
      const status = !s.ok ? "Unavailable" : fresh ? "Checked" : "Delayed";
      line.append(filter, external(s.kind==="social" ? "@"+s.id : new URL(s.home).host,s.home),
        node("small",status+(s.checked ? " · "+stamp(s.checked) : ""),fresh ? "" : "os-warning"));
      box.append(line);
    }
    const health = byId("osHealth");
    health.textContent = healthy+" of "+sources.size+" current · Hourly checks";
    health.classList.toggle("os-warning",healthy !== sources.size);
    render();
  }
  async function load(force=false) {
    if ((panel.hidden && news.hidden) || pending) return;
    if (data && !force && Date.now()-loadedAt < 300000) return render();
    pending = true;
    try {
      const next = await window.menaSiteJson("data/signals.json",{maxAgeMs:force?0:60000});
      if (!Array.isArray(next?.items) || !Array.isArray(next.sources)) throw Error();
      show(next);
      loadedAt = Date.now();
    } catch {
      if (data) show(data);
      else byId("osCount").textContent = "Source updates unavailable";
      const status = byId("osHealth");
      status.classList.add("os-warning");
      status.textContent = data ? "Refresh failed. Showing earlier results. " : "Could not load sources. ";
      const retry = node("button","Retry","btn sm");
      retry.onclick = () => load(true);
      status.append(retry);
    } finally { pending = false; }
  }
  byId("osTypes").onchange = e => {
    const kind=e.target.value;
    update("source","");
    update("type",kind);
  };
  byId("osJump").onclick = () => {
    byId("osHeading").focus({preventScroll:true});
    document.querySelector(".os-side").scrollIntoView({block:"start"});
  };
  search.oninput = () => update("q",search.value);
  area.onchange = () => update("area",area.value);
  byId("osReset").onclick = () => {
    flow.replaceCurrent("#signals");
    render();
    search.focus();
  };
  document.addEventListener("mena:view",()=>load());
  document.addEventListener("visibilitychange",()=>{ if(!document.hidden) load(); });
  setInterval(()=>{ if(!document.hidden) load(); },300000);
  load();
})();

// IMF PortWatch counts are a separate series from the desk's tanker estimates.
(() => {
  const mounts = document.querySelectorAll("[data-portwatch]");
  const markets = document.getElementById("marketChokepoints");
  const date = new Intl.DateTimeFormat("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
  const day = 86400000;
  let loading = false, last = 0;
  // Calls at ports, to show cargo moving to the coast outside Hormuz. Small numbers, so no percentages.
  function ports(mount, data) {
    const end = Date.parse(data?.through), rows = (data?.rows || []).filter(r => [r.usual, r.prior, r.current].every(v => Number.isSafeInteger(v) && v >= 0));
    if (!Number.isFinite(end) || !rows.length || Date.now() - end > 21 * day) return;
    const line = (text, cls) => { const p = document.createElement("p"); p.textContent = text; if (cls) p.className = cls; mount.append(p); };
    const head = document.createElement("div"), title = document.createElement("strong");
    head.className = "pw-head"; title.textContent = "Ship calls at ports / week"; head.append(title); mount.append(head);
    line(date.format(end - 6 * day) + " \u2013 " + date.format(end) + " vs the week before (UTC)", Date.now() - end > 12 * day ? "os-warning" : "");
    const table = document.createElement("table");
    table.className = "pw-ports";
    table.setAttribute("aria-label", "Estimated weekly ship calls at ports");
    table.innerHTML = `<thead><tr><th>Port</th><th>${Number(data.year)} average</th><th>Prior</th><th>Latest</th></tr></thead>`;
    for (const group of [...new Set(rows.map(r => r.group))]) {
      const body = table.createTBody(), label = document.createElement("th");
      label.colSpan = 4; label.scope = "rowgroup"; label.className = "mute"; label.textContent = group;
      body.insertRow().append(label);
      for (const r of rows.filter(x => x.group === group)) {
        const tr = body.insertRow(), th = document.createElement("th");
        th.scope = "row"; th.textContent = r.name; tr.append(th);
        for (const v of [r.usual, r.prior, r.current]) tr.insertCell().textContent = v;
      }
    }
    mount.append(table);
    line("Ships seen calling by satellite and shore receivers. One with its signal off is missed, so 0 does not mean a port is closed. Red Sea calls may be well undercounted. Yanbu is left out: almost no calls have been counted there since August, when tankers were reported hiding theirs.");
  }
  // Ways around the straits: data/bypass-routes.json, checked by hand against the sources it names (check_staleness.py asks after 60 days).
  // The list began as World Monitor's, which sends Gulf cargo round the Cape; a ship inside the Gulf cannot get there.
  function bypass(mount, data, calls) {
    if (data?.version !== 1 || !Array.isArray(data.groups)) return;
    const el = (tag, text, cls) => { const n = document.createElement(tag); if (text) n.textContent = text; if (cls) n.className = cls; return n; };
    const day = value => dayOf.format(Date.parse(value + "T00:00:00Z"));
    const head = el("div", "", "pw-head"), box = el("div", "", "pw-bypass");
    head.append(el("strong", "Ways around the straits"));
    const map = el("a", "Pipelines on the map"); map.href = "#map/24h/pipelines/26,46,4"; head.append(map);
    box.append(head, el("p", "mb/d is million barrels a day. Each figure has its own date. Checked " + day(data.checkedOn) + "."));
    for (const group of data.groups) {
      box.append(el("h3", group.around));
      const list = el("dl");
      for (const r of group.routes) {
        const term = el("dt", r.name), port = r.port && calls?.rows?.find(x => x.name === r.port);
        term.append(el("span", r.path, "mute"));
        const text = el("dd");
        const row = (label, value) => { const p = el("p"); p.append(el("b", label + " "), value); text.append(p); return p; };
        row("Carries", r.carries + ". Capacity: " + r.capacity + ".");
        row(r.asOf ? day(r.asOf) : "Now", r.now + ".");
        if (port) row("Ship calls at " + port.name, `${port.current} in the week to ${day(calls.through)}, against ${port.usual} in an average week of ${calls.year}.`);
        const last = row("Limit", r.limit + " ");
        r.sources.forEach(([name, url], i) => { if (!/^https:\/\//.test(url)) return; const a = el("a", name); a.href = url; a.target = "_blank"; a.rel = "noopener"; last.append(i ? ", " : "", a); });
        list.append(term, text);
      }
      box.append(list);
      if (group.none) box.append(el("p", group.none));
    }
    mount.append(box);
  }
  const dayOf = new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "short", year: "numeric", timeZone: "UTC"});
  function paint(mount, data) {
    const end = Date.parse(data?.through);
    mount.innerHTML = '<div class="pw-head"><strong>All tracked vessel transits / week</strong><a target="_blank" rel="noopener" href="https://portwatch.imf.org/">IMF PortWatch</a></div>';
    const note = text => {
      const p = document.createElement("p");
      p.textContent = text;
      mount.append(p);
      return p;
    };
    if (!Number.isFinite(end) || !data?.rows?.length || end > Date.now()) {
      note("Transit data unavailable. Check IMF PortWatch.");
      return;
    }
    const checked=Date.parse(data.checked);
    const delayed = !data.ok || !Number.isFinite(checked) || Date.now()-checked>3*3600000 || Date.now()-end>10*day;
    const span = offset => date.format(end-(offset+6)*day)+" – "+date.format(end-offset*day);
    const range = note((delayed?"Last available · ":"")+span(0)+" vs "+span(7)+" (UTC)");
    if (delayed) range.className = "os-warning";
    const table = document.createElement("table");
    table.setAttribute("aria-label","Estimated weekly ship transits");
    const normal = data.rows.some(row=>row.usual>0 && row.usualYear);
    table.innerHTML = "<thead><tr><th>Passage</th>"+(normal?"<th>Normal year</th>":"")+"<th>Prior</th><th>Latest</th><th>Change</th></tr></thead>";
    const body = table.createTBody();
    for (const {name,prior,current,usual,usualYear} of data.rows) {
      if (![prior,current].every(v=>Number.isSafeInteger(v)&&v>=0)) continue;
      const tr = body.insertRow();
      const change = prior ? ((current-prior)*100/prior).toFixed(1) : null;
      const label = document.createElement("th");
      label.scope = "row";
      label.textContent = name.replace(/^Strait of | Strait$| Canal$/g,"");
      tr.append(label);
      if (normal) tr.insertCell().textContent = usual>0 && usualYear ? `${usual} (${Number(usualYear)})` : "—";
      tr.insertCell().textContent = prior;
      tr.insertCell().textContent = current;
      tr.insertCell().textContent = change===null ? "—" : (change>0?"+":"")+change+"%";
    }
    mount.append(table);
    // Every value is checked and escaped by trackerTable() before it is written.
    mount.insertAdjacentHTML("beforeend", window.MenaTodayHub?.pure?.trackerTable?.(data) || "");
    const checkedText=Number.isFinite(checked)?" Source checked "+date.format(checked)+".":"";
    note("Seven daily AIS estimates summed per passage. Ships with no AIS signal may be missed."+(normal?" Normal year: the weekly average of the last full year before each passage was disrupted.":"")+" The Vortexa figure is a daily tanker average for a separate period and vessel population."+checkedText);
    if (markets.contains(mount)) ports(mount, data.ports);
  }
  async function refresh(){
    if(loading || document.hidden || Date.now()-last<300000 ||
       ![...mounts].some(m=>!m.closest("[hidden]") && (!markets.contains(m)||markets.open)))return;
    loading = true;
    try {
      const data = await window.menaSiteJson("data/portwatch.json");
      for(const mount of mounts)paint(mount,data);
      const inMarkets=[...mounts].find(m=>markets.contains(m));
      if(inMarkets)bypass(inMarkets,await window.menaSiteJson("data/bypass-routes.json").catch(()=>null),data?.ports);
      if(data)last=Date.now();
    }finally{loading=false}
  }
  markets.addEventListener("toggle",refresh);
  document.addEventListener("mena:view",refresh);
  document.addEventListener("visibilitychange",refresh);
  setInterval(refresh,300000);
  refresh();
})();
