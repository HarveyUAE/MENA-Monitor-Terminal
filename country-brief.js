// Snapshot the selected assessment before fetching the PDF library.
(function(root){
  "use strict";
  const list=x=>Array.isArray(x)?x:[];
  const join=(...xs)=>xs.filter(Boolean).join(" · ");
  function dimension(c,key,asOf,{safeUrl,format}){
    const e=c.dimensionEvidence?.[key];
    const withdrawn=e?.status==="withdrawn"||/^Source withdrawn pending review/i.test(c.why?.[key]||"");
    if(withdrawn)return {withdrawn:true,basis:"Source withdrawn",text:"Last published score. Rationale withheld pending review."};
    const url=safeUrl(c.src?.[key]);
    const report=list(c.reviewSources).find(r=>url&&safeUrl(r?.url)===url);
    const stamp=e?.supportedOn||report?.publishedAt;
    const cutoff=Date.parse(asOf);
    const date=x=>Date.parse(x)<=cutoff?format(x):"";
    const direct=url&&(!e||["cited","carried"].includes(e.status))&&
      (!e?.lastSource?.url||safeUrl(e.lastSource.url)===url)&&(!stamp||date(stamp));
    const carried=e?.status==="carried"||(!e&&!list(c.revisedDimensions).includes(key)&&!list(c.restatedDimensions).includes(key));
    const label=direct?(carried?"Carried source":"Source"):"No direct source";
    const reviewed=date(e?.reviewedOn);
    const basis=join(label,direct&&date(stamp)&&"Supported "+date(stamp),
      direct&&!stamp&&date(c.basisDates?.[key])&&"Basis "+date(c.basisDates[key]),reviewed&&"Reviewed "+reviewed);
    return {basis,url:direct?url:null,text:c.why?.[key]||"No rationale available."};
  }

  function snapshot({release,id,iran,snap,now,format,stale,assessment,terminalSource,safeUrl,risk}){
    const s=risk.validRelease(release),c=s?.countries.find(row=>row.id===id);
    if(!c)return null;
    const rows=s.dims.map(k=>({name:risk.names[k],value:c[k],weight:Math.round(s.weights[k]*100),
      ...dimension(c,k,s.asOf,{safeUrl,format})}));
    const held=rows.some(r=>r.withdrawn);
    const when=iran?.assessedAt||iran?.asOf;
    const showForecast=iran?.id==="iran"&&Date.parse(when)<=now&&Date.parse(iran.resolution?.date)>now&&
      !iran.resolution?.outcome&&iran.cases?.length===3&&["base","esc","settle"].every(k=>iran.cases.some(x=>x?.id===k))&&
      !risk.pauseReason("scen:base",null,iran,stale);
    const forecast=showForecast?{date:format(when),cases:iran.cases.map(x=>x.name+" "+x.prob+"%")}:null;
    const routes=Object.entries({hormuz:"Hormuz",babelmandeb:"Bab el-Mandeb",suez:"Suez"}).map(([key,name])=>{
      const reading=risk.routeReading(snap,key);
      return {name,status:reading.value?snap.chokepoints[key].ladder:"Unavailable",date:reading.value?format(reading.stamp):""};
    });
    const value=risk.score(s,c);
    return {id,name:c.name,rows,held,overall:value.toFixed(1),band:risk.label(value),
      assessment:assessment("scores",s.asOf),created:format(now),note:held?"Evidence withdrawn. Scores show the last published assessment.":c.note,
      up:held?[]:list(c.up).slice(),down:held?[]:list(c.down).slice(),forecast,routes,
      full:terminalSource("scorecards/"+id),outlook:terminalSource("scenarios?set=iran"),shipping:terminalSource("markets/chokepoints")};
  }

  // Each section has a fixed line budget. Link to the full card for longer text.
  function render(doc,m,plain){
    const ink="#122C40",muted="#475E70",teal="#00695F",white="#FFFFFF",warn="#97380F";
    const bar=y=>doc.setDrawColor("#CBD9DF").line(32,y,563,y);
    function put(str,x,y,size,color=ink,bold=false,width=530,limit=1,url=null){
      doc.setFont("helvetica",bold?"bold":"normal").setFontSize(size).setTextColor(color);
      const t=String(str||"").replace(/\s+/g," ").trim();
      const normalized=plain(t);
      const lines=doc.splitTextToSize(normalized,width);
      if(lines.length>limit){
        lines.length=limit;
        let last=lines[limit-1];
        while(last&&doc.getTextWidth(last+"...")>width)last=last.slice(0,-1);
        lines[limit-1]=last.trimEnd()+"...";
      }
      lines.forEach((line,i)=>{
        const top=y+i*size*1.16;
        if(url)doc.textWithLink(line,x,top,{url});
        else doc.text(line,x,top);
      });
    }
    doc.setFillColor(ink).rect(0,0,596,92,"F");
    put("MENA MONITOR   /   COUNTRY RISK",32,25,9,"#A4E3D7",true);
    put(m.name,32,55,23,white,true,365);
    put(m.overall+" / 10",437,41,21,white,true,124);
    put((m.held?"Last published · ":"")+m.band,435,57,9,white,true,128);
    put(m.assessment+"   ·   Automated judgment",32,77,10,white);
    put(m.note,32,110,10,m.held?warn:ink,false,530,3);
    put("EVIDENCE   /   "+m.rows.filter(r=>r.url).length+" OF 6 DIMENSIONS LINKED",32,156,9,teal,true);
    put("Weighted overall   ·   1 low to 10 critical",362,156,9,muted,false,201);
    m.rows.forEach((r,i)=>{
      const y=166+i*65;
      bar(y);
      put(r.name,32,y+16,11,ink,true,110);
      put(r.value+"/10   ·   "+r.weight+"% weight",32,y+32,9,muted,false,110);
      if(r.url)put("Open report",32,y+48,9,teal,true,110,1,r.url);
      put(r.basis,145,y+14,8.5,r.withdrawn?warn:muted,true,418);
      put(r.text,145,y+27,9.2,ink,false,418,4);
    });
    bar(556);
    put("WHAT COULD RAISE RISK",32,574,9,teal,true);
    put("WHAT COULD LOWER RISK",308,574,9,teal,true);
    for(const [items,x] of [[m.up,32],[m.down,308]]){
      put(items.join(" · ")||(m.held?"Withheld pending review":"No triggers listed"),x,589,9.5,ink,false,250,4);
    }
    bar(637);
    put("IRAN SCENARIOS   /   REGIONAL CONTEXT",32,655,9,teal,true);
    put("Cases and market ranges",431,655,9,teal,true,132,1,m.outlook);
    put(m.forecast?join(...m.forecast.cases):"No current forecast available.",32,672,10,ink,true,530,2);
    if(m.forecast)put("Assessed "+m.forecast.date,32,698,9,muted);
    bar(709);
    put("SHIPPING ROUTES",32,727,9,teal,true,300,1,m.shipping);
    m.routes.forEach((r,i)=>{
      put(r.name+" · "+r.status,32+i*180,744,9.5,ink,true,170);
      put(r.date,32+i*180,758,8.5,muted,false,170);
    });
    bar(774);
    put("Full assessment, radar and assumptions",32,792,10,teal,true,290,1,m.full);
    put("Exported "+m.created,354,792,9,muted,false,210);
    put("Ellipses indicate excerpts. Links open the current Terminal or the cited report.",32,811,8.5,muted);
  }
  root.MenaCountryBrief={snapshot,render,dimension};
})(globalThis);
