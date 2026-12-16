(() => {
  "use strict";

  const canonicalUrl = value => {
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
  const energyScopes = new Set(["hormuz","redsea","iran","opec","eastmed"]);
  const isOilStory = row => /\b(?:opec|brent|wti|crude oil|oil prices?|oil exports?)\b/i.test(row.title || "");

  // implications.js is normally loaded by index.html; load it here too so the page works without that tag.
  const ensureImplications = () => {
    if (window.MenaImplications || document.querySelector('script[src^="implications.js"]')) return;
    const tag = document.createElement("script");
    tag.src = "implications.js?v=20261210d";
    tag.onerror = () => tag.remove();
    document.head.append(tag);
  };

  window.MenaBriefings = {wireHref,situationHref,start};
  function start({tidyText,storyBackground=()=>"",sourceDetail=()=>"",esc, getJson, copyText, situation, commodities, wireGroup, clusterNews, feedEvent,
    primaryRecords, reportingOrigin, retainNews, preferPublishedNews, liveNews, findReports, readWire,
    loadFastWire, theatreName, onEvent, terminalFlow}) {
    const title = document.getElementById("eventBriefTitle");
    const body = document.getElementById("eventBriefBody");
    const scope = document.getElementById("eventBriefScope");
    const back = document.getElementById("eventBriefBack");
    const copyLink = document.getElementById("eventBriefCopy");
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
    const articleTitle = row => `<span${row.language==="ar"?' lang="ar" dir="rtl"':''}>${esc(row.title)}</span>`;
    const link = (row,label,button=false) => {
      const url = safeUrl(row.url);
      return url ? `<a${button?' class="btn"':""} href="${esc(url)}" target="_blank" rel="noopener">${label}</a>` : label;
    };
    const shownPublisher = value => String(value || "").replace(/\s*\(via Google News\)\s*$/i, "");
    const origin = row => row.origin || (row.kind==="official" ? row.publisher : "");
    const originCount = rows => new Set(rows.map(origin).filter(Boolean)).size;
    function readRoute() {
      const [view, kind, raw] = location.hash.slice(1).split("/");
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
        origin:reportingOrigin(row), kind:row.label==="official"?"official":"report",
        language:/[\u0600-\u06ff]/.test(row.title)?"ar":"en"
      };
    }
    function publishedGroup(urls, items) {
      const matchedUrls = new Set(urls.map(canonicalUrl).filter(Boolean));
      const keys = new Set(items.flatMap(row => row.eventKey && matchedUrls.has(canonicalUrl(row.url)) ? [row.eventKey] : []));
      if (!keys.size) return [];
      return items.filter(row => keys.has(row.eventKey)).flatMap(retainNews);
    }
    window.MenaBriefings.comparisonPanel=comparisonPanel;
    function comparisonPanel(event,items){
      const refs=event?.publisherCoverage?.comparison;
      if(!Array.isArray(refs)||refs.length!==2||refs[0].family===refs[1].family)return "";
      const sources=refs.map(ref=>items.find(row=>row.sourceId===ref.sourceId&&row.sourceVersion===ref.version&&
        row.eventId===event.eventId&&row.evidenceRevision===event.evidenceRevision&&safeUrl(row.url)));
      if(sources.some(row=>!row)||sources[0].url===sources[1].url)return "";
      return `<section class="event-block comparison-panel"><h3>Compare reporting</h3><div class="report-pair">${sources.map((row,i)=>{
        const report=wireSource(row),claim=window.MenaNewsEvidence.update(row);
        const excerpt=claim?.kind==="publisher-excerpt"?`<p>${esc(claim.text)}</p>`:"";
        const publisher=shownPublisher(report.publisher);
        return `<article><small>${i?"Later":"Earlier"} · ${timeTag(report)}</small><strong>${esc(publisher)}</strong>
          ${link(report,articleTitle(report))}${excerpt}
          ${refs[i].family!==publisher?`<small>Reporting family · ${esc(refs[i].family)}</small>`:""}</article>`;
      }).join("")}</div></section>`;
    }
    function wireModel(group, archive, requestedUrl, events, feed) {
      const lead = group.items.find(row=>canonicalUrl(row.url)===requestedUrl) || group.lead;
      const sources = group.items.map(wireSource);
      const known = primaryRecords(group).map(([label,url])=>({title:label,url,kind:"official"}));
      const official = [...new Map([...known,...sources.filter(row=>row.kind==="official")].map(row=>[row.url,row])).values()];
      const event = events?.find(row=>row.key===lead.eventKey);
      const updates = archive ? [lead].filter(row=>window.MenaNewsEvidence.update(row))
        : window.MenaNewsEvidence.eventUpdates(group.items, event, lead);
      if (!archive && !updates.length && window.MenaNewsEvidence.update(lead) && !event) updates.push(lead);
      return {
        history: archive ? "" : coverageHistory(feed,event),
        event, updates, neighbours: archive ? [] : neighbours(feed,sources),
        comparison: archive ? "" : comparisonPanel(event,group.items),
        background: archive ? "" : storyBackground(lead,feed),
        sourceDetail: archive ? "" : sourceDetail(lead,feed),
        coverageChanges: !archive && event?.eventId ? (feed?.publisherCoverage?.changes || []).filter(row=>row.eventId===event.eventId) : [],
        scores: archive ? {} : new Map(group.items.map(row=>[row.url,feed?.sourceScores?.[row.sourceId]?.score])),
        title:lead.title, language:/[\u0600-\u06ff]/.test(lead.title)?"ar":"en",
        scope:theatreName(lead.theatre) || lead.tag || "Regional news", publishedAt:lead.t,
        archived:archive, sources, official, topic:lead.theatre, leadUrl:lead.url,
        impl:{kind:"wire", theatre:lead.theatre, title:lead.title,
          text:group.items.map(row=>row.title).join(". ").slice(0,4000),
          countries:[...new Set(group.items.flatMap(row=>Array.isArray(row.countries)?row.countries:[]))]},
        market: /\b(?:wheat|grain prices?|grain exports?|grain imports?)\b/i.test(lead.title) ? "food" :
          energyScopes.has(lead.theatre) || isOilStory(lead) ? "energy" : "",
        sourceName:lead.source,
        aiKeys:[lead.eventKey,event?.eventId,event?.key],
        summary: window.MenaStorySummary?.forRows(group.items, lead) || null,
        analysis:updates.length ? `<h2 class="sr-only">Reported updates</h2>${updates.map(row=>`<p class="story-summary">${window.MenaNewsEvidence.statusLabel?.(row)?`<strong>${esc(window.MenaNewsEvidence.statusLabel(row))}. </strong>`:""}${esc(window.MenaNewsEvidence.update(row).text)} ${window.MenaNewsEvidence.citations(row).map(ref=>link(ref,esc(shownPublisher(ref.publisher)||"Source"))).join(" ")}</p>`).join("")}`
          : "",
        development:group.development,
        evidence:event?.evidence,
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
      return {...info, summary, archived, history, neighbours: archived ? [] : neighbours(wire,sources), topic:event.scope, market:energyScopes.has(event.scope)?"energy":"",
        publishedAt:event.publishedAt, sources, official:sources.filter(row=>row.kind==="official"),
        revisions:Array.isArray(event.revisions)?event.revisions:[], impl:info.implInput};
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
    function renderTimeline(sources,scores) {
      const sorted = [...sources].sort((a,b)=>Date.parse(b.publishedAt)-Date.parse(a.publishedAt));
      return sorted.map(row=>`<li>${link(row,articleTitle(row))}
        <div class="event-meta">${esc(shownPublisher(row.publisher))}${row.publisher?" · ":""}${row.clockLabel==="Notice record created"?"Notice created ":""}${timeTag(row)}
        ${row.kind==="official"?" · Official record":row.origin && row.origin!==String(row.publisher||"").replace(/ \(via Google News\)$/i,"")?` · Origin ${esc(row.origin)}`:""}
        ${Number.isInteger(scores?.get?.(row.url))?` · Source score ${scores.get(row.url)}/100`:""}
        ${row.eventAt?` · Incident time ${esc(time(row.eventAt))}`:""}</div></li>`).join("");
    }
    // One line on what the coverage establishes, so a confidence label never stands without saying whose and what.
    function established(model) {
      const ev=model.evidence;
      if (!ev || !window.MenaEvidenceText) return "";
      return `<p class="event-established"><strong>What is established:</strong> ${esc(window.MenaEvidenceText(ev))}. ${esc(window.MenaEvidenceTip(ev))}</p>`;
    }
    function coverageCounts(model) {
      const reporting=model.sources.filter(row=>row.kind!=="official");
      // The same counter the Quick read pane uses, so both surfaces give one number.
      const shared=window.MenaAiStory?.reportCount(reporting.map(row=>({...row,source:row.publisher})));
      const outlets=shared?shared.outlets:new Set(reporting.map(row=>shownPublisher(row.publisher)).filter(Boolean)).size;
      return {reporting, count:shared?shared.reports:reporting.length, outlets};
    }
    // The reports themselves, newest first. Always visible: this is the story's evidence.
    function renderSources(model) {
      const {reporting,count,outlets}=coverageCounts(model);
      const rows=reporting.length?reporting:model.sources;
      const meta=[count?`${count} ${count===1?"report":"reports"}`:"",
        outlets>1?`${outlets} outlets`:"",
        model.official.length?`${model.official.length} primary ${model.official.length===1?"record":"records"}`:""].filter(Boolean).join(" · ");
      const sorted=[...rows].sort((a,b)=>Date.parse(b.publishedAt)-Date.parse(a.publishedAt));
      const first=sorted.slice(0,6), rest=sorted.slice(6);
      return `<section class="event-block story-coverage" aria-labelledby="storyCoverageTitle">
        <div class="story-section-head"><h2 id="storyCoverageTitle">Reporting timeline</h2><span class="event-meta">${esc(meta)}</span></div>
        <ol class="rel event-list story-reports-list">${renderTimeline(first,model.scores)}</ol>
        ${rest.length?`<details class="story-more-reports"><summary>Show ${rest.length} earlier ${rest.length===1?"report":"reports"}</summary>
          <ol class="rel event-list story-reports-list">${renderTimeline(rest,model.scores)}</ol></details>`:""}
      </section>`;
    }
    // How the coverage was assessed: everything a careful reader may want, nothing the first read needs.
    function renderSourcing(model) {
      const {reporting,count}=coverageCounts(model);
      const origins = originCount(reporting);
      const unknown = reporting.filter(row=>!origin(row)).length;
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
      const inner = `${established(model)}
        ${model.coverageChanges?.length?`<h4>Coverage changes · 7 days</h4><ol class="coverage-shifts">${model.coverageChanges.map(row=>`<li>${esc(time(row.at,"minute"))} · now ${esc((window.menaCoverageWords||String)(row.to))}, was ${esc((window.menaCoverageWords||String)(row.from))}</li>`).join("")}</ol>`:""}
        ${count?`<p class="event-meta">${origins?`${origins} independent reporting ${origins===1?"origin":"origins"} across ${count} ${count===1?"report":"reports"}.`:""}${unknown?` ${unknown} ${unknown===1?"report has":"reports have"} no identified origin.`:""}</p>`:""}
        ${model.official.length?`<h4>Primary records</h4><ul class="rel event-list">${model.official.map(row=>
          `<li>${link(row,articleTitle(row))}${row.publisher?`<div class="event-meta">${esc(shownPublisher(row.publisher))} ${timeTag(row)}</div>`:""}</li>`).join("")}</ul>`:""}
        ${model.revisions?.length>1?`<h4>Notice history</h4><ol class="rel event-list event-revisions">${model.revisions.map(rev=>
          `<li>${esc(rev.change)}<div class="event-meta">${timeTag({publishedAt:rev.at,precision:"minute"})}</div></li>`).join("")}</ol>`:""}
        ${syndicated.length?`<h4>Syndicated reporting</h4><ul class="rel">
          ${syndicated.map(([name,outlets])=>`<li><strong>${esc(name)}</strong> · ${esc([...outlets].join(", "))}</li>`).join("")}
          </ul>`:""}
        ${model.comparison||""}
        ${model.history||""}
        ${detail}`;
      return inner.replace(/\s/g,"") ? `<details class="event-block story-fold story-sourcing"><summary><h2>How we know</h2><span class="event-meta">Sources, origins and how coverage changed</span></summary>${inner}</details>` : "";
    }
    function neighbours(feed,sources) {
      if(!feed?.storyLinks || feed.curatedOnly || !Array.isArray(feed.events) || !Array.isArray(feed.items))return [];
      const urls=new Set(sources.map(s=>canonicalUrl(s.url)).filter(Boolean));
      const here=feed.events.filter(e=>e.items?.some(url=>urls.has(canonicalUrl(url))));
      const keys=new Set(here.flatMap(e=>e.relatedEvents||[]));
      return feed.events.filter(e=>keys.has(e.key)&&!here.includes(e)).flatMap(e=>{
        const lead=feed.items.find(x=>x.eventKey===e.key&&x.title===e.title&&e.items.includes(x.url));
        return lead&&wireHref(lead.url)?[lead]:[];
      }).slice(0,3);
    }
    function renderRelated(model) {
      const related = findReports(model);
      const adjacent=model.neighbours?.length?`<section class="event-related"><h3>Related developments</h3><p class="event-meta">Matched by topic. Each story has its own sources and timeline.</p><ul class="rel event-list">
        ${model.neighbours.map(row=>`<li><a href="${esc(wireHref(row.url))}">${esc(row.title)}</a>
          <div class="event-meta">${esc(theatreName(row.theatre)||"Regional")} · ${esc(shownPublisher(row.source))} · ${timeTag(wireSource(row))}</div></li>`).join("")}</ul></section>`:"";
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
        body.append(slot);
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
      if (!rendered || rendered.hash!==location.hash) return;
      const slot = document.getElementById("eventImplications");
      const fallback = document.getElementById("eventScenarioFallback");
      const market = document.getElementById("eventMarket");
      const filled = slot?.dataset.implFilled;
      if (fallback) fallback.hidden = Boolean(rendered.model.impl && (!filled || slot.querySelector(".impl-ind")));
      if (market && marketHtml) {
        const box = document.createElement("div");
        box.innerHTML = marketHtml;
        if (slot?.querySelector('[data-impl="markets"]')) box.querySelectorAll(".price-context-list").forEach(el => el.remove());
        market.innerHTML = `<h3>Market context</h3>`;
        market.append(...box.childNodes);
        market.classList.add("event-market-ready");
      }
    }
    function changeSinceRead(model) {
      const event = model.event;
      if (!event?.materialRevision) return "";
      let previous;
      const key = "menaEventRevisions";
      try {
        const states = JSON.parse(localStorage.getItem(key) || "{}");
        previous = states[event.eventId];
        const next = {...states,[event.eventId]:{revision:event.materialRevision,at:new Date().toISOString()}};
        localStorage.setItem(key,JSON.stringify(Object.fromEntries(Object.entries(next).slice(-150))));
      } catch {}
      if (!previous) return `<p class="event-meta">Coverage as of ${esc(time(event.last,"minute"))}</p>`;
      if (previous.revision===event.materialRevision) return "";
      return `<p class="event-meta">Material update since ${esc(time(previous.at,"minute"))}. Compare the source records below.</p>`;
    }
    function summaryBlock(model, lead) {
      const story=model.summary;
      if (story) {
        const publisher=shownPublisher(story.publisher) || "the publisher";
        const source=safeUrl(story.url) ? link({url:story.url},esc(publisher)) : esc(publisher);
        const where=story.kind==="article" ? "from its article page" : "from its news feed";
        return `<div class="story-summary-block" data-summary-kind="${esc(story.kind||"publisher")}">
          ${story.url!==lead?.url?`<strong class="summary-origin">Related report · ${esc(publisher)}</strong>`:""}
          <p class="story-summary">${esc(tidyText(story.text))}</p>
          <p class="story-attribution">Summary by ${source}${story.note?` (${esc(story.note)})`:""}, ${where}. Not independently verified.</p></div>`;
      }
      if (model.analysis) return "";
      return '<p class="story-nosummary">No summary is available for this report.</p>';
    }
    window.MenaBriefings.summaryBlock = summaryBlock;
    let curatedView = false;
    async function paint(model, hash, revision) {
      if (revision!==generation || hash!==location.hash) return;
      rendered={model,hash};
      marketHtml="";
      title.textContent=model.title;
      title.dir=model.language==="ar"?"rtl":"auto";
      title.lang=model.language || "en";
      scope.textContent=model.scope;
      const pilot=hash.startsWith("#event/situation/");
      const origin=terminalFlow.coverageReturn();
      back.href=origin?.hash || (pilot ? "#situation/"+model.topic+"/7d" : "#wires");
      back.textContent="Back to "+(origin?.label || (pilot ? "Situation" : "News"));
      copyLink.hidden=true;
      onEvent({href:hash,title:model.title,language:model.language,scope:model.scope,topic:model.topic});
      const lead=model.sources.find(row=>row.url===model.leadUrl)||model.official[0]||model.sources[0];
      const openUrl=lead && safeUrl(lead.url);
      const changes=changeSinceRead(model);
      const corrections=model.updates?.filter(row=>row.correction?.at)||[];
      const guide = window.MenaTheatreGuides?.guideHref(model.topic,"origins");
      const developmentStage = {pending:"Pending", underway:"Under way", "reported-result":"Result reported"}[model.development?.stage];
      const {count,outlets}=coverageCounts(model);
      const reach=count>1?`<span>${count} reports${outlets>1?` from ${outlets} outlets`:""}</span>`:"";
      const publisher=shownPublisher(lead?.publisher || model.sourceName);
      const askText=(model.summary?.text || (model.updates?.[0] && window.MenaNewsEvidence.update(model.updates[0])?.text) || model.title).slice(0,600);
      const stale = document.getElementById("eventImplications");
      if (stale && !body.contains(stale)) stale.remove();
      const consequences=renderConsequences(model.development);
      const area = ({hormuz:"Gulf",gulf:"Gulf",redsea:"Red Sea",iran:"Iran",levant:"Israel & Palestine",
        lebanon:"Levant & Iraq",syria:"Levant & Iraq",iraq:"Levant & Iraq",sudan:"Sudan",
        egypt:"North Africa",maghreb:"North Africa",libya:"North Africa",turkey:"Türkiye",horn:"Horn of Africa"})[model.topic];
      const contextLink = area ? "#signals/area="+encodeURIComponent(area) : "#signals";
      body.innerHTML=`<article class="card event-paper story-view">
        <div class="event-clocks story-meta story-byline">${publisher?`<strong>${esc(publisher)}</strong>`:""}${model.clocks || timeTag(model)}${developmentStage?`<span>${esc(developmentStage)}</span>`:""}${reach}${openUrl?"":'<span class="event-nolink">No source link</span>'}${model.archived?"<span>Archived coverage</span>":""}${model.provChip||""}</div>
        <section class="event-block event-lead story-lead">
          ${model.analysis&&model.summary?.url!==lead?.url?"":summaryBlock(model, lead)}
          ${model.analysis||""}
          ${model.aiKeys&&!curatedView?window.MenaAiStory?.block(window.MenaAiStory.forKey(model.aiKeys))||"":""}
          ${model.updates?.length?`<p class="story-attribution">Reviewed update with its supporting sources. Each link opens the report it rests on.</p>`:""}
          ${model.analysis&&model.summary&&model.summary.url!==lead?.url?`<details class="related-summary"><summary>Also reported by ${esc(shownPublisher(model.summary.publisher))}</summary>${summaryBlock(model,lead)}</details>`:""}
          ${model.significance?`<h3>Why it matters</h3><p>${esc(model.significance)}</p>`:""}
          ${changes}
          ${corrections.map(row=>`<p class="event-meta">Source revised ${esc(time(row.correction.at,"minute"))}. ${link(row,esc(shownPublisher(row.source)||"Source"))}</p>`).join("")}
        </section>
        <div class="story-actions event-actions-row story-toolbar">
          ${openUrl?`<a class="btn pri" href="${esc(openUrl)}" target="_blank" rel="noopener">Read at ${esc(publisher||"the publisher")}</a>`:""}
          <button class="btn" type="button" data-askabout="${esc(model.title)}" data-asksum="${esc(askText)}">Ask AI</button>
          <a class="btn" href="${contextLink}">Open sources${area?" · "+esc(area):""}</a>
          <span id="eventSaveMount" class="event-save-mount"></span>
          <details class="event-more"><summary aria-label="More actions">More</summary><div class="event-more-menu"><span id="eventFollowMount" class="event-follow-mount"></span>${guide?`<a class="btn" href="${esc(guide)}">Theatre guide</a>`:""}<button class="btn" type="button" id="copyBriefLink">Copy event link</button><button class="btn" type="button" id="copyBriefEvidence">Copy evidence note</button></div></details>
        </div>
        ${renderSources(model)}
        <details class="event-block story-fold story-background"><summary><h2>Background and context</h2><span class="event-meta">What it connects to: scenarios, markets and related stories</span></summary>
          ${model.background||""}
          ${consequences}
          <div id="eventImplications" data-mount="implications"></div>
          <div id="eventScenarioFallback" class="event-scn" hidden>${model.context || ""}</div>
          ${model.market?'<div id="eventMarket" class="event-market"><span class="mute">Loading benchmark data…</span></div>':'<div id="eventMarket" class="event-market"></div>'}
          <div id="eventRelated">${renderRelated(model)}</div>
        </details>
        ${renderSourcing(model)}
      </article>`;
      document.dispatchEvent(new Event("mena:event-actions"));
      fillImplications(model);
      if (model.market && model.publishedAt) {
        const market = await commodities.eventContext(model.publishedAt.slice(0,10),hash,model.market);
        if (revision===generation && hash===location.hash) {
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
      if (lead) return {group:{items:ranked,lead,development:events?.find(row=>row.key===lead.eventKey)?.development}};
      const group = curatedOnly ? null : wireGroup(groupUrl);
      if (group) return {group};
      const current = [...(curatedOnly ? [] : liveNews()),...published];
      const find = rows=>rows.find(row=>canonicalUrl(row.url)===groupUrl);
      let reference = find(current), archived = false;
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
    async function enter({force=false}={}) {
      const route=readRoute(), hash=location.hash;
      if (!route || hash===activeRoute && !force) {
        if (!route) {
          activeRoute="";
          onEvent(null);
        }
        return;
      }
      activeRoute=hash;
      const revision=++generation;
      rendered=null;
      resetImplications();
      title.textContent="Full coverage";
      title.dir="auto";
      title.lang="en";
      scope.textContent="";
      copyLink.hidden=true;
      onEvent(null);
      const origin=terminalFlow.coverageReturn();
      back.href=origin?.hash || (route.kind==="situation" ? "#situation" : "#wires");
      back.textContent="Back to "+(origin?.label || (route.kind==="situation" ? "Situation" : "News"));
      body.innerHTML='<p class="empty" role="status">Loading coverage…</p>';
      if (route.kind) {
        const situationReady=situation.load();
        const [curatedOnly, feed] = await Promise.all([preferPublishedNews(), readWire(),
          window.MenaStorySummary?.load().catch(()=>null)]);
        const published = Array.isArray(feed?.items) ? feed.items : [];
        curatedView = Boolean(curatedOnly || feed?.curatedOnly);
        if (route.kind==="legacy") {
          const event=feed?.events?.find(row=>row.key===route.id||row.eventId===route.id||row.aliases?.includes(route.id));
          const archived=event?null:await getArchive("wire");
          if(revision!==generation||hash!==location.hash)return;
          const reports=allowedArchive(archived,curatedOnly,feed?.moderationRevision)?archived.items:[];
          const url=event?.timeline?.find(row=>row.title===event.title)?.url||event?.timeline?.[0]?.url||
            reports?.find(row=>row.eventId===route.id||row.eventKey===route.id)?.url;
          if(url&&wireHref(url))return terminalFlow.replaceCoverage(wireHref(url));
        }
        const [wire]=await Promise.all([route.kind==="wire"?getWire(route.url,curatedOnly,published,feed?.events,feed?.moderationRevision):null,situationReady]);
        if (revision!==generation || hash!==location.hash) return;
        if (route.kind==="situation") {
          const event=situation.byId(route.id,curatedOnly);
          if (event) return paint(situationModel(event,false,published,feed),hash,revision);
          const archive=archivedPilot(await getArchive("situation"),curatedOnly,feed?.moderationRevision);
          const match=archive.find(item=>item.id===route.id);
          if (match) return paint(situationModel(match,true,published),hash,revision);
        } else if (wire) {
          const {group, archived}=wire;
          if (revision!==generation || hash!==location.hash) return;
          const urls=group?.items.map(row=>row.url) || [route.url];
          const match=situation.byUrls(urls,curatedOnly);
          if (match) return terminalFlow.replaceCoverage(situationHref(match.id));
          if (archived) {
            const archive=archivedPilot(await getArchive("situation"),curatedOnly,feed?.moderationRevision);
            if (revision!==generation || hash!==location.hash) return;
            const keys=new Set(urls.map(canonicalUrl));
            const older=archive.find(event=>event.reports.some(row=>keys.has(canonicalUrl(row.url))));
            if (older) return terminalFlow.replaceCoverage(situationHref(older.id));
          }
          if (group) return paint(wireModel(group,archived,route.url,feed?.events,feed),hash,revision);
        }
      }
      if (revision===generation && hash===location.hash) {
        body.innerHTML='<p class="empty" role="status">This event could not be found in the available coverage. <button type="button" class="btn sm" id="eventBriefRetry">Retry</button></p>';
      }
    }
    back.addEventListener("click",event=>{
      if(!terminalFlow.coverageReturn() || event.button!==0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey)return;
      event.preventDefault();
      history.back();
    });
    copyLink.addEventListener("click",()=>copyText(location.href));
    body.addEventListener("click",event=>{
      if (event.target.closest("#eventBriefRetry")) {
        cache.clear();
        enter({force:true});
      }
      if (event.target.closest("#copyBriefLink")) copyText(location.href);
      if (event.target.closest("#copyBriefEvidence") && rendered) {
        const {model,hash}=rendered;
        const rows=[...model.official,...model.sources];
        const unique=[...new Map(rows.filter(row=>safeUrl(row.url)).map(row=>[row.url,row])).values()];
        copyText([model.title,new URL(hash,location.href).href,
          ...unique.map(row=>[row.publisher,time(row.publishedAt,row.precision),row.title,row.url].filter(Boolean).join(" · "))].join("\n"));
      }
    });
    document.addEventListener("mena:reports",()=>{
      const related=document.getElementById("eventRelated");
      if (rendered?.hash===location.hash && related) related.innerHTML=renderRelated(rendered.model);
    });
    document.addEventListener("mena:implications-filled",event=>{
      if (event.detail?.el?.id==="eventImplications") applyContext();
    });
    document.addEventListener("mena:view",()=>enter());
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
    enter();
  }
})();
