import assert from "node:assert/strict";
import { chromium } from "playwright";
const base = process.argv[2] || "http://localhost:8765/";
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try {
  const page = await browser.newPage({reducedMotion:"reduce"});
  const errors = [];
  page.on("pageerror", e=>errors.push(e.message));
  await page.route("**/*", r=>new URL(r.request().url()).origin===new URL(base).origin ? r.continue() : r.abort());
  await page.goto(base+"#reports");
  const download = page.waitForEvent("download");
  await page.locator("#researchExport").click();
  assert.equal((await download).suggestedFilename(), "mena-research.ris");
  await page.locator('[data-den="reading"]').evaluate(b=>b.click());
  await page.reload();
  await page.waitForSelector('html[data-density="reading"]');
  await page.goto(base+"#scenarios");
  await page.waitForFunction(()=>document.querySelector("#ledger").textContent.includes("Brier"));
  await page.goto(base+"#map/24h/w-shipping/26.5,56.3,5");
  const replay = page.locator(".map-replay");
  await replay.locator("summary").click();
  await replay.locator("input").fill("12");
  assert.equal(await replay.locator("output").textContent(),"12 h ago");
  await replay.getByText("Live",{exact:true}).click();
  assert.equal(await replay.locator("output").textContent(),"Now");
  assert.deepEqual(errors,[]);
} finally { await browser.close(); }
