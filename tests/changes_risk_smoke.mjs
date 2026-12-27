// Country and scenario alerts in Changes must agree with the terminal's assessment rules.
// No external data or running server is needed.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chromium } from "playwright";
const file = name => new URL("../" + name, import.meta.url);
const release = JSON.parse(readFileSync(file("data/desk.json"))).cols.scorecards[0][1];
const now = new Date("2026-12-26T20:00:00Z");
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror",e => errors.push(e.message));
  await page.clock.setFixedTime(now);
  await page.route("**/*", r => r.fulfill({contentType:"text/html",body:"<main></main>"}));
  await page.goto("http://localhost/");
  const provenance = readFileSync(file("index.html"), "utf8").split("<script>").find(s => s.includes("window.MenaProv="));
  await page.addScriptTag({content:provenance.split("</script>")[0]});
  const stamp = now.toISOString();
  const scores = {...release,asOf:stamp,history:[],countries:[{
    id:"EG",name:"Egypt",political:5,security:5,macro:7,fx:8,energy:7,credit:8
  }]};
  const forecast = p => ({assessedAt:stamp,asOf:stamp,cases:[{id:"esc",prob:p},{id:"base",prob:100-p}]});
  const rules = [
    {id:"war",label:"Iran escalation",metric:"scen:esc",op:">=",value:35},
    {id:"fx",label:"Egypt currency",metric:"score:EG:fx",op:">=",value:9}
  ];
  const desk = {cols:{scenarios:[["iran",forecast(20)],["redsea",forecast(70)]],
    scorecards:[["latest",scores]],alerts:[["config",{rules}]]}};
  await page.evaluate(desk => {
    window.desk = desk;
    window.menaSiteJson = async path => path === "data/desk.json" ? desk : {};
  },desk);
  for (const name of ["country-risk.js","market-observations.js","changes.js"]) await page.addScriptTag({path:file(name).pathname});
  await page.waitForFunction(() => window.MenaChanges?.isReady());
  const review = () => page.evaluate(() => MenaChanges.markReviewed());
  const read = () => page.evaluate(async desk => {
    window.desk.cols = desk.cols;
    await MenaChanges.refresh();
    return {digest:MenaChanges.digestText(),changes:MenaChanges.items().filter(i => i.type === "alert").map(i=>i.title).sort()};
  },desk);
  await review();
  scores.countries[0].fx = 9;
  desk.cols.scenarios[0][1] = forecast(40);
  assert.deepEqual((await read()).changes, ["Egypt currency","Iran escalation"]);
  await review();
  const iran = desk.cols.scenarios.shift();
  scores.asOf = "2026-12-01";
  const gap = await read();
  assert.match(gap.digest,/2 rules paused/);
  assert.doesNotMatch(gap.digest,/Alert breached:/);
  await review(); // A paused rule cannot be treated as having recovered.
  scores.asOf = stamp;
  desk.cols.scenarios.unshift(iran);
  const resumed = await read();
  assert.deepEqual(resumed.changes,[]);
  assert.match(resumed.digest,/Alert breached: Iran escalation/);
  assert.match(resumed.digest,/Alert breached: Egypt currency/);
  scores.countries[0].dimensionEvidence = {fx:{status:"withdrawn"}};
  iran[1].assessedAt = "2026-12-20";
  assert.doesNotMatch((await read()).digest,/Alert breached:/);
  delete scores.countries[0].dimensionEvidence;
  delete scores.countries[0].energy;
  iran[1].assessedAt = stamp;
  rules[0].value = "35";
  assert.doesNotMatch((await read()).digest,/Alert breached:/);
  const route={ladder:"Open",assessedAt:stamp};
  desk.cols.snapshot=[["latest",{chokepointsAssessedAt:stamp,chokepoints:{suez:route}}]];
  rules.splice(0,rules.length,{id:"transit",metric:"choke:suez",label:"Suez restriction",op:">=",value:3});
  await read();
  await review();
  route.ladder="Restricted";
  const chokes=()=>page.evaluate(()=>MenaChanges.items().filter(i=>i.type==="choke").length);
  for(const bad of [{assessedAt:null},{assessedAt:"2026-12-10T00:00:00Z"},{evidenceWithdrawn:true}]){
    Object.assign(route,{assessedAt:stamp,evidenceWithdrawn:false},bad);
    const paused=await read();
    assert.doesNotMatch(paused.digest,/Alert breached:/);
    assert.equal(await chokes(),0);
  }
  route.evidenceWithdrawn=false;
  assert.deepEqual((await read()).changes,["Suez restriction"]);
  assert.equal(await chokes(),1);
  // Reproduce the Red Sea lead reversal, including the conditional outlook and case route.
  const sea = (base,esc,settle) => ({
    title:"Red Sea",assessedAt:"2026-12-26T05:46:40Z",asOf:"26 Dec 2026",
    resolution:{condition:{set:"iran",outcome:"base"}},
    cases:[{id:"base",name:"Contained attrition",prob:base},{id:"esc",name:"Red Sea export crisis",prob:esc},{id:"settle",name:"Truce",prob:settle}]
  });
  const seaChange = async (before,after) => {
    desk.cols.scenarios = [["redsea",before]];
    await read();
    await review();
    desk.cols.scenarios = [["redsea",after]];
    return (await read()).digest;
  };
  const current = sea(49,48,3);
  const digest = await seaChange(sea(43,52,5), current);
  assert.match(digest,/Now leads Red Sea export crisis by 1 percentage point \(49% vs 48%\)\. Assumes the Iran base case\./);
  assert.match(digest,/26 Dec, 09:46 Dubai/);
  assert.match(digest,/#scenarios\?set=redsea&case=base/);
  const narrow = await seaChange(sea(48,49,3),current);
  assert.equal(narrow.match(/Now leads/g)?.length,1);
  assert.match(narrow,/Now leads Red Sea export crisis by 1 percentage point \(49% vs 48%\).*48%→49%/);
  assert.match(narrow,/#scenarios\?set=redsea&case=base/);
  for (const [before,after,leader] of [[sea(48,49,3),sea(48,47,5),"base"],[current,sea(47,48,5),"esc"]]) {
    const flat = await seaChange(before,after);
    assert.equal(flat.match(/Now leads/g)?.length,1);
    assert.match(flat,/Now leads .*\(48% vs 47%\).*Unchanged at 48%/);
    assert.ok(flat.includes("#scenarios?set=redsea&case="+leader));
    const item = await page.evaluate(() => MenaChanges.items().find(i => i.title.includes("Now leads")));
    assert.equal(item.before,"");
    assert.equal(item.after,"Unchanged at 48%");
  }
  assert.doesNotMatch(await seaChange(sea(50,47,3),current),/#scenarios\?set=redsea/);
  for (const prior of [sea(45,45,10),sea(39,52,3),sea(39,61,null),sea(41,39,20)])
    assert.doesNotMatch(await seaChange(prior,current),/Now leads/);
  assert.doesNotMatch(await seaChange(sea(43,52,5),sea(49,49,2)),/Now leads/);
  const duplicate = sea(43,52,5);
  duplicate.cases.push(duplicate.cases[0]);
  assert.doesNotMatch(await seaChange(duplicate,current),/Now leads/);
  for (const bad of [
    {resolution:{outcome:"base"}}, {resolution:{date:"2026-12-26"}}, {resolution:{date:"invalid"}},
    {assessedAt:"2026-12-26T20:01:00Z"}, {assessedAt:"2026-12-24T19:59:00Z"}, {assessedAt:"invalid"},
    {cases:[...current.cases,current.cases[0]]}, {cases:[...current.cases,{id:"extra",prob:-1}]}
  ]) {
    assert.doesNotMatch(await seaChange(sea(43,52,5),{...current,...bad}),/Now leads/);
  }
  await page.evaluate(() => {window.scenarioCondition = () => "Custom assumption.";});
  assert.match(await seaChange(sea(43,52,5),current),/Custom assumption/);
  assert.deepEqual(errors,[]);
  console.log("Changes and digest passed stale, withdrawn, invalid, missing Iran and resumed assessment checks");
} finally { await browser.close(); }
