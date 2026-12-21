// Keep observation time independent of fetch time and rule evaluation time.
(function(root){
  "use strict";
  const hour=3600000, day=24*hour;
  function freshness({value,observedAt,retained,frequency},now=Date.now()){
    if(!Number.isFinite(value))return "No data";
    const stamp=String(observedAt||"");
    const month=/^\d{4}-\d{2}$/.test(stamp);
    const dateOnly=/^\d{4}-\d{2}-\d{2}$/.test(stamp);
    const iso=month?stamp+"-01":stamp;
    const ms=Date.parse(iso);
    if(!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,10)!==iso.slice(0,10)||
       (!month&&!dateOnly&&!/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d\d:\d\d)$/.test(stamp)))return "Undated";
    if(ms>now)return "Future date";
    if(retained)return "Retained";
    if(frequency==="Delayed futures")return now-ms>hour?"Stale":"";
    // A chart month alone cannot date an intramonth threshold crossing.
    if(month)return "Month only";
    const limit=frequency==="Weekly survey"?7:3;
    return (dateOnly?Math.floor(now/day)*day:now)-ms>limit*day?"Stale":"";
  }

  function quote(last,next,now=Date.now()){
    if(Number.isFinite(next?.price)&&next.price>0&&Number.isFinite(next.at)&&next.at>0&&
       next.at*1000<=now&&(!last||next.at>=last.at))return next;
    return last?{...last,retained:true}:null;
  }
  function futures(q){
    return {label:"Brent futures",unit:"USD/bbl",source:"Yahoo Finance BZ=F",
      value:q?.price,observedAt:q?.at?new Date(q.at*1000).toISOString():"",
      frequency:"Delayed futures",retained:!!q?.retained,checkedAt:q?.checkedAt};
  }
  function evaluate(observation,now=Date.now()){
    const status=freshness(observation,now);
    return {...observation,status,checkedByRuleAt:now,usable:!status};
  }
  root.MenaObservations={freshness,quote,futures,evaluate};
})(globalThis);
