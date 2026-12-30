// Ask the desk sends structured input to the worker (never a client-written prompt) and attaches a Turnstile
// token only when the page has a site key. Usage: node tests/ask_smoke.mjs [baseUrl] (serve the repo at baseUrl first)
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const WORKER = "https://mena-desk.mena-terminal.workers.dev";
const turnstileStub = `window.turnstile={_cb:null,render(el,o){this._cb=o.callback;this.opts=o;return "w1"},execute(){setTimeout(()=>this._cb("tok-"+(this.n=(this.n||0)+1)),10)},reset(){}};`;

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
try {
  for (const siteKey of ["", "0x4AAAAAAATESTKEY"]) {
    const page = await browser.newPage({viewport:{width:1280,height:900}});
    const errors = [], bodies = [];
    page.on("pageerror", error => errors.push(error.message));
    let turnstileLoads = 0;
    await page.route(url => url.origin !== base.origin && url.origin !== WORKER && !/challenges\.cloudflare\.com$/.test(url.hostname), route => route.abort());
    await page.route("https://challenges.cloudflare.com/**", route => { turnstileLoads++; return route.fulfill({contentType:"text/javascript", body:turnstileStub}); });
    await page.route(`${WORKER}/ask`, route => {
      bodies.push(JSON.parse(route.request().postData()));
      const records=bodies.at(-1).context.split("\n").slice(1).map(line=>JSON.parse(line.slice(line.indexOf(" ")+1)));
      const i=records.findIndex(x=>x.k==="Terminal forecast");
      const f=records[i];
      const content="test answer\nFact: 46% and $91 [9999]\nTerminal forecasts\n"+f.probability+"% ["+(i+1)+"]";
      const response="data: "+JSON.stringify({choices:[{delta:{content}}]})+"\n\ndata: [DONE]\n\n";
      return route.fulfill({status:200, contentType:"text/event-stream", headers:{"Access-Control-Allow-Origin":base.origin}, body:response});
    });
    await page.route(new URL("index.html", base).href, async route => {
      const response = await route.fetch();
      const html = (await response.text()).replace('<meta name="mena-turnstile" content="">', `<meta name="mena-turnstile" content="${siteKey}">`);
      return route.fulfill({response, body:html});
    });
    await page.route(base.href, async route => {
      const response = await route.fetch();
      const html = (await response.text()).replace('<meta name="mena-turnstile" content="">', `<meta name="mena-turnstile" content="${siteKey}">`);
      return route.fulfill({response, body:html});
    });
    await page.goto(new URL("#ask", base).href);
    await page.locator("#ago").waitFor({state:"visible"});
    await page.waitForFunction(() => document.querySelector("#ago").textContent.includes("Ask"));
    await page.waitForFunction(()=>buildRefs("Hormuz").some(x=>x?.k==="Terminal forecast") &&
      buildRefs("Hormuz").some(x=>x?.k==="Country assessment"));
    await page.locator('#presets [data-example="0"]').click();   // the box opens empty; an example fills it
    await page.locator("#ago").click();
    await page.waitForFunction(() => document.querySelector("#aout").textContent.includes("test answer"));
    const output=await page.innerText("#aout");
    assert.match(output,/Evidence gap/);
    assert.doesNotMatch(output,/\$91|9999/);
    assert.match(output,/Terminal forecast .*confidence.*assessed/i);
    await page.click("#aBands summary");
    assert.match(await page.innerText("#aBands"),/45–54%/);
    assert.match(await page.innerText("#aBands"),/calibration has not been established/);
    const label = siteKey ? "with a site key" : "without a site key";
    assert.equal(bodies.length, 1, `${label}: one /ask call`);
    const [body] = bodies;
    assert.equal(body.mode, "ask", `${label}: structured mode`);
    assert.ok(typeof body.question === "string" && /Hormuz/.test(body.question), `${label}: the question is sent on its own`);
    assert.ok(typeof body.context === "string" && body.context.includes("SOURCE RECORDS"), `${label}: desk context is sent as data`);
    const records=body.context.split("\n").slice(1).map((line,i)=>{
      assert.ok(line.startsWith("["+(i+1)+"] "));
      return JSON.parse(line.slice(line.indexOf(" ")+1));
    });
    const forecast=records.find(x=>x.k==="Terminal forecast");
    assert.ok(forecast.horizon && forecast.confidence && forecast.at && forecast.method && forecast.u.includes("#scenarios"));
    assert.ok(records.some(x=>x.k==="Country assessment" && x.at && x.u.includes("#scorecards")));
    assert.ok(records.some(x=>x.k==="Market observation" && x.at && x.s && x.unit));
    assert.ok(!("prompt" in body) && !("system" in body) && !("messages" in body), `${label}: no client-written prompt`);
    assert.ok(!JSON.stringify(body).includes("You are a senior MENA geopolitics"), `${label}: instructions stay on the server`);
    if (siteKey) {
      assert.equal(body.turnstile, "tok-1", "the Turnstile token is attached");
      assert.equal(turnstileLoads >= 1, true, "the Turnstile script was requested");
    } else {
      assert.ok(!("turnstile" in body), "no token while Turnstile is off");
      assert.equal(turnstileLoads, 0, "Turnstile is never loaded while off");
    }
    assert.deepEqual(errors, [], `${label}: no page errors`);
    console.log(`PASS ask ${label}`);
    await page.close();
  }
} finally {
  await browser.close();
}
