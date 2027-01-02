/* The coverage explorer counts available reports (including low-severity ones).
   Use the same event theatre and report topic as News, so each cell can be opened in Wire. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaNewsCoverage = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const LANGS = {ar:"Arabic · العربية",fa:"Persian · فارسی",fr:"French · Français",tr:"Turkish · Türkçe"};
  const HOUR = 3600000;
  const clock = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Dubai", hour: "2-digit", minute: "2-digit" });
  const date = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Dubai", day: "numeric", month: "short" });
  const stamp = t => Number.isFinite(t) ? date.format(t) + " " + clock.format(t) : "Unknown";
  const range = (start, hours) => stamp(start) + " – " + stamp(start + hours * HOUR) + " GST";
  function measure(events, theatres, hours, now, eventTheatre, topicOf, narrow = false) {
    const step = hours === 72 ? (narrow ? 12 : 6) : hours === 24 && narrow ? 3 : 1, start = now + 1 - hours * HOUR;
    const bins = Array.from({length: hours / step}, (_, i) => ({ start: start + step * i * HOUR, n: 0 }));
    const rows = new Map(), topics = new Map(), outlets = new Set();
    const add = id => rows.set(id, {id, n: 0, tags: new Map()});
    theatres.forEach(add);
    let total = 0;
    for (const c of events) {
      const id = eventTheatre(c) || "";
      for (const x of c.items) {
        const index = Math.floor((Date.parse(x.t) - start) / (step * HOUR));
        if (!bins[index]) continue;
        if (!rows.has(id)) add(id);
        const row = rows.get(id), topic = topicOf(x.tag);
        row.n++; total++; bins[index].n++;
        row.tags.set(topic, (row.tags.get(topic) || 0) + 1);
        topics.set(topic, (topics.get(topic) || 0) + 1);
        if (x.source) outlets.add(x.source.replace(/\s*\(via Google News\)$/i, ""));
      }
    }
    return { total, outlets: outlets.size, rows: [...rows.values()].sort((a,b) => b.n - a.n),
      topics: [...topics].sort((a,b) => b[1] - a[1]), bins, start, step };
  }

  function statusLabel(row) {
    const code = /^<?HTTPError (\d{3})/.exec(row.error || "");
    if (code) return "HTTP " + code[1];
    if (/^ParseError/.test(row.error)) return "Invalid XML";
    return ({ok:"Usable", failed:"Failed", filtered:"Filtered", "partial-undated":"Missing dates",
      "invalid-links":"No valid links"})[row.status] || row.status || "Unknown";
  }

  // Candidates are pre-selection. Only the collector can attribute wire placements to a route.
  function backupLabel(row, feed) {
    const {recovery, fallback} = row;
    const route = recovery || fallback;
    if (!route) return "";
    const parts = [];
    if (recovery) {
      const names = list => Array.isArray(list) ? list.filter(Boolean).join(", ") : "";
      parts.push("Area backup", names(recovery.areas));
      const triggers = names(recovery.triggers);
      if (triggers) parts.push("Triggered by " + triggers);
    } else {
      parts.push("Google News backup");
      const n = fallback.candidates;
      parts.push(fallback.status === "ok" && Number.isInteger(n) && n >= 0
        ? n + (n === 1 ? " candidate" : " candidates") : statusLabel(fallback));
    }
    const current = !feed.curatedOnly && !feed.coverage?.servedStale &&
      (!feed.coverage?.state || feed.coverage.state === "fresh");
    const {wire, added} = route;
    if (current && Number.isInteger(wire) && Number.isInteger(added) && wire >= added && added >= 0) {
      parts.push(wire + " on wire, " + added + " new this check");
    } else if (current && !recovery && !("wire" in route) && !("added" in route) && Array.isArray(feed.items)) {
      // Older editions only identify the publisher, which can appear in several searches.
      const via = feed.items.filter(item=>item.source === row.name + " (via Google News)").length;
      parts.push(via + " on wire across all Google News searches");
    } else {
      parts.push("Wire count unavailable");
    }
    return parts.filter(Boolean).join(" · ");
  }

  const valid = x => typeof x?.lang === "string" && Object.hasOwn(LANGS,x.lang)
        && typeof x.source === "string" && x.source.trim();
  function recentOriginals(feed, safeUrl, now) {
    const regional = feed?.regional;
    if (feed?.curatedOnly || feed?.coverage?.servedStale || !Array.isArray(regional?.items) || !Array.isArray(regional.health)) return [];
    return regional.items.filter(x => valid(x) && safeUrl(x.url)
        && typeof x.title === "string" && x.title.trim() && typeof x.place === "string" && x.place.trim()
        && typeof x.t === "string" && Date.parse(x.t) >= now - 24*HOUR && Date.parse(x.t) <= now);
  }
  function create(env, openWire) {
    const { $, esc, TM, topicLabel, getFeed, getClusters, eventTheatre, topicOf } = env;
    const dialog = $("newsCoverage"), pulse = $("newsPulse"), body = $("coverageBody");
    const period = $("coverageWindow"), query = $("coverageQuery");
    const language = $("coverageLanguage");
    const short = id => window.MenaTaxonomy.short(id, TM[id]?.[1] || id || "Unassigned");
    let memo, asOf, tab;
    const data = (hours, now) => measure(getClusters(), Object.keys(TM), hours, now, eventTheatre, topicOf);
    function refresh() {
      const feed = getFeed(), events = getClusters(), minute = Math.floor(Date.now()/60000);
      if (memo && memo.feed === feed && memo.events === events && memo.minute === minute) return;
      if (dialog.open && tab === "languages" && memo?.feed !== feed) originals();
      if (dialog.open && tab === "sources" && memo?.feed !== feed) sources();
      memo = {feed, events, minute};
      const {total, outlets} = data(24, Date.now());
      pulse.textContent = `${total} reports from ${outlets} outlets in 24 hours`;
    }
    function reports() {
      const hours = Number(period.value);
      const { total, outlets, rows, topics, bins, start, step } = measure(getClusters(), Object.keys(TM), hours, asOf, eventTheatre, topicOf, window.innerWidth < 840);
      const peak = Math.max(1, ...bins.map(b => b.n));
      const tags = topics.filter(([tag]) => window.MenaNewsState.TAGS.includes(tag));
      const max = Math.max(1, ...rows.flatMap(r => [...r.tags.values()]));
      const href = opts => window.MenaNewsState.serialiseNewsRoute({hours, start, triage:"all", ...opts}, {mode:"wire"});
      const cell = (r, tag, n) => {
        const name = short(r.id) + (tag === "All" ? "" : " · " + topicLabel(tag)) + " · " + n + " reports";
        return !n || !r.id ? `<td class="mute">${n || "–"}</td>` :
          `<td><a href="${esc(href({theatre:r.id,tag}))}" aria-label="${esc(name)}" title="${esc(name)}" style="--heat:${tag==="All"?0:8+32*Math.sqrt(n/max)}%">${n}</a></td>`;
      };
      body.innerHTML = `<div class="cov-total"><strong>${total} reports · ${outlets} outlets</strong><span>${esc(range(start,hours))}</span></div>
        <p>All available reports, including stories below Signal. Open a bar or a number to read the matching wire.</p>
        <div class="cov-bars">${bins.map(b => {
          const label = range(b.start, step) + " · " + b.n + " reports";
          return `<a href="${esc(href({start:b.start,hours:step}))}" title="${esc(label)}" aria-label="${esc(label)}" style="--size:${Math.round(100*b.n/peak)}%"><span>${b.n}</span><i></i></a>`;
        }).join("")}</div>
        <div class="pulse-axis"><span>${hours}h ago</span><span>Reports per ${step===1?"hour":step+" hours"}</span><span>Now</span></div>
        <div class="cov-table"><table><thead><tr><th scope="col">Theatre</th><th scope="col">Total</th>${tags.map(([t])=>`<th scope="col">${esc(topicLabel(t))}</th>`).join("")}</tr></thead>
        <tbody>${rows.map(r=>`<tr><th scope="row">${esc(short(r.id))}</th>${cell(r,"All",r.n)}${tags.map(([t])=>cell(r,t,r.tags.get(t))).join("")}</tr>`).join("")}</tbody></table></div>
        <p>Totals include unclassified topics. A dash means no report in this window. Counts measure reporting volume. Assess risk and corroboration separately.</p>`;
    }
    function sources() {
      const feed = getFeed(), s = feed?.sources, edge = env.getEdge();
      const rows = Object.values(feed?.health || {}).filter(x=>x && x.name && !x.standby);
      const match = query.value.trim().toLowerCase();
      const backups = new Map(rows.map(x=>[x,backupLabel(x,feed)]));
      const hits = rows.filter(x=>[x.name,x.status,statusLabel(x),x.error,backups.get(x)].join(" ").toLowerCase().includes(match));
      const ok = x => ["ok", "filtered", "partial-undated"].includes(x.status);
      const excluded = x => Object.entries(x.excluded || {}).filter(([,n])=>n>0)
        .map(([reason,n]) => String(n)+" "+reason.replace(/([A-Z])/g," $1").toLowerCase()).join(", ") || "–";
      const fast = edge.sources, checked = Date.parse(feed?.checkedAt);
      const summary = s?.configured ? `${s.usable ?? "?"} of ${s.configured - (s.standby || 0)} feeds usable` : "Full feed check unavailable";
      body.innerHTML = `<div class="cov-total"><strong>${esc(summary)}</strong><span>Full check · ${stamp(checked)} GST</span></div>
        ${fast?.attempted ? `<p>Fast feed · ${esc(fast.reachable)} of ${esc(fast.attempted)} reached · ${stamp(edge.checked)} GST${Number.isInteger(fast.contributingFeeds) ? ` · ${fast.contributingFeeds} contributing · ${Number(fast.omitted)||0} omitted by the display limit` : ""}</p>
          ${(fast.failures||[]).map(x=>`<p>${esc(x.displayName||x.source)} · ${esc(x.reason)}</p>`).join("")}` : ""}
        ${s?.standby ? `<p>Backup feeds on standby · ${Number(s.standby)}. The total excludes standby feeds.</p>` : ""}
        ${hits.some(x=>x.recovery) ? "<p>Area backups cover the same region. They may report different stories and do not establish corroboration.</p>" : ""}
        <p>${rows.filter(x=>x.candidates>0 && ok(x)).length} feeds had candidates before final selection. Filtered feeds had no qualifying items. A publisher can supply several feeds. Exclusions appear where recorded.</p>
        ${!hits.length ? "<p>No matching feed records.</p>" : `<div class="cov-table cov-feeds"><table><thead><tr><th>Feed</th><th>Status</th><th>Candidates</th><th>Excluded entries</th><th>Last success · GST</th></tr></thead>
        <tbody>${hits.sort((a,b)=>Number(ok(a))-Number(ok(b))||a.name.localeCompare(b.name)).map(x=>`<tr><th scope="row">${esc(x.name)}${backups.get(x) ? `<div class="cov-backup">${esc(backups.get(x))}</div>` : ""}</th>
          <td class="${ok(x)?"":"cov-warning"}">${x.error ? `<details><summary>${esc(statusLabel(x))}</summary>${esc(x.error)}</details>` : esc(statusLabel(x))}</td>
          <td data-label="Candidates">${ok(x)?esc(x.candidates ?? "–"):"–"}</td><td data-label="Excluded entries">${esc(excluded(x))}</td><td data-label="Last success · GST">${stamp(Date.parse(x.lastOk))}</td></tr>`).join("")}</tbody></table></div>`}`;
    }
    function originals(requested) {
      const feed = getFeed();
      const regional = !feed?.curatedOnly && !feed?.coverage?.servedStale && feed?.regional;
      if (!Array.isArray(regional?.items) || !Array.isArray(regional.health)) {
        language.hidden = true;
        body.innerHTML = "<p>Original-language coverage is unavailable for this edition.</p>";
        return;
      }
      language.hidden = false;
      const now = Date.now();
      const items = recentOriginals(feed, env.safeUrl, now);
      const selected = requested || language.value || "all";
      const matches = (x, code=selected) => code === "all" || x.lang === code;
      language.innerHTML = Object.entries({all:"All languages", ...LANGS}).map(([code,name])=>
        `<option value="${code}">\u2066${name}\u2069 · ${items.filter(x=>matches(x,code)).length}</option>`).join("");
      language.value = selected;
      const rows = items.filter(x=>matches(x));
      const health = regional.health.filter(x=>valid(x) && matches(x));
      const failures = health.filter(x=>x.status==="failed").length;
      const search = q => window.MenaNewsState.serialiseNewsRoute({q,triage:"all"},{mode:"wire"});
      body.innerHTML = `<div class="cov-total"><strong>Original headlines · 24h</strong><span>Checked ${stamp(Date.parse(feed.checkedAt))} GST</span></div>
        <p>Originals are excluded from English story counts, alerts and AI briefings. Place searches may include other events.</p>
        <details class="original-health"><summary>Feed health · ${health.length} checked · ${failures} failed</summary>
          ${health.map(x=>`<div><span>${esc(x.source)} · ${LANGS[x.lang]}</span><span class="${x.status==="failed"?"cov-warning":""}">${x.status==="ok"? (Number(x.count)||0)+" selected" : x.status==="quiet"?"No qualifying headlines":esc(statusLabel(x))}</span></div>`).join("")}
        </details>
        ${rows.length ? rows.map(x=>`<article class="original-row">
          <div><span>${esc(x.source)}</span> · <bdi>${LANGS[x.lang]}</bdi> · <time datetime="${esc(x.t)}">${stamp(Date.parse(x.t))} GST</time></div>
          <a class="original-title" href="${esc(env.safeUrl(x.url))}" lang="${x.lang}" dir="auto" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>
          <a class="original-search" href="${esc(search(x.place))}">Search English wire for ${esc(x.place)} →</a>
        </article>`).join("") : "<p>No qualifying headlines in the last 24 hours.</p>"}`;
    }
    function show(next, requested) {
      tab = next;
      for (const button of dialog.querySelectorAll("[data-coverage]")) button.setAttribute("aria-pressed",String(button.dataset.coverage===tab));
      period.hidden = tab !== "reports";
      query.hidden = tab !== "sources";
      language.hidden = tab !== "languages";
      if (tab === "reports") reports();
      else if (tab === "languages") originals(requested);
      else sources();
      body.scrollTop = 0;
    }
    pulse.addEventListener("click", (e) => {
      asOf = Date.now();
      show("reports");
      env.showDeskDialog(dialog,$("coverageClose"),pulse);
    });
    const close = () => env.hideDeskDialog(dialog);
    env.bindDeskDialog(dialog, close);
    $("coverageClose").addEventListener("click", close);
    language.addEventListener("change",()=>show("languages"));
    period.addEventListener("change", reports);
    query.addEventListener("input", sources);
    query.addEventListener("keydown", e=>{
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    });
    dialog.addEventListener("click", e=>{
      const b = e.target.closest("[data-coverage]");
      if (b) show(b.dataset.coverage);
      const a = e.target.closest('a[href^="#wires/wire?"]');
      if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      close();
      openWire(window.MenaNewsState.parseNewsRoute(a.hash).state);
    });
    function shortcuts(news) {
      const feed = getFeed(), now = Date.now();
      if (!feed || feed.curatedOnly || feed.coverage?.servedStale) return "";
      const items = recentOriginals(feed, env.safeUrl, now);
      const buttons = Object.keys(LANGS).map(code => {
        const count = items.filter(x => x.lang === code).length;
        return count ? `<button type="button" class="sc-act-btn" data-open-originals="${code}" aria-haspopup="dialog"><bdi>${LANGS[code]}</bdi> (${count})</button>` : "";
      }).join(" ");
      const latest = news.reduce((t,x) => {
        const published = Date.parse(x.t);
        return topicOf(x.tag) === "Humanitarian" && published <= now && published > t ? published : t;
      }, 0);
      const href = window.MenaNewsState.serialiseNewsRoute({tag:"Humanitarian",triage:"all"},{mode:"wire"});
      const aid = latest ? `<li class="sl-more"><a class="news-link" href="${esc(href)}">Humanitarian wire · Latest ${stamp(latest)} GST →</a></li>` : "";
      return (buttons.trim() ? `<li class="sl-more"><div>Original headlines · 24h ${buttons}</div></li>` : "") + aid;
    }
    function openOriginals(trigger) {
      const code = trigger.dataset.openOriginals;
      if (!Object.hasOwn(LANGS, code)) return;
      asOf = Date.now();
      show("languages", code);
      env.showDeskDialog(dialog,$("coverageClose"),trigger);
    }
    return { refresh, shortcuts, openOriginals };
  }
  return { recentOriginals, measure, range, statusLabel, backupLabel, create };
});
