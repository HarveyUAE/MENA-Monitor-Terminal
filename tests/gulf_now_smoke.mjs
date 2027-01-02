// The first screen of Today: the situation in the Gulf. Its figures are recomputed here from the published files, so a wrong
// count fails. Also: old and missing data, the four lenses, news on hover, close-ups, the keyboard, and untrusted text.
// Usage: node tests/gulf_now_smoke.mjs [baseUrl] [outDir]
import assert from "node:assert/strict";
import {mkdirSync, readFileSync} from "node:fs";
import {chromium} from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const OUT = (process.argv[3] || "tests/out") + "/";
mkdirSync(OUT, {recursive: true});
const fixture = name => JSON.parse(readFileSync(new URL("../data/" + name + ".json", import.meta.url)));
const feed = fixture("feed"), desk = fixture("desk"), flows = fixture("portwatch"), oil = fixture("hormuz-exposure"), situation = fixture("situation");
const col = (name, id) => desk.cols[name].find(row => row[0] === id)[1];
const now = Date.parse(feed.lastSuccessfulCheck) + 15 * 60e3, DAY = 864e5;
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath: process.env.CHROMIUM_PATH} : {});
let passed = 0; const ok = (value, message) => { assert.ok(value, message); console.log("PASS " + message); passed++; };

// The checks below are of a day without an escalation, whatever data/escalation.json says today; one block further down turns it on.
const CALM = {version: 1, checkedAt: new Date(now).toISOString(), active: false};
async function open({width = 1440, height = 900, touch = false, at = now, block = [], give = {}, hash = "", scheme = "dark"} = {}) {
  const context = await browser.newContext({viewport: {width, height}, isMobile: touch, hasTouch: touch, reducedMotion: "reduce"});
  await context.addInitScript(s => localStorage.setItem("color-scheme", s), scheme);
  const page = await context.newPage(), errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.clock.setFixedTime(at);
  await page.route(u => u.origin !== base.origin, r => r.abort());
  for (const name of block) await page.route(u => u.pathname.endsWith(name), r => r.fulfill({status: 503, body: ""}));
  for (const [name, body] of Object.entries({"/data/escalation.json": CALM, ...give})) await page.route(u => u.pathname.endsWith(name), r => r.fulfill({json: body}));
  await page.goto(new URL("/" + hash, base).href);
  await page.waitForFunction(() => window.MenaEvents?.ready() && !/^Reading/.test(document.getElementById("gnHead").textContent), null, {timeout: 20000});
  await page.waitForTimeout(700);
  return {page, errors, done: async what => { assert.deepEqual(errors, [], what + ": no script errors"); await context.close(); }};
}

