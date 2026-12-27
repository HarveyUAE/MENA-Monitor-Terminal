// The daily odds review and the longer-form analysis have separate clocks.
(function(root){
  "use strict";
  const list=x=>Array.isArray(x)?x:[];
  function background(set,format,now=Date.now()){
    const at=set.textAssessedAt;
    return "Background · "+(Date.parse(at)<=now&&format(at)||"date unavailable");
  }
  function stateSources(set,safeUrl,now=Date.now()){
    const refs=list(set.stateRefs);
    return set.currentState&&refs.length<=3&&refs.every(r=>safeUrl(r?.url)&&
      typeof r.title==="string"&&r.title.trim()&&typeof r.publisher==="string"&&r.publisher.trim()&&
      Date.parse(r.publishedAt)<=now)?refs:[];
  }
  // Never infer a case's rationale from the set-wide summary or an earlier log.
  function moves(set,safeUrl,now=Date.now()){
    const stamp=Date.parse(set.assessedAt),end=set.resolution?.date;
    if(!(stamp<=now)||set.resolution?.outcome||(end&&!(Date.parse(end)>now)))return [];
    const day=new Date(stamp).toISOString().slice(0,10);
    const change=list(set.changes).at(-1),history=list(set.history);
    const before=history.at(-2),after=history.at(-1);
    if(change?.d!==day||after?.d!==day||!(before?.d<day)||
       !Number.isFinite(Date.parse(before.d))||new Date(before.d).toISOString().slice(0,10)!==before.d)return [];
    const cases=list(set.cases),ids=new Set(cases.map(c=>c?.id));
    if(ids.size!==cases.length||cases.some(c=>!c?.id||after.p?.[c.id]!==c.prob))return [];
    for(const p of [before.p,after.p]){
      if(!p||Object.keys(p).length!==ids.size||cases.some(c=>!Number.isFinite(p[c.id])||p[c.id]<0||p[c.id]>100)||
         Math.abs(Object.values(p).reduce((a,b)=>a+b,0)-100)>1e-6)return [];
    }
    const changed=cases.filter(c=>before.p[c.id]!==c.prob),rows=list(change.moves);
    if(rows.length!==changed.length)return [];
    const result=[];
    for(const c of changed){
      const m=rows.find(row=>row?.id===c.id);
      if(!m||m.before!==before.p[c.id]||m.after!==c.prob||typeof m.note!=="string"||!m.note.trim())return [];
      const src=[...new Set(list(m.src).map(u=>safeUrl(u)))];
      if(!src.length||src.some(u=>!u))return [];
      result.push({id:c.id,note:m.note,src,label:m.before+"% to "+m.after+"%"});
    }
    return result;
  }
  root.MenaScenarioReview={background,moves,stateSources};
})(globalThis);
