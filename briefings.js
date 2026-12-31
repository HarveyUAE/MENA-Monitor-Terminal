(() => {
  "use strict";

  const cleaned = new Map();   // the same story links are cleaned on every redraw
  const canonicalUrl = value => {
    if (cleaned.has(value)) return cleaned.get(value);
    if (cleaned.size > 6000) cleaned.clear();
    const url = cleanUrl(value);
    cleaned.set(value, url);
    return url;
  };
  const cleanUrl = value => {
    try {
      const url = new URL(value);
      if (url.protocol!=="https:" || url.username || url.password) return "";
      for (const key of [...url.searchParams.keys()]) {
        if (/^(utm_|at_)/i.test(key)) url.searchParams.delete(key);
      }
      if (!/(^|\.)ukmto\.org$/i.test(url.hostname)) url.hash="";
      return url.href;
    } catch { return ""; }
  };
  const situationHref = id => /^[a-f0-9]{20}$/.test(id) ? "#event/situation/" + id : "";
  const wireHref = value => {
    const url = canonicalUrl(value);
    return url && url.length<=2000 ? "#event/wire/" + encodeURIComponent(url) : "";
  };
  const dateLabel = new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", year:"numeric", timeZone:"UTC"
  });
  const DUBAI = new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"
  });
  const UTC = new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit", timeZone:"UTC"
  });
  const energyScopes = new Set(["hormuz","redsea","iran"]);
  const isOilStory = row => /\b(?:opec|brent|wti|crude oil|oil prices?|oil exports?)\b/i.test(row.title || "");

  // implications.js is normally loaded by index.html; load it here too so the page works without that tag.
  const ensureImplications = () => {
    if (window.MenaImplications || document.querySelector('script[src^="implications.js"]')) return;
    const tag = document.createElement("script");
    tag.src = "implications.js?v=20261217a";
    tag.onerror = () => tag.remove();
    document.head.append(tag);
  };

  let openPanelImpl = null;
  const openHrefInPanel = (href, originEl) => openPanelImpl ? openPanelImpl(href, originEl) : false;
  window.MenaBriefings = {wireHref,situationHref,openHrefInPanel,start};
  function start({tidyText,storyBackground=()=>"",sourceDetail=()=>"",esc, getJson, copyText, situation, commodities, wireGroup, clusterNews, feedEvent,
    primaryRecords, reportingOrigin, retainNews, preferPublishedNews, liveNews, findReports, readWire,
    loadFastWire, theatreName, onEvent, terminalFlow, countryName=()=>"", isSaved=()=>false, savedCopy=()=>null, changesFor=()=>[], markRead=()=>{}}) {
    const title = document.getElementById("eventBriefTitle");
    const body = document.getElementById("eventBriefBody");
    const scope = document.getElementById("eventBriefScope");
    const back = document.getElementById("eventBriefBack");
    const copyLink = document.getElementById("eventBriefCopy");
    const pageHost = {mode:"page", title, scope, body};
    const SR = window.MenaStoryReader;
    const panelHost = () => ({mode:"panel", title:SR.panel.title(), scope:SR.panel.scope(), body:SR.panel.body()});
    let activeRoute = "", rendered, generation = 0, marketHtml = "", feedIdentity;
    const cache = new Map();
    const getArchive = path => {
      const prior = cache.get(path);
      if (prior && Date.now()-prior.at<3*60e3) return prior.data;
      const data = getJson("data/"+path+"-archive.json",true).then(result=>{
        if(!result && cache.get(path)?.data===data)cache.delete(path);
        return result;
      });
      cache.set(path,{at:Date.now(),data});
      return data;
    };
    const safeUrl = raw => {
      try {
        const url = new URL(raw);
        return url.protocol==="https:" && !url.username && !url.password ? url.href : "";
      } catch { return ""; }
    };
    const time = (value, precision) => {
      const stamp = Date.parse(value);
      if (!Number.isFinite(stamp)) return "";
      return precision==="day" ? dateLabel.format(stamp) : DUBAI.format(stamp) + " Dubai";
    };
    const utcTitle = (value, precision) => {
      const stamp = Date.parse(value);
      return Number.isFinite(stamp) && precision!=="day" ? UTC.format(stamp) + " UTC" : "";
    };
    const timeTag = row => {
      const label = time(row.publishedAt,row.precision);
      const full = utcTitle(row.publishedAt,row.precision);
      return label ? `<time datetime="${esc(row.publishedAt)}"${full?` title="${esc(full)}"`:""}>${esc(label)}</time>` : "";
    };
    const DAY = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", timeZone:"Asia/Dubai"});
    const HM = new Intl.DateTimeFormat("en-GB", {hour:"2-digit", minute:"2-digit", hour12:false, timeZone:"Asia/Dubai"});
    // Compact clock for the timeline: date and Dubai time apart so a column of times stays narrow.
    const clock = (value, precision) => {
      const stamp = Date.parse(value);
      if (!Number.isFinite(stamp)) return null;
      return {day:DAY.format(stamp), date:DAY.format(stamp), hm:precision==="day"?"":HM.format(stamp),
        title:(time(value,precision)+(utcTitle(value,precision)?" · "+utcTitle(value,precision):""))};
    };
    const articleTitle = row => `<span${row.language==="ar"?' lang="ar" dir="rtl"':''}>${esc(row.title)}</span>`;
    const link = (row,label,button=false) => {
      const url = safeUrl(row.url);
      return url ? `<a${button?' class="btn"':""} href="${esc(url)}" target="_blank" rel="noopener">${label}</a>` : label;
    };
    const shownPublisher = value => String(value || "").replace(/\s*\(via Google News\)\s*$/i, "");
    const origin = row => row.origin || (row.kind==="official" ? row.publisher : "");
    const originCount = rows => new Set(rows.map(origin).filter(Boolean)).size;
    function readRoute(hashStr = location.hash) {
      const [view, kind, raw] = hashStr.slice(1).split("?")[0].split("/");
      if (view==="wires" && kind==="story") {
        // #wires/story/<eventId> or #wires/story/<encoded report url>: the reader panel over the News list
        if (raw && /^https%3A/i.test(raw) && raw.length<=6000) {
          try {
            const url = canonicalUrl(decodeURIComponent(raw));
            if (url && wireHref(url)) return {kind:"wire",url,panel:true};
          } catch {}
          return {panel:true};
        }
        if (raw && /^[A-Za-z0-9_-]{1,40}$/.test(raw)) return {kind:"eventId",id:raw,panel:true};
        return {panel:true};
      }
      if (view!=="event") return null;
      if (kind==="situation" && situationHref(raw)) return {kind,id:raw};
      if (!raw && /^[a-f0-9]{10}$/.test(kind || "")) return {kind:"legacy",id:kind};
      if (kind==="wire" && raw?.length<=6000) {
        try {
          const url = canonicalUrl(decodeURIComponent(raw));
          if (url && wireHref(url)) return {kind,url};
        } catch {}
      }
      return {};
    }
    function wireSource(row) {
      return {
        title:row.title, url:row.url, publisher:row.source, publishedAt:row.t,
        summary:row.summary,
        evidenceRole:row.claimRole || row.evidenceRole, evidenceFamily:row.evidenceFamily,
        origin:reportingOrigin(row), kind:window.MenaWireClusters?.directOfficial?.(row)?"official":"report", label:row.label,
        language:/[\u0600-\u06ff]/.test(row.title)?"ar":"en"
      };
    }
    function conflictingReports(rows){
      const conflict=window.MenaWireClusters?.reportConflict;
      return conflict && rows.some((a,i)=>rows.slice(i+1).some(b=>conflict(a.title,b.title)));
    }
    function publishedGroup(urls, items) {
      const matchedUrls = new Set(urls.map(canonicalUrl).filter(Boolean));
      const leads = items.filter(row => row.eventKey && matchedUrls.has(canonicalUrl(row.url)));
      // A generic headline from a stale cluster must not reunite incompatible
      // locations. Keep the requested source alone if it cannot disambiguate.
      const selected = new Set();
      for(const lead of leads){
        const wire=window.MenaWireClusters;
        const members=items.filter(row=>row.eventKey===lead.eventKey);
        const separate=wire?.mixedLeaders?.(members);
        const target=separate && wire.leaderGroup(lead.title);
        if(separate && !target){selected.add(lead);continue}
        const peers=members.filter(row=>(!separate || wire.leaderGroup(row.title)===target) &&
          !wire?.reportConflict(lead.title,row.title));
        if(conflictingReports(peers))selected.add(lead);
        else for(const row of peers)selected.add(row);
      }
      return items.filter(row=>selected.has(row)).flatMap(retainNews);
    }
    function wireModel(group, archive, requestedUrl, events, feed) {
      const lead = group.items.find(row=>canonicalUrl(row.url)===requestedUrl) || group.lead;
      const sources = group.items.map(wireSource);
      const known = primaryRecords(group).map(([label,url])=>({title:label,url,kind:"official"}));
      const official = [...new Map([...known,...sources.filter(row=>row.kind==="official")].map(row=>[row.url,row])).values()];
      const matchEv = list => Array.isArray(list) ? list.find(row => row && (
        (lead.eventKey && (row.key === lead.eventKey || row.aliases?.includes(lead.eventKey))) ||
        (lead.eventId && (row.eventId === lead.eventId || row.key === lead.eventId))
      )) : null;
      const conflict = window.MenaWireClusters?.reportConflict;
      const found = matchEv(events);
      // A feed event about a different place than the lead headline is not this story.
      const mixed = conflict && found && (conflict(lead.title,found.title) ||
        conflictingReports((feed?.items||[]).filter(row=>row.eventKey===lead.eventKey)));
      const evFromFeed = mixed ? null : found;
      const evFromMem = mixed || group.kept ? null : group.ranked || matchEv(window.MenaEvents?.latest?.());
      const baseRow = evFromFeed || evFromMem;
      const mergedRow = baseRow && evFromMem && baseRow !== evFromMem ? {
        ...evFromMem,
        ...baseRow,
        severity: baseRow.severity ?? evFromMem.severity,
        exposure: baseRow.exposure || evFromMem.exposure,
        phase: baseRow.phase || evFromMem.phase,
        evidence: baseRow.evidence?.status ? baseRow.evidence : (evFromMem.evidence?.status ? evFromMem.evidence : (baseRow.evidence || evFromMem.evidence)),
        note: baseRow.note || evFromMem.note,
      } : baseRow;
      const event = mergedRow ? (window.MenaNewsIndex?.decorate?.(mergedRow) || mergedRow) : mergedRow;
      const assessment = archive || group.kept ? null : SR.currentAssessment(feed, evFromFeed, lead, {
        safeUrl, retainNews, directOfficial:window.MenaWireClusters?.directOfficial
      });
      // The note and the evidence label are about the event's headline, not a condemnation or another incident inside the story.
      const note = archive || lead.claimRole || event?.evidence?.contest ? null : SR.supportedNote(event, group.items, safeUrl);
      const updates = archive ? [lead].filter(row=>window.MenaNewsEvidence.update(row))
        : window.MenaNewsEvidence.eventUpdates(group.items, event, lead);
      if (!archive && !updates.length && window.MenaNewsEvidence.update(lead) && !event) updates.push(lead);
      const regionalLinks = !archive && !feed?.curatedOnly && !feed?.coverage?.servedStale
        ? (Array.isArray(event?.regionalLinks) && event.regionalLinks.length ? event.regionalLinks
          : (Array.isArray(feed?.regional?.items) ? feed.regional.items.filter(r => r && (r.theatre === (event?.theatre || lead.theatre))).slice(0, 3) : []))
        : [];
      const saved=window.MenaStorySummary?.cleanStory(group.kept?.summary);
      const safeSaved=saved&&window.MenaWireClusters?.summaryMatches?.(lead.title,saved.text,saved.title||lead.title)!==false ? saved : null;
      const alignedUpdates = updates.filter(row=>window.MenaWireClusters?.summaryMatches(
        lead.title,window.MenaNewsEvidence.update(row).text,row.title)??true);
      return {
        history: archive ? "" : coverageHistory(feed,event),
        event, assessment, updates:alignedUpdates,
        edition:Date.parse(feed?.lastSuccessfulCheck||feed?.checkedAt),
        changeEvent:evFromFeed,
        changeSources:!archive && !group.kept && !mixed && !feed?.coverage?.servedStale && !feed?.curatedOnly && evFromFeed
          ? (feed?.items||[]).filter(row=>row.eventKey===event.key && !row.claimRole && row.eventId===event.eventId)
          : [],
        sourceRevisions:archive ? [] : group.items.filter(row=>row.updateRemovedAt || row.correction?.at),
        ...connections(archive ? null : feed,sources),
        regionalLinks,
        background: archive ? "" : storyBackground(lead,feed),
        sourceDetail: archive ? "" : sourceDetail(lead,feed),
        coverageChanges: !archive && event?.eventId ? (feed?.publisherCoverage?.changes || []).filter(row=>row.eventId===event.eventId) : [],
        title:lead.title, language:/[\u0600-\u06ff]/.test(lead.title)?"ar":"en",
        scope:theatreName(event?.theatre||lead.theatre) || lead.tag || "Regional news", publishedAt:lead.t,
        archived:archive, sources, official, topic:event?.theatre||lead.theatre, leadUrl:lead.url,
        impl:{kind:"wire", theatre:event?.theatre||lead.theatre, title:lead.title,
          text:group.items.map(row=>row.title).join(". ").slice(0,4000),
          countries:[...new Set(group.items.flatMap(row=>Array.isArray(row.countries)?row.countries:[]))]},
        market: /\b(?:wheat|grain prices?|grain exports?|grain imports?)\b/i.test(lead.title) ? "food" :
          isOilStory(lead) || energyScopes.has(lead.theatre) && event?.impact?.markets?.length ? "energy" : "",
        sourceName:lead.source,
        // One AI-drafted line on why the story matters (scripts/story_notes.py), labelled.
        note, significance: note?.why || "",
        summary: group.kept ? safeSaved : window.MenaStorySummary?.forRows(group.items, lead), kept: group.kept,
        analysis:alignedUpdates.length ? `<h2 class="sr-only">Reported updates</h2>${alignedUpdates.map(row=>`<p class="story-summary">${window.MenaNewsEvidence.statusLabel?.(row)?`<strong>${esc(window.MenaNewsEvidence.statusLabel(row))}. </strong>`:""}${esc(window.MenaNewsEvidence.update(row).text)} ${window.MenaNewsEvidence.citations(row).map(ref=>link(ref,esc(shownPublisher(ref.publisher)||"Source"))).join(" ")}</p>`).join("")}`
          : "",
        development:group.development,
        evidence:lead.claimRole ? null : window.MenaStoryCard?.normalizeEvidence?.(event?.evidence, lead.title) ?? event?.evidence, linkStory:event||null,
      };
    }
    function situationModel(event, archived, published, wire) {
      const info = situation.describe(event,archived?null:wire);
      const urls = event.reports.map(row => row.url);
      const sources = [...new Map([
        ...publishedGroup(urls, published).map(wireSource), ...event.reports
      ].map(row => [canonicalUrl(row.url) || row.url, row])).values()];
      const ids = new Set(sources.map(row=>canonicalUrl(row.url)).filter(Boolean));
      const matches = wire?.events?.filter(e=>e.items?.some(url=>ids.has(canonicalUrl(url))))||[];
      const history = !archived && matches.length===1 ? coverageHistory(wire,matches[0]) : "";
      const summary = archived ? null : window.MenaStorySummary?.forRows(sources, null) || null;
      return {...info, summary, archived, history, ...connections(archived ? null : wire,sources), topic:event.scope, market:energyScopes.has(event.scope)?"energy":"",
        publishedAt:event.publishedAt, sources, official:sources.filter(row=>row.kind==="official"),
        revisions:Array.isArray(event.revisions)?event.revisions:[], impl:info.implInput,
        linkStory:window.MenaStoryLinks?.theatreStory(event.scope==="sanctions"?"iran":event.scope,window.MenaTaxonomy,{first:event.publishedAt,tag:event.scope==="sanctions"?"Sanctions":""})};
    }
    function coverageHistory(feed,event) {
      if(!event?.eventId || feed?.curatedOnly)return "";
      const trail=feed?.storyHistory?.[event.eventId];
      if(!Array.isArray(trail?.reports))return "";
      const reports=trail.reports.flatMap(ref=>{
        const row=ref.sourceId?feed.items.find(x=>x.sourceId===ref.sourceId&&x.eventId===event.eventId):ref;
        if(!row?.title||!safeUrl(row.url)||!Number.isFinite(Date.parse(row.t)))return [];
        return [{...wireSource(row),years:ref.years,archived:!ref.sourceId}];
      });
      if(reports.length<2)return "";
      const differing=reports.filter(r=>r.years);
      const note=differing.length===2?`<p class="event-meta"><strong>Reported intervals differ.</strong>
        ${differing.map(r=>link(r,esc(shownPublisher(r.publisher)+" · "+r.years+" years"))).join(" / ")}.
        The reports may use different starting dates.</p>`:"";
      return `<section class="event-block coverage-history">${note}
        <details${note?" open":""}><summary>How coverage evolved · ${reports.length} of ${esc(trail.distinct)} distinct headlines</summary>
          <p class="event-meta">Selected reports from the past seven days, ordered by publication time. Coverage may include syndicated reports.</p>
          <ol class="rel event-list">${reports.map(r=>`<li>${link(r,articleTitle(r))}
            <div class="event-meta">${esc(shownPublisher(r.publisher))} · ${timeTag(r)}${r.archived?" · From the archive":""}</div></li>`).join("")}</ol>
        </details></section>`;
    }
    function coverageCounts(model) {
      const reporting=model.sources.filter(row=>row.kind!=="official");
      return {reporting, count:reporting.length};
    }
    // How the coverage was assessed: the one folded part of the reader. The label, outlets, source types and primary
    // records are visible in the Evidence section; this holds what only a careful reader wants.
    function renderMethod(model) {
      const {reporting}=coverageCounts(model);
      const unknown = model.evidence?.provenance ? 0 : reporting.filter(row=>!origin(row)).length;
      const byOrigin = new Map();
      for (const row of model.sources) {
        const key=origin(row);
        if (key && row.publisher && row.kind!=="official") {
          if (!byOrigin.has(key)) byOrigin.set(key,new Set());
          byOrigin.get(key).add(row.publisher);
        }
      }
      const syndicated = [...byOrigin].filter(([,outlets])=>outlets.size>1);
      // A missing source score is not news to the reader, so only a real score is shown.
      const detail = /Source score unavailable/.test(model.sourceDetail||"") ? "" : (model.sourceDetail||"");
      const inner = `${model.coverageChanges?.length?`<h4>Coverage changes · 7 days</h4><ol class="coverage-shifts">${model.coverageChanges.map(row=>`<li>${esc(time(row.at,"minute"))} · now ${esc((window.menaCoverageWords||String)(row.to))}, was ${esc((window.menaCoverageWords||String)(row.from))}</li>`).join("")}</ol>`:""}
        ${unknown?`<p class="event-meta">${unknown} ${unknown===1?"report has":"reports have"} no identified origin.</p>`:""}
        ${model.revisions?.length>1?`<h4>Notice history</h4><ol class="rel event-list event-revisions">${model.revisions.map(rev=>
          `<li>${esc(rev.change)}<div class="event-meta">${timeTag({publishedAt:rev.at,precision:"minute"})}</div></li>`).join("")}</ol>`:""}
        ${syndicated.length?`<h4>Syndicated reporting</h4><ul class="rel">
          ${syndicated.map(([name,outlets])=>`<li><strong>${esc(name)}</strong> · ${esc([...outlets].join(", "))}</li>`).join("")}
          </ul>`:""}
        ${model.history||""}
        ${detail}`;
      return inner.replace(/\s/g,"") ? `<details class="rd-method story-sourcing"><summary>How we know</summary>${inner}</details>` : "";
    }
    function connections(feed,sources) {
      const incidents = SR.incidentStories(feed,sources,canonicalUrl,row=>wireHref(row.url) && retainNews(row).length);
      const exclude = new Set(incidents.map(({lead})=>lead.eventKey));
      const neighbours = SR.relatedStories(feed,sources,canonicalUrl,exclude).filter(({lead})=>wireHref(lead.url));
      return {incidents,neighbours};
    }
    function renderIncidents(rows) {
      if (!rows?.length) return "";
      const matched = rows.filter(row=>row.kind==="matched").length;
      const counts = [matched && matched+" matched", rows.length>matched && (rows.length-matched)+" possible"].filter(Boolean);
      return `<details class="rd-incidents"><summary>Compare incident coverage <span>${counts.join(" · ")}</span></summary>
        <p class="rd-note">Each story keeps its own evidence. These links add no independent confirmation.</p>
        <ul>${rows.map(({lead,kind,reason,ai})=>{
          const report = wireSource(lead), c = clock(report.publishedAt);
          return `<li data-match="${kind}">
            <strong>${kind==="matched"?"Same incident":"Possibly the same incident"}</strong>${ai?' <span>AI-assisted match</span>':""}
            <a class="rd-incident-title" href="${esc(wireHref(report.url))}">${articleTitle(report)}</a>
            <div class="rd-incident-source">${link(report,"Read "+esc(report.publisher))}
              <time datetime="${esc(report.publishedAt)}" title="${esc(c.title)}">${esc(c.date+" · "+c.hm)} Dubai</time></div>
            <p class="rd-note"><b>Why linked</b> · ${esc(reason)}</p>
          </li>`;
        }).join("")}</ul></details>`;
    }
    function renderRelated(model) {
      const related = findReports(model);
      const adjacent=model.neighbours?.length?`<section class="event-related"><h3>Related developments</h3><ul class="rel event-list">
        ${model.neighbours.map(({lead:row,shared})=>`<li>
          <a href="${esc(wireHref(row.url))}">${esc(row.title)}</a>
          <div class="event-meta">${esc(shownPublisher(row.source))} · ${timeTag(wireSource(row))}${shared.length?" · "+esc(shared.slice(0,2).join(", ")):""}</div></li>`).join("")}</ul></section>`:"";
      return adjacent+(related.length?`<section class="event-related"><h3>Related deep dives</h3><ul class="rel event-list">
        ${related.map(row=>`<li><a href="#reports/${encodeURIComponent(row.id)}">${esc(row.title)}</a></li>`).join("")}</ul></section>`:"");
    }
    function renderConsequences(development) {
      if (!Array.isArray(development?.paths) || !development.paths.length) return "";
      const paths = development.paths.map(path => {
        const url = canonicalUrl(path?.source?.url);
        if (!url || !path.title || !path.watch || !path.consequence) return "";
        const source = {...path.source, url};
        const scenario = window.menaScenarioSnapshot?.()?.[path.scenario];
        const scenarioLink = scenario?.title ? ` · <a href="#scenarios" data-scs="${esc(path.scenario)}">${esc(scenario.title)}</a>` : "";
        return `<li><strong>${esc(path.title)}</strong>
          <p>${esc(path.watch)} ${esc(path.consequence)}</p>
          <div class="event-meta">${link(source, esc(shownPublisher(source.source) || "Source report"))}
          <span> · ${esc(source.title)}</span>${scenarioLink}</div></li>`;
      }).filter(Boolean);
      return paths.length ? `<section class="event-related"><h3>What to watch across theatres</h3>
        <ul class="rel event-list">${paths.join("")}</ul></section>` : "";
    }
    // The So what slot lives inside the "Context and scenario links" details that paint() writes into the article.
    // index.html still ships an empty #eventImplications between header and article; paint() removes it so the id stays unique.
    function implicationsSlot() {
      let slot = document.getElementById("eventImplications");
      if (!slot) {
        slot = document.createElement("div");
        slot.id = "eventImplications";
        (rendered?.host?.body||body).append(slot);
      }
      return slot;
    }
    function resetImplications() {
      const slot = document.getElementById("eventImplications");
      if (!slot) return;
      slot.innerHTML = "";
      slot.hidden = true;
      slot.className = "";
      delete slot._implModel; delete slot._implInput; delete slot.dataset.implFilled;
    }
    function fillImplications(model) {
      const slot = implicationsSlot();
      slot.className = "impl-wrap";
      slot.hidden = !model.impl;
      if (!model.impl) return;
      slot._implModel = model;
      if (!slot.dataset.implFilled) slot.innerHTML = '<p class="mute" role="status">Linking to scenarios, countries and markets…</p>';
      ensureImplications();
      if (window.MenaImplications) window.MenaImplications.fill(slot, model.impl, {fold:true});
    }
    // De-duplicate once So what has rendered: scenario indicators appear only if So what found none,
    // and market numbers appear only if So what did not already list them (the chart links always stay).
    function applyContext() {
      if (!rendered || rendered.hash!==activeRoute) return;
      const slot = document.getElementById("eventImplications");
      const fallback = document.getElementById("eventScenarioFallback");
      const market = document.getElementById("eventMarket");
      const filled = slot?.dataset.implFilled;
      // The generic indicator list stands in only when the scenario data could not be read, not when it was read and nothing matched.
      if (fallback) fallback.hidden = Boolean(rendered.model.impl && filled !== "unavailable");
      if (market && marketHtml) {
        const box = document.createElement("div");
        box.innerHTML = marketHtml;
        if (slot?.querySelector('[data-impl="markets"]')) box.querySelectorAll(".price-context-list").forEach(el => el.remove());
        // Chart buttons alone are not a finding: the Markets pill above already opens the chart.
        if (!box.querySelector("table,p")) box.replaceChildren();
        if (box.querySelector("table,p")) market.innerHTML = `<h3>Market context</h3>`;
        else market.replaceChildren();
        market.append(...box.childNodes);
        market.classList.add("event-market-ready");
      }
      showAffects();
    }
    // The scenario join and prices arrive after the story. Until one has something to say, the section is not there.
    function showAffects() {
      const section=document.querySelector(".rd-why");
      if (!section) return;
      const slot=document.getElementById("eventImplications"), fallback=document.getElementById("eventScenarioFallback");
      section.hidden=![section.querySelector(".rd-impact, :scope > .event-related"), !slot?.hidden && slot?.querySelector(".impl, [role=status]"),
        fallback && !fallback.hidden && fallback.textContent.trim(), document.getElementById("eventMarket")?.childElementCount].some(Boolean);
      const jump=section.parentElement.querySelector('[data-rd-jump="rdWhyH"]');
      if (jump) jump.hidden=section.hidden;
    }
    function changeSinceRead(model) {
      if (!model.changeSources?.length) return "";
      const labels = new Map([
        ["correction","Correction or clarification"], ["withdrawal","Reviewed update removed"],
        ["review","Reviewed assessment changed"], ["number-change","Revised figure"],
        ["official","First official record"], ["confirmation","Independent corroboration"],
        ["development","Reported development"], ["dispute","Competing account reported"]
      ]);
      const reports = new Map();
      for (const change of changesFor(model.changeEvent).slice().reverse()) {
        const row = change.kind==="dispute" ? model.assessment?.challenge :
          model.changeSources.find(r=>r.sourceId===change.sourceId);
        if (!row || !safeUrl(row.url) || !labels.has(change.kind)) continue;
        if (!reports.has(row)) reports.set(row, {at:change.at, reasons:[]});
        const label=labels.get(change.kind);
        reports.get(row).reasons.push(change.delta ? label+" · "+change.delta : label);
      }
      if (!reports.size) return "";
      const lines=[...reports].map(([row,{at,reasons}])=>{
        const report=link(row,esc(shownPublisher(row.source)||"Source"));
        return `<li><strong>${esc(reasons.join(" · "))}</strong>
          <span dir="auto">${esc(row.title)}</span>
          <div class="rd-note">${report} · Detected ${esc(time(at,"minute"))}</div></li>`;
      });
      return `<section class="rd-changes" aria-label="Since you read this story">
        <h3>Since you read this story</h3><ul>${lines.slice(0,3).join("")}</ul>
        ${lines.length>3?`<details><summary>Show ${lines.length-3} more</summary><ul>${lines.slice(3).join("")}</ul></details>`:""}</section>`;
    }
    /* Feed text arrives as HTML with entities and repeated sentences. Reduce it to plain, deduped prose that is not just the headline. */
    const DANGLING_END = /\b(?:of|to|in|on|at|for|with|from|by|as|into|over|under|about|between|after|before|during|through|against|the|a|an|and|or|but|that|which|who|whose|its|their|our|his|her)$/i;
    function cleanSummary(raw, title) {
      const box=document.createElement("textarea");
      let text=String(raw ?? "").replace(/<(script|style)[\s\S]*?<\/\1>/gi," ").replace(/<[^>]*>/g," ");
      box.innerHTML=text; text=box.value.replace(/\s+/g," ").trim();
      text=window.MenaStorySummary?.publisherText(text) ?? text;
      const seen=new Set(), parts=[];
      for (const sentence of text.split(/(?<=[.!?])\s+(?=[A-Z0-9"'\u201c])/)) {
        const key=sentence.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,"");
        if (key && !seen.has(key)) { seen.add(key); parts.push(sentence); }
      }
      text=parts.join(" ");
      if (window.MenaWireClusters?.summaryMatches(title,text)===false) return "";
      const norm=v=>String(v||"").toLowerCase().replace(/[^\p{L}\p{N}]+/gu," ").trim();
      const head=norm(title), body=norm(text);
      if (text.length<40 || !body || head && (body===head || body.startsWith(head) && body.length-head.length<30)) return "";
      if (text.length>360) {
        const cut=text.slice(0,360), end=Math.max(cut.lastIndexOf(". "),cut.lastIndexOf("? "),cut.lastIndexOf("! "));
        text=end>160 ? cut.slice(0,end+1) : cut.replace(/\s+\S*$/,"")+"\u2026";
      }
      if (!/[.!?]["”’')]*$|…$/.test(text)) {
        let trimmed = text.replace(/[,;:–—-]+$/, "").trim();
        while (trimmed.includes(" ") && DANGLING_END.test(trimmed)) trimmed = trimmed.replace(/\s+\S+$/, "").replace(/[,;:–—-]+$/, "").trim();
        if (trimmed.length < 40) return "";
        text = trimmed + "\u2026";
      }
      return text;
    }
    function summaryBlock(model, lead) {
      const story=model.summary;
      if (story) {
        const publisher=shownPublisher(story.publisher) || "the publisher";
        const wire=model.sources.find(r=>r.url===story.url)?.origin;
        const credit=window.MenaStoryCard.publisherCredit(publisher,wire);
        // The line under the headline already names this publisher and time.
        const own=story.url===lead?.url && credit===publisher && publisher===shownPublisher(lead?.publisher);
        const source=safeUrl(story.url) ? link({url:story.url},esc(credit)) : esc(credit);
        return `<div class="story-summary-block" data-summary-kind="${esc(story.kind||"publisher")}">
          <p class="story-summary">${esc(tidyText(story.text.replace(/([a-z]{2}[.!?])([A-Z][a-z])/g,"$1 $2")))}</p>
          ${own&&!story.note?"":`<p class="story-attribution">Summary by ${source}${story.t&&!own?" · "+timeTag({publishedAt:story.t}):""}${story.note?` (${esc(story.note)})`:""}</p>`}</div>`;
      }
      if (model.analysis) return "";
      const text=cleanSummary(lead?.summary,lead?.title||model.title);
      if (!text) return "";
      return `<div class="story-summary-block" data-summary-kind="feed"><p class="story-summary">${esc(tidyText(text))}</p></div>`;
    }
    window.MenaBriefings.summaryBlock = summaryBlock;
    async function paint(model, hash, revision, host=pageHost) {
      if (revision!==generation || hash!==activeRoute) return;
      rendered={model,hash,host};
      marketHtml="";
      const panel=host.mode==="panel";
      host.title.textContent=model.title;
      host.title.dir=model.language==="ar"?"rtl":"auto";
      host.title.lang=model.language || "en";
      host.scope.textContent=model.scope;
      const pilot=hash.startsWith("#event/situation/");
      if (!panel) {
        const origin=terminalFlow.coverageReturn();
        back.href=origin?.hash || (pilot ? "#situation/"+model.topic+"/7d" : "#wires");
        back.textContent="Back to "+(origin?.label || (pilot ? "Situation" : "News"));
        copyLink.hidden=true;
      }
      onEvent({href:hash,title:model.title,language:model.language,scope:model.scope,topic:model.topic});
      const lead=model.sources.find(row=>row.url===model.leadUrl)||model.official[0]||model.sources[0];
      const openUrl=!model.kept?.localKey && lead && safeUrl(lead.url);
      const changes=changeSinceRead(model);
      const corrections=model.sourceRevisions || model.updates?.filter(row=>row.correction?.at)||[];
      const guide = window.MenaTheatreGuides?.guideHref(model.topic,"origins");
      const {count}=coverageCounts(model);
      const publisher=shownPublisher(lead?.publisher || model.sourceName);
      const storyLinks=model.linkStory && window.MenaStoryLinks?.for ? window.MenaStoryLinks.for(model.linkStory) : null;
      const mapHref=storyLinks?.map && /^#[\w\-./?=&%:,~]*$/.test(storyLinks.map) ? storyLinks.map : "";
      const askText=(model.summary?.text || (model.updates?.[0] && window.MenaNewsEvidence.update(model.updates[0])?.text) || model.title).slice(0,600);
      const stale = document.getElementById("eventImplications");
      if (stale && !host.body.contains(stale)) stale.remove();
      const consequences=renderConsequences(model.development);
      const area = window.MenaTaxonomy?.areaOf(model.topic) || ({egypt:"North Africa"})[model.topic] || "";
      const contextLink = area ? "#signals/area="+encodeURIComponent(area) : "#signals";
      const hl=panel?"h3":"h2";
      const h={esc,time,timeTag,clock,link,shownPublisher,safeUrl,hl,evidenceText:window.MenaEvidenceText,evidenceTip:window.MenaEvidenceTip};
      const names={theatre:model.scope,market:id=>window.MenaStoryLinks?.instrumentLabel(id)||String(id).toUpperCase(),set:id=>window.MenaTaxonomy?.short?.(id,id)||id,country:id=>countryName(id)};
      const sev=Number(model.event?.severity)||0;
      const correction = "https://github.com/HarveyUAE/MENA-Monitor-Terminal/issues/new?" + new URLSearchParams({
        title:"News correction request",
        body:[model.title, openUrl || "", lead?.publishedAt || "", "What should change and why?", "Supporting source:"].join("\n")
      });
      // The status row carries the evidence label. Only what it cannot say gets a line of its own.
      const evidenceLine=model.evidence?.ukmto && !model.assessment && model.evidence.status!=="confirmed" ? "UKMTO takes its reports from the ships themselves" : "";
      const last=model.event?.last||model.sources.map(row=>row.publishedAt).filter(Boolean).sort().pop();
      const saveRow=model.kept?.localKey ? savedCopy(model.kept.localKey)?.lead : lead&&(liveNews().find(row=>canonicalUrl(row.url)===canonicalUrl(lead.url)) || model.kept && savedCopy(lead.url)?.lead);
      const saved=saveRow&&isSaved(saveRow);
      const saveButton=saveRow?`<button class="btn" type="button" data-save="-1" data-wire-url="${esc(model.kept?.localKey||saveRow.url)}" aria-pressed="${Boolean(saved)}">${saved?"Saved":"Save"}</button>`:"";
      const draft=model.note?.kind==="ai" && model.note.refs?.length ? model.note : null;
      // What the AI line rests on, and every wording edit to a source, belong to the record at the foot. A withdrawn update stays with the news.
      const inputs=draft?`<h4>Why it matters: drafted by AI</h4>
        <p class="rd-note">Generated ${timeTag({publishedAt:draft.at})} from these headlines and available excerpts. Check the original reporting.</p>
        <ul class="rd-records">${draft.refs.map(ref=>`<li>${link(ref,esc(ref.title))}<div class="event-meta">${esc(shownPublisher(ref.source))} · ${timeTag({publishedAt:ref.t})}</div></li>`).join("")}</ul>`:"";
      const withdrawn=corrections.filter(row=>row.updateRemovedAt), edited=corrections.filter(row=>!row.updateRemovedAt);
      const edits=edited.length?`<h4>Changes to these reports</h4><ul class="rel">${edited.map(row=>`<li>${link(row,esc(shownPublisher(row.source)||"Source"))} · text changed ${esc(time(row.correction.at,"minute"))}</li>`).join("")}</ul>`:"";
      const why=SR.addsOnly(model.significance,[model.title,publisher,"says said reports",model.summary?.text||cleanSummary(lead?.summary,lead?.title||model.title)].join(" "));
      const significance=model.significance?`<div class="rd-why-callout"><strong>Why it matters${model.note?' <span class="rd-sub">AI-drafted</span>':""}</strong> ${esc(why)}</div>`:"";
      const relative=value=>{const t=Date.parse(value);if(!Number.isFinite(t))return "";const m=(Date.now()-t)/6e4;
        return m>=0&&m<60?Math.max(1,Math.floor(m))+"m ago":m>=0&&m<1440?Math.round(m/60)+"h ago":DAY.format(t)};
      // Date the article alongside its publisher. The most recent report can be many hours newer.
      const stamped=lead?.publishedAt || model.publishedAt;
      const latest=last && Date.parse(last)>Date.parse(stamped) && lead?.precision!=="day";
      const kind=model.sources.length===1 && lead ? SR.sourceKind(lead) : "";
      const meta=[publisher?`<span class="rd-src">${esc(publisher)}</span>`:"",kind?`<span>${esc(kind)}</span>`:"",
        stamped?`<time datetime="${esc(stamped)}" title="${esc(time(stamped,lead?.precision))}">${esc(lead?.precision==="day"?time(stamped,"day"):relative(stamped))}</time>`:(model.clocks||""),
        latest?`<span>Updated <time datetime="${esc(last)}" title="${esc(time(last,"minute"))}">${esc(relative(last))}</time></span>`:"",
        model.kept?.localKey?"Publisher link may now show a different story":openUrl?"":'<span class="event-nolink">No source link</span>',model.kept?'<span>Saved copy, no longer updated</span>':model.archived?"<span>Archived</span>":""].filter(Boolean).join("");
      const related=renderRelated(model), relatedBody=related?`<div id="eventRelated">${related}</div>`:"";
      const explore=SR.exploreHtml(model,h,names,`<p class="rd-links">${theatreName(model.topic)?`<a href="#theatres/${esc(model.topic)}/news">News timeline</a>`:""}${guide?`<a href="${esc(guide)}">Theatre guide</a>`:""}<a href="${contextLink}">Open sources${area?" · "+esc(area):""}</a></p>${model.background||""}`);
      // A short story fits on a screen or two and needs no table of contents.
      const sections=model.sources.length>3 ? [["rdBrief","Brief"],["rdTlH",`Reports (${model.sources.length})`],["rdWhyH","Affects"],...(relatedBody?[["rdRelH","Related"]]:[])] : [];
      const jumps=sections.map(([id,text])=>`<button type="button" data-rd-jump="${id}"${panel&&id==="rdBrief"?' aria-current="location"':""}>${text}</button>`).join("");
      host.body.innerHTML=`<article class="rd story-view${panel?"":" card event-paper"}" data-reader="${panel?"panel":"page"}">
        ${jumps?`<nav class="rd-jumps" aria-label="Story sections">${jumps}</nav>`:""}
        <div id="rdBrief" class="event-clocks story-meta story-byline rd-byline">${meta}</div>
        ${SR.scorecardHtml ? SR.scorecardHtml(model,h) : ""}
        ${SR.assessmentHtml(model.assessment,h)}
        <section class="rd-sec rd-what story-lead event-lead" aria-label="Summary">
          ${model.assessment?.amendment||model.analysis&&model.summary?.url!==lead?.url?"":summaryBlock(model, lead)}
          ${model.analysis||""}
          ${model.updates?.length?`<p class="story-attribution">Reviewed update with its supporting sources. Each link opens the report it rests on.</p>`:""}
          ${model.analysis&&model.summary&&model.summary.url!==lead?.url?`<details class="related-summary"><summary>Also reported by ${esc(shownPublisher(model.summary.publisher))}</summary>${summaryBlock(model,lead)}</details>`:""}
          ${evidenceLine?`<p class="report-basis" data-status="${esc(model.evidence?.status||"")}">${esc(evidenceLine)}</p>`:""}
          ${changes}
          ${withdrawn.map(row=>`<p class="event-meta">Previous update no longer shown ${esc(time(row.updateRemovedAt,"minute"))}. ${link(row,esc(shownPublisher(row.source)||"Source"))}</p>`).join("")}
        </section>
        ${significance}
        ${SR.timelineHtml(model,h)}
        ${renderIncidents(model.incidents)}
        <section class="rd-sec rd-why" aria-labelledby="rdWhyH"><div class="rd-sec-head"><${hl} id="rdWhyH">What it affects</${hl}></div>
          ${SR.impactHtml(model,h,names)}
          ${consequences}
          <div id="eventImplications" data-mount="implications"></div>
          <div id="eventScenarioFallback" class="event-scn" hidden>${model.context || ""}</div>
          <div id="eventMarket" class="event-market"></div>
        </section>
        ${relatedBody?`<section class="rd-sec rd-related" aria-labelledby="rdRelH"><div class="rd-sec-head"><${hl} id="rdRelH">Related</${hl}></div>${relatedBody}</section>`:""}
        ${SR.regionalHtml?SR.regionalHtml(model,h):""}
        ${explore}
        ${window.MenaStoryReader.evidenceHtml({...model,methodHtml:inputs+edits+renderMethod(model)},h)}
        <div class="rd-actions" role="group" aria-label="Story actions">
          ${openUrl?`<a class="btn pri" href="${esc(openUrl)}" target="_blank" rel="noopener">Read full article</a>`:""}
          ${saveButton||'<span id="eventSaveMount" class="event-save-mount"></span>'}
          ${mapHref?`<a class="btn" href="${esc(mapHref)}" aria-label="Show story on map">Map</a>`:""}
          <button class="btn" type="button" data-askabout="${esc(model.title)}" data-asksum="${esc(askText)}">Ask AI</button>
          <details class="event-more"><summary aria-label="More actions">More</summary><div class="event-more-menu">${saveButton?'<span id="eventSaveMount" class="event-save-mount"></span>':""}<span id="eventFollowMount" class="event-follow-mount"></span><button class="btn" type="button" id="copyBriefLink">Copy link</button><button class="btn" type="button" id="copyBriefEvidence">Copy evidence note</button><a class="btn" href="${esc(correction)}" target="_blank" rel="noopener noreferrer">Report an error (GitHub, public)</a></div></details>
        </div>
      </article>`;
      if (panel) {
        host.body.scrollTop=0;
        const panelEl=SR.panel.node();
        const {cards,at}=storySequence(hash);
        panelEl.querySelector(".rd-position").textContent=at>=0 && cards.length>1 ? (at+1)+" / "+cards.length : "";
        for(const step of panelEl.querySelectorAll("[data-rd-step]")) {
          step.hidden=at<0 || cards.length<2;
          step.disabled=!cards[at+Number(step.dataset.rdStep)];
        }
        if (!panelEl.contains(document.activeElement)) host.title.focus({preventScroll:true});
      }
      const readRow=model.changeSources?.find(row=>row.url===lead?.url)||saveRow;
      if (readRow && !model.kept && !model.archived && (!model.changeEvent || model.changeSources?.length)) {
        markRead(readRow,model.changeSources?.length ? model.edition : 0);
      }
      document.dispatchEvent(new Event("mena:event-actions"));
      fillImplications(model);
      showAffects();
      if (model.market && model.publishedAt) {
        const market = await commodities.eventContext(model.publishedAt.slice(0,10),hash,model.market);
        if (revision===generation && (inlinePanelMode || hash===location.hash)) {
          marketHtml = market;
          applyContext();
        }
      } else if (model.market) document.getElementById("eventMarket")?.replaceChildren();
    }
    const allowedArchive = (archive, curatedOnly, policy) => archive?.version===1 &&
      (!curatedOnly || Boolean(policy) && archive.curatedOnly && archive.moderationRevision===policy);
    async function getWire(groupUrl, curatedOnly, published, events, policy) {
      const ranked = publishedGroup([groupUrl], published);
      const lead = ranked.find(row=>canonicalUrl(row.url)===groupUrl);
      if (lead) return {group:{items:ranked,lead,development:events?.find(row=>row.key===lead.eventKey &&
        !window.MenaWireClusters?.reportConflict(lead.title,row.title))?.development}};
      const group = curatedOnly ? null : wireGroup(groupUrl);
      if (group) return {group};
      const current = [...(curatedOnly ? [] : liveNews()),...published];
      const find = rows=>rows.find(row=>canonicalUrl(row.url)===groupUrl);
      let reference = find(current), archived = false;
      const copy = !reference && !curatedOnly && savedCopy(groupUrl);
      if (copy) return {group:copy, archived:true};
      if (!reference) {
        const archive=await getArchive("wire");
        const available=allowedArchive(archive,curatedOnly,policy) && Array.isArray(archive.items) ? archive.items : [];
        reference=find(available);
        if (reference) {
          const currentVersions = new Map(published.map(row=>[canonicalUrl(row.url),row.sourceVersion]));
          const archivedGroup = publishedGroup([groupUrl], available).map(row=>
            currentVersions.has(canonicalUrl(row.url)) && currentVersions.get(canonicalUrl(row.url)) !== row.sourceVersion
              ? {...row,approvedUpdate:null} : row);
          if (archivedGroup.length) return {group:{items:archivedGroup,lead:reference},archived:true};
          current.unshift(...available);
          archived=true;
        } else if (!curatedOnly) {
          current.push(...await loadFastWire());
          reference=find(current);
        }
      }
      if (!reference) return {};
      const referenceTime = Date.parse(reference.t);
      const rows = new Map();
      for (const item of current) {
        const key=canonicalUrl(item.url);
        if (key && Math.abs(Date.parse(item.t)-referenceTime)<72*3600e3) {
          const [accepted]=retainNews(item);
          if (accepted) rows.set(key,accepted);
        }
      }
      if (!rows.has(groupUrl)) return {};
      const candidate = clusterNews([...rows.values()].sort((a,b)=>Date.parse(b.t)-Date.parse(a.t)))
        .find(event=>event.items.some(row=>canonicalUrl(row.url)===groupUrl));
      return {group:candidate, archived};
    }
    function archivedPilot(archive, curatedOnly, policy) {
      return allowedArchive(archive,curatedOnly,policy) && Array.isArray(archive.events) ? archive.events.flatMap(window.MenaEnglish.event) : [];
    }
    let inlinePanelMode = false;
    function closePanel() {
      trail.length=0;
      /* Close and hand focus back now, not after the history change settles: the opener must hold focus as soon as Esc is pressed. */
      if (SR.panel.isOpen()) { SR.panel.hide(); SR.panel.returnFocus(document.querySelector(inlinePanelMode ? '[data-view="overview"] h1' : '[data-view="wires"] h1')); }
      if (inlinePanelMode) {
        inlinePanelMode = false;
        activeRoute = "";
        onEvent(null);
        rendered = null;
        return;
      }
      if (terminalFlow.storyReturn?.()) { history.back(); return; }
      const query = location.hash.split("?")[1];
      location.replace("#wires" + (query ? "?" + query : ""));
    }
    // Follow the visible order of each desk. Duplicate mentions on Today count once.
    function storySequence(hash) {
      const cards=[...document.querySelectorAll(inlinePanelMode
        ? '[data-view="overview"] a:is([href^="#event/"],[href^="#wires/story/"])'
        : '#feed a.sc-title[href^="#wires/story/"]')];
      const seen=new Set();
      const visible=cards.filter(link=>{
        const href=link.getAttribute("href").split("?")[0];
        if (!link.getClientRects().length || seen.has(href)) return false;
        seen.add(href);
        return true;
      });
      return {cards:visible,at:visible.findIndex(link=>link.getAttribute("href").split("?")[0]===hash.split("?")[0])};
    }
    function stepStory(direction) {
      const {cards,at}=storySequence(activeRoute);
      const target=at>=0 && cards[at+direction];
      if (!target) return;
      target.scrollIntoView({block:"nearest"});
      // The list is inert on phones, so a programmatic click can't stand in for navigation.
      if (inlinePanelMode) openPanelImpl(target.getAttribute("href"),target);
      else {
        trail.length=0;
        SR.panel.setOpener(target);
        terminalFlow.replaceCurrent(target.getAttribute("href"));
        enter();
      }
    }
    // Related links stay inside the reader. Close always returns to the original desk.
    const trail=[];
    function visitStory(href) {
      if (inlinePanelMode) enter({overrideHref:href,force:true});
      else {
        terminalFlow.replaceCurrent(href);
        enter({force:true});
      }
    }
    function resolveEventUrl(id, feed, published) {
      const idxDoc = window.MenaNewsIndex?.peek?.();
      const memEvents = Array.isArray(window.MenaEvents?.latest?.()) ? window.MenaEvents.latest() : [];
      const allEvents = [...(Array.isArray(feed?.events) ? feed.events : []), ...(Array.isArray(idxDoc?.events) ? idxDoc.events : []), ...memEvents];
      const event = allEvents.find(row => row && (row.key === id || row.eventId === id || row.aliases?.includes(id)));
      let url = event?.timeline?.find(row => row.title === event.title)?.url
        || event?.timeline?.[0]?.url
        || event?.items?.[0];
      if (!url && event && idxDoc?.items) {
        const entry = (event.timeline || []).find(e => Number.isInteger(e.i) && idxDoc.items[e.i]?.url);
        if (entry) url = idxDoc.items[entry.i].url;
        else url = idxDoc.items.find(row => row && row.eventKey === event.key && row.url)?.url;
      }
      if (!url) {
        const live = Array.isArray(liveNews()) ? liveNews() : [];
        const pool = [...published, ...live, ...(idxDoc?.items || [])];
        url = pool.find(row => row && (row.eventKey === id || row.eventId === id) && wireHref(row.url) && retainNews(row).length)?.url
          || pool.find(row => row && (row.eventKey === id || row.eventId === id) && wireHref(row.url))?.url;
      }
      return url && canonicalUrl(url) ? canonicalUrl(url) : "";
    }
    async function enter({force=false, overrideHref="", originEl=null}={}) {
      const hash=overrideHref||location.hash;
      const route=readRoute(hash);
      if (overrideHref && route) { route.panel = true; inlinePanelMode = true; }
      else if (!overrideHref && route) { inlinePanelMode = false; }
      if (!route || hash===activeRoute && !force) {
        if (!route) {
          trail.length=0;
          inlinePanelMode=false;
          generation++;
          activeRoute="";
          onEvent(null);
          rendered=null;
          if (SR.panel.isOpen()) { SR.panel.hide(); SR.panel.returnFocus(document.querySelector('[data-view="wires"] h1')); }
        }
        return;
      }
      const panel=Boolean(route.panel);
      const stillCurrent=()=>revision===generation && (inlinePanelMode || hash===location.hash);
      activeRoute=hash;
      const revision=++generation;
      rendered=null;
      resetImplications();
      let host=pageHost;
      if (panel) {
        // Only one reader holds the ids (#eventImplications, #eventMarket): clear the page host before the panel fills.
        body.replaceChildren();
        host=panelHost();
        const first=!SR.panel.isOpen();
        SR.panel.show({origin:originEl,close:closePanel});
        const previous=SR.panel.node().querySelector("[data-rd-back]");
        previous.hidden=!trail.length;
        previous.title=trail.at(-1)?.title || "";
        host.title.textContent="Loading story";
        host.scope.textContent="";
        host.body.innerHTML='<p class="empty" role="status">Loading coverage…</p>';
        if (first) host.title.focus({preventScroll:true});
      } else {
        trail.length=0;
        if (SR.panel.isOpen()) SR.panel.hide();
        title.textContent="Full coverage";
        title.dir="auto";
        title.lang="en";
        scope.textContent="";
        copyLink.hidden=true;
        const origin=terminalFlow.coverageReturn();
        back.href=origin?.hash || (route.kind==="situation" ? "#situation" : "#wires");
        back.textContent="Back to "+(origin?.label || (route.kind==="situation" ? "Situation" : "News"));
        body.innerHTML='<p class="empty" role="status">Loading coverage…</p>';
      }
      onEvent(null);
      if (route.kind) {
        const situationReady=situation.load();
        const [curatedOnly, feed] = await Promise.all([preferPublishedNews().catch(()=>false), readWire().catch(()=>null),
          window.MenaStorySummary?.load().catch(()=>null), window.MenaNewsIndex?.load?.().catch(()=>null)]);
        const published = Array.isArray(feed?.items) ? feed.items : [];
        if (route.kind==="legacy") {
          const event=feed?.events?.find(row=>row.key===route.id||row.eventId===route.id||row.aliases?.includes(route.id));
          const archived=event?null:await getArchive("wire");
          if(!stillCurrent())return;
          const reports=allowedArchive(archived,curatedOnly,feed?.moderationRevision)?archived.items:[];
          const url=event?.timeline?.find(row=>row.title===event.title)?.url||event?.timeline?.[0]?.url||
            reports?.find(row=>row.eventId===route.id||row.eventKey===route.id)?.url || resolveEventUrl(route.id, feed, published);
          if(url&&wireHref(url))return terminalFlow.replaceCoverage(wireHref(url));
        }
        if (route.kind==="eventId") {
          if (!curatedOnly && route.id.startsWith("copy-")) {
            const copy = savedCopy(route.id);
            if (copy?.kept?.localKey === route.id)
              return paint(wireModel(copy,true,canonicalUrl(copy.lead.url),[],null),hash,revision,host);
          }
          const url = resolveEventUrl(route.id, feed, published) || canonicalUrl(savedCopy(route.id)?.lead.url || "");
          if (url) { route.kind="wire"; route.url=url; }
          else route.kind="";
        }
        const eventsPool = Array.isArray(feed?.events) && feed.events.length ? feed.events
          : (Array.isArray(window.MenaEvents?.latest?.()) && window.MenaEvents.latest().length ? window.MenaEvents.latest()
            : (Array.isArray(window.MenaNewsIndex?.peek?.()?.events) ? window.MenaNewsIndex.peek().events : []));
        const [wire]=await Promise.all([route.kind==="wire"?getWire(route.url,curatedOnly,published,eventsPool,feed?.moderationRevision):null,situationReady]);
        if (!stillCurrent()) return;
        if (route.kind==="situation") {
          const event=situation.byId(route.id,curatedOnly);
          if (event) return paint(situationModel(event,false,published,feed),hash,revision,host);
          const archive=archivedPilot(await getArchive("situation"),curatedOnly,feed?.moderationRevision);
          const match=archive.find(item=>item.id===route.id);
          if (match) return paint(situationModel(match,true,published),hash,revision,host);
        } else if (wire) {
          const {group, archived}=wire;
          if (!stillCurrent()) return;
          const urls=group?.items.map(row=>row.url) || [route.url];
          if (!panel) {
            const match=situation.byUrls(urls,curatedOnly);
            if (match) return terminalFlow.replaceCoverage(situationHref(match.id));
            if (archived) {
              const archive=archivedPilot(await getArchive("situation"),curatedOnly,feed?.moderationRevision);
              if (!stillCurrent()) return;
              const keys=new Set(urls.map(canonicalUrl));
              const older=archive.find(event=>event.reports.some(row=>keys.has(canonicalUrl(row.url))));
              if (older) return terminalFlow.replaceCoverage(situationHref(older.id));
            }
          }
          if (group) return paint(wireModel(group,archived,route.url,eventsPool,feed),hash,revision,host);
        }
      }
      if (stillCurrent()) {
        host.title.textContent="Story not found";
        host.body.innerHTML='<p class="empty" role="status">This story could not be found in the available coverage. <button type="button" class="btn sm" id="eventBriefRetry">Retry</button></p>';
      }
    }
    back.addEventListener("click",event=>{
      if(!terminalFlow.coverageReturn() || event.button!==0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey)return;
      event.preventDefault();
      history.back();
    });
    copyLink.addEventListener("click",()=>copyText(location.href));
    const readerClick=event=>{
      if (event.target.closest("[data-rd-back]") && trail.length) {
        visitStory(trail.pop().hash);
        return;
      }
      const related=event.target.closest('#storyReader :is(.rd-next,#eventRelated,.rd-incidents) a[href^="#event/wire/"]');
      if (related && !event.defaultPrevented && !event.button && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey
          && (inlinePanelMode || !related.closest(".rd-incidents"))) {
        event.preventDefault();
        const href=related.getAttribute("href");
        const filters=location.hash.includes("?") ? location.hash.slice(location.hash.indexOf("?")) : "";
        trail.push({hash:activeRoute,title:SR.panel.title().textContent});
        if (trail.length>30) trail.shift();
        visitStory(inlinePanelMode ? href : href.replace("#event/wire/","#wires/story/")+filters);
        return;
      }
      const menu=event.currentTarget.querySelector(".event-more[open]");
      if (menu && !menu.contains(event.target)) menu.open=false;
      const jump=event.target.closest("[data-rd-jump]");
      if (jump) {
        const target=document.getElementById(jump.dataset.rdJump);
        if (!target || !jump.closest(".rd")?.contains(target)) return;
        const details=target.closest(".rd-more-detail, .rd-evidence");
        if (details) details.open=true;
        if (target.id==="rdTlH") target.closest(".rd-coverage")?.querySelector('[data-rd-tl="all"]')?.click();
        target.tabIndex=-1;
        target.focus({preventScroll:true});
        target.scrollIntoView({block:"start"});
        return;
      }
      if (event.target.closest("#eventBriefRetry")) {
        cache.clear();
        enter({force:true, overrideHref:inlinePanelMode ? activeRoute : ""});
      }
      if (event.target.closest("#copyBriefLink")) copyText(new URL(activeRoute, location.href).href);
      if (event.target.closest("#copyBriefEvidence") && rendered) {
        const {model,hash}=rendered;
        const rows=[...model.official,...model.sources];
        const unique=[...new Map(rows.filter(row=>safeUrl(row.url)).map(row=>[row.url,row])).values()];
        copyText([model.title,new URL(hash,location.href).href,
          ...unique.map(row=>[row.publisher,time(row.publishedAt,row.precision),row.title,row.url].filter(Boolean).join(" · "))].join("\n"));
      }
    };
    body.addEventListener("click",readerClick);
    SR.panel.ensure()?.addEventListener("click",readerClick);
    SR.panel.node()?.addEventListener("click",event=>{
      const step=event.target.closest("[data-rd-step]");
      if (step) stepStory(Number(step.dataset.rdStep));
    });
    // On the News list the panel stays open beside it: choosing another story swaps the panel in place (one history entry).
    document.addEventListener("click",event=>{
      const link=event.target.closest?.('a[href^="#wires/story/"]');
      if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (!SR.panel.isOpen() || inlinePanelMode || link.closest("#storyReader")) return;
      trail.length=0;
      event.preventDefault();
      SR.panel.setOpener(link);
      terminalFlow.replaceCurrent(link.getAttribute("href"));
      enter();
    },true);
    document.addEventListener("keydown",event=>{
      if (!SR.panel.isOpen() || event.defaultPrevented) return;
      if (event.key==="Escape" && !document.querySelector("dialog[open]") && !event.target.closest?.("input,select,textarea")) { event.preventDefault(); closePanel(); }
      else if ((event.key==="["||event.key==="]") && !event.target.closest?.("input,select,textarea") && !event.ctrlKey && !event.metaKey && !event.altKey) { event.preventDefault(); stepStory(event.key==="]"?1:-1); }
    });
    document.addEventListener("mena:reports",()=>{
      const related=document.getElementById("eventRelated");
      if (rendered?.hash===activeRoute && related) related.innerHTML=renderRelated(rendered.model);
    });
    document.addEventListener("mena:implications-filled",event=>{
      if (event.detail?.el?.id==="eventImplications") applyContext();
    });
    // The page announces its view once more when it finishes starting up. A story already opened over Today, at an
    // address that has not changed, stays open.
    let viewHash=location.hash;
    document.addEventListener("mena:view",()=>{
      const same=viewHash===location.hash;
      viewHash=location.hash;
      if (same && inlinePanelMode && SR.panel.isOpen()) return;
      enter();
    });
    document.addEventListener("mena:feed-updated",event=>{
      const next = event.detail?.items;
      if (next && feedIdentity!==next) {
        const was=feedIdentity;
        feedIdentity=next;
        if (was && rendered?.hash===location.hash) {
          cache.clear();
          enter({force:true});
        }
      }
    });
    document.addEventListener("mena:implications-ready",()=>{
      const slot = document.getElementById("eventImplications");
      if (slot?._implModel && !slot.dataset.implFilled) fillImplications(slot._implModel);
    });
    openPanelImpl = (href, originEl) => {
      if (!readRoute(href)) return false;
      trail.length=0;
      enter({force: true, overrideHref: href, originEl});
      return true;
    };
    enter();
  }
})();
