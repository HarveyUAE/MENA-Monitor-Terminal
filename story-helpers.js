/* Story helpers: the metadata line, action row, references, primary records and evidence lookups that the source and research drawers
   and the reader share (moved out of index.html). create(E) reads page state through E. */
(function(root){
  /* create(E): E exposes the page bindings these functions read (getters, so values are always current). */
  function create(E){
    function feedEvent(key){
      return key ? E.arr(E.siteFeed?.events).find(event=>event.key===key||event.eventId===key||E.arr(event.aliases).includes(key)) : null;
    }
    function cachedFeedEventId(row){return row.eventId||feedEvent(row.eventKey)?.eventId||""}
    function publisherPreview(row){
      if(!row?.sourceId||row.approvedUpdate||!E.safeUrl(row.url))return "";
      const preview=E.siteFeed?.publisherPreviews?.[row.sourceId];
      if(!preview||preview[0]!==row.sourceVersion||preview[1]!==row.title||typeof preview[2]!=="string")return "";
      const text=window.MenaStorySummary?.publisherText(preview[2]) ?? preview[2];
      if(!text)return "";
      return `<p class="s publisher-preview"><strong>Publisher preview</strong> · ${E.esc(E.tidyText(text))}</p>`;
    }
    function newsUpdate(item,withSource=true,fallback="Headline only"){
      const update=E.approvedNews(item);
      if(!update)return fallback?`<p class="s mute">${E.esc(fallback)}</p>`:"";
      const cites=withSource?window.MenaNewsEvidence.citations(item).map(source=>`<a href="${E.esc(source.url)}" target="_blank" rel="noopener">${E.esc(source.publisher.replace(/\s*\(via Google News\)$/i,""))}</a>`):[];
      return `<p class="s" data-claim-id="${E.esc(update.claimId)}">${E.esc(update.text)}${cites.length?' <span class="cite-list">'+cites.join(" · ")+"</span>":""}</p>`;
    }
    function citedIn(url){if(!E.safeUrl(url))return [];const out=[];E.briefs.slice(0,1).forEach(b=>{if(E.arr(b.sources).some(s=>s.url===url))out.push(["Daily brief · "+(b.title||b.date),"brief/"+b.date])});E.reports.forEach(r=>{if(E.arr(r.evidence).some(e=>e.url===url))out.push(["Deep dive · "+r.title,"reports/"+r.id])});for(const [id,set] of Object.entries(E.scenSets||{iran:E.scen})){
        const route="scenarios?set="+encodeURIComponent(id)+"&case=";
        for(const c of E.arr(set?.cases))for(const s of E.arr(c.signposts)){
          if(s.url===url)out.push([`Signpost · ${c.name}: ${s.text}`,route+encodeURIComponent(c.id)]);
          if(E.statusReports?.(s).some(r=>r.url===url))out.push([`Status review · ${c.name}: ${s.text}`,route+encodeURIComponent(c.id)]);
        }
      }
      E.arr(E.snap?.signals).forEach(s=>{if(s.url===url)out.push(["Signal · "+s.text,"overview"])});E.arr(E.snap?.kpis).forEach(k=>{if(k.url===url)out.push(["Market tape · "+k.label,"overview"])});E.arr(E.score?.countries).forEach(c=>Object.entries(c.src||{}).forEach(([k,u])=>{if(u===url)out.push([`Score rationale · ${c.name} ${E.DN[k]||k}`,"scorecards"])}));return out}
    function storyMeta(item,includeTheatre=true){
      const stamp=item.publishedAt||item.t||item.date;
      const parsed=Date.parse(stamp);
      const shown=Number.isFinite(parsed)?(/^\d{4}-\d{2}-\d{2}$/.test(stamp)?E.fmtP(stamp):E.gulfTime(parsed)):"";
      const publisher=String(item.source||item.org||E.hostOf(item.url)||"").replace(/\s*\(via Google News\)\s*$/i,"");
      const theatre=includeTheatre&&E.TM[item.theatre]?.[1];
      return `<div class="story-meta"><strong>${E.esc(publisher)}</strong>${shown?`<time datetime="${E.esc(stamp)}">${E.esc(shown)}</time>`:""}${theatre?`<span>${E.esc(theatre)}</span>`:""}${item.label==="analysis"?'<span>Analysis</span>':window.MenaWireClusters?.directOfficial?.(item)?'<span>Primary record</span>':""}${E.safeUrl(item.url)?"":'<span class="mute">No source link</span>'}</div>`;
    }
    function storyActions(item,{citation=true}={}){
      const url=E.safeUrl(item.url);
      if(!url)return "";
      const original=`<a class="btn pri" href="${E.esc(url)}" target="_blank" rel="noopener">Open original</a>`;
      const copy=citation?`<button class="btn" data-copyurl="${E.esc(url)}" data-copyt="${E.esc(item.title)}">Copy citation</button>`:"";
      return `<div class="story-actions">${original}${copy?`<details class="story-more"><summary class="btn" aria-label="More actions">More</summary><div class="story-more-menu">${copy}</div></details>`:""}</div>`;
    }
    function storyReferences(url){
      const citations=citedIn(url);
      return citations.length?`<details class="story-section"><summary>Used in MENA Monitor</summary><ul class="rel">${citations.map(([label,route])=>`<li><button data-go="${E.esc(route)}">${E.esc(label)}</button></li>`).join("")}</ul></details>`:"";
    }
    function storyReportRows(items){
      return `<ul class="rel story-reports">${items.map(([kind,item,index])=>`<li><button data-rd="${kind}:${index}" data-wire-url="${E.esc(item.url||"")}">${E.esc(item.title)}</button>${storyMeta(item,false)}</li>`).join("")}</ul>`;
    }
    /* A news report opens in the Story reader (#event/... from here; the News list opens the panel route). Research items and bare
       source links keep a small source drawer. */
    function openStoryRoute(url){
      const href=window.MenaBriefings.wireHref(url);
      if(!href){E.toast("No source link for this item");return}
      if(location.hash.slice(1)===href.slice(1))return;
      location.hash=href;
    }
    function storyBackground(item,feed=E.siteFeed,compact=false){
      const data=feed?.storyBackground, match=data?.matches?.[item?.sourceId];
      if(!match||!item.sourceVersion||match[0]!==item.sourceVersion)return "";
      const entry=data.entries?.[match[1]];
      if(!entry||entry.guide!==item.theatre||!entry.text||!entry.refs?.length||!entry.refs.every(ref=>E.safeUrl(ref.url)))return "";
      const href=window.MenaTheatreGuides.guideHref(entry.guide,entry.chapter);
      if(!href)return "";
      const links=entry.refs.map(ref=>`<a href="${E.esc(ref.url)}" title="${E.esc(ref.title)}" target="_blank" rel="noopener">${E.esc(ref.publisher)} ↗</a>`).join(" · ");
      return `<details class="report-background"${compact?"":" open"}><summary>Background · ${E.esc(entry.title)}</summary><p>${E.esc(entry.text)}</p><small>Guide reviewed ${E.esc(entry.reviewed)} · ${links}</small><a href="${E.esc(href)}">Read the chapter →</a></details>`;
    }
    function sourceDetail(item,feed=E.siteFeed){
      const profile=feed?.sourceScores?.[item?.sourceId];
      if(!Number.isInteger(profile?.score))return '<p class="event-meta">Source score unavailable · <a href="trust/#method">Scoring criteria</a></p>';
      const {score,tier,risk,families}=profile;
      return `<details class="source-detail"><summary>Source score <b>${score}/100</b> · ${E.esc(item.source)}</summary>
        <p>Publisher tier ${E.esc(tier)} of 4 · Propaganda risk ${E.esc(risk)} · ${E.esc(families)} independent ${families===1?"outlet group":"outlet groups"}</p>
        <p>This measures source characteristics and breadth of reporting. It cannot verify the claim. <a href="trust/#method">Calculation</a></p></details>`;
    }
    function evidenceLink(url,label){
      return E.safeUrl(url)?`<a href="${E.esc(url)}" target="_blank" rel="noopener">${E.esc(label)} ↗</a>`:"";
    }
    function sourceRecord(url){
      if(!E.safeUrl(url))return null;
      const canonical=url.split(/[?#]/,1)[0];
      return E.PRIMARY_RECORDS[canonical]||Object.values(E.PRIMARY_RECORDS).find(([,recordUrl])=>recordUrl===canonical);
    }
    function eventPrimaryRecords(event){
      const records=new Map();
      for(const record of E.arr(event.ranked?.primaryRecords))if(E.safeUrl(record?.url))records.set(record.url,[String(record.label||"Primary record"),record.url]);
      for(const report of event.items){
        const record=sourceRecord(report.url);
        if(record)records.set(record[1],record);
      }
      return [...records.values()];
    }
    function primaryEvidence(url){
      const record=sourceRecord(url);
      return record?evidenceLink(record[1],record[0]):"";
    }
    function openStoryFrom(trigger){
      const key=trigger.dataset.rd,url=trigger.dataset.wireUrl;
      if(url){E.openUrl(url,trigger.textContent.trim());return}
      const [kind,i]=key.split(":");
      if(kind==="n"){const x=E.news[+i];if(x)openStoryRoute(x.url);return}
      E.openResearch(i);
    }
    return {feedEvent, cachedFeedEventId, publisherPreview, newsUpdate, citedIn, storyMeta, storyActions, storyReferences, storyReportRows, openStoryRoute, storyBackground, sourceDetail, evidenceLink, sourceRecord, eventPrimaryRecords, primaryEvidence, openStoryFrom};
  }
  const api={create};
  if(typeof module==="object"&&module.exports)module.exports=api;
  if(root)root.MenaStoryHelpers=api;
})(typeof window!=="undefined"?window:null);
