// Request-scoped citation numbers. Answer snapshots never look up a newer edition.
(function(root){
  "use strict";
  function valid(ref){
    if(!ref || typeof ref.t!=="string" || !ref.t.trim() || typeof ref.u!=="string" || /[\r\n]/.test(ref.u))return false;
    try{
      const url=new URL(ref.u);
      return url.protocol==="https:"&&!url.username&&!url.password;
    }catch{return false}
  }
  function pack(records,limit=60000){
    const refs=[];
    let context="SOURCE RECORDS (cite as [n]):";
    for(const record of records){
      if(!valid(record))continue;
      const {contextOnly,...snapshot}=record;
      const n=refs.length+1;
      const line="\n["+n+"] "+JSON.stringify({...snapshot,contextOnly});
      if(context.length+line.length>limit)continue;
      refs.push({...snapshot,n});
      context+=line;
    }
    return {context,refs};
  }
  function references(rows){
    return (Array.isArray(rows)?rows:[]).filter(r=>valid(r)&&Number.isSafeInteger(r.n)&&r.n>0);
  }
  function metadata(r){
    return [r.k,r.s||"Publisher unavailable",r.at?(r.dateRole||"Published")+" "+r.at:"Date unavailable",r.detail].filter(Boolean).join(" · ");
  }
  function copy(answer){
    const refs=references(answer.refs);
    if(!refs.length)return answer.a;
    return answer.a+"\n\n"+(answer.prompt?"Source records":"Cited sources")+"\n"+refs.map(r=>
      "["+r.n+"] "+r.t+"\n"+metadata(r)+"\n"+r.u).join("\n\n");
  }
  function cited(text,refs){
    const ids=new Set([...text.matchAll(/\[(\d+)\]/g)].map(m=>Number(m[1])));
    return references(refs).filter(r=>ids.has(r.n));
  }
  root.MenaEvidence={pack,references,metadata,copy,cited};
})(globalThis);
