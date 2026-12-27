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

  function matchesSymbol(key,q){
    if(q?.symbol===key+(["EGP","ILS","TRY"].includes(key)?"=X":"=F"))return true;
    const named=/^(BZ|NG)([FGHJKMNQUVXZ])(\d\d)\.NYM$/.exec(q?.symbol);
    if(!named||named[1]!==key)return false;
    const month="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")["FGHJKMNQUVXZ".indexOf(named[2])];
    return q.contract===month+" 20"+named[3];
  }
  function contractLabel(q){
    const inferred=q.contractBasis==="price-match"||(!q.contractBasis&&/^(HG|SI|KC|CC)=F$/.test(q.symbol));
    return q.contract?String(q.contract)+(inferred?" (inferred)":""):"";
  }
  function quote(last,next,now=Date.now(),key){
    const valid=q=>(!key||matchesSymbol(key,q))&&Number.isFinite(q?.price)&&q.price>0&&
      Number.isFinite(q.at)&&q.at>0&&q.at*1000<=now;
    if(!valid(last))last=null;
    if(valid(next)&&(!last||next.at>=last.at))return next;
    return last?{...last,retained:true}:null;
  }
  function quoteStatus(q,now=Date.now()){
    if(!q)return "No data";
    // Thin trading in Dutch gas allows six hours between quotes.
    if(q.symbol==="TTF=F"&&!q.retained&&now>=q.at*1000&&now-q.at*1000<6*hour)return "";
    return freshness(futures(q),now);
  }
  function futures(q){
    return {label:"Brent futures",unit:"USD/bbl",source:"Yahoo Finance",
      value:q?.price,observedAt:q?.at?new Date(q.at*1000).toISOString():"",
      frequency:"Delayed futures",contract:q&&contractLabel(q),retained:!!q?.retained,checkedAt:q?.checkedAt};
  }
  /* Quotes, charts and price tables all give the time in Dubai, so one reading never shows two clock times. */
  const dubaiDay=new Intl.DateTimeFormat("en-GB",{day:"numeric",month:"short",timeZone:"Asia/Dubai"});
  const dubaiClock=new Intl.DateTimeFormat("en-GB",{hour:"2-digit",minute:"2-digit",timeZone:"Asia/Dubai"});
  function quoteTime(ms,now=Date.now()){
    if(!Number.isFinite(ms)||!Number.isFinite(+new Date(ms))||ms<=0)return "";
    const day=dubaiDay.format(ms);
    return (day===dubaiDay.format(now)?"":day+", ")+dubaiClock.format(ms)+" Dubai";
  }
  /* A figure stored as text ("20.93") is still a figure. Anything else is not a price. */
  function exactValue(value){
    if(typeof value!=="string")return price(value);
    const m=/^([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(bn|b|m|k)?$/i.exec(value.trim().replace("−","-"));
    return m?price(Number(m[1].replaceAll(",",""))*({bn:1e9,b:1e9,m:1e6,k:1e3}[m[2]?.toLowerCase()]||1)):null;
  }
  function validRule(rule){
    return [">",">=","<","<="].includes(rule?.op)&&price(rule.value)!=null;
  }
  function price(value){
    const number=typeof value==="string"&&/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value.trim())?Number(value):value;
    return Number.isFinite(number)?number:null;
  }
  function evaluate(observation,now=Date.now()){
    const status=freshness(observation,now);
    return {...observation,status,checkedByRuleAt:now,usable:!status};
  }
  function hormuzTransit(kpi, sources){
    const evidence=(sources||[]).find(row=>row.url&&row.url===kpi.url&&
      row.source===kpi.source&&String(row.value)===String(kpi.value)&&
      /^per day, /i.test(row.unit)&&/tanker/i.test(row.scope));
    const daily=/^\s*(?:\/day|per day|tankers\/day)\s*$/i.test(kpi.unit);
    return {
      unit:daily?"tankers/day":kpi.unit,
      period:evidence?.unit.replace(/^per day, /i,""),
      method:evidence?.scope,
      baseline:evidence?.baseline || "No like-for-like baseline published",
      qualified:/^[~≈<>≤≥]|\+$|\d\s*[–—-]\s*\d/.test(String(kpi.value).trim())
    };
  }
  function dateStamp(date){
    if(!/^\d{4}-\d{2}-\d{2}$/.test(date))return NaN;
    const ms=Date.parse(date);
    return Number.isFinite(ms)&&new Date(ms).toISOString().slice(0,10)===date?ms:NaN;
  }
  const move=(from,to,rate=false)=>rate?(to[1]-from[1])*100:(to[1]/from[1]-1)*100;
  const horizons=[["1","1D"],["7","1W"],["30","1M"],["ytd","YTD"],["365","1Y"],["war","Pre-war"]];
  /* What a change column measures, in one sentence. word: "close" or "reading". */
  const periodNote=(period,word)=>({
    "1":`1D compares the latest ${word} with the one before it.`,
    "7":`1W compares the latest ${word} with the last one at least 7 days earlier.`,
    "30":`1M compares the latest ${word} with the last one at least 30 days earlier.`,
    ytd:`YTD compares the latest ${word} with the last one of the previous year.`,
    "365":`1Y compares the latest ${word} with the last one at least 365 days earlier.`,
    war:`Pre-war compares the latest ${word} with the last one on or before 27 Feb 2026.`,
  })[period]||"";
  function comparison(row,period){
    const latest=row.points.at(-1);
    const latestDate=dateStamp(latest?.[0]);
    if(!Number.isFinite(latestDate)||!Number.isFinite(latest[1])||row.labels?.[latest[0]])return null;
    let base=row.prewar;
    if(period==="ytd"){
      const year=Number(latest[0].slice(0,4));
      const target=Date.UTC(year-1,11,31);
      base=row.monthly?row.points.find(([d])=>d===String(year-1)+"-12-01"):
        row.points.findLast(([d])=>dateStamp(d)<=target&&dateStamp(d)>=target-4*day);
    }else if(period!=="war"){
      if(!["1","7","30","365"].includes(period))return null;
      const days=Number(period);
      if(row.monthly&&days<30)return null;
      const target=latestDate-days*day;
      if(row.monthly){
        const dt=new Date(latestDate);
        const month=dt.getUTCMonth()-(days===30?1:12);
        base=row.points.find(([d])=>dateStamp(d)===Date.UTC(dt.getUTCFullYear(),month,1));
      }else{
        const earliest=days===1?latestDate-4*day:target-4*day;
        base=row.points.findLast(([d])=>dateStamp(d)<=target&&dateStamp(d)>=earliest);
      }
    }
    const baseDate=dateStamp(base?.[0]);
    if(!Number.isFinite(baseDate)||baseDate>=latestDate||!Number.isFinite(base[1])||
       row.labels?.[base[0]]||(!row.rate&&base[1]<=0))return null;
    if(period==="war"&&(row.monthly?base[0]!=="2026-01-01":base[0]>"2026-02-27"))return null;
    const change=move(base,latest,row.rate);
    return Number.isFinite(change)?{base,latest,change}:null;
  }
  const eventWindows=[0,1,7];
  function eventStudy(row,date,today=new Date().toISOString().slice(0,10)){
    const anchor=dateStamp(date), asOf=dateStamp(today);
    if(row.monthly||!Number.isFinite(asOf)||!Number.isFinite(anchor)||anchor>asOf)return null;
    const points=row.points.filter(([d,v])=>Number.isFinite(v)&&(row.rate||v>0)&&dateStamp(d)<=asOf&&!row.labels?.[d]).sort(([a],[b])=>a.localeCompare(b));
    const base=points.findLast(([d,v])=>d<date&&dateStamp(d)>=anchor-4*day&&(row.rate||v>0));
    const results=eventWindows.map(offset=>{
      const target=anchor+offset*day;
      if(!base||target>asOf)return null;
      // Keep day zero distinct from day one. Later horizons may roll forward for closures.
      const end=target+(offset===0?0:3*day);
      const point=points.find(([d])=>dateStamp(d)>=target&&dateStamp(d)<=end);
      const change=point&&move(base,point,row.rate);
      return Number.isFinite(change)?{point,change}:null;
    });
    return {base,results};
  }
  root.MenaObservations={exactValue,validRule,contractLabel,quoteStatus,freshness,quote,futures,evaluate,hormuzTransit,dateStamp,horizons,periodNote,comparison,eventStudy,quoteTime,price};
})(globalThis);
