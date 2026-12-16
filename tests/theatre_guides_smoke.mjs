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
    page.on("request",request=>{
      if(request.url().includes("/data/guides/"))loaded.push(new URL(request.url()).pathname);
    });
    await page.goto(new URL("#reports",base).href);
    await page.getByRole("heading",{name:"Theatre guides",exact:true}).waitFor();
    assert.equal(await page.locator("#guideLibrary a[href^='#reports/theatre/']").count(),16);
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
    await page.getByRole("link",{name:/Maghreb and Western Sahara/}).click();
    await page.getByRole("heading",{name:"Maghreb and Western Sahara",exact:true}).waitFor();
    await page.getByRole("link",{name:"Theatre profile",exact:true}).click();
    await page.locator(".desk-head h1").filter({hasText:/Morocco/}).waitFor();
    await page.goBack();
    await page.getByRole("heading",{name:"Maghreb and Western Sahara",exact:true}).waitFor();
    await page.route("**/data/guides/invalid-test.json",route=>route.fulfill({status:404}));
    await page.goto(new URL("#reports/theatre/invalid-test",base).href);
    await page.getByText("Theatre guide unavailable.",{exact:false}).waitFor();
    assert.deepEqual(errors,[]);
    console.log(`${width}px: guide library, lazy loading, keyboard navigation, direct links, return and failure handling passed.`);
    await page.close();
  }
} finally { await browser.close(); }
