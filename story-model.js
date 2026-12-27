/* Story model: turns one cluster of reports into the model story-card.js draws (severity, evidence, summary, impact chips,
   triage state), plus the Markets and Analysis "News moving this" lists built from it. News, Today, Markets and Analysis all call it,
   so the same story carries the same metadata on every surface. Moved out of index.html; create(E) reads page state through E. */
(function(root){
  // Select display rows without pooling sources, evidence or AI notes across events.
  // Keep the caller's relevance order and fill the limit after removing repeats.
  function distinct(rows,limit=rows.length){
    const kept=[],ids=new Set(),urls=new Set(),titles=new Map();
    const wire=root?.MenaWireClusters;
    for(const row of rows){
      if(kept.length>=limit)break;
      const lead=row.lead||row, event=row.ranked||row;
      const id=row.splitEvent ? null : event.incidentKey||lead.incidentKey||event.eventId||event.key||lead.eventKey;
      const key=wire?.headlineKey?.(lead)||lead.title;
      const prior=titles.get(key);
      if((id&&ids.has(id))||(lead.url&&urls.has(lead.url))||
        prior?.some(x=>wire?.sameHeadline?.(lead,x)))continue;
      if(id)ids.add(id);
      if(lead.url)urls.add(lead.url);
      if(prior)prior.push(lead);else titles.set(key,[lead]);
      kept.push(row);
    }
    return kept;
  }

  // Select the most relevant original inside each story before ranking stories.
  function references(groups,score,allowed,limit=12){
    const candidates=[];
    for(const {items,ranked} of groups){
      let lead,rank=-1;
      for(const item of items){
        if(!item.title||!allowed(item.url))continue;
        const points=score(item.title.toLowerCase());
        if(points>rank||(points===rank&&Date.parse(item.t)>Date.parse(lead.t))){
          lead=item;rank=points;
        }
      }
      if(lead)candidates.push({lead,ranked,rank});
    }
    candidates.sort((a,b)=>b.rank-a.rank||Date.parse(b.lead.t)-Date.parse(a.lead.t));
    return distinct(candidates,limit).map(({lead})=>lead);
  }
  // Association only. Never use a headline to change a price, score or probability.
  function alertMatch(row,metric,scenario){
    const [kind,id]=metric.split(":"),impact=row.impact||{};
    if(!id)return false;
    if(kind==="kpi")return impact.markets?.some(x=>x.id===id)===true;
    if(kind==="scen")return !!scenario&&impact.scenarios?.some(x=>x.set===scenario)===true;
    if(kind==="score")return (impact.countries||row.countries||[]).includes(id);
    if(kind==="choke"){
      const name={hormuz:/\bhormuz\b/i,babelmandeb:/\b(?:bab[ -](?:al[ -]|el[ -])?)?mand[ae]b\b/i,suez:/\bsuez\b/i}[id];
      return !!name&&name.test(row.title);
    }
    return false;
  }
  /* create(E): E exposes the page bindings these functions read (getters, so values are always current). */
  function create(E){
    function reportUpdate(row){
      return E.approvedNews(row)&&window.MenaNewsEvidence.visibleEventUpdate([row],E.feedEvent(row.eventKey),E.approvedNews,row);
    }
    function storySpark(items){
      const ts=items.map(x=>Date.parse(x.t)).filter(Number.isFinite).sort((a,b)=>a-b);
      if(ts.length<3)return null;
      const first=ts[0],span=Math.max(ts[ts.length-1]-first,60e3),out=new Array(E.SPARK_BUCKETS).fill(0);
      for(const t of ts)out[Math.min(E.SPARK_BUCKETS-1,Math.floor((t-first)/span*E.SPARK_BUCKETS))]++;
      const hours=Math.max(1,Math.round(span/36e5));
      return {buckets:out,title:`${ts.length} reports over ${hours<2?"about an hour":hours+" hours"}`};
    }
    function previewText(row){
      if(!row?.sourceId||row.approvedUpdate||!E.safeUrl(row.url))return "";
      const preview=E.siteFeed?.publisherPreviews?.[row.sourceId];
      const text=window.MenaStorySummary?.publisherText(preview?.[2]) ?? preview?.[2];
      return preview&&preview[0]===row.sourceVersion&&preview[1]===row.title&&typeof preview[2]==="string"&&
        (window.MenaWireClusters?.summaryMatches(row.title,text)??true)?E.tidyText(text):"";
    }
    function storyModel(c,{summary=true,reader=false}={}){
      const x=c.lead,r=c.ranked,th=r?.theatre&&E.TM[r.theatre]?r.theatre:x.theatre;
      const latest=(c.matchItems || c.items).reduce((m,y)=>Date.parse(y.t)>Date.parse(m)?y.t:m,x.t);
      const earliest=(c.matchItems || c.items).reduce((m,y)=>Date.parse(y.t)<Date.parse(m)?y.t:m,x.t);
      const outlets=[...new Set(c.items.map(E.outletName))];
      const coverage=window.MenaBriefings.wireHref(x.url);
      const eventKey=r?.eventId||E.cachedFeedEventId(x)||(coverage?E.canonicalWireUrl(x.url):"");
      // The collector's label is about the event's own headline. Under a report that reacts to it or tells another part (a filter can
      // hide the lead), neither that label nor the note on why the event matters applies.
      const raw=(!x.claimRole&&r?.evidence) || (c.items.every(y=>["state","partisan"].includes(y.label)) ? {status:"claimed",partisanOnly:true} : null);
      const evidence=window.MenaStoryCard.normalizeEvidence(raw);
      const ev=evidence&&E.EVIDENCE_WORD[evidence.status]?{...evidence,tip:E.evidenceTip(evidence),independent:evidence.independentCount}:null;
      const note = !E.siteFeed?.curatedOnly && r && !r.evidence?.contest ? window.MenaStoryReader?.supportedNote?.(r, c.items, E.safeUrl) : null;
      let text=null;
      if(summary&&!ev?.partisanOnly){
        const matches=row=>{const claim=E.approvedNews(row);
          return claim&&(window.MenaWireClusters?.summaryMatches(x.title,claim.text,row.title)??true)};
        const update=!c.splitEvent&&window.MenaNewsEvidence.visibleEventUpdate(c.items,E.feedEvent(x.eventKey),matches,x);
        const approved=update&&E.approvedNews(update);
        if(approved){const cites=window.MenaNewsEvidence.citations(update).map(s=>s.publisher.replace(/\s*\(via Google News\)$/i,""));
          text={text:approved.text,by:cites.length?cites.join(", "):"Reviewed update",claimId:approved.claimId,kind:"reviewed"}}
        else{
          const story=!c.kept&&!E.siteFeed?.curatedOnly?window.MenaStorySummary?.forRows(c.items,x):null;
          const preview=story?"":previewText(x);
          const kept=window.MenaStorySummary?.cleanStory(c.kept?.summary);
          const wire=story&&c.items.find(row=>row.url===story.url)?.reportingOrigin;
          if(story)text={text:E.tidyText(story.text),by:window.MenaStoryCard.publisherCredit(story.publisher,wire)+(story.note?` (${story.note})`:""),kind:"publisher"};
          else if(preview)text={text:preview,by:E.outletName(x),kind:"preview"};
          else if(kept&&window.MenaWireClusters?.summaryMatches?.(x.title,kept.text,kept.title||x.title)!==false)text={text:E.tidyText(kept.text),by:kept.publisher,kind:"publisher"};
        }
      }
      const countries=(r?.impact?.countries||r?.countries||[...new Set(c.items.flatMap(E.wireCountries))]).filter(id=>E.CNAME[id]);
      const chips=[];
      if(E.TM[th])chips.push({kind:"theatre",text:MenaTaxonomy.name(th,E.TM[th][1]),href:`#wires?theatre=${th}`,title:"Show this theatre in News"});
      const topic=E.topicOf(x.tag);
      if(window.MenaNewsState.TAGS.includes(topic)&&topic!=="All")chips.push({kind:"topic",text:E.topicLabel(x.tag),href:`#wires?topic=${encodeURIComponent(topic)}`,title:"Show this topic in News"});
      /* A theatre named after a country ("Iraq") must not repeat as a country chip. */
      const named=new Set(chips.map(chip=>chip.text.trim().toLowerCase()));
      for(const id of countries){
        if(chips.filter(chip=>chip.kind==="country").length>=2)break;
        if(named.has(String(E.CNAME[id]).trim().toLowerCase()))continue;
        chips.push({kind:"country",text:E.CNAME[id],href:`#wires?country=${id}`,title:"Show this country in News"});
      }
      const links=r&&window.MenaStoryLinks?window.MenaStoryLinks.for(r):null;
      const mk=links?.instruments[0];
      if(mk)chips.push({kind:"market",text:mk.label.replace(/ crude$/,""),href:mk.href,title:(mk.why?mk.why+". ":"")+"Open "+mk.label+" in Markets"});
      const sc=links?.scenarios[0];
      if(sc)chips.push({kind:"scenario",text:"Scenario: "+MenaTaxonomy.short(sc.set,sc.set),href:sc.href,title:sc.indicator?`${sc.indicator}: ${sc.direction==="lower"?"would lower":"would raise"}. Open the scenario`:"Open the scenario"});
      const records=E.eventPrimaryRecords(c);
      if(records.length)chips.push({kind:"primary",text:"Primary record",href:E.safeUrl(records[0][1])||"",title:records[0][0]});
      const related=new Set(c.items.map(item=>item.url));
      const research=E.reports.find(report=>E.arr(report.evidence).some(record=>related.has(record.url)));
      if(research)chips.push({kind:"research",text:"Related research",href:"#reports/"+research.id,title:"A deep dive cites this reporting"});
      const spark=storySpark(c.items);
      const watchRules=window.MenaWatchlist&&!window.MenaWatchlist.isEmpty()?[...new Set(window.MenaWatchlist.match(c.items.map(i=>i.title).join(". "),{theatre:th,countries,topic:E.topicOf(x.tag),label:x.label}).map(h=>h.label))]:[];
      const others=outlets.filter(o=>o!==E.outletName(x));
      return {key:c.kept?.localKey||E.itemKey(x),localKey:c.kept?.localKey,eventId:c.splitEvent?"":E.cachedFeedEventId(x),idx:E.news.indexOf(x),title:x.title,dispute:r?.evidence?.contestChecked||x.contested||c.kept||E.siteFeed?.coverage?.servedStale?null:window.MenaNewsEvidence?.dispute?.(x,E.siteFeed?.items)||null,url:x.url,href:reader&&coverage&&eventKey&&!c.splitEvent?E.NV.storyHref(eventKey):coverage||"",
        theatre:E.TM[th]?{id:th,name:MenaTaxonomy.name(th,E.TM[th][1]),short:MenaTaxonomy.short(th,E.TM[th][1])}:null,topic:E.topicLabel(x.tag),
        sev:Number(r?.severity)||window.MenaStorylines?.severity(c)||0,summary:text,why:!ev?.partisanOnly&&!x.claimRole&&note?.why?E.tidyText(note.why):"",exposure:r?.exposure||"",evidence:ev,reports:c.kept?.total||c.items.length,outlets,independent:ev?.independent,
        time:latest,first:earliest,updated:c.items.length>1&&Date.parse(latest)-Date.parse(earliest)>10*60e3,
        spark:spark?.buckets,sparkTitle:spark?.title,chips,also:others.slice(0,3),alsoMore:Math.max(0,others.length-3),
        read:E.isRead(x),changed:!c.kept&&!c.splitEvent&&!!E.changesFor?.(x)?.length,isNew:!!E.isNew(latest),saved:E.isSaved(x),watch:!!E.kwHit(x)||watchRules.length>0,watchWhy:watchRules,mapHref:links?.map||"",lead:E.outletName(x)};
    }
    /* Stories whose collector-computed impact touches something (an instrument, a scenario set): every tab lists them with the same
       compact card, and each opens the same reader. The tail names what the story touches, as links back into that tab. */
    function storiesWhere(pred,limit=5,maxAgeH=96){
      const cutoff=Date.now()-maxAgeH*36e5;
      return distinct(E.wireEvents().filter(c=>c.ranked&&pred(c.ranked)&&Date.parse(c.ranked.last||c.lead.t)>=cutoff)
        .sort((a,b)=>Date.parse(b.ranked.last||0)-Date.parse(a.ranked.last||0)),limit);
    }
    function storyListHtml(list,empty,tail){
      return list.length?list.map(c=>storyCard(c,"compact",{showOutlet:true,tail:tail?tail(c):""})).join(""):`<li class="empty">${E.esc(empty)}</li>`;
    }
    const MARKET_RE=/\b(?:brent|crude|oil|opec|barrels?|tankers?|hormuz|shipping|vessel|lng|gas|wheat|grain|gold|rates?|central bank|fed|inflation|stocks?|equit\w*|markets?|sanctions?|exports?|pipeline|refiner\w*|freight|war-?risk|currency|pound|rial|gdp|debt|bonds?|sukuk|ipo|banks?|trade)\b/i;
    const MARITIME_RE=/\b(?:tanker|vessel|ship\w*|lng|hormuz|strait|port|maritime|sea|gulf of oman|red sea|aden)\b/i;
    const isMarketStory=r=>{
      const mk=E.arr(r.impact?.markets);
      if(!mk.length)return false;
      return ["Energy","Shipping","Markets"].includes(r.tag)||r.theatre==="hormuz"||MARKET_RE.test(r.title||"")||mk.some(m=>m.id!=="brent");
    };
    function renderMarketNews(){
      const panel=E.$("marketNews");if(!panel)return;
      const list=storiesWhere(isMarketStory,Infinity).sort((a,b)=>{
        const sa=(Number(a.ranked?.severity)>=3?1:0)+(MARKET_RE.test(a.ranked?.title||"")?1:0);
        const sb=(Number(b.ranked?.severity)>=3?1:0)+(MARKET_RE.test(b.ranked?.title||"")?1:0);
        return sb-sa||Date.parse(b.ranked?.last||0)-Date.parse(a.ranked?.last||0);
      }).slice(0,5);
      panel.hidden=!list.length;
      if(!list.length)return;
      const html=storyListHtml(list,"",c=>`<span class="sc-links">${window.MenaStoryLinks.for(c.ranked).instruments.slice(0,2).map(i=>E.chipLink(i.href,i.label,i.why||"")).join("")}</span>`);
      const box=E.$("marketNewsList");if(box.innerHTML!==html)box.innerHTML=html;
    }
    function renderScenarioNews(){
      const panel=E.$("scNews");if(!panel)return;
      const set=E.scenSel,want=(window.__scenarioRoute?.set===set?window.__scenarioRoute.indicator||"":"").toLowerCase();
      const validScenChip=(c,x)=>!(x.indicator==="Tankers struck"&&!MARITIME_RE.test(c.ranked?.title||""));
      const relevant=r=>E.arr(r.impact?.scenarios).filter(x=>x.set===set&&validScenChip({ranked:r},x));
      const matches=c=>!!want&&relevant(c.ranked).some(x=>String(x.indicator||"").toLowerCase()===want);
      const list=storiesWhere(r=>relevant(r).length,Infinity,24*14)
        .sort((a,b)=>Number(matches(b))-Number(matches(a))).slice(0,5);
      panel.hidden=!list.length;
      if(!list.length)return;
      const th=window.MenaTaxonomy.data.theatres.find(t=>t.scenario===set);
      E.$("scNewsAll").href=th?`#wires?theatre=${th.id}`:"#wires";
      E.$("scNewsAll").textContent=th?`All ${MenaTaxonomy.short(th.id,th.id)} stories`:"All stories";
      const html=storyListHtml(list,"",c=>`<span class="sc-links">${window.MenaStoryLinks.for(c.ranked).scenarios.filter(x=>x.set===set&&validScenChip(c,x)).slice(0,2).map(x=>E.chipLink(x.href,x.indicator||"Scenario",x.direction==="lower"?"Would lower this indicator":"Would raise this indicator")).join("")}</span>`);
      const box=E.$("scNewsList");if(box.innerHTML!==html)box.innerHTML=html;
    }
    function renderTodayLinks(scopeArg){
      const WATCH_FEED={hormuz:{theatre:"hormuz"},redsea:{theatre:"redsea"},sanctions:{topic:"Sanctions"},levant:{theatre:"levant"}};
      const scope=typeof scopeArg==="string"?scopeArg:document.querySelector("[data-watch-scope][aria-pressed='true']")?.dataset.watchScope||"all";
      for(const a of document.querySelectorAll("[data-watch-wire-link]")){
        a.href=window.MenaStoryLinks.feedHref(WATCH_FEED[scope]||{});
        const name=scope==="all"||!WATCH_FEED[scope]?"":MenaTaxonomy.scopeLabel(scope,scope);
        a.textContent=name?`All ${name} stories`:"Full wire";
      }
      const country=E.$("countryNewsAll");
      if(country){country.href=E.ovCtry!=="all"&&E.CNAME[E.ovCtry]?window.MenaStoryLinks.feedHref({country:E.ovCtry}):"#wires";country.textContent=E.ovCtry!=="all"&&E.CNAME[E.ovCtry]?`All ${E.CNAME[E.ovCtry]} stories →`:"Full wire →"}
    }
    function storyCard(c,variant="row",extra={}){const {reader,...opts}=extra;return MenaStoryCard.render(storyModel(c,{summary:variant==="lead"||variant==="row",reader:!!reader}),{variant,...opts})}
    return {reportUpdate, storySpark, previewText, storyModel, storiesWhere, storyListHtml, renderMarketNews, renderScenarioNews, renderTodayLinks, storyCard};
  }
  const api={create,distinct,references,alertMatch};
  if(typeof module==="object"&&module.exports)module.exports=api;
  if(root)root.MenaStoryModel=api;
})(typeof window!=="undefined"?window:null);
