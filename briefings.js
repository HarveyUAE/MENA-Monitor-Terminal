(() => {
  "use strict";

  const canonicalUrl = value => {
    try {
      const url = new URL(value);
      if (url.protocol!=="https:" || url.username || url.password) return "";
      for (const key of [...url.searchParams.keys()]) {
        if (/^(utm_|at_)/i.test(key)) url.searchParams.delete(key);
      }
      url.hash="";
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
  const UTC = new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit", timeZone:"UTC"
  });
  const energyScopes = new Set(["hormuz","redsea","iran","opec","eastmed"]);
  const isOilStory = row => /\b(?:opec|brent|wti|crude oil|oil prices?|oil exports?)\b/i.test(row.title || "");

  // implications.js is normally loaded by index.html; load it here too so the page works without that tag.
  const ensureImplications = () => {
    if (window.MenaImplications || document.querySelector('script[src^="implications.js"]')) return;
    const tag = document.createElement("script");
    tag.src = "implications.js?v=20261202d";
    tag.onerror = () => tag.remove();
    document.head.append(tag);
  };

  window.MenaBriefings = {wireHref,situationHref,start};
  function start({esc, getJson, copyText, situation, commodities, wireGroup, clusterNews,
    primaryRecords, reportingOrigin, retainNews, preferPublishedNews, liveNews, findReports, readWire,
    loadFastWire, theatreName, addStoryContext, onEvent, terminalFlow}) {
    const title = document.getElementById("eventBriefTitle");
    const body = document.getElementById("eventBriefBody");
    const scope = document.getElementById("eventBriefScope");
    const back = document.getElementById("eventBriefBack");
    const copyLink = document.getElementById("eventBriefCopy");
    let activeRoute = "", rendered, generation = 0;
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
      return precision==="day" ? dateLabel.format(stamp) : UTC.format(stamp) + " UTC";
    };
    const timeTag = row => {
      const label = time(row.publishedAt,row.precision);
      return label ? `<time datetime="${esc(row.publishedAt)}">${esc(label)}</time>` : "";
    };
    const articleTitle = row => `<span${row.language==="ar"?' lang="ar" dir="rtl"':''}>${esc(row.title)}</span>`;
    const link = (row,label,button=false) => {
      const url = safeUrl(row.url);
      return url ? `<a${button?' class="btn"':""} href="${esc(url)}" target="_blank" rel="noopener">${label}</a>` : label;
    };
    const origin = row => row.origin || (row.kind==="official" ? row.publisher : "");
    const originCount = rows => new Set(rows.map(origin).filter(Boolean)).size;
    function readRoute() {
      const [view, kind, raw] = location.hash.slice(1).split("/");
      if (view!=="event") return null;
      if (kind==="situation" && situationHref(raw)) return {kind,id:raw};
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
    function wireModel(group, archive, requestedUrl) {
      const lead = group.items.find(row=>canonicalUrl(row.url)===requestedUrl) || group.lead;
      const sources = group.items.map(wireSource);
      const known = primaryRecords(group).map(([label,url])=>({title:label,url,kind:"official"}));
      const official = [...new Map([...known,...sources.filter(row=>row.kind==="official")].map(row=>[row.url,row])).values()];
      return {
        title:lead.title, language:/[\u0600-\u06ff]/.test(lead.title)?"ar":"en",
        scope:theatreName(lead.theatre) || lead.tag || "Regional news", publishedAt:lead.t,
        archived:archive, sources, official, topic:lead.theatre, leadUrl:lead.url,
        impl:{kind:"wire", theatre:lead.theatre, title:lead.title,
          text:group.items.map(row=>[row.title,row.summary].filter(Boolean).join(". ")).join(" ").slice(0,4000),
          countries:[...new Set(group.items.flatMap(row=>Array.isArray(row.countries)?row.countries:[]))]},
        market: /\b(?:wheat|grain prices?|grain exports?|grain imports?)\b/i.test(lead.title) ? "food" :
          energyScopes.has(lead.theatre) || isOilStory(lead) ? "energy" : "",
        sourceName:lead.source,
        analysis:lead.summary?.trim() && lead.summary.trim()!==lead.title.trim() ?
          `<h2>Publisher summary</h2><p class="story-summary">${esc(lead.summary)}</p>` : "",
        significance:lead.why,
      };
    }
    function situationModel(event, archived, published) {
      const info = situation.describe(event);
      const urls = event.reports.map(row => row.url);
      const sources = [...new Map([
        ...publishedGroup(urls, published).map(wireSource), ...event.reports
      ].map(row => [canonicalUrl(row.url) || row.url, row])).values()];
      return {...info, archived, topic:event.scope, market:energyScopes.has(event.scope)?"energy":"",
        publishedAt:event.publishedAt, sources, official:sources.filter(row=>row.kind==="official"),
        impl:info.implInput};
    }
    function renderTimeline(sources) {
      const sorted = [...sources].sort((a,b)=>Date.parse(b.publishedAt)-Date.parse(a.publishedAt));
      return sorted.map(row=>`<li>${link(row,articleTitle(row))}
        <div class="event-meta">${esc(row.publisher || "")}${row.publisher?" · ":""}${row.clockLabel==="Notice record created"?"Notice created ":""}${timeTag(row)}
        ${row.kind==="official"?" · Official record":row.origin && row.origin!==String(row.publisher||"").replace(/ \(via Google News\)$/i,"")?` · Origin ${esc(row.origin)}`:""}
        ${row.eventAt?` · Incident time ${esc(time(row.eventAt))}`:""}</div></li>`).join("");
    }
    function renderSources(model) {
      const reporting=model.sources.filter(row=>row.kind!=="official");
      const origins = originCount(reporting);
      const unknown = reporting.filter(row=>!origin(row)).length;
      const count = reporting.length;
      const byOrigin = new Map();
      for (const row of model.sources) {
        const key=origin(row);
        if (key && row.publisher && row.kind!=="official") {
          if (!byOrigin.has(key)) byOrigin.set(key,new Set());
          byOrigin.get(key).add(row.publisher);
        }
      }
      const syndicated = [...byOrigin].filter(([,outlets])=>outlets.size>1);
      return `<section class="event-block"><h2>Sources and evidence</h2>
        <p class="event-meta">${[model.official.length?`${model.official.length} primary ${model.official.length===1?"record":"records"}`:"",
          count?`${count} ${count===1?"report":"reports"}`:"",
          origins?`${origins} identified reporting ${origins===1?"origin":"origins"}`:"",
          unknown?`${unknown} with origin unverified`:""].filter(Boolean).join(" · ")}</p>
        ${model.official.length?`<h3>Primary records</h3><ul class="rel event-list">${model.official.map(row=>
          `<li>${link(row,articleTitle(row))}${row.publisher?`<div class="event-meta">${esc(row.publisher)} ${timeTag(row)}</div>`:""}</li>`).join("")}</ul>`:""}
        ${syndicated.length?`<details class="event-origins"><summary>Syndicated reporting</summary><ul>
          ${syndicated.map(([name,outlets])=>`<li><strong>${esc(name)}</strong> · ${esc([...outlets].join(", "))}</li>`).join("")}
          </ul></details>`:""}
        <h3>Reporting timeline</h3><ol class="rel event-list">${renderTimeline(reporting.length?reporting:model.sources)}</ol>
      </section>`;
    }
    function renderRelated(model) {
      const related = findReports(model);
      return related.length?`<section class="event-block"><h2>Related deep dives</h2><ul class="rel event-list">
        ${related.map(row=>`<li><a href="#reports/${encodeURIComponent(row.id)}">${esc(row.title)}</a></li>`).join("")}</ul></section>`:"";
    }
    // index.html reserves #eventImplications between the header and the article; make one if it is absent.
    function implicationsSlot() {
      let slot = document.getElementById("eventImplications");
      if (!slot) {
        slot = document.createElement("div");
        slot.id = "eventImplications";
        body.before(slot);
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
      slot.className = "card event-paper impl-wrap";
      slot.hidden = !model.impl;
      if (!model.impl) return;
      slot._implModel = model;
      if (!slot.dataset.implFilled) slot.innerHTML = '<p class="mute" role="status">Linking to scenarios, countries and markets…</p>';
      ensureImplications();
      if (window.MenaImplications) window.MenaImplications.fill(slot, model.impl);
    }
    async function paint(model, hash, revision) {
      if (revision!==generation || hash!==location.hash) return;
      rendered={model,hash};
      title.textContent=model.title;
      title.dir=model.language==="ar"?"rtl":"auto";
      title.lang=model.language || "en";
      scope.textContent=model.scope;
      const pilot=hash.startsWith("#event/situation/");
      const origin=terminalFlow.coverageReturn();
      back.href=origin?.hash || (pilot ? "#situation/"+model.topic+"/7d" : "#wires");
      back.textContent="Back to "+(origin?.label || (pilot ? "Situation" : "News"));
      copyLink.hidden=false;
      onEvent({href:hash,title:model.title,language:model.language,scope:model.scope,topic:model.topic});
      const lead=model.sources.find(row=>row.url===model.leadUrl);
      body.innerHTML=`<article class="card event-paper">
        <div class="event-clocks story-meta">${model.sourceName?`<strong>${esc(model.sourceName)}</strong>`:""}${model.clocks || timeTag(model)}${model.archived?"<span>Archived coverage</span>":""}</div>
        <section class="event-block event-lead${model.analysis?"":" event-lead-empty"}">${model.analysis}
        ${model.significance?`<h3>Why it matters</h3><p>${esc(model.significance)}</p>`:""}</section>
        ${lead?`<div class="story-actions">${link(lead,"Original source",true)}</div>`:""}
        ${renderSources(model)}
        ${model.market?'<section class="event-block"><h2>Market context</h2><div id="eventMarketData">Loading benchmark data…</div></section>':""}
        ${model.context || ""}<div id="eventRelated">${renderRelated(model)}</div>
        <div class="event-block event-actions"><button class="btn" type="button" id="copyBriefEvidence">Copy evidence note</button></div>
      </article>`;
      fillImplications(model);
      if (lead && (lead.summary || model.official.length || model.sources.length>1)) {
        addStoryContext([lead,...model.official,...model.sources],body.querySelector(".event-lead"));
      }
      if (model.market && model.publishedAt) {
        const market = await commodities.eventContext(model.publishedAt.slice(0,10),hash,model.market);
        if (revision===generation && hash===location.hash) document.getElementById("eventMarketData").innerHTML=market;
      }
    }
    async function getWire(groupUrl, curatedOnly, published) {
      const ranked = publishedGroup([groupUrl], published);
      const lead = ranked.find(row=>canonicalUrl(row.url)===groupUrl);
      if (lead) return {group:{items:ranked,lead}};
      const group = curatedOnly ? null : wireGroup(groupUrl);
      if (group) return {group};
      const current = [...(curatedOnly ? [] : liveNews()),...published];
      const find = rows=>rows.find(row=>canonicalUrl(row.url)===groupUrl);
      let reference = find(current), archived = false;
      if (!reference) {
        const archive=await getArchive("wire");
        const available=archive?.version===1 && (!curatedOnly || archive.curatedOnly) && Array.isArray(archive.items) ? archive.items : [];
        reference=find(available);
        if (reference) {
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
    function archivedPilot(archive, curatedOnly) {
      return archive?.version===1 && (!curatedOnly || archive.curatedOnly) && Array.isArray(archive.events) ? archive.events.flatMap(window.MenaEnglish.event) : [];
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
        const [curatedOnly, feed] = await Promise.all([preferPublishedNews(), readWire()]);
        const published = Array.isArray(feed?.items) ? feed.items : [];
        const [wire]=await Promise.all([route.kind==="wire"?getWire(route.url,curatedOnly,published):null,situationReady]);
        if (revision!==generation || hash!==location.hash) return;
        if (route.kind==="situation") {
          const event=situation.byId(route.id,curatedOnly);
          if (event) return paint(situationModel(event,false,published),hash,revision);
          const archive=archivedPilot(await getArchive("situation"),curatedOnly);
          const match=archive.find(item=>item.id===route.id);
          if (match) return paint(situationModel(match,true,published),hash,revision);
        } else {
          const {group, archived}=wire;
          if (revision!==generation || hash!==location.hash) return;
          const urls=group?.items.map(row=>row.url) || [route.url];
          const match=situation.byUrls(urls,curatedOnly);
          if (match) return terminalFlow.replaceCoverage(situationHref(match.id));
          if (archived) {
            const archive=archivedPilot(await getArchive("situation"),curatedOnly);
            if (revision!==generation || hash!==location.hash) return;
            const keys=new Set(urls.map(canonicalUrl));
            const older=archive.find(event=>event.reports.some(row=>keys.has(canonicalUrl(row.url))));
            if (older) return terminalFlow.replaceCoverage(situationHref(older.id));
          }
          if (group) return paint(wireModel(group,archived,route.url),hash,revision);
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
    document.addEventListener("mena:view",()=>enter());
    document.addEventListener("mena:implications-ready",()=>{
      const slot = document.getElementById("eventImplications");
      if (slot?._implModel && !slot.dataset.implFilled) fillImplications(slot._implModel);
    });
    enter();
  }
})();
