// Serve the repository and run node tests/country_integrity_smoke.mjs [baseUrl].
// Intercept every desk read, including independent reads by Changes, Exposure and the map.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
const {chromium} = createRequire(import.meta.url)("playwright");
const base = new URL(process.argv[2] || "http://localhost:8765/");
const published = JSON.parse(readFileSync(new URL("../data/desk.json", import.meta.url)));
const now = new Date("2026-12-26T19:00:00Z");
const ago = h => new Date(+now - h * 3600000).toISOString();

function fixture(kind) {
  const {cols} = structuredClone(published);
  const sc = cols.scorecards.find(([id]) => id === "latest")[1];
  const old = structuredClone(sc);
  for (const c of old.countries) for (const dim of old.dims) c[dim] = 3;
  old.asOf = ago(30 * 24);
  cols.scorecards.unshift(["archived", old]);
  sc.asOf = kind === "expired" ? ago(8 * 24) : kind === "invalid-date" ? "bad-date" : ago(2);
  sc.history = [{d:"2026-12-25",o:{EG:5,KW:5}}];
  for (const c of sc.countries) {
    c.dimensionEvidence = {};
    c.why = {};
    for (const dim of sc.dims) c[dim] = c.id === "EG" && kind !== "clear" ? 9 : 7;
    if (kind === "partial" && c.id === "EG") delete c.fx;
    if (kind === "invalid") c.fx = 0;
  }
  cols.alerts[0][1].rules = [
    {id:"overall",metric:"score:EG:overall",op:">=",value:8,label:"Egypt overall warning"},
    {id:"fx",metric:"score:EG:fx",op:">=",value:8,label:"Egypt FX warning"},
    {id:"kw",metric:"score:KW:overall",op:">=",value:8,label:"Kuwait overall warning"}
  ];
  return {...published, cols};
}

const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:["--disable-webgl"]});
try {
  const page = await browser.newPage({viewport:{width:1440,height:960},reducedMotion:"reduce"});
  const errors = [], notifications = [];
  let desk = fixture("partial");
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  await page.clock.setFixedTime(now);
  await page.exposeFunction("recordNotification", body => notifications.push(body));
  await page.addInitScript(() => {
    window.Notification = class {
      static permission = "granted";
      constructor(_, opts) { window.recordNotification(opts.body); }
    };
    localStorage.setItem("menaExposure.v1",JSON.stringify({countries:["EG","KW"]}));
    if (!localStorage.getItem("menaSeen.v1")) {
      localStorage.setItem("menaSeen.v1",JSON.stringify({
        at:Date.now()-6*36e5, scores:{EG:{o:5,fx:5}, KW:{o:5}}, alerts:[]
      }));
    }
  });
  await page.route(url => url.origin !== base.origin, r => r.abort());
  await page.route("**/data/desk.json*",r => r.fulfill({json:desk}));
  const states = () => page.locator("#alertList [data-alert-id]").evaluateAll(rows =>
    Object.fromEntries(rows.map(row => [row.dataset.alertId,row.querySelector(".pill").textContent.trim()])));
  const changes = () => page.evaluate(() => window.MenaChanges.items());
  const go = hash => page.goto(new URL(hash,base).href);
  async function check(kind, expected, count) {
    desk = fixture(kind);
    if (page.url().endsWith("#alerts")) await page.reload();
    else await go("?fixture="+kind+"#alerts");
    await page.waitForFunction(() => window.MenaChanges?.isReady() &&
      document.querySelectorAll("#alertList [data-alert-id]").length === 3);
    const actual = await states();
    for (const id of ["overall","fx","kw"]) {
      const state = id === "kw" && ["partial","current","clear"].includes(kind) ? "OK" : expected;
      assert.equal(actual[id],state,kind+" / "+id+" status");
    }
    if (expected === "Paused") {
      assert.ok(!(await changes()).some(c => c.type === "alert" && /Egypt/.test(c.title)),kind+" false change-log breach");
    }
    assert.equal(notifications.length,count,kind+" duplicate or missing notification: "+notifications);
    assert.deepEqual(errors,[]);
  }

  await check("partial","Paused",0);
  const items = await changes();
  assert.ok(items.some(c => c.type === "score" && c.country === "KW" && c.title === "Kuwait overall"),
    "a valid country must still report real changes");
  assert.ok(!items.some(c => c.type === "score" && c.country === "EG"),"incomplete country produced a score change");

  await go("#exposure");
  const exposure = id => page.locator('#exposureMount .ex-table tr:has(a[href="#scorecards/'+id+'"])');
  await exposure("KW").waitFor();
  assert.equal(await exposure("KW").locator("td.n").innerText(),"7.0");
  if (await exposure("EG").count()) {
    assert.match(await exposure("EG").locator("td.n").innerText(),/n\/a|unavailable|not assessed|—/i);
    assert.doesNotMatch(await exposure("EG").locator(".ex-change").innerText(),/\d/);
  }

  await go("#map/24h/risk");
  const paths = page.locator("#mapFallback .fallback-land");
  await page.locator('#mapFallback a[href="#country/KW"] title').waitFor({state:"attached"});
  const labels = await paths.evaluateAll(rows => rows.map(r=>[r.textContent,r.getAttribute("class")]));
  const kuwait = labels.find(([t])=>t.startsWith("Kuwait"));
  const egypt = labels.find(([t])=>t.startsWith("Egypt"));
  assert.match(kuwait[0],/risk 7\.0\/10/);
  assert.doesNotMatch(egypt[1],/risk-\d/);
  assert.doesNotMatch(egypt[0],/\d+\.\d+\/10/);

  await go("?direct=1#scorecards/EG");
  await page.locator('#drawer[open] #drTitle').waitFor();
  assert.equal(await page.locator('#drawer #drTitle').innerText(),"Egypt");
  assert.doesNotMatch(await page.locator("#drawer").innerText(),
    /Risk\s+\d.*\/10/,"incomplete profile cannot borrow another country's risk");
  await page.locator("#drawer #drX").click();
  const detail = await page.locator("#detT").textContent();
  assert.ok(/Egypt/i.test(detail) && /unavailable|not assessed/i.test(detail),
    "missing Egyptian assessment replaced by "+detail);
  await page.locator('#heat tr:has([data-c="KW"]) .ov').waitFor();
  assert.equal(await page.locator('#heat tr:has([data-c="KW"]) .ov').innerText(),"7.0");
  assert.equal(await page.locator('#heat tr:has([data-c="EG"]) .ov').filter({hasText:/\d/}).count(),0);

  await check("current","Breached",2);
  await check("current","Breached",2);
  await check("expired","Paused",2);
  await check("invalid-date","Paused",2);
  await check("invalid","Paused",2);
  await page.evaluate(() => window.MenaChanges.markReviewed());
  await check("current","Breached",2);
  assert.ok(!(await changes()).some(c => c.type === "alert" && /Egypt/.test(c.title)),
    "resuming a paused breach is not a new crossing");
  await check("clear","OK",2);
  await check("current","Breached",4);
  console.log("Country integrity checks passed across alerts, changes, Exposure, map and scorecards.");
} finally {
  await browser.close();
}
