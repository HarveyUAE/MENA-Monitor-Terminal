/* Country scores use the six published dimensions, separately from theatre and event levels. */
(function(root){
  "use strict";
  const names={political:"Political",security:"Security",macro:"Macro",fx:"FX",energy:"Energy",credit:"Credit"};
  const dimensions=release=>release?.dims?.length?release.dims:Object.keys(names);
  const bands=["Not assessed","Minimal","Moderate","Elevated","Severe","Critical"];
  // Keep the existing lower cuts and include each published anchor in its own band.
  const ceilings=[2.5,4,6,8,10];
  const band=value=>value>=1&&value<=10?ceilings.findIndex(max=>value<=max)+1:0;
  const label=value=>bands[band(value)];
  const hundredths=value=>Math.round(Number(value)*100);
  const tenths=units=>Math.floor((units+5)/10);
  const round=value=>tenths(hundredths(value))/10;

  // Published weights are proportions. Multiply integer dimension scores by integer
  // percentage points, then round the weighted score to the nearest tenth, ties up.
  // The published model has six dimensions. Synthetic models used to test rounding
  // may supply their own keys, but a partial published model is never reweighted.
  const countryNames={"AE": "UAE", "SA": "Saudi Arabia", "QA": "Qatar", "KW": "Kuwait", "OM": "Oman", "BH": "Bahrain", "EG": "Egypt", "IQ": "Iraq", "JO": "Jordan", "IR": "Iran", "IL": "Israel", "TR": "Turkey", "LB": "Lebanon", "SD": "Sudan", "YE": "Yemen", "SY": "Syria", "LY": "Libya", "TN": "Tunisia", "DZ": "Algeria", "MA": "Morocco"};
  const published={political:.2,security:.2,macro:.15,fx:.15,energy:.1,credit:.2};
  const validPoint=n=>Number.isInteger(n)&&n>=1&&n<=10;
  const validValue=n=>Number.isFinite(n)&&n>=1&&n<=10;
  function schema(release){
    const keys=release?.dims;
    return Array.isArray(keys)&&keys.length===6&&new Set(keys).size===6&&
      Object.keys(release.weights||{}).length===6&&keys.every(k=>Object.hasOwn(published,k)&&release.weights[k]===published[k]);
  }
  function validRelease(release){
    if(!schema(release)||!Array.isArray(release.countries))return null;
    const ids=new Set(),duplicates=new Set();
    for(const c of release.countries){
      if(ids.has(c?.id))duplicates.add(c?.id);
      ids.add(c?.id);
    }
    const countries=release.countries.filter(c=>typeof c?.id==="string"&&/^[A-Z]{2}$/.test(c.id)&&!duplicates.has(c.id)&&
      release.dims.every(k=>validPoint(c[k]))).map(c=>({...c,name:countryNames[c.id]||c.name}));
    if(!countries.length)return null;
    const dates=new Set(),conflicts=new Set();
    const cutoff=day(release.asOf);
    const history=[];
    for(const row of Array.isArray(release.history)?release.history:[]){
      const d=row?.d;
      if(typeof d!=="string"||!/^\d{4}-\d\d-\d\d$/.test(d)||!(day(d)<=cutoff)||new Date(d).toISOString().slice(0,10)!==d)continue;
      if(dates.has(d))conflicts.add(d);
      dates.add(d);
      if(row.weights&&release.dims.some(k=>row.weights[k]!==published[k]))continue;
      history.push({...row,o:Object.fromEntries(Object.entries(row.o||{}).filter(([,v])=>validValue(v)))});
    }
    return {...release,countries,excluded:release.countries.length-countries.length,
      history:history.filter(row=>!conflicts.has(row.d)).sort((a,b)=>a.d.localeCompare(b.d))};
  }
  function pauseReason(metric,release,iran,stale,op,value){
    const parts=String(metric).split(":"),[kind,id,k]=parts;
    if(kind!=="score"&&kind!=="scen")return "";
    const isScore=kind==="score";
    const stamp=isScore?release?.asOf:iran?.assessedAt||iran?.asOf;
    const state=stale(isScore?"scores":"scenarios",stamp);
    if(state==="dated")return "Paused · outdated assessment";
    if(state!=="fresh"&&state!=="aging")return "Paused · unknown assessment date";
    const max=isScore?10:100,min=isScore?1:0;
    if(arguments.length>=5&&(![">",">=","<","<="].includes(op)||typeof value!=="number"||!Number.isFinite(value)||value<min||value>max))
      return "Paused · invalid threshold";
    if(!isScore){
      const cases=iran?.cases;
      return parts.length===2&&Array.isArray(cases)&&new Set(cases.map(c=>c?.id)).size===cases.length&&cases.some(c=>c?.id===id)&&
        cases.every(c=>Number.isFinite(c?.prob)&&c.prob>=0&&c.prob<=100)&&
        Math.abs(cases.reduce((sum,c)=>sum+c.prob,0)-100)<1e-6?"":"Paused · unavailable forecast";
    }
    const country=release?.countries?.find(c=>c.id===id);
    if(parts.length!==3||!country||!schema(release)||!release.dims.every(d=>validPoint(country[d]))||
       !(k==="overall"||release.dims.includes(k)))return "Paused · missing or invalid score";
    const affected=k==="overall"?release.dims:[k];
    if(affected.some(d=>country.dimensionEvidence?.[d]?.status==="withdrawn"||
      /^Source withdrawn pending review/i.test(country.why?.[d]||"")))return "Paused · evidence withdrawn";
    return "";
  }
  // Only developments with a working story destination qualify. Country links
  // cover exposures and reactions and do not locate an incident.
  function developments(events,id,since,now=Date.now()){
    const seen=new Set(),out=[];
    if(!Number.isFinite(since)||since>now||!Array.isArray(events))return out;
    for(const event of events){
      const at=Date.parse(event?.newFactAt||event?.first);
      if(!(at>since&&at<=now)||!Number.isInteger(event.severity)||event.severity<3||event.severity>5||
         !Array.isArray(event.countries)||!event.countries.includes(id)||!event.title||
         !/^[A-Za-z0-9_-]{1,40}$/.test(event.eventId||""))continue;
      out.push({event,at});
    }
    return out.sort((a,b)=>b.at-a.at).filter(({event})=>{
      const key=event.incidentKey||event.eventId;
      if(seen.has(key))return false;
      seen.add(key);return true;
    });
  }
  function units(release,country){
    const keys=dimensions(release);
    if(!country||!Array.isArray(keys)||!keys.length||keys.some(k=>!validPoint(country[k]))||
       (keys.some(k=>Object.hasOwn(published,k))&&!schema(release)))return null;
    let sum=0,weight=0;
    for(const key of dimensions(release)){
      const w=release?.weights?hundredths(release.weights[key]||0):1;
      sum+=Number(country[key]||0)*w;
      weight+=w;
    }
    return weight?Math.round(sum*100/weight):0;
  }
  const score=(release,country)=>{const u=units(release,country);return u==null?null:tenths(u)/10};
  const day=date=>Math.floor(Date.parse(date)/86400000);
  function previous(release,id){
    const current=day(release.asOf);
    let prior=null;
    for(const row of release.history||[]){
      const value=row.o?.[id],at=day(row.d);
      if(!validValue(value)||!(at<current))continue;
      if(!prior||at>prior.at)prior={at,since:row.d,value:+value};
    }
    return prior;
  }
  function change(release,country){
    const prior=previous(release,country.id);
    if(!prior)return null;
    const now=units(release,country),before=hundredths(prior.value);
    if(now==null)return null;
    // A legacy one-decimal release may have rounded a tie down. A review that
    // explicitly changed no dimensions cannot establish a rise from this alone.
    const unchanged=country.revisedDimensions?.length===0&&country.trend==="flat"&&
      before%10===0&&Math.abs(now-before)===5;
    return {since:prior.since,delta:unchanged?0:(tenths(now)-tenths(before))/10};
  }
  // Route observations have their own review clock. A newer market snapshot
  // cannot renew an older chokepoint assessment.
  function routeReading(snapshot,id,...rule){
    const route=snapshot?.chokepoints?.[id];
    const stamp=route?.assessedAt;
    const elapsed=Date.now()-Date.parse(stamp);
    const value=["Open","Conditional","Restricted","Closed"].indexOf(route?.ladder)+1;
    const [op,threshold]=rule;
    const reason=!["hormuz","babelmandeb","suez"].includes(id)||!value?"Unavailable route":
      route.evidenceWithdrawn?"Evidence withdrawn":
      !(elapsed>=0)||typeof stamp!=="string"||!/^\d{4}-\d\d-\d\dT/.test(stamp)?"Unknown review date":elapsed>48*3600e3?"Outdated route assessment":
      rule.length&&(![">",">=","<","<="].includes(op)||!Number.isInteger(threshold)||threshold<1||threshold>4)?"Invalid threshold":"";
    return {stamp,value:reason?null:value,reason:reason?"Paused · "+reason:""};
  }

  const api={routeReading,validRelease,pauseReason,developments,dimensions,names,ceilings,band,label,round,score,change};
  if(typeof module==="object"&&module.exports)module.exports=api;
  else root.MenaCountryRisk=api;
})(typeof window!=="undefined"?window:null);
