import assert from "node:assert/strict";
import {mkdir} from "node:fs/promises";
import {chromium} from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const output = process.argv[3] || "/tmp/mena-guide-images";
await mkdir(output,{recursive:true});
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({
      viewport:{width,height:width===1440?900:844}, reducedMotion:"reduce",
    });
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    const loaded=[];
    await page.route(url=>url.origin!==base.origin,route=>route.abort());
    // Keep report and research routing checks independent of the rolling archive.
    await page.route("**/data/desk.json*",async route=>{
      const response=await route.fetch();
      const json=await response.json();
      // Deep dives older than 30 days are hidden, so the fixture is dated a few days back.
      json.cols.reports=["iran","hormuz"].map(id=>[id,{id,title:id+" analysis",summary:"Test report",date:new Date(Date.now()-5*864e5).toISOString().slice(0,10)}]);
      await route.fulfill({response,json});
    });
    await page.route("**/data/research.json*",route=>route.fulfill({json:{
      version:1,sources:[],items:[{title:"Trade through Hormuz",org:"Example",date:"2026-12-10",url:"https://example.org/trade"}]
    }}));
    page.on("request",request=>{
      if(request.url().includes("/data/guides/"))loaded.push(new URL(request.url()).pathname);
    });
    await page.goto(new URL("#reports",base).href);
    await page.getByRole("heading",{name:"Theatre guides",exact:true}).waitFor();
    assert.equal(await page.locator("#guideLibrary a[href^='#reports/theatre/']").count(),11);
    assert(loaded.every(path=>path.endsWith("/index.json")),"the guide library should not load all dossiers");
    const first=page.getByRole("link",{name:/The US–Iran war and Israel's role/});
    await first.focus();
    await page.keyboard.press("Enter");
    await page.getByRole("heading",{name:"The US–Iran war and Israel's role"}).waitFor();
    await page.getByRole("link",{name:"Read the background",exact:true}).click();
    await page.waitForURL("**/#reports/theatre/iran/origins");
    await page.reload();
    await page.getByRole("heading",{name:"How we got here",exact:true}).waitFor();
    await page.waitForFunction(()=>document.activeElement?.id==="guide-origins");
    assert.equal(await page.locator("#guide-timeline li").count(),10);
    assert.equal(await page.locator("#guide-origins a").first().getAttribute("target"),"_blank");
    await page.screenshot({path:`${output}/iran-${width}.png`});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.getByRole("link",{name:"Catch up",exact:true}).click();
    await page.getByRole("button",{name:"Since last read",exact:true}).click();
    assert.equal(await page.getByRole("button",{name:"Since last read",exact:true}).getAttribute("aria-pressed"),"true");
    if(width<741){
      const jump=page.getByLabel("Jump to chapter");
      await jump.selectOption("disagreements");
      await page.waitForURL("**/#reports/theatre/iran/disagreements");
    }
    await page.goto(new URL("#reports",base).href);
    await page.getByRole("link",{name:/Libya and the Maghreb/}).click();
    await page.getByRole("heading",{name:"Libya and the Maghreb",exact:true}).waitFor();
    await page.getByRole("link",{name:"Theatre profile",exact:true}).click();
    await page.locator("#theatrePanel").getByText(/Maghreb/).first().waitFor();
    await page.goBack();
    await page.getByRole("heading",{name:"Libya and the Maghreb",exact:true}).waitFor();
    await page.goto(new URL("#theatres",base).href);
    // Each row also links its news timeline; the deep-dive link is the one into the reports.
    const links=page.locator('#thGrid tr[data-th] .th-dive[href^="#reports/"]');
    await links.first().waitFor({state:"attached"});
    const targets=await links.evaluateAll(els=>els.map(a=>[a.closest("tr").dataset.th,a.hash]));
    assert.equal(targets.length,11);
    for(const [id,hash] of targets)assert.equal(hash,"#reports/theatre/"+id);
    // On a phone the row leaves its links to the opened theatre.
    if(await links.first().isVisible())await page.locator('#thGrid [data-th="iran"] .th-dive[href^="#reports/"]').click();
    else{await page.locator('#thGrid [data-th="iran"] .theatre-name').click();await page.locator('#theatrePanel .tp-more a[href="#reports/theatre/iran"]').click()}
    await page.waitForURL("**/#reports/theatre/iran");
    await page.waitForFunction(()=>!document.querySelector("dialog[open]"));
    await page.locator('.guide-header a[href$="/research"]').click();
    await page.waitForFunction(()=>document.activeElement?.id==="guide-research");
    const published=page.locator('#guide-research a[href="#reports/iran"]');
    await published.waitFor();
    assert.equal(await page.locator('#guide-research a[href="#reports/hormuz"]').count(),0);
    await published.click();
    await page.locator('#rbody a[href="#reports/theatre/iran"]').click();
    await page.goto(new URL("#theatres",base).href);
    await page.locator('#thGrid [data-th="hormuz"] .theatre-name').click();
    const drawer=page.getByRole("dialog");
    await page.locator("#theatrePanel").getByRole("link",{name:"Related research"}).click();
    await page.waitForURL("**/#reports/theatre/hormuz/research");
    await page.locator('#guide-research a[href="#reports/hormuz"]').waitFor();
    const publication=page.locator('#guide-research button[data-wire-url="https://example.org/trade"]');
    await publication.waitFor();
    const title=await publication.innerText();
    await publication.click();
    await drawer.getByText(title,{exact:true}).first().waitFor();
    await page.keyboard.press("Escape");
    await page.route("**/data/guides/invalid-test.json",route=>route.fulfill({status:404}));
    await page.goto(new URL("#reports/theatre/invalid-test",base).href);
    await page.getByText("Theatre guide unavailable.",{exact:false}).waitFor();
    assert.deepEqual(errors,[]);
    console.log(`${width}px: guide library, lazy loading, keyboard navigation, direct links, related research, return and failure handling passed.`);
    await page.close();
  }
} finally { await browser.close(); }
