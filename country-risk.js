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
  function units(release,country){
    let sum=0,weight=0;
    for(const key of dimensions(release)){
      const w=release?.weights?hundredths(release.weights[key]||0):1;
      sum+=Number(country[key]||0)*w;
      weight+=w;
    }
    return weight?Math.round(sum*100/weight):0;
  }
  const score=(release,country)=>tenths(units(release,country))/10;
  const day=date=>Math.floor(Date.parse(date)/86400000);
  function previous(release,id){
    const current=day(release.asOf);
    let prior=null;
    for(const row of release.history||[]){
      const value=row.o?.[id],at=day(row.d);
      if(value==null||value===""||!Number.isFinite(+value)||!(at<current))continue;
      if(!prior||at>prior.at)prior={at,since:row.d,value:+value};
    }
    return prior;
  }
  function change(release,country){
    const prior=previous(release,country.id);
    if(!prior)return null;
    const now=units(release,country),before=hundredths(prior.value);
    // A legacy one-decimal release may have rounded a tie down. A review that
    // explicitly changed no dimensions cannot establish a rise from this alone.
    const unchanged=country.revisedDimensions?.length===0&&country.trend==="flat"&&
      before%10===0&&Math.abs(now-before)===5;
    return {since:prior.since,delta:unchanged?0:(tenths(now)-tenths(before))/10};
  }
  const api={dimensions,names,ceilings,band,label,round,score,change};
  if(typeof module==="object"&&module.exports)module.exports=api;
  else root.MenaCountryRisk=api;
})(typeof window!=="undefined"?window:null);