/* ---------- the figures ---------- */
const attack = /^UKMTO #(\d+) · Attack · (.+)$/;
const week = new Map(feed.events.flatMap(e => { const m = attack.exec(e.title || ""), t = Date.parse(e.first); return m && now - t < 7 * DAY && t <= now ? [[m[1], m[2]]] : []; }));
const places = new Set(situation.events.flatMap(e => attack.exec(e.title || "") && e.reports.some(r => Array.isArray(r.position)) ? [attack.exec(e.title)[1]] : []));
const IDS = ["IR", "SA", "AE", "IQ", "KW", "QA", "BH", "OM", "YE"], cards = Object.fromEntries(col("scorecards", "latest").countries.map(c => [c.id, c]));
{
  const {page, done} = await open();
  const head = await page.locator("#gnHead").innerText(), points = col("snapshot", "latest").chokepoints;
  const fresh = id => now - Date.parse(points[id].assessedAt) < 36 * 36e5;
  const says = {Open:"open", Conditional:"open with conditions", Restricted:"restricted", Closed:"closed"};
  if (fresh("hormuz") && points.hormuz.ladder !== "Open") ok(head.includes("Hormuz is " + says[points.hormuz.ladder]), "the headline states the published status: " + head);
  const strait = JSON.parse(readFileSync(new URL("../data/portwatch.json", import.meta.url))).rows.find(r => r.name === "Strait of Hormuz");
  if (fresh("hormuz") && /Restricted|Closed/.test(points.hormuz.ladder)) ok(head.includes(`at ${Math.round(strait.current / strait.usual * 100)}% of usual tracked ships`), "with its share of the usual ships");
  const brent = [await page.locator("#gnSub").innerText(), await page.locator("#gnCost").innerText()].map(t => /\$(\d+\.\d\d)/.exec(t)?.[1]);
  ok(brent[0] && brent[0] === brent[1], "one Brent price in the summary and the costs: " + brent);
  for (const id of ["hormuz", "babelmandeb", "suez"]) if (fresh(id)) ok((await page.locator(`#gnFlow [data-pick="${id}"]`).innerText()).includes(points[id].ladder), `${id}: the same status word as Shipping`);
  if (week.size) ok(head.includes(`${week.size} ship ${week.size === 1 ? "attack" : "attacks"} reported by UKMTO in seven days`), `it counts ${week.size} attacks, one per UKMTO notice`);
  const marks = await page.locator("#gnMap .ship").evaluateAll(els => els.map(el => el.dataset.hover.slice(4)).sort());
  assert.deepEqual(marks, [...week.keys()].filter(n => places.has(n)).sort()); ok(true, `only the ${marks.length} attacks with a published position are drawn`);
  const bars = await page.locator("#gnDays button").evaluateAll(els => els.reduce((n, el) => n + +/: (\d+) ship/.exec(el.getAttribute("aria-label"))[1], 0));
  ok(bars === week.size, "the seven days add up to the same count");
  const shown = await page.locator("#gnStates li").evaluateAll(els => els.map(el => [el.querySelector("button").dataset.pick, el.querySelector("b").textContent]));
  // One scale on the whole page: a card shows the published level, and Iran and Iraq show their theatre's.
  const snap = col("snapshot", "latest"), rated = id => { const r = {IR:snap.theatres.iran, IQ:snap.theatres.iraq}[id] || snap.states?.[id]; return r?.level && now - Date.parse(r.assessedAt) < 72 * 36e5 ? r.level : 0; };
  for (const [id, value] of shown) assert.equal(parseInt(value) || 0, rated(id), id);
  ok(shown.length === IDS.length && shown.every(([, v], i) => !i || (parseInt(v) || 0) <= (parseInt(shown[i - 1][1]) || 0)), "each country shows its published 1 to 5 level, highest first");
  const onMap = await page.locator("#gnMap .land[data-pick]").evaluateAll(els => els.length); ok(onMap >= IDS.length, "every one of them is on the map");
  const far = Object.entries(snap.theatres).filter(([id, t]) => ["levant", "lebanon", "sudan", "turkey", "libya", "nile"].includes(id) && t.level >= 4 && now - Date.parse(t.assessedAt) < 72 * 36e5);
  ok(far.length ? (await page.locator("#gnBeyond").innerText()).includes(`${far.length} more`) : !(await page.locator("#gnBeyond").innerText()), `the ${far.length} theatres at 4 or 5 beyond the map are counted, with a link to them`);
  ok(/Assessed \d+ \w+/.test(await page.locator("#gnScale").innerText()), "and carry their date");
  // Every development carries how far to trust it, its type and its age, and opens inside the site.
  const rows = await page.locator("#gnChanges li").evaluateAll(els => els.map(el => ({tags: el.querySelectorAll(".gn-tag").length, time: el.querySelector("time")?.textContent, href: el.querySelector("a")?.getAttribute("href")})));
  ok(rows.length && rows.every(r => r.tags >= 2 && /^\d+[mhd]$/.test(r.time) && r.href.startsWith("#")), `${rows.length} developments, each tagged and dated`);
  ok(await page.evaluate(() => { const box = document.querySelector("#gnChanges").getBoundingClientRect(); return [...document.querySelectorAll("#gnChanges li:not(.is-cut)")].every(li => li.getBoundingClientRect().bottom <= box.bottom + 1); }), "no story is cut in half");
  ok(await page.evaluate(() => { const links = [...document.querySelectorAll("#gnChanges li > a")]; const seen = links.every(l => { l.focus(); return document.activeElement === l && getComputedStyle(l.parentElement).opacity === "1" && getComputedStyle(l).visibility === "visible"; }); document.activeElement.blur(); document.querySelector("#gnChanges").scrollTop = 0; return seen; }), "every story can still be reached and seen from the keyboard");
  ok(await page.evaluate(() => document.querySelector("#gnStates").getBoundingClientRect().bottom <= innerHeight + 1 && document.querySelector(".gn-news").getBoundingClientRect().bottom <= innerHeight + 1), "it all fits one laptop screen");

  const own = [...week.values()].filter(where => /Strait of Hormuz/.test(where)).length, label = await page.locator('#gnMap .gt[data-pick="hormuz"]').innerText().catch(() => page.locator('#gnMap .gt[data-pick="hormuz"]').textContent());
  ok(own ? label.includes(`${own} of ${week.size} attacks, 7 days`) : !/attack/.test(label), "the strait's label counts only the attacks in the strait: " + own);

  /* ---------- hover and keyboard ---------- */
  const tip = page.locator("#gnTip");
  for (const id of ["SA", "KW", "OM"]) {
    await page.locator(`#gnStates [data-pick="${id}"]`).hover();
    // The first span is the country name. A change in level adds a second span for the delta.
    ok(await tip.isVisible() && (await tip.locator("header b").innerText()) === (await page.locator(`#gnStates [data-pick="${id}"] span`).first().innerText()), id + ": pointing at a country names it at once");
  }
  const box = await page.locator("#gnMap").boundingBox(), at = await page.evaluate(() => { const r = document.querySelector('#gnMap .land[data-pick="YE"]').getBoundingClientRect(); for (let x = r.x; x < r.right; x += 6) for (let y = r.y; y < r.bottom; y += 6) if (document.elementFromPoint(x, y)?.closest("[data-hover]")?.dataset.hover === "YE") return [x, y]; });
  await page.mouse.move(...at);
  ok(/^Yemen/.test(await tip.innerText()) && await tip.evaluate((el, b) => { const r = el.getBoundingClientRect(); return r.left >= b.x && r.right <= b.x + b.width && r.top >= b.y; }, box), "so does the map, with the card inside it");
  // Every name and number on the map answers for its own country, whatever land lies under it.
  const owned = await page.evaluate(() => [...document.querySelectorAll("#gnMap .lab")].flatMap(g => [...g.querySelectorAll("text")].map(t => { const r = t.getBoundingClientRect(); return [g.dataset.of, document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest("[data-pick]")?.dataset.pick]; })));
  ok(owned.length >= 9 && owned.every(([a, b]) => a === b), "each name and number belongs to its own country: " + owned.filter(([a, b]) => a !== b).join(" "));
  await page.keyboard.press("Escape"); ok(!await tip.isVisible(), "Escape puts the card away");
  await page.mouse.move(5, 5);
  await page.locator('#gnMap .gt[data-pick="hormuz"]').focus(); await page.keyboard.press("Shift+Tab"); await page.keyboard.press("Tab");
  ok(await tip.isVisible() && /Hormuz/.test(await tip.innerText()), "a strait reached with the keyboard shows its card");
  await page.keyboard.press("Enter"); await page.waitForTimeout(300);
  ok(await page.evaluate(() => document.activeElement.id === "gnPick") && /^Strait of Hormuz/.test(await page.locator("#gnDetail").innerText()), "Enter opens it and moves there");
  const row = flows.rows.find(r => r.name === "Strait of Hormuz");
  ok((await page.locator("#gnDetail").innerText()).includes(`${Math.round(row.current / row.usual * 100)}% of the ${row.usualYear} average: ${row.current} ships`), "its traffic matches the published count");
  ok(await page.locator("#gnMap .marks.is-near").count() === 1, "and the map moves in");
  const inStrait = [...week.values()].filter(where => /Strait of Hormuz/.test(where)).length;
  ok(!inStrait || new RegExp(`${inStrait} in the strait`, "i").test(await page.locator("#gnDetail").innerText()), "the detail says how many attacks were in the strait itself: " + inStrait);
  // Who the strait reaches: every state once, those with no way round first, each leading to its own panel.
  const reached = await page.locator("#gnDetail .gn-rows li").allInnerTexts();
  ok(reached.length === oil.countries.length + 1 && /^Iraq|^Kuwait/.test(reached[0]) && /^Oman/.test(reached.at(-1)), "who it reaches: " + reached.length + " states, no way round first, Oman last");
  ok(oil.countries.every(c => reached.some(r => r.includes(c.total.toFixed(1)))), "each with the oil it sent through the strait");
  await page.keyboard.press("Escape"); await page.waitForTimeout(300);
  ok(await page.evaluate(() => document.activeElement.dataset.pick === "hormuz" && document.activeElement.classList.contains("gt")), "Escape goes back to the strait on the map");
  // A country: the worst case most likely to reach it, its news, both scores.
  await page.locator('#gnStates [data-pick="KW"]').click(); await page.waitForTimeout(300);
  const kuwait = await page.locator("#gnDetail").innerText(), worst = col("scenarios", "iran").cases.filter(c => /r[45]/.test(c.color)).sort((a, b) => b.prob - a.prob)[0];
  ok(kuwait.includes(worst.name) && kuwait.includes(worst.prob + "%"), "Kuwait shows the worst case most likely to reach it, with its published probability");
  ok(/How Hormuz reaches it/.test(kuwait) && kuwait.includes(oil.countries.find(c => c.id === "KW").total.toFixed(1) + " million barrels") && /None\. No pipeline takes its oil round/.test(kuwait) && /each 1 to 10/.test(kuwait), "why it reaches Kuwait, and its country profile on its own scale");
  await page.evaluate(() => document.querySelector("#gnDetail .gn-body").scrollTop = 60); await page.evaluate(() => { document.querySelector("#gnDetail").dataset.h = ""; window.MenaGulfNow.render(); });
  ok(await page.evaluate(() => document.querySelector("#gnDetail").getClientRects().length && document.querySelector("#gnDetail .gn-body").scrollTop === 60 && document.activeElement.id === "gnPick"), "a refresh leaves the country open where the reader was");
  ok(await page.locator('#gnDetail a[href="#scorecards/KW"]').count() === 1, "and leads to its full profile");
  ok(rated("KW") ? kuwait.startsWith("Kuwait") && kuwait.includes(`Level ${rated("KW")} of 5`) : /not assessed/.test(kuwait), "its level is the one on its card");
  await page.evaluate(() => { location.hash = "#wires"; }); await page.waitForTimeout(500); await page.evaluate(() => { location.hash = "#overview"; }); await page.waitForTimeout(700);
  ok(await page.locator("#gnMap .marks.is-near").count() === 0 && await page.locator("#gnBack").isHidden() && await page.locator("#gnDetail").isHidden(), "coming back to Today shows the region again");

  /* ---------- lenses ---------- */
  for (const [lens, mark] of [["shipping", '.site[data-hover^="port"]'], ["energy", ".ln-cable"], ["military", '.site[data-hover^="ba"]'], ["conflict", ".rim"]]) {
    await page.locator(`[data-maplens="${lens}"]`).click(); await page.locator("#gnMap " + mark).first().waitFor({state: "attached"});
    ok(await page.locator("#gnMap " + mark).count() > 3 && await page.locator(`[data-maplens="${lens}"]`).getAttribute("aria-pressed") === "true" && await page.locator("#gnKey b").count() >= 3, lens + ": shows its own marks and key");
    const clash = await page.evaluate(() => { const r = [...document.querySelectorAll("#gnMap :is(.cn, .pl, .pm)")].map(t => t.getBoundingClientRect()); return r.some((a, i) => r.some((b, j) => j > i && a.left + 2 < b.right && b.left + 2 < a.right && a.top + 4 < b.bottom && b.top + 4 < a.bottom)); });
    ok(!clash, lens + ": no two names overlap");
    const under = await page.evaluate(() => [...document.querySelectorAll("#gnMap .site[data-hover]")].filter(g => { const r = g.querySelector(".hold").getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return hit?.matches(".area"); }).length);
    ok(under === 0, lens + ": no name's area covers a port, base or site");
    await page.screenshot({path: OUT + "gulf-" + lens + ".png"});
  }
  await page.locator('[data-maplens="shipping"]').click(); await page.locator('#gnMap [data-hover="portJebel Ali"] .hold').hover({force: true});
  const jebel = flows.ports.rows.find(r => r.name === "Jebel Ali");
  ok((await tip.innerText()).includes(`${jebel.current} ships in the week`) && (await tip.innerText()).includes(String(jebel.usual)), "a port's card gives its count and its usual");
  await done("wide screen");
}
/* ---------- a link to a strait, a phone, light colours ---------- */
{
  const {page, done} = await open({hash: "#overview/redsea"});
  ok(/^Bab el-Mandeb/.test(await page.locator("#gnDetail").innerText()), "#overview/redsea opens Bab el-Mandeb"); await done("link");
  const news = await open({hash: "#wires"}); await news.page.evaluate(() => { location.hash = "#overview"; });
  ok(await news.page.locator("#gnMap .marks").waitFor({timeout: 3000}).then(() => true, () => false), "Today opened from another page draws its map"); await news.done("from News");
  for (const scheme of ["dark", "light"]) {
    const phone = await open({width: 390, height: 844, touch: true, scheme});
    ok(await phone.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), scheme + " phone: no sideways scroll");
    ok(await phone.page.locator("#gnMap image").first().getAttribute("href") === `map/region-${scheme}-s.webp`, scheme + " phone: the map matches the colours");
    await phone.page.locator('#gnMap .gt[data-pick="hormuz"] .tag').tap(); await phone.page.waitForTimeout(400);
    ok(await phone.page.evaluate(() => document.querySelector("#gnMap").getBoundingClientRect().top < innerHeight / 2 && document.querySelector("#gnDetail").getBoundingClientRect().top < innerHeight), scheme + " phone: a tap opens the strait with the map still in view");
    await phone.page.locator("#gnBack").tap(); await phone.page.waitForTimeout(700);
    await phone.page.evaluate(() => { const el = document.querySelector('#gnMap .land[data-pick="SA"]'), b = el.getBoundingClientRect(); el.dispatchEvent(new MouseEvent("click", {bubbles: true, clientX: b.x + b.width / 2, clientY: b.y + b.height / 2})); }); await phone.page.waitForTimeout(700);
    await phone.page.locator("#gnBack").tap(); await phone.page.waitForTimeout(900);
    ok(await phone.page.evaluate(() => { const r = document.querySelector("#gnMap").getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight / 2; }), scheme + " phone: going back to the region keeps the map in view");
    await phone.page.screenshot({path: OUT + `gulf-phone-${scheme}.png`}); await phone.done(scheme + " phone");
  }
}
/* ---------- which headlines put a mark on land ---------- */
{
  const {page, done} = await open();
  const at = titles => page.evaluate(all => all.map(t => window.MenaGulfNow.strikeAt(t, window.MENA_MAP_DATA.places)?.[0] || ""), titles);
  assert.deepEqual(await at(["Missile strikes Riyadh suburb overnight", "Drones hit Jeddah power station", "Air strikes on Sanaa kill four", "Explosions heard in Erbil"]), ["Riyadh", "Jeddah", "Sanaa", "Erbil"]);
  assert.deepEqual(await at(["Tanker hit by drone off Fujairah", "Doha condemns attack on shipping", "Dubai drone show lights up the bay", "Riyadh warns of new strikes", "Oil laden ship attacked in Red Sea", "UKMTO #200 · Attack · Gulf of Aden"]), ["", "", "", "", "", ""]);
  ok(true, "only a strike or interception at a named town marks the map"); await done("strikes");
}
/* ---------- the panels under the map ---------- */
{
  const {page, done} = await open(); await page.locator("#gnDeck").scrollIntoViewIfNeeded(); await page.waitForSelector("#gnReach .gn-rows li");
  const bab = fixture("bab-exposure"), row = flows.rows.find(r => /Bab/.test(r.name));
  ok(await page.locator("#gnFlow .gn-gates li").count() === 3 && (await page.locator('#gnFlow [data-pick="babelmandeb"]').innerText()).includes(Math.round(row.current / row.usual * 100) + "% of " + row.usualYear), "the three straits with their share of usual traffic");
  ok(await page.locator("#gnPorts li").count() === flows.ports.rows.length, "every tracked port against its usual week");
  await page.click('[data-reach="babelmandeb"]'); const list = await page.locator("#gnReach li").allInnerTexts();
  ok(list.length === bab.countries.length && list.some(x => /Egypt/.test(x) && /50%/.test(x)) && await page.locator('[data-reach="babelmandeb"]').getAttribute("aria-pressed") === "true", "Bab el-Mandeb: " + list.length + " states and what is left of normal");
  ok(await page.evaluate(() => document.activeElement.dataset.reach === "babelmandeb"), "the keyboard stays on the chosen tab");
  await page.hover('#gnReach a[href="#scorecards/EG"]'); ok(/2022\/23/.test(await page.locator("#gnNote").innerText()), "pointing at a row gives its period and source");
  await page.focus('[data-plot="brent"]'); await page.keyboard.press("ArrowLeft"); const one = await page.locator("#gnNote").innerText(); await page.keyboard.press("ArrowLeft"); const two = await page.locator("#gnNote").innerText();
  ok(/\$\d+\.\d\d a barrel/.test(one) && one !== two, "arrow keys read a price line day by day"); await page.keyboard.press("Escape"); ok(await page.locator("#gnNote").isHidden(), "and Escape puts the card away");
  await page.click('#gnPorts [data-pick="SA"]'); await page.waitForTimeout(1500); ok(await page.locator("#gnPick").evaluate(e => e.getBoundingClientRect().top >= 0 && e.getBoundingClientRect().top < innerHeight && /Saudi/.test(e.textContent)), "a port opens its country, in view");
  await page.keyboard.press("Escape"); await page.waitForTimeout(1500); ok(await page.evaluate(() => !!document.activeElement.closest("#gnPorts")), "and closing it returns to that port"); await done("panels");
}
{
  const {page, done} = await open({width:390, height:844, touch:true}); await page.locator("#gnCost").scrollIntoViewIfNeeded(); await page.waitForSelector('[data-plot="brent"]'); await page.waitForTimeout(1500); await page.locator('[data-plot="brent"]').scrollIntoViewIfNeeded(); await page.waitForTimeout(500);
  await page.locator('[data-plot="brent"]').tap(); await page.waitForTimeout(300); ok(/a barrel/.test(await page.locator("#gnNote").innerText()), "on a phone a tap reads the line, and the reading stays");
  ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "the row of panels swipes without widening the page"); await done("panels on a phone");
}
/* ---------- a level the strait holds up, and an alert on it ---------- */
{
  const held = structuredClone(desk), states = held.cols.snapshot.find(r => r[0] === "latest")[1].states;
  Object.assign(states.AE, {level:3, own:1, line:"No material incident on its soil or off its coast in this week's reports. The Strait of Hormuz, on its coast or on its way to sea, is restricted, which sets this minimum."}); Object.assign(states.KW, {level:4, own:4});
  const {page, done} = await open({hash:"#overview/uae", give:{"/data/desk.json":held}}); await page.waitForSelector("#gnOwn");
  ok(/Held at 3 by the Strait of Hormuz.*would be 1\./s.test(await page.locator("#gnOwn").innerText()) && !/calm/i.test(await page.locator("#gnOwn").innerText()) && (await page.locator("#gnDetail").innerText()).split("Strait of Hormuz, on its").length === 2, "the UAE says what it would be on its own, and gives the strait's part once");
  ok(/On their own incidents: .*UAE.* 1/.test(await page.locator("#gnLifted").textContent()) && !/Kuwait/.test(await page.locator("#gnLifted").textContent()), "the strip names only the countries the strait holds up");
  await page.locator("[data-level-alert]").click(); await page.waitForFunction(() => document.getElementById("afMetric").value === "level:AE");
  ok(await page.locator("#afOp").inputValue() === ">=" && await page.locator("#afVal").inputValue() === "4" && /Now 3/.test(await page.locator("#afCur").innerText()), "its alert form is filled in for one level up");
  await page.waitForTimeout(600); ok(await page.evaluate(() => { const r = document.querySelector("#alertForm button[type=submit]").getBoundingClientRect(); return document.activeElement.id === "afVal" && r.top >= 0 && r.bottom <= innerHeight; }), "and the form is on screen with its value in focus"); await done("held level");
}
/* ---------- old, missing and hostile data ---------- */
{
  // Without the pipelines file a state that has a way round must never read as having none.
  const {page, done} = await open({block: ["bypass-routes.json"]});
  for (const [id, words] of [["SA", "Red Sea pipeline"], ["AE", "Fujairah pipeline"], ["IQ", "Almost none"]]) {
    await page.evaluate(id => window.MenaGulfNow.pick(id), id); await page.waitForTimeout(400);
    const text = await page.locator("#gnDetail").innerText(); ok(text.includes(words) && !/None\. No pipeline/.test(text), `without bypass-routes.json ${id} still shows its way round`);
  }
  await done("no pipelines");
}
{
  let {page, done} = await open({at: now + 3 * DAY});
  ok(/No current assessment/.test(await page.locator("#gnHead").innerText()) && !/Restricted|Closed/.test(await page.locator("#gnMap").textContent()), "three days later no strait status is shown as current"); await done("old data");
  ({page, done} = await open({give: {"/data/feed.json": {...feed, lastSuccessfulCheck: new Date(now - 9 * 36e5).toISOString()}}}));
  ok(!/ship attack/.test(await page.locator("#gnHead").innerText()) && !await page.locator("#gnDays button").count() && !/0 attacks|0 ship/.test(await page.locator("#gulfNow").innerText()), "a feed that stopped nine hours ago gives no count of attacks"); await done("stopped feed");
  ({page, done} = await open({block: ["/data/desk.json", "/data/ai-brief.json"]}));
  ok(/could not be loaded/.test(await page.locator("#gnNext").innerText()) && !/No scenario/.test(await page.locator("#gnNext").innerText()), "a failed file is not reported as having no scenarios"); await done("no desk file");
  ({page, done} = await open({block: ["/map/shapes.json"]}));
  ok(await page.locator("#gnStates li").count() === 9 && await page.locator("#gnChanges li").count() > 0, "without the map the scores and news still show"); ok(/could not be loaded/.test(await page.locator("#gnMap").innerText()), "and the map says it could not be loaded"); await done("no map");
  for (const name of ["portwatch", "commodities", "hormuz-exposure", "bypass-routes", "bab-exposure", "shipping", "country-week", "situation", "layers/gps", "travel-advice"]) {
    ({page, done} = await open({block: [`/data/${name}.json`]}));
    await page.locator('#gnStates [data-pick="SA"]').click(); await page.waitForTimeout(200); await page.locator('#gnMap .gt[data-pick="hormuz"]').first().click({force: true}).catch(() => {});
    ok(!/undefined|NaN|null/.test(await page.locator("#gulfNow").innerText()), `without ${name}.json nothing breaks`); await done(name);
  }
  const bad = '<img src=x onerror="window.hit=1">', hostile = structuredClone(feed);
  for (const e of hostile.events) { e.title = attack.test(e.title) ? e.title + bad : bad + e.title; e.tag = e.tag === "Conflict" ? "Conflict" : bad; e.sources = [bad]; if (e.evidence) e.evidence.label = '"' + bad; }
  ({page, done} = await open({give: {"/data/feed.json": hostile}}));
  await page.locator('#gnStates [data-pick="SA"]').hover(); await page.locator('#gnStates [data-pick="SA"]').click(); await page.waitForTimeout(300);
  ok(!await page.evaluate(() => window.hit) && !await page.locator('#gulfNow img[src="x"]').count(), "markup in a headline is shown as text"); await done("hostile text");
}
/* ---------- major escalation: on, and no file at all ---------- */
{
  let {page, done} = await open({block: ["/data/escalation.json"]});
  ok(/^(Hormuz|Bab|Suez|The straits)/.test(await page.locator("#gnHead").innerText()), "with no escalation file the straits lead"); await done("no escalation file");
  ({page, done} = await open());
  const listed = await page.locator("#gnChanges li[data-event-id]").evaluateAll(els => els.map(el => el.dataset.eventId));
  // The lowest listed story whose id is not its key, where the day has one: the file must name the id.
  const stories = listed.slice(1).reverse().map(id => feed.events.find(e => e.eventId === id)).filter(Boolean), lead = stories.find(e => e.eventId !== e.key) || stories[0]; assert.ok(lead, "a listed story");
  const calm = await page.locator("#gnHead").innerText(); await done("calm");
  const iran = col("scenarios", "iran"), at = new Date(now - 36e5).toISOString();
  const war = {...CALM, active: true, since: new Date(Date.parse(iran.assessedAt || iran.asOf) + 6e4).toISOString(), lastMet: at, set: "iran",
    attackers: ["US", "IL"], targets: ["IR"], theatres: ["iran"], reach: ["SA", "KW"], leadEventId: lead.eventId};
  for (const [width, height, touch] of [[1440, 900, false], [390, 844, true]]) {
    ({page, done} = await open({width, height, touch, give: {"/data/escalation.json": war}}));
    ok(await page.locator("#gnHead").innerText() === "The US and Israel are striking Iran. Iran has fired at Saudi Arabia and Kuwait.", "the strikes are the headline at " + width);
    const sub = await page.locator("#gnSub").innerText();
    ok(sub.startsWith(calm) && !/Suez is open/.test(sub), "the strait sentence opens the line under it");
    const rows = await page.locator("#gnChanges li[data-event-id]").evaluateAll(els => els.map(el => el.dataset.eventId));
    ok(rows[0] === lead.eventId && rows.filter(id => id === lead.eventId).length === 1, "the named story is first, once");
    const odds = await page.locator("#gnNext").innerText();
    ok(/Under review\./.test(odds) && !/[▲▼]|Arrows|becomes likelier/.test(odds), "the odds are under review, with no arrows");
    if (touch) ok(await page.locator("#gnSub").evaluate(el => el.getBoundingClientRect().height <= 5.5 * parseFloat(getComputedStyle(el).lineHeight)), "on a phone the line under it is five lines at most");
    await done("escalation " + width);
  }
  ({page, done} = await open({hash: "#scenarios", give: {"/data/escalation.json": war}}));
  await page.waitForFunction(() => /^Under review/.test(document.getElementById("scTitle").textContent));
  const view = await page.locator('[data-view="scenarios"]').innerText();
  ok(!/Latest review ·|Where we are now|likeliest outcome/.test(view), "Scenarios shows no change, latest review or likeliest case"); await done("escalation scenarios");
}
await browser.close();
console.log(`Gulf situation passed ${passed} checks`);
