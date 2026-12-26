(() => {
  "use strict";
  const idPattern = /^[a-z][a-z0-9-]{0,39}$/;
  const guideHref = (id, chapter) => idPattern.test(id || "")
    ? "#reports/theatre/" + id + (idPattern.test(chapter || "") ? "/" + chapter : "") : "";
  const windows = [[24, "24 hours"], [168, "7 days"], [720, "30 days"], [0, "Since last read"]];
  const date = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", year:"numeric", timeZone:"Asia/Dubai"});
  const labelDate = value => /^\d{4}(?:-\d{2})?$/.test(value) ? value :
    Number.isFinite(Date.parse(value)) ? date.format(new Date(value)) : value;
  const compiled = "data/guides/";
  const library = document.getElementById("guideLibrary");
  const sheet = document.getElementById("guideSheet");
  let index, current, indexTask, token = 0, period = 168, guideReturn;
  let config;
  const cached = new Map();

  function getIndex() {
    indexTask ||= config.getJson(compiled+"index.json", {maxAgeMs:60000}).then(data=>{
      if (data?.version !== 1 || !Array.isArray(data.guides)) {
        indexTask = null;
        return null;
      }
      index = data.guides.filter(g=>guideHref(g.id));
      return index;
    }).catch(()=>{indexTask=null;return null});
    return indexTask;
  }

  function sourceLink(id, record) {
    const {esc} = config;
    const url = config.safeUrl(record.url);
    return url ? `<a id="guide-src-${esc(id)}" href="${esc(url)}" target="_blank" rel="noopener">${esc(record.title)}</a>` : esc(record.title);
  }

  function refs(ids, guide) {
    const {esc} = config;
    return ids.flatMap(id=>{
      const record = guide.sources[id];
      const url = record && config.safeUrl(record.url);
      return url ? [`<a class="guide-ref" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(record.title)}">${esc(record.publisher)}</a>`] : [];
    }).join(" ");
  }

  function milestone(row, guide) {
    const {esc} = config;
    return `<li id="${esc(row.id)}"><time datetime="${esc(row.date)}">${esc(labelDate(row.date))}</time>
      <div><h3>${esc(row.title)}</h3><p>${esc(row.text)} ${refs(row.sources,guide)}</p></div></li>`;
  }

  function liveRows(id) {
    const feed = config.feed();
    const rows = feed?.items || [];
    const groups = (feed?.events || []).filter(event=>event.origin===id || event.theatre===id)
      .flatMap(event=>window.MenaNewsEvidence.eventUpdates(rows.filter(row=>row.eventKey===event.key),event)
        .slice(0, 1).map(row=>({row, event})));
    return {feed, groups};
  }

  function paintRecent() {
    if (!current || !sheet.querySelector("[data-guide-recent]")) return;
    const {guide, previousRead} = current;
    const {esc} = config;
    const {feed, groups} = liveRows(guide.id);
    const now = Date.now();
    const cutoff = period ? now-period*3600000 : previousRead || now-7*86400000;
    const updates = groups.filter(({row})=>Date.parse(row.correction?.at || row.t)>=cutoff)
      .sort((a,b)=>Date.parse(b.row.correction?.at || b.row.t)-Date.parse(a.row.correction?.at || a.row.t)).slice(0, 12);
    const history = guide.milestones.filter(row=>row.date.length===10 && Date.parse(row.date)>=cutoff)
      .slice().reverse();
    const controls = windows.map(([hours, name])=>`<button class="btn sm" type="button" data-guide-period="${hours}" aria-pressed="${period===hours}">${name}</button>`).join("");
    const body = sheet.querySelector("[data-guide-recent]");
    const focused = body.contains(document.activeElement) && document.activeElement.dataset.guidePeriod;
    body.innerHTML = `<div class="guide-window" role="group" aria-label="Update window">${controls}</div>
      <p class="note">From ${esc(labelDate(new Date(cutoff).toISOString()))} · ${feed?.lastSuccessfulCheck
        ? `Wire last checked ${esc(labelDate(feed.lastSuccessfulCheck))}` : "Live wire snapshot unavailable"}</p>
      ${updates.length || history.length ? `<ol class="guide-timeline">${updates.map(({row, event})=>{
        const update = window.MenaNewsEvidence.update(row);
        return `<li><time datetime="${esc(row.t)}">${esc(labelDate(row.correction?.at || row.t))}</time><div>
          <h3><a href="${esc(window.MenaBriefings.wireHref(row.url))}">${esc(event.title)}</a></h3>
          <p>${esc(update.text)} ${window.MenaNewsEvidence.citations(row).map(ref=>`<a class="guide-ref" href="${esc(ref.url)}" target="_blank" rel="noopener">${esc(ref.publisher)}</a>`).join(" ")}</p>
          ${row.correction?`<p class="note">Source revised on ${esc(labelDate(row.correction.at))}.</p>`:""}</div></li>`;
      }).join("")}${history.map(row=>milestone(row,guide)).join("")}</ol>` :
      '<p class="guide-empty">No sourced updates in this window. Check the theatre profile for the latest wire headlines.</p>'}`;
    if (focused !== false && focused !== undefined) body.querySelector(`[data-guide-period="${period}"]`)?.focus({preventScroll:true});
  }

  function paintGuide(guide, chapter, focusChapter) {
    const {esc, name, scenario, store, canUseSource} = config;
    const known = Object.fromEntries(Object.entries(guide.sources).filter(([id,source])=>canUseSource(source,guide.id,id)));
    guide = {...guide, sources:known,
      chapters:guide.chapters.map(sec=>({...sec,entries:sec.entries.filter(entry=>entry.sources.every(id=>known[id]))})),
      milestones:guide.milestones.filter(row=>row.sources.every(id=>known[id]))};
    const last = Object.values(known).map(s=>s.date).filter(value=>/^\d{4}-\d{2}-\d{2}$/.test(value)).sort().at(-1);
    const read = store.get("menaGuideRead", {});
    const previousRead = current?.guide.id===guide.id ? current.previousRead : read[guide.id];
    current = {guide, previousRead};
    if (!read[guide.id] || Date.now()-read[guide.id]>30*60000) store.set("menaGuideRead", {...read, [guide.id]:Date.now()});
    const chapters = [...guide.chapters.map(({id,title})=>[id,title]),["timeline","Timeline"],["recent","Recent updates"],["research","Related research"],["sources","Sources"]];
    const hash = id=>guideHref(guide.id,id);
    const scenarioSet = scenario(guide.id);
    sheet.innerHTML = `<header class="guide-header"><div class="guide-breadcrumb">
      <a href="#reports">Research</a>
      <a href="#theatres/${esc(guide.id)}">Theatre profile</a>
      ${guideReturn?.id===guide.id?`<a href="${esc(guideReturn.route)}">Return to ${esc(guideReturn.label)}</a>`:""}
      </div><h2 tabindex="-1" id="guideTitle">${esc(guide.title)}</h2>
      <p class="guide-question">${esc(guide.question)}</p>
      <p class="note">Sources reviewed ${esc(labelDate(guide.reviewed))}${last?" · Latest dated source "+esc(labelDate(last)):""}</p>
      <div class="guide-breadcrumb"><a href="${hash("origins")}">Read the background</a><a href="${hash("recent")}">Catch up</a>
        <a href="${hash("disagreements")}">Compare accounts</a><a href="${hash("research")}">Related research</a><button class="btn sm" type="button" data-guide-copy>Copy brief</button></div></header>
      <div class="guide-layout"><nav class="guide-chapters" aria-label="Guide chapters">
        <label class="guide-select">Jump to chapter <select>${chapters.map(([id,title])=>
          `<option value="${esc(id)}"${id===(chapter||"summary")?" selected":""}>${esc(title)}</option>`).join("")}</select></label>
        <ul>${chapters.map(([id,title])=>`<li><a href="${hash(id)}"${id===(chapter||"summary")?' aria-current="location"':""}>${esc(title)}</a></li>`).join("")}</ul>
      </nav><div class="guide-reading">
        ${guide.chapters.map(sec=>`<section id="guide-${esc(sec.id)}" tabindex="-1" class="guide-chapter">
          <h2>${esc(sec.title)}</h2><p class="note">Sources reviewed ${esc(labelDate(sec.reviewed))}</p>
          ${sec.entries.map(entry=>`<p>${esc(entry.text)} ${refs(entry.sources,guide)}</p>`).join("")||'<p class="mute">Source coverage is temporarily unavailable.</p>'}
          ${sec.id==="spillovers"&&["hormuz","redsea"].includes(guide.id)?`<p><a href="#markets/chokepoints">Check shipping flows →</a> · <a href="#exposure?route=${guide.id}">Trace country exposure →</a></p>`:""}
          ${sec.id==="outlook"&&scenarioSet?.asOf?`<p><a data-scs="${esc(guide.id)}" href="#scenarios">Open scenario ledger</a> <span class="note">${esc(labelDate(scenarioSet.asOf))}</span></p>`:""}
        </section>`).join("")}
        <section id="guide-timeline" tabindex="-1" class="guide-chapter"><h2>Timeline</h2>
          <ol class="guide-timeline">${guide.milestones.map(row=>milestone(row,guide)).join("")}</ol></section>
        <section id="guide-recent" tabindex="-1" class="guide-chapter"><h2>Recent updates</h2><div data-guide-recent></div></section>
        <section id="guide-research" tabindex="-1" class="guide-chapter"><h2>Related research</h2><div data-guide-research></div></section>
        <section id="guide-sources" tabindex="-1" class="guide-chapter"><h2>Sources</h2>
          ${["Document","Reporting","Dataset","Analysis"].map(kind=>{
            const records=Object.entries(known).filter(([,r])=>r.kind===kind);
            return records.length?`<h3>${kind==="Analysis"?kind:kind==="Reporting"?kind:kind+"s"}</h3><ul class="guide-sources">${records.map(([id,r])=>
              `<li>${sourceLink(id,r)}<div class="note">${esc(r.publisher)} · ${esc(labelDate(r.date))} · ${esc(r.language)}</div></li>`).join("")}</ul>`:"";
          }).join("")}
          ${Array.isArray(guide.corrections)&&guide.corrections.length?
            `<h3>Guide corrections</h3><ul>${guide.corrections.map(row=>`<li>${esc(labelDate(row.at))} · ${esc(row.text)}</li>`).join("")}</ul>`:""}
        </section>
        <nav class="guide-related" aria-label="Related theatre guides"><h2>Related theatres</h2>
          ${guide.related.map(id=>`<a class="btn sm" href="${guideHref(id)}">${esc(name(id))}</a>`).join("")}</nav>
      </div></div>`;
    paintRecent();
    refreshResearch();
    if (focusChapter) {
      const target = chapter && idPattern.test(chapter) ? document.getElementById("guide-"+chapter) :
        document.getElementById("guideTitle");
      if (target) {
        target.scrollIntoView({block:"start",behavior:"instant"});
        target.focus({preventScroll:true});
      }
    }
  }

  function refreshResearch() {
    if (!current || sheet.hidden) return;
    const box = sheet.querySelector("[data-guide-research]");
    if (!box) return;
    const id = current.guide.id;
    const markup = config.guideResearch(id) || `<p class="note">No matching publications. <a href="${guideHref(id,"sources")}">View guide sources</a></p>`;
    if (current.research !== markup) {
      box.innerHTML = markup;
      current.research = markup;
    }
  }

  async function render(parts, reports) {
    const request = ++token;
    const {esc} = config;
    const showGuide = parts[1]==="theatre";
    const showLibrary = !parts[1];
    library.hidden = !showLibrary;
    sheet.hidden = !showGuide;
    if (!showGuide) current = null;
    if (showLibrary) {
      const guides = index || await getIndex();
      if (request!==token) return;
      library.innerHTML = `<section aria-labelledby="publishedResearch"><h2 id="publishedResearch">Deep dives</h2><p class="note">Our own long-form analysis of one question, dated and sourced.</p>
        ${reports.length?`<ul class="guide-grid">${reports.map(r=>`<li><a href="#reports/${esc(r.id)}"><strong>${esc(r.title)}</strong><span>${esc(labelDate(r.date))}</span></a></li>`).join("")}</ul>`:
        `<p class="mute">${(window.menaDeskNone || String)("No deep dives published in the last 30 days.")}</p>`}</section>
        <section aria-labelledby="guideLibraryTitle"><h2 id="guideLibraryTitle">Theatre guides</h2><p class="note">Background on each theatre: actors, history and what to watch. Reviewed less often than the news.</p>
        ${guides ? `<ul class="guide-grid">${guides.map(g=>`<li><a href="${guideHref(g.id)}"><strong>${esc(g.title)}</strong><span>${esc(g.question)}</span></a></li>`).join("")}</ul>`
          : '<p role="status">Theatre guides are temporarily unavailable. <button class="btn sm" type="button" data-guide-retry>Retry</button></p>'}</section>`;
    }
    if (showGuide) {
      const id = parts[2], chapter = parts[3];
      if (current?.guide.id===id && cached.has(id) && current.chapter===chapter) return refreshResearch();
      const doc = cached.get(id);
      if (!doc) sheet.innerHTML='<p role="status">Loading theatre guide…</p>';
      // Let route() finish focusing the page heading before focusing a cached chapter.
      const data = await (doc || (idPattern.test(id || "") ? config.getJson(compiled+id+".json", {maxAgeMs:300000}).catch(()=>null) : null));
      if (request!==token || sheet.hidden || location.hash.slice(1)!==parts.join("/")) return;
      if (data?.version!==1 || data.id!==id || !data.sources || !Array.isArray(data.chapters)) {
        sheet.innerHTML='<p role="status">Theatre guide unavailable. <button class="btn sm" type="button" data-guide-retry>Retry</button> <a href="#reports">Back to Research</a></p>';
        return;
      }
      cached.set(id,data);
      paintGuide(data,chapter,true);
      current.chapter=chapter;
    }
  }
  function start(options) {
    config=options;
    getIndex();
    const moderationKey=()=>JSON.stringify([Boolean(config.feed()?.curatedOnly),config.feed()?.guideWithdrawals||{}]);
    let moderation=moderationKey();
    document.addEventListener("mena:feed-updated",()=>{
      const policy=moderationKey();
      if(current&&moderation!==policy){
        const {guide,chapter}=current;
        const latest=cached.get(guide.id);
        if(latest){
          const focusId=sheet.contains(document.activeElement)?document.activeElement.id:"";
          paintGuide(latest,chapter,false);
          current.chapter=chapter;
          if(focusId)document.getElementById(focusId)?.focus({preventScroll:true});
        }
      }else paintRecent();
      moderation=policy;
    });
    document.addEventListener("click",event=>{
      const link=event.target.closest("a[href^='#reports/theatre/']");
      if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey && !location.hash.startsWith("#reports")) {
        guideReturn={id:link.hash.split("/")[2],route:location.hash||"#overview",
          label:location.hash.startsWith("#event")?"event":location.hash.startsWith("#wires")?"News":"previous view"};
      }
      const retry=event.target.closest("[data-guide-retry]");
      if(retry)config.rerender();
    });
    sheet.addEventListener("change",event=>{
      if(event.target.matches(".guide-select select") && current)location.hash=guideHref(current.guide.id,event.target.value);
    });
    sheet.addEventListener("click",event=>{
      const button=event.target.closest("[data-guide-period]");
      if(button){period=Number(button.dataset.guidePeriod);paintRecent()}
      if(event.target.closest("[data-guide-copy]") && current){
        const {guide}=current;
        const summary=guide.chapters.find(row=>row.id==="summary");
        const seen=new Set();
        const lines=(summary?.entries||[]).map(row=>{
          row.sources.forEach(id=>seen.add(id));
          return row.text;
        });
        config.copyText([guide.title,`Sources reviewed ${labelDate(guide.reviewed)}`,...lines,
          new URL(guideHref(guide.id),location.href).href,...Array.from(seen,id=>guide.sources[id]?.url).filter(Boolean)].join("\n"));
      }
    });
  }
  window.MenaTheatreGuides={guideHref,render,start,refreshResearch,entries:()=>index||[]};
})();
