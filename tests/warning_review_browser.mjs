import assert from "node:assert/strict";
import {chromium} from "playwright";
const browser = await chromium.launch();
try {
 const page = await browser.newPage({viewport:{width:390,height:844}});
 const now=new Date().toISOString();
 const names="iran iraq gulf hormuz redsea turkey sudan levant lebanon libya nile".split(" ");
 const horizons=Object.fromEntries(["6h","24h","72h","7d","30–90d"].map(h=>[h,{level:"watch",change:"steady",challenge:[],review:{escalation:[],sensitiveTo:[]}}]));
 const all=value=>Object.fromEntries(names.map(k=>[k,value]));
 const data={version:1,status:"partial",at:now,last:now,theatres:all({horizons,evidence:[]})};
 const extra={version:1,forWarning:now,at:now,coverage:{},theatres:all({cases:[],previous:[],covered:[],notices:[{label:"<img src=x onerror=alert(1)>",url:"javascript:alert(1)"}]})};
 await page.route("**/data/early-warning.json",r=>r.fulfill({json:data}));
 await page.route("**/data/warning-context.json",r=>r.fulfill({json:extra}));
 await page.goto("http://localhost:8765/warning-review.html");
 await page.waitForSelector("#matrix button");
 assert.equal(await page.locator("button").count(),55);
 assert.equal(await page.locator("#detail img,#detail a").count(),0);
 assert.match(await page.locator("#detail").innerText(),/Official notices/);
 await page.locator("button").last().click();
 assert.match(await page.locator("h2").innerText(),/30–90d/);
 extra.forWarning="old";
 await page.evaluate(()=>window.refresh());
 assert.match(await page.locator("#detail").innerText(),/context unavailable/);
 data.last=new Date(Date.now()-7200000).toISOString();
 await page.evaluate(()=>window.refresh());
 assert.equal(await page.locator("button").count(),0);
 assert.match(await page.locator("#status").innerText(),/No current/);
} finally {await browser.close()}
