/* A short, source-linked reading list for a selected issue. */
(function(root){
  "use strict";
  const words = text => String(text || "").normalize("NFKC").toLowerCase()
    .match(/[\p{L}\p{N}\p{M}]+/gu) || [];
  const compact = text => String(text || "").replace(/\s+/g," ").trim();
  function breakdown(rows){
    const publishers = rows.map(row=>row.publisher.normalize("NFKC").toLowerCase());
    return {
      publishers:new Set(publishers.filter(Boolean)).size,
      unknownPublishers:publishers.filter(name=>!name).length,
      earliest:rows.at(-1)?.date || "",
      latest:rows[0]?.date || "",
    };
  }
  function build({theatre="",topic="",research=[],reports=[],matchesTheatre,safeUrl,canonicalUrl}){
    const query = words(topic);
    if(!theatre && !query.length)return null;
    const matches = row => {
      if(theatre && !matchesTheatre(row,theatre))return false;
      const terms = new Set(words([row.title,row.tag,...(Array.isArray(row.topics)?row.topics:[])].join(" ")));
      return query.every(term=>terms.has(term));
    };
    const seenUrls=new Set(), seenTitles=new Set(), seenEvents=new Set();
    function select(rows,kind,limit){
      const dated=rows.filter(row=>row?.title && matches(row)).map(row=>{
        const time=[row.publishedAt,row.date,row.t].map(value=>Date.parse(compact(value))).find(Number.isFinite);
        return {row,time,url:safeUrl(row.url)};
      }).filter(entry=>entry.url && Number.isFinite(entry.time)).sort((a,b)=>b.time-a.time);
      const result=[];
      for(const {row,time,url} of dated){
        const key=canonicalUrl(url)||url, title=words(row.title).join(" ");
        const event=kind==="report"?row.eventKey:"";
        if(seenUrls.has(key)||seenTitles.has(title)||(event&&seenEvents.has(event)))continue;
        const plain=kind==="research"?compact(row.summary):"";
        const excerpt=plain.length>220?plain.slice(0,219).replace(/\s+\S*$/,"")+"…":plain;
        const publisher=(compact(row.org)||compact(row.source)).replace(/\s*\(via Google News\)$/i,"");
        result.push({url,title:compact(row.title),date:new Date(time).toISOString().slice(0,10),publisher,
          excerpt, label:row.label==="advocacy"?"Advocacy":row.label==="background"?"Explainer":""});
        seenUrls.add(key);
        seenTitles.add(title);
        if(event)seenEvents.add(event);
        if(result.length===limit)break;
      }
      return result;
    }
    const curated=select(research,"research",3),linked=select(reports,"report",4);
    return {research:curated,reports:linked,breakdown:{research:breakdown(curated),reports:breakdown(linked)}};
  }
  const api={build};
  if(typeof module==="object"&&module.exports)module.exports=api;
  if(root)root.MenaIssueDossiers=api;
})(typeof window!=="undefined"?window:null);
