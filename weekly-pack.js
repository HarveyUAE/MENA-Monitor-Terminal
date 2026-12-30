// One snapshot for both formats. The time of export never dates a source.
(function(root){
  "use strict";
  const list=x=>Array.isArray(x)?x:[];
  const join=(...xs)=>xs.filter(x=>x!=null&&x!=="").join(" · ");
  const item=(title,detail="",url)=>({title:String(title??""),detail:String(detail??""),url});
  const section=(title,subtitle,rows)=>({title,subtitle,rows});
  function scenarioSections(set,id,{now,format,assessment,condition,probability,statusReports,terminalSource,safeUrl}){
    if(!set)return [section("Scenarios","Assessment unavailable",[])];
    const stamp=set.assessedAt||set.asOf;
    const cases=list(set.cases),end=set.resolution?.date;
    const valid=cases.length>0&&cases.every(c=>c?.id&&Number.isFinite(c.prob)&&c.prob>=0&&c.prob<=100)&&
      new Set(cases.map(c=>c.id)).size===cases.length&&Math.abs(cases.reduce((n,c)=>n+c.prob,0)-100)<1e-6;
    const closed=set.resolution?.outcome||end&&(!(Date.parse(end)>now));
    const when=assessment("scenarios",stamp);
    const summary=join(set.horizon,condition(set),when);
    const title=set.title||"Scenarios";
    const unavailable=!valid?"Estimates unavailable. Check the case probabilities.":closed?"Forecast closed or expired.":
      !format(stamp)||Date.parse(stamp)>now?"Assessment date unavailable.":"";
    if(unavailable)return [section(title,summary,[item(unavailable)])];
    const route="scenarios?set="+encodeURIComponent(id);
    const sections=[section(title,summary,[
      item("Situation summary",set.currentState||"No current assessment text.",terminalSource(route)),
      ...cases.map(c=>item(join(c.name,c.prob+"%",probability(c.prob)),join((c.confidence||set.confidence||"Unknown")+" confidence",
        String(set.resolution?.criteria?.[c.id]||c.threshold||"").replace(/^Neither of the above, and /,"If neither escalation nor settlement applies, ")),terminalSource(route+"&case="+encodeURIComponent(c.id))))
    ])];
    const moves=root.MenaScenarioReview.moves(set,safeUrl,now);
    const background=root.MenaScenarioReview.background(set,format,now);
    for(const ref of root.MenaScenarioReview.stateSources(set,safeUrl,now)){
      sections[0].rows.push(item("Situation source · "+ref.publisher,join(ref.title,"Published "+format(ref.publishedAt)),ref.url));
    }
    for(const c of cases){
      const context=join(title,condition(set),when);
      const move=moves.find(row=>row.id===c.id);
      const rows=[];
      if(move){
        rows.push(item("Latest review · "+move.label,move.note));
        move.src.forEach((url,i)=>rows.push(item(c.name+" · Review source "+(i+1)+" · "+(root.menaLinkHost?.(url)||new URL(url).hostname),"",url)));
      }
      rows.push(item(background,c.narrative),item("Markets · "+background,c.markets));
      for(const [key,text] of Object.entries(c.impact||{}))rows.push(item(join(key,background),text));
      sections.push(section(join(c.name,c.prob+"%"),context,rows));
      const signs=[];
      for(const [index,sign] of list(c.signposts).entries()){
        const number="Signpost "+(index+1);
        const source=safeUrl(sign.url);
        const state=({seen:"Observed",watch:"Watch",absent:"Not yet"})[sign.status]||"Unknown";
        const direction=sign.direction==="supports"?"Supports":sign.direction==="weakens"?"Weakens":"Direction unclear";
        signs.push(item(join(number,state,direction,source?"Original source":"Source unavailable"),sign.text,source));
        for(const r of statusReports(sign)){
          signs.push(item(join(number,"Status review",format(sign.statusEvidence.reviewedAt)),
            join(r.publisher,"Published "+format(r.publishedAt),r.title),r.url));
        }
      }
      if(signs.length)sections.push(section(c.name+" · Evidence and watch points",context,signs));
    }
    const rules=forecastAudit.rules(set);
    if(rules.length)sections.push(section("Resolution criteria · "+(end||"Date unavailable"),join(title,condition(set)),rules));
    const ranges=list(set.ranges?.rows);
    if(ranges.length)sections.push(section("Scenario ranges · "+(set.horizon||end||"Horizon unavailable"),join(title,condition(set),when),
      ranges.map(r=>{
        const values=cases.map(c=>{
          const bounds=list(r[c.id]);
          return c.name+" "+(bounds.length===2&&bounds.every(Number.isFinite)&&bounds[0]<=bounds[1]?bounds.join(bounds[0]<0?" to ":"–"):"unavailable");
        });
        const reference=r.now!=null&&r.nowNote?join(r.observedReference?"Observed reference":"Framework reference",r.nowText||r.now,r.nowNote):"Reference unavailable";
        return item(join(r.asset,r.unit),join(...values)+"\n"+reference);
      })));
    return sections;
  }
  function build(input){
    const {brief,report,markets,format,assessment,signals,updates,set,id}=input;
    const edition="Brief edition "+(brief.date||"unavailable");
    const market=section("Market observations","Prices and indicators retain their individual observation dates.",
      markets.map(m=>item(m.t,join(m.s,m.at&&format(m.at)?"Observed "+(m.at.length===7?m.at:format(m.at)):m.detail.includes("Undated")?"":"Undated",m.detail),m.u)));
    const sources=[...list(brief.sources).map((s,i)=>item("["+ (i+1)+"] "+(s.t||s.title||"Brief source"),"",s.url)),
      ...list(report.evidence).map(s=>item(join(s.source||"Research source",s.grade),s.claim,s.url))];
    return {edition,scoreDate:assessment("scores",input.scoreDate),market,scenarios:scenarioSections(set,id,input),
      lead:section("Bottom line and key judgments",edition,[
        item(brief.title,brief.bottomLine),...updates.map(t=>item("Update",t)),
        ...list(brief.keyJudgments).map(k=>item((k.conf||"Unknown")+" confidence",k.t)),
        ...list(brief.watch).map(t=>item("Watch next 72 hours",t)),
        ...signals.map(x=>item("Signal",x.text,x.url))]),
      findings:section("Deep dive",report.title,[item("Summary",report.summary),...list(report.keyFindings).map((x,i)=>item("Finding "+(i+1),x))]),
      sources:section("Sources",edition,sources)};
  }
  root.MenaWeeklyPack={build};
})(globalThis);

