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
  // What the desk holds beyond the headlines: its current and disputed facts, and who depends on the Strait of Hormuz.
  // The words are the desk's, so the desk is named as the source and the link goes to the report behind them.
  const FACT_AGE=5*3600e3, FACTS=10;
  const STATUS={disputed:"Disputed: ",claimed:"Claimed by one side: ",corrected:"Corrected: "};
  function deskRecords(facts,exposure,question,now,relevance=()=>0){
    const out=[],made=Date.parse(facts?.generatedAt);
    if(facts?.version===1&&Array.isArray(facts.facts)&&now-made<=FACT_AGE&&made-now<=5*60e3)
      out.push(...facts.facts.filter(f=>f?.now&&Array.isArray(f.refs)&&f.refs[0]?.url)
        .map(f=>({f,score:relevance(f.topic+" "+f.theatre+" "+f.now)}))
        .sort((a,b)=>b.score-a.score||Date.parse(b.f.changedAt)-Date.parse(a.f.changedAt)).slice(0,FACTS)
        .map(({f})=>({k:"Desk fact",t:(STATUS[f.status]||"")+f.now,s:"MENA Monitor, from "+[...new Set(f.refs.map(r=>r.publisher))].join(", "),
          u:f.refs[0].url,at:f.changedAt,contextOnly:f.before?{earlier:f.before}:undefined})));
    if(exposure?.version===1&&/hormuz|strait|bypass|pipeline|chokepoint|exposed|exposure|\blng\b|oil exports?/i.test(question))
      out.push(...exposure.countries.map(c=>({k:"Structural exposure",s:exposure.source.publisher,u:exposure.source.url,at:exposure.asOf,dateRole:"Edition",
        t:c.name+": "+c.total.toFixed(2)+" "+exposure.unit+" of oil exports crossed the Strait of Hormuz in "+exposure.year+" ("+c.crude.toFixed(2)+
          " crude, "+c.products.toFixed(2)+" products). "+c.bypass+(c.lng?" "+c.lng:""),
        detail:exposure.year+" baseline, not current flows"})));
    return out;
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
  // Check one claim per line against the exact request snapshot. Matching tokens
  // cannot establish that a publisher's account is true or independently sourced.
  const amounts=text=>[...String(text).replace(/(\d),(?=\d{3}\b)/g,"$1").replace(/−/g,"-")
    .matchAll(/(?<![\d.])[-+]?\d+(?:\.\d+)?\s*(?:%|percent\b)?/gi)]
    .map(m=>m[0].trim().replace(/\s*(?:percent|%)$/i,"%"));
  /* The model is told to date its claims, and a record's date lives in its own field, not its headline. A date that matches
     a cited record (UTC or Dubai day) is therefore supported; any other date is left in place and checked like a figure. */
  const MONTH="jan feb mar apr may jun jul aug sep oct nov dec".split(" ");
  const DATE=/\b\d{4}-\d{2}-\d{2}(?:T[\d:.]+(?:Z|[+-]\d\d:\d\d)?)?|\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,?\s+(\d{4}))?\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4})\b)?/gi;
  const recordDays=r=>{
    const at=String(r.at||""),ms=Date.parse(at);
    if(!Number.isFinite(ms))return [];
    return at.includes("T")?[ms,ms+4*3600e3].map(t=>new Date(t).toISOString().slice(0,10)):[at.slice(0,10)];
  };
  function withoutCitedDates(body,cited){
    const days=cited.flatMap(recordDays);
    return body.replace(DATE,(match,d1,m1,y1,m2,d2,y2)=>{
      const day=d1||d2,month=m1||m2,year=y1||y2;
      const iso=month?"-"+String(MONTH.indexOf(month.toLowerCase())+1).padStart(2,"0")+"-"+day.padStart(2,"0"):match.slice(0,10);
      return days.some(x=>month?x.endsWith(iso)&&(!year||x.startsWith(year)):x===iso)?" ":match;
    });
  }
  // "Two tankers" in a headline supports "2 tankers" in the answer.
  const WORDS="zero one two three four five six seven eight nine ten eleven twelve".split(" ");
  const spelled=text=>(String(text).toLowerCase().match(/[a-z]+/g)||[]).map(w=>WORDS.indexOf(w)).filter(n=>n>0).map(String);
  function validate(text,records){
    const refs=references(records),byId=new Map(refs.map(r=>[r.n,r]));
    let section="",warnings=0;
    // A withheld claim leaves the answer. Its reason is counted and stated once at the end.
    const gaps=new Map();
    const warn=reason=>{warnings++;gaps.set(reason,(gaps.get(reason)||0)+1);return null;};
    const isHeading=line=>/^(terminal forecasts?|forecasts?|market observations?|observations?|facts?|reported claims?|ai judg(?:e)?ments?|uncertainties|indicators|assumptions|analysis)\s*:?$/i.test(line.replace(/[*#]/g,"").trim());
    const lines=text.split(/\r?\n/).map(line=>{
      if(!line.trim())return line;
      const claim=line.replace(/^\s*(?:[-*•]|\d+[.)])\s+/,"").replace(/\*\*/g,"");
      const heading=claim.match(/^(terminal forecasts?|forecasts?|market observations?|observations?|facts?|reported claims?|ai judg(?:e)?ments?|uncertainties|indicators|bottom line|assumptions|analysis)(?:\s*[:—-]|\s*$)/i);
      if(heading)section=heading[1].toLowerCase();
      const ids=[...new Set([...claim.matchAll(/\[(\d+)\]/g)].map(m=>Number(m[1])))];
      const body=claim.replace(/\[\d+\]/g,"");
      if(ids.some(id=>!byId.has(id))||/\[[^\]]*\d/.test(body))return warn("The reference is not in the source list.");
      const cited=ids.map(n=>byId.get(n));
      const numbers=amounts(withoutCitedDates(body,cited));
      const forecast=/forecast/.test(section);
      const fact=/fact|observation/.test(section);
      const recordsOfType=k=>cited.filter(r=>r.k===k);
      const scenarios=recordsOfType("Terminal forecast");
      const markets=recordsOfType("Market observation");
      if(heading&&!claim.slice(heading[0].length).trim())return line;
      if(!cited.length&&(numbers.length||fact||forecast||section.startsWith("reported")))
        return warn("No source was cited.");
      if(scenarios.length&&fact)return warn("A scenario estimate was presented as an observation.");
      if(!numbers.length)return line;
      const percentages=numbers.filter(n=>n.endsWith("%"));
      if(scenarios.length||forecast||(/\b(probability|chance|likelihood|scenario|odds)\b/i.test(body)&&percentages.length)){
        if(!forecast||scenarios.length!==1||cited.length!==1)
          return warn("A probability needs a separate terminal forecast and citation.");
        const r=scenarios[0];
        if(!r.horizon||!r.confidence||!r.at||!Number.isFinite(r.probability)||
           percentages.length!==1||percentages[0]!==r.probability+"%")
          return warn("The probability or its assessment details do not match the cited forecast.");
        // Render the terminal's term and dates, never a generated probability band.
        return "Terminal forecast · "+r.t+" · "+r.detail+" · assessed "+r.at+" ["+r.n+"]";
      }
      if(markets.length){
        if(cited.length!==1)return warn("Separate the market readings and cite each instrument.");
        const r=markets[0];
        if(!r.at||!r.s||!r.unit||!r.status||["Undated","Future date","No data"].includes(r.status))
          return warn("Market observation lacks a usable date or source.");
        if((/\bfutures?\b/i.test(body)&&!/future/i.test(r.instrument))||
           (/\bspot\b/i.test(body)&&!/spot/i.test(r.instrument))||
           (/\bBrent\b/i.test(body)&&!/brent/i.test(r.instrument)))
          return warn("The instrument does not match its citation.");
        const values=amounts(r.value);
        if(!values.length||!values.every(v=>numbers.some(n=>Number(n.replace("%",""))===Number(v.replace("%","")))))
          return warn("The figure does not match the cited observation.");
        const old=r.status!=="Latest observation";
        if(old&&/\b(now|current(?:ly)?|today|live)\b/i.test(body))
          return warn("The cited reading cannot establish a current value.");
        return (old?"Historical observation · ":"Market observation · ")+r.t+" · "+r.s+" · "+r.at+" · "+r.status+" ["+r.n+"]";
      }
      if(/\bbrent\b/i.test(body)&&/\b(now|today|current(?:ly)?|live)\b/i.test(body))
        return warn("A current Brent price requires a dated market observation.");
      const supported=new Set(cited.flatMap(r=>[...amounts(r.t),...spelled(r.t)]));
      if(numbers.some(n=>!supported.has(n)))return warn("The figures are not in the cited records.");
      return line;
    }).filter(line=>line!==null);
    // Drop a section heading left with nothing under it.
    const kept=lines.filter((line,i)=>{
      if(!isHeading(line))return true;
      const next=lines.slice(i+1).find(row=>row.trim());
      return next!==undefined&&!isHeading(next);
    });
    const notes=[...gaps].map(([reason,n])=>"Evidence gap: "+(n>1?n+" statements left out. ":"1 statement left out. ")+reason);
    const checked=[kept.join("\n").replace(/\n{3,}/g,"\n\n").trim(),...notes].filter(Boolean).join("\n\n");
    return {a:checked,warnings,refs:cited(checked,refs)};
  }
  root.MenaEvidence={deskRecords,validate,pack,references,metadata,copy,cited};
})(globalThis);
