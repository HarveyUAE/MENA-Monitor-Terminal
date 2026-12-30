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
  const el = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; };
  // One panel in Markets, in the same frame as the rest of the page.
  function panel(mount, title, small, link) {
    const box = el("section", null, "card an-p"), head = el("div", null, "ch");
    head.append(el("h2", title), el("small", small || ""));
    if (link) { const a = el("a", link[0], "more"); a.href = link[1]; head.append(a); }
    box.append(head); mount.append(box);
    return box;
  }
  // Calls at ports, to show cargo moving to the coast outside Hormuz, with the share of a usual week as Today gives it.
  function ports(mount, data) {
    const end = Date.parse(data?.through), rows = (data?.rows || []).filter(r => [r.usual, r.prior, r.current].every(v => Number.isSafeInteger(v) && v >= 0));
    if (!Number.isFinite(end) || !rows.length || Date.now() - end > 21 * day) return;
    const box = panel(mount, "Ships calling at ports", "Week to " + dayOf.format(end));
    if (Date.now() - end > 12 * day) box.append(el("p", "No newer count has been published.", "note os-warning"));
    const table = el("table", null, "an-table pw-ports");
    table.setAttribute("aria-label", "Estimated weekly ship calls at ports");
    table.innerHTML = `<thead><tr><th scope="col">Port</th><th scope="col" class="num">Latest week</th><th scope="col" class="num mk-wide">Week before</th><th scope="col" class="num mk-wide">Usual week in ${Number(data.year)}</th><th scope="col" class="num">Share of usual</th></tr></thead>`;
    const busiest = [...rows].sort((a, b) => b.usual - a.usual)[0];
    if (busiest.usual) box.querySelector(".ch h2").after(el("small", `${busiest.name} at ${Math.round(busiest.current / busiest.usual * 100)}% of usual`, "pf-key"));
    for (const group of [...new Set(rows.map(r => r.group))]) {
      const body = table.createTBody(), label = el("th", group);
      label.colSpan = 3; label.scope = "rowgroup"; label.className = "mute";
      const head = body.insertRow(); head.append(label);
      const rest = head.insertCell(); rest.colSpan = 2; rest.className = "mk-wide";
      for (const r of rows.filter(x => x.group === group)) {
        const tr = body.insertRow(), th = el("th", r.name);
        th.scope = "row"; tr.append(th);
        for (const [v, cls] of [[r.current, "num"], [r.prior, "num mk-wide"], [r.usual, "num mk-wide"]]) { const td = tr.insertCell(); td.textContent = v; td.className = cls; }
        const share = tr.insertCell(), part = r.usual > 0 ? Math.round(r.current / r.usual * 100) : null;
        share.className = "num"; share.append(part == null ? "–" : part + "%");
        if (part != null) { const bar = el("i", null, "ex-meter"); bar.setAttribute("aria-hidden", "true"); bar.style.setProperty("--w", Math.min(100, part) + "%"); bar.style.setProperty("--c", part < 34 ? "var(--bad)" : part < 67 ? "var(--amber)" : "var(--good)"); share.append(bar); }
      }
    }
    box.append(table, el("p", "Counted by satellite and shore receivers. A ship with its signal off is missed, so 0 does not mean a port is closed. Red Sea calls may be well undercounted. Yanbu is left out: almost no calls have been counted there since August, when tankers were reported hiding theirs.", "note"));
  }
  // Ways around the straits: data/bypass-routes.json, checked by hand against the sources it names (check_staleness.py asks after 60 days).
  // The list began as World Monitor's, which sends Gulf cargo round the Cape; a ship inside the Gulf cannot get there.
  function bypass(mount, data, calls) {
    if (data?.version !== 1 || !Array.isArray(data.groups)) return;
    const on = value => dayOf.format(Date.parse(value + "T00:00:00Z"));
    const box = panel(mount, "Ways round the straits", "Checked " + on(data.checkedOn), ["Pipelines on the map", "#map/24h/pipelines/26,46,4"]);
    const routes = data.groups.reduce((n, g) => n + g.routes.length, 0);
    box.querySelector(".ch h2").after(el("small", routes + " routes", "pf-key"));
    const table = el("table", null, "an-table pw-bypass");
    table.innerHTML = '<thead><tr><th scope="col">Route</th><th scope="col">Carries</th><th scope="col">Now</th><th scope="col">Limit</th></tr></thead>';
    for (const group of data.groups) {
      const body = table.createTBody(), label = el("th", "Round the " + group.around);
      label.colSpan = 4; label.scope = "rowgroup"; label.className = "mute";
      body.insertRow().append(label);
      for (const r of group.routes) {
        const tr = body.insertRow(), port = r.port && calls?.rows?.find(x => x.name === r.port), name = el("th", r.name);
        name.scope = "row"; name.append(el("small", r.path)); tr.append(name);
        const carries = tr.insertCell(), now = tr.insertCell(), limit = tr.insertCell();
        carries.append(r.carries, el("small", r.capacity));
        now.append(r.now + ".", el("small", (r.asOf ? on(r.asOf) : "No date") + (port ? `. ${port.name} had ${port.current} ship calls in the week to ${on(calls.through)}, against a usual ${port.usual}` : "")));
        limit.append(r.limit, el("small"));
        r.sources.forEach(([label, url]) => { if (!/^https:\/\//.test(url)) return; const a = el("a", label); a.href = url; a.target = "_blank"; a.rel = "noopener"; limit.lastChild.append(limit.lastChild.childNodes.length ? ", " : "", a); });
      }
    }
    box.append(table, el("p", [...data.groups.map(g => g.none), "mb/d is million barrels a day."].filter(Boolean).join(" "), "note"));
  }
  const dayOf = new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "short", year: "numeric", timeZone: "UTC"});
  // Markets shows the straits in its own table (index.html drawChoke), so only what that table leaves out is drawn here.
  function paintMarkets(mount, data) {
    mount.textContent = "";
    // Every value is checked and escaped by trackerTable() before it is written.
    const html = window.MenaTodayHub?.pure?.trackerTable?.(data, {crossings: false});   // the straits table gives the crossings
    if (html) {
      const box = panel(mount, "Oil and cargo that got out", "");
      box.insertAdjacentHTML("beforeend", html);
      const head = box.querySelector(".ship-est-head");
      box.querySelector(".ch small").textContent = head.textContent.replace(/^.*, /, "").replace(/^./, c => c.toUpperCase());
      head.remove();
    }
    ports(mount, data?.ports);
  }
  function paint(mount, data) {
    if (markets.contains(mount)) return paintMarkets(mount, data);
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
  }
  async function refresh(){
    if(loading || document.hidden || Date.now()-last<300000 ||
       ![...mounts].some(m=>!m.closest("[hidden]") && (!markets.contains(m)||!markets.hidden)))return;
    loading = true;
    try {
      const data = await window.menaSiteJson("data/portwatch.json");
      for(const mount of mounts)paint(mount,data);
      const inMarkets=[...mounts].find(m=>markets.contains(m));
      if(inMarkets)bypass(inMarkets,await window.menaSiteJson("data/bypass-routes.json").catch(()=>null),data?.ports);
      if(data)last=Date.now();
    }finally{loading=false}
  }
  document.addEventListener("mena:market-section",refresh);
  document.addEventListener("mena:view",refresh);
  document.addEventListener("visibilitychange",refresh);
  setInterval(refresh,300000);
  refresh();
})();
