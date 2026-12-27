import test from "node:test";
import assert from "node:assert/strict";
import "../weekly-pack.js";

const sign={status:"seen",direction:"weakens",text:"Route is open",url:"https://example.org/source",
  statusEvidence:{reviewedAt:"2026-12-26",refs:[{publisher:"Bulletin",title:"Route closes",
    url:"https://example.org/review",publishedAt:"2026-12-25"}]}};
const scenario={title:"Conditional outlook",horizon:"March 2027",assessedAt:"2026-12-26",
  resolution:{date:"2027-03-31",criteria:{base:"Controlling definition"}},
  cases:[{id:"base",name:"Current path",prob:95,signposts:[sign]},
    {id:"change",name:"Other",prob:5,signposts:[{...sign,url:"javascript:void()"}]}],
  ranges:{rows:[{asset:"Growth",unit:"%",now:0,nowNote:"Annual",base:[-4,-1],change:[0,1]}]}};
function build(set=scenario){
  return MenaWeeklyPack.build({id:"redsea",set,brief:{date:"2026-12-27",
    sources:Array.from({length:32},(_,i)=>({t:"Source "+i,url:"https://example.org/"+i}))},
    report:{},markets:[{t:"Zero · 0",s:"Source",at:"2026-12-21",detail:"Stale"}],scoreDate:"2026-12-23",
    format:x=>x,assessment:(_,stamp)=>stamp,condition:()=>"Assumes parent case",probability:()=>"Judgment",
    statusReports:x=>x.statusEvidence.refs,terminalSource:x=>"https://example.org/#"+x,
    safeUrl:x=>x?.startsWith("https:")?x:null,now:Date.parse("2026-12-27"),signals:[],updates:[]});
}
test("pack retains source identity, original wording and assessment timing across pages",()=>{
  const d=build(),summary=d.scenarios[0],signs=d.scenarios[2].rows;
  assert.match(summary.subtitle,/March 2027.*Assumes parent case.*2026-12-26/);
  assert.match(summary.rows[1].detail,/Controlling definition/);
  assert.match(summary.rows[1].url,/set=redsea&case=base/);
  assert.match(signs[0].title,/Signpost 1.*Weakens.*Original source/);
  assert.match(signs[1].title,/Signpost 1.*Status review.*2026-12-26/);
  assert.match(signs[1].detail,/Published 2026-12-25/);
  assert.deepEqual(signs.map(x=>x.url),[sign.url,sign.statusEvidence.refs[0].url]);
  assert.match(d.scenarios[4].rows[0].title,/Source unavailable/);
  assert.equal(d.sources.rows.length,32);
  assert.match(d.market.rows[0].detail,/2026-12-21.*Stale/);
  assert.match(d.scenarios.at(-1).rows[0].detail,/-4 to -1.*\nFramework reference · 0/);
});
test("an invalid, expired or resolved assessment never produces normalized odds",()=>{
  for(const patch of [{cases:[scenario.cases[0]]},{assessedAt:"2026-12-28"},
    {resolution:{date:"2026-12-27"}},{resolution:{outcome:"change"}}]){
    const result=build({...scenario,...patch}).scenarios;
    assert.equal(result.length,1);
    assert.doesNotMatch(JSON.stringify(result),/95%|5%|Current path/);
  }
});
