// Section headers, scales and the explanations printed beside each number.
// Usage: node tests/explanations_smoke.mjs [baseUrl] [outDir]
import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = new URL(process.argv[2] || "http://localhost:8765/");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const ok = text => console.log("ok " + text);

async function run(width) {
  const page = await browser.newPage({ viewport: { width, height: 760 } });
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route(url => url.origin !== base.origin, r => r.abort());
  const open = async (hash, ready) => {
    await page.goto(new URL(hash, base).href, { waitUntil: "domcontentloaded" });
    await page.locator(ready).first().waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${hash} fits ${width}px`);
  };
  const L = text => ok(`${width}px: ${text}`);

  if (width >= 840) {
    // The first tab starts at one x position on every section, on one line with the section name.
    const starts = [];
    for (const [hash, tabs] of [["#wires", ".news-modes"], ["#situation", ".news-modes"], ["#scenarios", ".analysis-tabs"], ["#scorecards", ".analysis-tabs"], ["#markets", "#marketNav"]]) {
      await open(hash, `.view:visible ${tabs} > *`);
      const box = await page.locator(`.view:visible ${tabs} > *`).first().boundingBox();
      starts.push([hash, Math.round(box.x), Math.round(box.y)]);
    }
    for (const at of [1, 2]) {
      const values = starts.map(row => row[at]);
      assert.ok(Math.max(...values) - Math.min(...values) <= 4, "tabs line up: " + JSON.stringify(starts));
    }
    L("section tabs start at the same place");
  }

  await open("#scorecards", "#heat tbody tr");
  assert.deepEqual(await page.locator("#riskScale li").evaluateAll(list => list.map(e => e.textContent.replace(/\s+/g, " ").trim().split(" ")[0])).then(a => a.map(t => t.replace(/[\d.–-]+.*/, ""))),
    ["Minimal", "Moderate", "Elevated", "Severe", "Critical"]);
  const order = await page.evaluate(() => document.getElementById("riskScale").getBoundingClientRect().bottom <= document.getElementById("heat").getBoundingClientRect().top);
  assert.ok(order, "the scale is above the scores");
  const wrap = page.locator(".heatwrap");
  assert.ok(await wrap.evaluate(e => e.scrollWidth <= e.clientWidth + 1), "every score column is in view");
  const contrast = await page.locator("#heat tbody td").evaluateAll(cells => {
    const lum = color => {
      const [r, g, b] = color.match(/[\d.]+/g).slice(0, 3).map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
      return .2126 * r + .7152 * g + .0722 * b;
    };
    return cells.map(cell => {
      const target = [cell, ...cell.querySelectorAll("*")].find(e => /^rgb\(/.test(getComputedStyle(e).backgroundColor));
      if (!target) return 21;
      const s = getComputedStyle(target), a = lum(s.color), b = lum(s.backgroundColor);
      return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    });
  });
  assert.ok(Math.min(...contrast) >= 4.5, "score contrast " + Math.min(...contrast).toFixed(2));
  const countries = await page.locator("#heat tbody tr").count();
  await page.locator('[data-risk-view="chart"]').click();
  assert.equal(await page.locator("#riskPlot .rp-row").count(), countries + 1, "the chart keeps every country");
  assert.equal(await page.isVisible("#heat"), false);
  await page.locator('[data-risk-view="table"]').click();
  assert.equal(await page.isVisible("#heat"), true);
  L("risk scale, contrast, table and chart");

  await open("#scenarios", "#scCases .case");
  assert.match(await page.locator("#scDate").textContent(), /Assessed.*\d/);
  await page.locator("#scBarCard > summary").click();
  await page.locator("#scHow summary").click();
  const how = await page.locator("#scHow").innerText();
  assert.match(how, /Probability[\s\S]*\d+[\s\S]*Confidence[\s\S]*does not make a case more or less likely/);
  L("probability, confidence and date are explained in place");

  await open("#theatres", "#thGrid tr[data-th]");
  assert.match(await page.locator("#theatreTools").textContent(), /level[\s\S]*direction[\s\S]*can differ/i);
  const moved = Number((await page.locator('#theatreFilters [data-scope="moved"]').innerText()).match(/\((\d+)\)/)[1]);
  await page.locator('#theatreFilters [data-scope="moved"]').click();
  assert.equal(await page.locator("#thGrid tr[data-th]").count(), moved);
  assert.equal(await page.locator("#thGrid .an-lv").filter({hasText: /(Up|Down) from/}).count(), moved);
  L("a level change and the review direction are separate");

  await open("#exposure", ".ex-table tbody tr");
  assert.match(await page.locator(".ex-scope").innerText(), /Showing[\s\S]*UAE[\s\S]*all sectors/);
  await page.locator('[data-ex-act="gcc"]').click();
  await page.locator(".ex-chip").filter({ hasText: /^Banks$/ }).click();
  assert.match(await page.locator(".ex-scope").innerText(), /Banks/);
  if (width < 600) await page.locator('#exposureMount [data-desk="scenarios"] > .pf-btn').click();
  assert.match(await page.locator("#exposureMount").innerText(), /same whichever countries you select/);
  L("exposure states its scope");

  await open("#reports", "#guideLibraryTitle");
  assert.equal(await page.locator('.view:visible h1').innerText(), "Research");
  assert.deepEqual(await page.locator("#guideLibrary h2, #researchTitle").allInnerTexts(), ["Deep dives", "Theatre guides", "Research from other publishers"]);
  L("research separates our work from other publishers");

  await open("#markets/indices", "#mkIdx [data-equity-chart]");
  assert.ok(await page.evaluate(() => document.getElementById("indexPeriod").getBoundingClientRect().bottom <= document.getElementById("mkIdx").getBoundingClientRect().top), "the period control is above the table");
  await page.selectOption("#indexPeriod", "war");
  assert.match(await page.locator("#indexBasis").innerText(), /27 Feb 2026/);
  await page.selectOption("#indexPeriod", "7");
  assert.match(await page.locator("#indexBasis").innerText(), /7 days/);
  assert.doesNotMatch(await page.locator("#indexBasis").innerText(), /27 Feb/);
  L("the note under the index table follows the period");

  await open("#markets/commodities", '#commodityRows [data-commodity-chart="brent"]');
  const bases = new Set(await page.locator("#commodityRows .basis").evaluateAll(list => list.map(e => e.firstChild.textContent)));
  for (const word of ["Futures daily close", "Spot", "Monthly average"]) assert.ok(bases.has(word), `${word} in ${[...bases]}`);
  assert.equal(await page.locator("#commodityRows .basis").count(), await page.locator("#commodityRows tr:has(.market-name)").count());
  L("every price says what kind of price it is");

  await open("#markets/shipping", "#cpLadder .cprow");
  assert.equal(await page.locator('#marketNav a[aria-current]').getAttribute("href"), "#markets/chokepoints");
  const evidence = page.locator("#cpLadder .cp-evidence").first();
  assert.equal(await evidence.locator("li").first().isVisible(), false);
  const promised = Number((await evidence.locator("summary").innerText()).match(/(\d+) reports?/)[1]);
  await evidence.locator("summary").click();
  assert.equal(await evidence.locator("li:visible").count(), promised, "the count matches the list");
  assert.equal(await page.locator("#cpLadder").getByText("logged").count(), 0);
  L("shipping evidence opens on request");

  assert.deepEqual(errors, []);
  await page.close();
}

try {
  await Promise.all([1022, 390].map(run));
} finally { await browser.close(); }
