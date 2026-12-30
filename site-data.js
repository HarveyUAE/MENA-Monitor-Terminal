/* Site data: the pure parts of the static-site data layer (moved out of index.html). deskDb gives the page a Firestore-shaped store over
   the published JSON snapshots; retainNews, editorialKeep and preferPublishedNews decide which reports stay on the wire; withWireBrief and
   withAiBrief merge the reviewed brief into the feed. The loaders that assign page state stay in index.html. create(E) reads page state through E. */
(function(root){
  /* create(E): E exposes the page bindings these functions read (getters, so values are always current). */
  function create(E){
    function deskDb(data, priorityColumn=null){
      let cols=data.cols||{};
      const watchers=[];
      const key=x=>String(x&&(x.t||x.date||x.published)||"");
      const subscribe=(column,notify)=>{
        const watcher={column,notify};
        watchers.push(watcher);
        if (column === priorityColumn) queueMicrotask(notify);
        else setTimeout(notify,0);
        return ()=>watchers.splice(watchers.indexOf(watcher),1);
      };
      return {
        doc:path=>({onSnapshot(cb){
          const [column,id]=path.split("/");
          return subscribe(column,()=>{
            const row=(cols[column]||[]).find(([k])=>k===id);
            cb({exists:!!row,data:()=>row?.[1],metadata:{fromCache:false}});
          });
        }}),
        collection:column=>({orderBy(){return this},limit(){return this},where(){return this},onSnapshot(cb){
          return subscribe(column,()=>{
            const docs=(cols[column]||[]).slice().sort((a,b)=>key(b[1]).localeCompare(key(a[1])))
              .map(([id,x])=>({id,data:()=>x}));
            cb({docs,metadata:{fromCache:false}});
          });
        }}),
        _push(next){
          const previous=cols;
          cols=next.cols||{};
          for(const {column,notify} of watchers){
            if(previous[column]===cols[column])continue;
            try{notify()}catch(error){console.warn("Could not update "+column,error)}
          }
        }
      };
    }
    function editorialKeep(title, source) {
      const supervisorySource = E.FINANCIAL_SUPERVISOR.test(source);
      const supervisoryTitle = E.FINANCIAL_SUPERVISOR.test(title) || /\b(?:ADGM|DIFC)\b/i.test(title);
      if ((supervisorySource || supervisoryTitle) && E.DISCIPLINARY_ACTION.test(title)) return false;
      if (E.ECONOMIC_STATECRAFT.test(title)) return true;
      if (E.ROUTINE_COMPLIANCE.test(title) || E.ROUTINE_COMPLIANCE.test(source)) return false;
      if (E.STRATEGIC_ECONOMICS.test(title)) return true;
      return !(supervisorySource || (supervisoryTitle && E.SUPERVISORY_ACTION.test(title)));
    }
    // Live-blog feeds can attach the text of a different update on the same page.
    function isLiveBlogReport(url){
      try{
        return /\/live(?:\/|$)|(?:^|[/_-])live[-_]?(?:blogs?|updates?)(?=[/_-]|$)/i.test(new URL(url).pathname);
      }catch{return false}
    }
    function retainNews(item){
      if(window.MenaEnglish.sportsFeature?.(item?.title)||!window.MenaEnglish.text(item?.title)||!item.title||E.GENERIC_WIRE_HEADLINE.test(item.title.trim())||!editorialKeep(item.title,item.source||item.org||""))return [];
      if(item.theatre&&window.MenaTaxonomy&&MenaTaxonomy.canon(item.theatre)!==item.theatre)item={...item,theatre:MenaTaxonomy.canon(item.theatre)};
      if(item.summary&&(isLiveBlogReport(item.url)||!window.MenaEnglish.text(item.summary)))item={...item,summary:""};
      return [item.tag==="Regulation"?{...item,tag:publisherTag(item.title)}:item];
    }
    function publicReviewStatus(status){
      return status==="Awaiting human peer review"?"Automated, no human review":status;
    }
    // Share the published-wire request between the headline and situation workspaces.
    function readPublishedWire(){
      return window.menaSiteJson("data/feed.json",{maxAgeMs:15e3});
    }
    async function preferPublishedNews(){
      const feed=await readPublishedWire();
      return Boolean((feed||E.siteFeed)?.curatedOnly);
    }
    function canonicalWireUrl(value){
      if(!E.safeUrl(value))return "";
      try{
        const url=new URL(value);
        for(const key of [...url.searchParams.keys()]){
          if(/^(utm_|at_)/i.test(key))url.searchParams.delete(key);
        }
        url.hash="";
        return url.href;
      }catch{return ""}
    }
    // brief: it replaces the desk brief for the same date. Drafts older than two days are ignored.
    function wireClaims(ids){
      const claims=new Map(E.arr(E.siteFeed?.items).filter(row=>E.approvedNews(row)).map(row=>[row.approvedUpdate.claimId,row]));
      return E.arr(ids).flatMap(id=>claims.has(id)?[claims.get(id)]:[]);
    }
    // The headlines that lead Today, for a day whose AI brief was not written: each with its outlet, in the outlet's words.
    function topBrief(top,read){
      const at=Date.parse(top?.lastSuccessfulCheck),now=Date.now();
      if(top?.version!==1||!(now-at<3*E.HOUR&&at-now<5*6e4))return null;
      const items=E.arr(E.siteFeed?.items),byUrl=new Map(items.map(row=>[row.url,row]));
      const sources=[],points=[],cite=(name,title,url)=>sources.push({t:name+" · "+title,url})-1;
      for(const row of E.arr(top.rows)){
        let url="";
        try{url=decodeURIComponent(String(row.href||"").split("#event/wire/")[1]||"")}catch{}
        if(row.caution||byUrl.get(url)?.contested||!row.title||!E.safeUrl(url)||!(now-Date.parse(row.last)<24*E.HOUR))continue;
        const host=new URL(url).hostname.replace(/^www\./,"");
        // A Google News address does not name the outlet.
        const name=byUrl.get(url)?.source||(host==="news.google.com"?"":host),s=[cite(name||"Report",row.title,url)];
        const denial=!top.contestChecked&&window.MenaNewsEvidence?.dispute?.({title:row.title,at:row.last},items);
        if(denial){s.push(cite(denial.source,denial.title,denial.url));sources.at(-1).denial=true}   // not a further report
        points.push({t:(name?name+": ":"")+String(row.title).trim().replace(/([^.?!…])$/,"$1.")+(denial?" Another report disputes this.":""),s});
      }
      if(points.length<3)return null;
      return {date:E.calendarDate(new Date(at)),title:"Regional wire brief",wire:true,generatedAt:top.lastSuccessfulCheck,
        bottomLine:`${points.length} leading headlines reported in the past 24 hours, ranked as on Today.${read?" No AI brief has been written for this day yet.":""}`,sections:[{h:"Leading headlines",points}],sources};
    }
    const written=([,b])=>!b?.wire&&b?.bottomLine&&E.arr(b.sections).length;
    const early=(rows,time)=>{const at=Date.parse(time);
      return new Date(at+4*E.HOUR).getUTCHours()<6&&rows.some(row=>row[0]===E.calendarDate(new Date(at-24*E.HOUR))&&written(row))};
    // `read`: the AI brief's own file was read in this session, so its absence is known and not guessed.
    function withTopBrief(D,top,read=false){
      const brief=D?.cols&&topBrief(top,read),rows=D?.cols?.briefs||[];
      // A brief that a model or a person wrote for the day stands; only the short source-only list gives way.
      if(!brief||rows.some(row=>row[0]===brief.date&&written(row)))return D;
      // The day's AI brief is due from 05:00 Dubai (daily-brief.yml). Until it can be there, yesterday's stays in front.
      const others=rows.filter(([id])=>id!==brief.date);
      if(early(others,brief.generatedAt))return {...D,cols:{...D.cols,briefs:others}};
      return {...D,cols:{...D.cols,briefs:[[brief.date,brief],...others]}};
    }
    function withWireBrief(D){
      const from=E.siteFeed?.lastSuccessfulCheck;
      if(!D?.cols||!from||Date.now()-Date.parse(from)>48*E.HOUR)return D;
      const items=wireClaims(E.siteFeed.briefClaimIds);
      if(!items.length)return D;
      const date=E.calendarDate(new Date(from));
      // A full brief for the day (the desk's or the AI daily brief) stands; the reviewed-claims list only fills a
      // day that has none. Before, one reviewed claim could replace the whole day's brief with a one-line stub.
      if((D.cols.briefs||[]).some(([id,b])=>id===date&&b?.bottomLine&&E.arr(b.sections).length))return D;
      if(early(D.cols.briefs||[],from))return D;
      const sources=[];
      const points=items.map(row=>({t:row.approvedUpdate.text,s:window.MenaNewsEvidence.citations(row).map(ref=>{
        const idx=sources.length;
        sources.push({t:ref.publisher+" · "+ref.title,url:ref.url,claimId:row.approvedUpdate.claimId});
        return idx;
      })}));
      const brief={date,title:"Regional wire brief",wire:true,generatedAt:from,bottomLine:"Source-attributed developments from the past 24 hours.",
        sections:[{h:"What changed",points}],sources};
      const rows=(D.cols.briefs||[]).filter(([id])=>id!==date);
      return {...D,cols:{...D.cols,briefs:[[date,brief],...rows]}};
    }
    function withAiBrief(D,ai){
      const b=ai?.brief;
      if(!D?.cols||!b||Date.now()-Date.parse(ai.generatedAt)>48*E.HOUR)return D;
      // An empty model identifies the source-only fallback in ai-brief.json.
      const model=String(ai.model??b.aiModel??"").trim();
      if(!model&&(D.cols.briefs||[]).some(([id,x])=>id===b.date&&!x?.wire&&x?.bottomLine&&E.arr(x.sections).length))return D;
      // The desk's edition of this same draft is the published copy: brief_odds.py keeps its scenario odds in step
      // with the scenario sets, so it wins over the raw draft it was made from.
      if((D.cols.briefs||[]).some(([id,x])=>id===b.date&&!x?.wire&&x?.generatedAt===ai.generatedAt&&x?.bottomLine))return D;
      const rows=(D.cols.briefs||[]).filter(([id])=>id!==b.date);
      const sources=E.arr(b.sources).map(row=>window.MenaEnglish.text(row.t)?row:
        {...row,t:window.MenaEnglish.text(String(row.t).split(":")[0])?String(row.t).split(":")[0]:"Source"});
      return {...D,cols:{...D.cols,briefs:[[b.date,{...b,sources,wire:!model,aiModel:model,generatedAt:ai.generatedAt}],...rows]}};
    }
    function publisherTag(title){
      if(/\b(sanction\w*|embargo|export controls?|asset freez\w*|OFAC|OFSI|shadow (?:fleet|banking))\b/i.test(title))return "Sanctions";
      if(/\b(strike\w*|attack\w*|missile\w*|drone\w*|intercept\w*|kill\w*|air defen[cs]e)\b/i.test(title))return "Conflict";
      if(/\b(tanker\w*|ship\w*|vessel\w*|Hormuz|blockade)\b/i.test(title))return "Shipping";
      if(/\b(oil|gas|OPEC|LNG)\b/i.test(title))return "Energy";
      if(E.STRATEGIC_ECONOMICS.test(title)||/\b(bank\w*|sukuk|IPO|rate (?:cut|hike)|default|downgrade)\b/i.test(title))return "Markets";
      if(/\b(famine|hunger|starv\w*|displace\w*|refugee\w*|humanitarian)\b/i.test(title))return "Humanitarian";
      if(/\b(talks|ceasefire|negotiat\w*|envoy|mediat\w*|truce|summit|accord|treaty)\b/i.test(title))return "Negotiations";
      if(/\b(minister\w*|embassy|ambassador|election\w*|parliament|cabinet|government|president|crown prince|emir|king)\b/i.test(title))return "Politics";
      return "Other";
    }
    return {deskDb, editorialKeep, isLiveBlogReport, retainNews, publicReviewStatus, readPublishedWire, preferPublishedNews, canonicalWireUrl, wireClaims, withWireBrief,withTopBrief, withAiBrief, publisherTag};
  }
  // Older editions have no case IDs. Bind odds to a named case in the same clause.
  // A figure for physical throughput elsewhere in the paragraph is not a forecast.
  const redSeaCases=["Red Sea export crisis","Saudi–Houthi truce","Contained attrition"];
  function quotesCase(text,name){
    if(typeof text!=="string"||typeof name!=="string"||!name.trim())return false;
    const normal=s=>s.toLowerCase().replace(/[–—-]/g," ").replace(/\s+/g," ");
    const key=normal(name).trim();
    return normal(text).split(/[;!?]|\.(?=\s|$)/).some(clause=>{
      const i=clause.indexOf(key);
      if(i<0 || /\w/.test(clause.charAt(i-1)) || /\w/.test(clause.charAt(i+key.length)))return false;
      const before=clause.slice(0,i), after=clause.slice(i+key.length);
      if(/\b(?:100|\d{1,2})(?:\.\d+)?\s*(?:%|per\s*cent\b)\s+(?:chance|probability|likelihood|odds) (?:of|that) (?:a |an |the )?$/.test(before))return true;
      const odds=after.match(/\b(?:100|\d{1,2})(?:\.\d+)?\s*(?:%|per\s*cent\b)/);
      if(!odds)return false;
      const link=after.slice(0,odds.index).trim();
      if(/^(?:scenario )?(?:,? ?at(?: a)?|is|remains at|stands at|holds at|rose to|fell to|rises to|falls to|moves to|:|\()?$/.test(link))return true;
      return link.length<100 && /(?:\(|\bat(?: a)?)$/.test(link) &&
        /\b(?:chance|odds|likely|unlikely|probable|probability|likeliest|persists)\b/.test(link);
    });
  }
  // Legacy (s: [...]) annotations refer to intermediate points, not published source IDs.
  function prepareBrief(b){
    const clean=t=>String(t||"").replace(/\(\s*s\s*:\s*\[[^\]]*\]\s*\)/gi,"").trim();
    const qualify=t=>{
      if(typeof t!=="string" || /\bIran(?:['’]s)? (?:base case|(?:armed )?stalemate)\b/i.test(t))return t;
      return t.split(/(?<=[.!?])(?=\s)/).map(line=>{
        if(!redSeaCases.some(name=>quotesCase(line,name)))return line;
        return line.replace(/^(\s*)(There|An?|Under|The)?\b/,(_,space,first)=>space+"Assuming the Iran base case, "+(first||"").toLowerCase());
      }).join("");
    };
    const copy={...b};
    for(const key of ["watch","questions"])if(Array.isArray(b[key]))copy[key]=b[key].map(clean);
    for(const key of ["title","bottomLine","onePara","change"])if(b[key])copy[key]=qualify(b[key]);
    if(Array.isArray(b.keyJudgments))copy.keyJudgments=b.keyJudgments.map(j=>({...j,t:qualify(j.t)}));
    return copy;
  }
  // Short-lived reading queue only. Never change country grades or fire a rule notification.
  function pendingReports(events,now=Date.now()){
    const seen=new Set(), out=[];
    for(const e of Array.isArray(events)?events:[]){
      const at=Date.parse(e?.newFactAt||e?.first), proof=e?.evidence;
      if(!Number.isFinite(at)||at>now||now-at>=6*3600000||!e.title||!e.eventId||
         e.digestEligible!==true||!(e.severity>=4)||!proof||proof.official||proof.partisanOnly||globalThis.MenaStoryCard?.normalizeEvidence?.(proof,e.title)?.ukmto||
         !["claimed","attributed","reported","single","unconfirmed"].includes(proof.status))continue;
      const key=e.incidentKey||e.eventId;
      if(seen.has(key))continue;
      seen.add(key);
      out.push({event:e,expires:at+6*3600000});
      if(out.length===3)break;
    }
    return out;
  }
  const api={create,prepareBrief,quotesCase,pendingReports};
  if(typeof module==="object"&&module.exports)module.exports=api;
  if(root)root.MenaSiteData=api;
})(typeof window!=="undefined"?window:null);
