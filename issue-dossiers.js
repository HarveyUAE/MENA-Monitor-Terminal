/* A short, source-linked reading list for a selected issue. */
(function(root){
  "use strict";
  const words = text => String(text || "").normalize("NFKC").toLowerCase()
    .match(/[\p{L}\p{N}\p{M}]+/gu) || [];
  const compact = text => String(text || "").replace(/\s+/g," ").trim();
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
        const date=[row.publishedAt,row.date,row.t].map(compact).find(value=>Number.isFinite(Date.parse(value)));
        return {row,date,time:Date.parse(date),url:safeUrl(row.url)};
      }).filter(entry=>entry.url && Number.isFinite(entry.time)).sort((a,b)=>b.time-a.time);
      const result=[];
      for(const {row,date,url} of dated){
        const key=canonicalUrl(url)||url, title=words(row.title).join(" ");
        const event=kind==="report"?row.eventKey:"";
        if(seenUrls.has(key)||seenTitles.has(title)||(event&&seenEvents.has(event)))continue;
        const plain=kind==="research"?compact(row.summary):"";
        const excerpt=plain.length>220?plain.slice(0,219).replace(/\s+\S*$/,"")+"…":plain;
        result.push({url,title:compact(row.title),date:date.slice(0,10),publisher:compact(row.org||row.source),
          excerpt, label:row.label==="advocacy"?"Advocacy":row.label==="background"?"Explainer":""});
        seenUrls.add(key);
        seenTitles.add(title);
        if(event)seenEvents.add(event);
        if(result.length===limit)break;
      }
      return result;
    }
    return {research:select(research,"research",3),reports:select(reports,"report",4)};
  }
  const api={build};
  if(typeof module==="object"&&module.exports)module.exports=api;
  if(root)root.MenaIssueDossiers=api;
})(typeof window!=="undefined"?window:null);
