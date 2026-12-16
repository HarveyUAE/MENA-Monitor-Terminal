/* Read only the published snapshot. Visiting the desk never contacts a social network. */
(() => {
  const byId = id => document.getElementById(id);
  const panel = document.querySelector('[data-view="signals"]');
  const search = byId("osSearch"), area = byId("osArea");
  const date = new Intl.DateTimeFormat("en-GB", {
    timeZone:"UTC", month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"
  });
  const stamp = time => Number.isFinite(Date.parse(time)) ? date.format(new Date(time))+" UTC" : "Unknown";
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
  let data, pending, loadedAt = 0;
  const sources = new Map();
  const params = () => new URLSearchParams(location.hash.split("/")[1] || "");
  function update(key, value) {
    const q = params();
    if (value) q.set(key, value);
    else q.delete(key);
    history.replaceState(history.state, "", "#signals"+(q.size ? "/"+q : ""));
    render();
  }
  const inWindow = row => {
    const age = Date.now() - Date.parse(row.at);
    return sources.has(row.source) && age >= -120000 && age <= 14*86400000;
  };
  function render() {
    const q = params(), kind = q.get("type") || "", id = q.get("source");
    const region = q.get("area") || "";
    if (region && ![...area.options].some(o=>o.value===region)) area.add(new Option(region,region));
    area.value = region;
    search.value = q.get("q") || "";
    const term = search.value.trim().toLowerCase();
    for (const button of byId("osTypes").children)
      button.setAttribute("aria-pressed", String(button.dataset.kind === kind));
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
        history.replaceState(history.state,"","#signals");
        update("source",active ? "" : s.id);
        if (matchMedia("(max-width:800px)").matches) byId("osSearch").focus({preventScroll:true});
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
    if (panel.hidden || pending) return;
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
  byId("osTypes").onclick = e => {
    if (e.target.dataset.kind === undefined) return;
    update("source","");
    update("type",e.target.dataset.kind);
  };
  byId("osJump").onclick = () => {
    byId("osHeading").focus({preventScroll:true});
    byId("osHeading").scrollIntoView({block:"start"});
  };
  search.oninput = () => update("q",search.value);
  area.onchange = () => update("area",area.value);
  byId("osReset").onclick = () => {
    history.replaceState(history.state,"","#signals");
    render();
    search.focus();
  };
  document.addEventListener("mena:view",()=>load());
  document.addEventListener("visibilitychange",()=>{ if(!document.hidden) load(); });
  setInterval(()=>{ if(!document.hidden) load(); },300000);
  load();
})();
