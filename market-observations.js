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
  /* What a reader sees. An old quote is usually a closed market, not a fault, so it reads as the last price beside its date.
     Rules and checks keep the plain status. */
  const shownStatus=status=>status==="Stale"?"Last price":status;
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
    if(typeof date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(date))return NaN;
    const ms=Date.parse(date);
    return Number.isFinite(ms)&&new Date(ms).toISOString().slice(0,10)===date?ms:NaN;
  }
  const move=(from,to,rate=false)=>rate?(to[1]-from[1])*100:(to[1]/from[1]-1)*100;
  /* Futures sessions change over at 18:00 in New York, so a trade at 19:00 belongs to the next day's session. */
  const newYorkDay=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:"America/New_York"});
  const sessionDay=ms=>newYorkDay.format(new Date(ms+6*hour));
  /* A price's change on the close before its own session. The quote's own figure is good only while that session lasts:
     after it, the provider measures the same last trade from that day's settlement, which can turn a fall into a rise.
     The close kept with the quote comes first, since the daily history can still hold the expired contract. */
  function dayMove(row,now=Date.now()){
    const q=row.live,own=q&&sessionDay(q.at*1000);
    if(q&&own===sessionDay(now)&&Number.isFinite(q.change))return q.change;
    if(q?.previousClose>0)return (q.price/q.previousClose-1)*100;
    const last=comparison(row,"1");
    if(!last||row.namedHistory?.from>last.base[0]||q&&own!==row.points.at(-1)[0])return null;   // a new contract, or a trade after that day's close
    return last.change;
  }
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
  // Preserve the desk's date precision. Only a dated level can represent a CDS quote.
  function creditEvidence(entries,now=Date.now()){
    const rows=[],seen=new Set(),noSwap=[];
    let withheld=0,other=0;
    for(const c of entries){
      const m=/^(\d{4}-\d\d-\d\d)(?:\/(\d\d)| \((?:week of|approx[^()]*)\))?$/.exec(c?.date);
      const date=m?.[1],end=m?.[2]?date.slice(0,8)+m[2]:date;
      const stamp=dateStamp(date),through=dateStamp(end);
      const value=String(c?.value??"").trim(),cds=/\bCDS\b/i.test(c?.metric);
      if(!(stamp<=through&&through<=now)||!c.country||!c.metric||!value||
          cds&&(c.date!==date||Math.floor(now/day)*day-stamp>30*day||
          !/^\d+(?:\.\d+)?\s*bp(?:s)?\b/i.test(value)||/stale|not found/i.test(value))){
        withheld++;
        if(cds&&c.country)noSwap.push(c.country);else other++;
        continue;
      }
      const key=JSON.stringify([c.country,c.metric,c.date,value]);
      if(seen.has(key))continue;
      seen.add(key);
      rows.push({...c,value,stamp,cds});
    }
    return {rows:rows.sort((a,b)=>b.stamp-a.stamp),withheld,other,
      noSwap:[...new Set(noSwap)].filter(country=>!rows.some(r=>r.cds&&r.country===country))};   // countries with a default swap in the file and no current level
  }
  function issuanceEvidence(entries,now=Date.now()){
    const groups=new Map();
    const norm=x=>String(x??"").trim().replace(/\s+/g," ").toLowerCase();
    for(const d of entries){
      if(!(dateStamp(d?.date)<=now)||!norm(d.issuer)||!norm(d.type)||!(/^[A-Z]{3}$/.test(d.currency)))continue;
      const key=JSON.stringify([d.date,d.currency,...[d.issuer,d.type,d.tenor].map(norm)]);
      const size=price(d.size),prev=groups.get(key);
      groups.set(key,{...d,size:size>0&&(!prev||prev.size===size)?size:null,conflict:!!prev&&prev.size!==size});
    }
    const rows=[...groups.values()].sort((a,b)=>b.date.localeCompare(a.date));
    const usd=rows.filter(d=>d.currency==="USD"&&d.size!=null);
    return {rows,count:usd.length,total:usd.reduce((n,d)=>n+d.size,0),excluded:entries.length-rows.length};
  }
  // Generated from the collector's instrument and trading session definitions.
  const venues={
    "tasi":{"weekend":[5,6],"holidays":["2026-02-22","2026-09-23"],"close":"15:35","zone":"Etc/GMT-3","urls":{"Mubasher":["https://www.mubasher.info/markets/TDWL/","https://english.mubasher.info/markets/TDWL/"],"Yahoo Finance":["https://finance.yahoo.com/quote/%5ETASI.SR/history/"]}},
    "dfm":{"weekend":[0,6],"holidays":["2026-12-02"],"close":"15:15","zone":"Etc/GMT-4","urls":{"Mubasher":["https://www.mubasher.info/markets/DFM/","https://english.mubasher.info/markets/DFM/"],"Yahoo Finance":["https://finance.yahoo.com/quote/DFMGI.AE/history/"]}},
    "fadgi":{"weekend":[0,6],"holidays":["2026-12-02"],"close":"15:15","zone":"Etc/GMT-4","urls":{"Mubasher":["https://www.mubasher.info/markets/ADX/","https://english.mubasher.info/markets/ADX/"],"Yahoo Finance":["https://finance.yahoo.com/quote/FADGI.FGI/history/"],"Abu Dhabi Securities Exchange":["https://www.adx.ae/"]}},
    "qe":{"weekend":[5,6],"holidays":["2026-12-18"],"close":"13:45","zone":"Etc/GMT-3","urls":{"Mubasher":["https://www.mubasher.info/markets/DSM/","https://english.mubasher.info/markets/DSM/"],"Yahoo Finance":["https://finance.yahoo.com/quote/%5EGNRI.QA/history/"]}},
    "egx30":{"weekend":[5,6],"holidays":[],"close":"14:45","zone":"Africa/Cairo","urls":{"Mubasher":["https://www.mubasher.info/markets/EGX/","https://english.mubasher.info/markets/EGX/"],"Yahoo Finance":["https://finance.yahoo.com/quote/%5ECASE30/history/"]}},
    "kw_premier":{"weekend":[5,6],"holidays":["2026-02-25","2026-02-26","2026-03-01"],"close":"13:45","zone":"Etc/GMT-3","urls":{"Mubasher":["https://www.mubasher.info/markets/KSE/indices/01","https://english.mubasher.info/markets/KSE/indices/01"],"Yahoo Finance":["https://finance.yahoo.com/quote/%5EBKP.KW/history/","https://finance.yahoo.com/quote/BKP.KW/history/"]}},
    "kw_all":{"weekend":[5,6],"holidays":["2026-02-25","2026-02-26","2026-03-01"],"close":"13:45","zone":"Etc/GMT-3","urls":{"Mubasher":["https://www.mubasher.info/markets/KSE/","https://english.mubasher.info/markets/KSE/"],"Yahoo Finance":["https://finance.yahoo.com/quote/%5EBKA.KW/history/","https://finance.yahoo.com/quote/BKA.KW/history/"]}},
    "msx30":{"weekend":[5,6],"holidays":[],"close":"14:30","zone":"Etc/GMT-4","urls":{"Mubasher":["https://www.mubasher.info/markets/MSM/","https://english.mubasher.info/markets/MSM/"],"Yahoo Finance":["https://finance.yahoo.com/quote/%5EMSX30/history/","https://finance.yahoo.com/quote/MSX30.OM/history/"]}},
    "bhb":{"weekend":[5,6],"holidays":["2026-12-16","2026-12-17"],"close":"13:30","zone":"Etc/GMT-3","urls":{"Mubasher":["https://www.mubasher.info/markets/BB/","https://english.mubasher.info/markets/BB/"],"Yahoo Finance":["https://finance.yahoo.com/quote/%5EBHSEASI/history/","https://finance.yahoo.com/quote/BAX.BH/history/"]}}
  };
  // The last close before the war, checked on 28 Dec 2026 against the source named here (docs/market-verification.md).
  const WFE="https://focus.world-exchanges.org/issue/may-2026/market-statistics";
  const preWar={
    tasi:["2026-02-26",10709.04,"Arab News","https://www.arabnews.com/finance/closing-bell-saudi-main-index-closes-in-red-at-10709-2634540"],
    dfm:["2026-02-27",6503.5,"Dubai Financial Market","https://www.dfm.ae/the-exchange/statistics-reports/historical-data/dfmgi"],
    fadgi:["2026-02-27",10453.88,"World Federation of Exchanges",WFE],
    qe:["2026-02-26",11055.18,"Wasata","https://www.wasata.qa/wp-content/uploads/2026/03/QSE-Daily-Market-Update-26-February-2026.pdf"],
    egx30:["2026-02-26",49212.83,"The Egyptian Exchange","https://www.egx.com.eg/get_pdf.aspx?ID=54278&Lang=ENG"],
    msx30:["2026-02-26",7393.37,"Wasata","https://www.wasata.qa/wp-content/uploads/2026/03/QSE-Daily-Market-Update-26-February-2026.pdf"],
    bhb:["2026-02-26",2060.72,"Bahrain Bourse","https://bahrainbourse.com/en/Publications/Bulletins/Monthly%20Bulletin/February%202026.pdf"],
    kw_premier:["2026-02-24",9155.77,"Boursa Kuwait","https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20260224"],
    kw_all:["2026-02-24",8572.31,"Boursa Kuwait","https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20260224"]
  };
  function session(id,stamp){
    const v=venues[id];
    return !!v&&Number.isFinite(stamp)&&!v.weekend.includes(new Date(stamp).getUTCDay())&&
      !v.holidays.includes(new Date(stamp).toISOString().slice(0,10));
  }
  function priorSession(id,stamp){
    if(!Object.hasOwn(venues,id)||!Number.isFinite(stamp))return null;
    do{stamp-=day}while(!session(id,stamp));
    return new Date(stamp).toISOString().slice(0,10);
  }
  function completed(id,stamp,now){
    if(!session(id,stamp)||stamp>now)return false;
    const v=venues[id];
    if(now-stamp>=day)return true;
    // Past midnight at the exchange, the dated session is over whatever the clock reads.
    if(new Intl.DateTimeFormat("en-CA",{timeZone:v.zone}).format(now)>new Date(stamp).toISOString().slice(0,10))return true;
    const clock=new Intl.DateTimeFormat("en-GB",{timeZone:v.zone,hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
    return clock.format(now)>=v.close;
  }
  /* How many trading days an exchange has finished since a close, up to now or to the end of another day. */
  function missedSessions(id,from,to=Date.now()){
    const end=typeof to==="string"?Date.parse(to+"T23:59:00Z"):to;let n=0;
    if(!Number.isFinite(dateStamp(from)))return Infinity;
    // An index with no trading hours on file counts Sunday to Thursday, the week most exchanges here keep.
    const over=stamp=>Object.hasOwn(venues,id)?completed(id,stamp,end):![5,6].includes(new Date(stamp).getUTCDay())&&end-stamp>=day;
    for(let stamp=dateStamp(from)+day;stamp<=end;stamp+=day)if(over(stamp))n++;
    return n;
  }
  function equityEvidence(row,now=Date.now()){
    const {id,date,value}=row,v=Object.hasOwn(venues,id)?venues[id]:null;
    const seen=new Set(),history=new Map();
    const validLevel=Number.isFinite(value)&&value>0&&dateStamp(date)<=now;
    if(!v)return {archive:[],last:null,prev:null,base:null,baseSource:null,baseUrl:null,validLevel};
    for(const point of Array.isArray(row.verifiedCloses)?row.verifiedCloses:[]){
      if(!Array.isArray(point))continue;
      const [d,n,provider,url]=point;
      if(seen.has(d)){history.delete(d);continue}
      seen.add(d);
      if(point.length===4&&d<=date&&Number.isFinite(n)&&n>0&&completed(id,dateStamp(d),now)&&
          Object.hasOwn(v.urls,provider)&&v.urls[provider].includes(url))history.set(d,point);
    }
    function match(d,n,prefix){
      const point=history.get(d),checked=Date.parse(row[prefix+"CheckedAt"]);
      return point&&point[1]===n&&point[2]===row[prefix+"Source"]&&point[3]===row[prefix+"Url"]&&
        checked<=now&&completed(id,dateStamp(d),checked)?[d,n]:null;
    }
    const last=row.closeStatus==="closed"&&!row.retained&&!["retained","unavailable"].includes(row.status)
      ?match(date,value,"close"):null;
    const prior=priorSession(id,dateStamp(date));
    const previous=last&&row.previousDate===prior?match(prior,row.previousClose,"previous"):null;
    const prev=previous&&Math.abs(value/previous[1]-1)<=.15?previous:null;
    // The desk's own figure must match the checked one, so a changed or mistyped baseline shows as missing.
    const anchor=row.preWarAnchor,known=Object.hasOwn(preWar,id)?preWar[id]:null;
    const base=known&&Array.isArray(anchor)&&anchor[0]===known[0]&&anchor[1]===known[1]&&known[0]===priorSession(id,dateStamp("2026-02-28"))?anchor:null;
    if(!last)history.delete(date);
    if(last&&!prev)history.delete(prior);
    return {last,prev,base,baseSource:base?known[2]:null,baseUrl:base?known[3]:null,archive:[...history.values()],validLevel};
  }

  root.MenaObservations={creditEvidence,issuanceEvidence,equityEvidence,exactValue,validRule,contractLabel,missedSessions,quoteStatus,shownStatus,freshness,quote,futures,evaluate,hormuzTransit,dateStamp,comparison,dayMove,eventStudy,quoteTime,price};
})(globalThis);
