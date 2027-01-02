import {chromium} from 'playwright';
import assert from 'node:assert/strict';

// Arrange panels: one list orders and hides the panels under the first screen of Today. The first screen never moves, the page is
// untouched until the reader changes something, and a stored order that cannot be read is no order at all.
const base = new URL(process.argv[2] || 'http://localhost:4173/'), KEY = 'menaTodayLayout.v1';
const USUAL = ['deck', 'prices', 'changes', 'next', 'elsewhere', 'sanctions', 'brief', 'watch'];
const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH});
/* What the reader sees from the top down, read from the page itself and not from the store. */
const panels = page => page.evaluate(() => {
  const id = el => el.id === 'gnDeck' ? 'deck' : el.dataset.lower, shown = el => getComputedStyle(el).display !== 'none' || el.id === 'todayWatchCard' && !el.hasAttribute('data-away');
  return [...document.querySelectorAll('#gnDeck, #todayMore > [data-lower]')].filter(shown).map(id);
});
const stored = page => page.evaluate(key => localStorage.getItem(key), KEY);
const button = (page, id, what) => page.locator(`.arrange [data-id="${id}"] [data-do="${what}"]`);
const said = page => page.locator('.arrange [role=status]').innerText();
try {
  for (const width of [1440, 390]) {
    const page = await browser.newPage({viewport: {width, height: width > 600 ? 900 : 844}, deviceScaleFactor: 0.65}), errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route(u => u.origin !== base.origin, r => r.abort());
    const open = async (hash = '') => { await page.goto('about:blank'); await page.goto(new URL(hash, base).href); await page.locator('#gnStates li').first().waitFor(); };

    // Untouched: the usual order, the strip with the first screen, nothing stored, one quiet link at the foot.
    await open();
    assert.deepEqual(await panels(page), USUAL);
    assert.equal(await page.evaluate(() => document.getElementById('gnDeck').closest('#todayMore')), null, 'the strip stays with the first screen');
    assert.equal(await stored(page), null);
    assert.equal((await page.locator('#todayArrange').innerText()).trim(), 'Arrange panels');

    // By keyboard alone: open, move a panel up twice, hide one, undo it, hide it again, close.
    await page.locator('#todayArrange [data-arrange=open]').focus();
    await page.keyboard.press('Enter');
    await page.locator('dialog.arrange[open]').waitFor();
    assert.equal(await page.evaluate(() => document.activeElement.dataset.do), 'done');
    assert.equal(await button(page, 'deck', 'up').getAttribute('aria-disabled'), 'true');
    await button(page, 'next', 'up').focus();
    await page.keyboard.press('Enter');
    assert.equal(await said(page), 'Coming up is now 3 of 8.');
    assert.equal(await page.evaluate(() => document.activeElement.closest('[data-id]').dataset.id + ' ' + document.activeElement.dataset.do), 'next up', 'the focus moves with the panel');
    await page.keyboard.press('Enter');
    await button(page, 'brief', 'show').focus();
    await page.keyboard.press('Enter');
    assert.equal(await said(page), 'Daily brief hidden.');
    await page.locator('.arrange [data-do=undo]').press('Enter');
    assert.equal(await said(page), 'Last change undone.');
    assert.ok((await panels(page)).includes('brief'));
    await button(page, 'brief', 'show').press('Enter');
    await page.keyboard.press('Escape');
    await page.locator('dialog.arrange').waitFor({state: 'hidden'});
    // The dialog is hidden at once, but its close event, which places the focus, is a later task.
    await page.waitForFunction(() => document.activeElement.dataset.arrange === 'open', null, {timeout: 5000})
      .catch(() => assert.fail('the focus returns to the link'));
    const mine = ['deck', 'next', 'prices', 'changes', 'elsewhere', 'sanctions', 'watch'];
    assert.deepEqual(await panels(page), mine);
    assert.match(await page.locator('#todayArrange').innerText(), /Hidden by you: Daily brief\./);

    // Width: a choice only where there are two columns. A hidden panel with something urgent still says so.
    await page.locator('#todayArrange [data-arrange=open]').click();
    assert.equal(await page.locator('.arrange [data-do=width]:visible').count(), width >= 1024 ? 7 : 0);
    if (width >= 1024) {
      const wide = () => page.evaluate(() => document.querySelector('[data-lower=prices]').getBoundingClientRect().width / document.getElementById('todayMore').clientWidth);
      assert.ok(await wide() < .6); await button(page, 'prices', 'width').press('Enter');
      assert.equal(await said(page), 'Market prices takes the full width.'); assert.ok(await wide() > .9);
      await page.locator('.arrange [data-do=undo]').press('Enter'); assert.ok(await wide() < .6);
    }
    await page.keyboard.press('Escape');
    await page.evaluate(() => { const own = MenaTodayMore.notices; MenaTodayMore.notices = () => [{panel: 'brief', href: '#brief', text: 'Test notice'}, {panel: 'changes', href: '#alerts', text: 'Not hidden'}]; MenaToday.line(); MenaTodayMore.notices = own; });
    assert.deepEqual(await page.locator('#todayArrange > a').allTextContents(), ['Test notice']);

    // Kept for the next visit, and in place before the panels are drawn.
    await open();
    assert.deepEqual(await panels(page), mine);
    const order = await page.evaluate(() => [...document.querySelectorAll('#todayMore > *')].map(el => el.getBoundingClientRect()).filter(r => r.width).map(r => Math.round(r.top + scrollY)));
    assert.deepEqual(order, [...order].sort((a, b) => a - b), 'the page reads in the stored order');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'no sideways scroll');
    // The strip still answers where it now stands.
    await page.locator('#gnDeck').scrollIntoViewIfNeeded();
    await page.locator('#gnDeck [data-reach]').nth(1).click();
    assert.equal(await page.locator('#gnDeck [data-reach]').nth(1).getAttribute('aria-pressed'), 'true');
    // A link that leads to a hidden panel shows it for that visit and changes nothing.
    await open('#overview/brief');
    assert.ok((await panels(page)).includes('brief'));
    assert.match(await page.locator('#todayArrange').innerText(), /^Hidden by you, but shown for this visit because a link led here: Daily brief\./);
    await page.evaluate(() => { location.hash = '#overview'; });
    await page.waitForFunction(() => getComputedStyle(document.getElementById('todayBrief')).display === 'none');
    // Show all keeps the order; Reset goes back to the usual page and leaves nothing behind.
    await page.locator('#todayArrange [data-arrange=all]').click();
    assert.deepEqual(await panels(page), ['deck', 'next', 'prices', 'changes', 'elsewhere', 'sanctions', 'brief', 'watch']);
    await page.locator('#todayArrange [data-arrange=reset]').click();
    assert.deepEqual(await panels(page), USUAL);
    assert.equal(await stored(page), null);
    // A slip on either link is taken back right there.
    await page.locator('#todayArrange [data-arrange=undo]').click();
    assert.deepEqual(await panels(page), ['deck', 'next', 'prices', 'changes', 'elsewhere', 'sanctions', 'brief', 'watch']);
    await page.locator('#todayArrange [data-arrange=reset]').click();
    assert.equal(await stored(page), null);
    // Opened from Views, the list gives the focus back at the top of the page and not at its foot.
    if (width > 600) {
      await page.evaluate(() => scrollTo(0, 0));
      await page.locator('#openViews').click(); await page.locator('#svArrange').click();
      await page.locator('dialog.arrange').waitFor(); await page.keyboard.press('Escape');
      await page.locator('dialog.arrange').waitFor({state: 'hidden'});
      assert.ok(await page.evaluate(() => scrollY < 200), 'the page stays where the reader was');
    }

    // What cannot be read is no order; what is not known is left out; what is new takes its usual place and says so.
    for (const bad of ['{', '[]', '"x"', '{"order":"prices"}', '{"order":["nothing"]}', 'null']) {
      await page.evaluate(([key, value]) => localStorage.setItem(key, value), [KEY, bad]);
      await open();
      assert.deepEqual(await panels(page), USUAL, bad);
    }
    await page.evaluate(([key, value]) => localStorage.setItem(key, value), [KEY, JSON.stringify({v: 1, order: ['sanctions', 'nothing', 'prices', 'prices', 'deck', 'changes', 'next', 'brief', 'watch'], hidden: ['next', 'nothing']})]);
    await open();
    assert.deepEqual(await panels(page), ['sanctions', 'prices', 'deck', 'changes', 'elsewhere', 'brief', 'watch']);
    await page.evaluate(() => window.MenaToday.open());
    assert.match(await page.locator('.arrange [data-id=elsewhere]').innerText(), /New/);
    const box = await page.locator('dialog.arrange').boundingBox();
    assert.ok(box.x >= 0 && box.x + box.width <= width && box.y >= 0 && box.y + box.height <= (width > 600 ? 900 : 844) + 1, 'the whole list fits the screen');
    if (width < 600) assert.ok(await page.locator('.arrange button:not(.arr-w)').evaluateAll(all => all.every(b => b.getBoundingClientRect().height >= 43.5)), 'thumb-sized controls');
    await page.locator('.arrange [data-do=reset]').click();
    assert.equal(await stored(page), null);
    assert.deepEqual(errors, []);
    console.log('Arrange panels passed at', width);
    await page.close();
  }
  // A half panel beside one with nothing to show takes the row.
  { const page = await browser.newPage({viewport: {width: 1440, height: 900}}); await page.route(u => u.origin !== base.origin, r => r.abort()); await page.goto(base.href);
    await page.evaluate(([k, order]) => localStorage.setItem(k, JSON.stringify({v: 1, order, hidden: [], wide: ['deck']})), [KEY, USUAL]); await page.reload(); await page.locator('#gnStates li').first().waitFor(); await page.waitForTimeout(500);
    assert.equal(await page.locator('#todayWatchCard').isVisible(), false); const grid = await page.locator('#todayMore').boundingBox(), brief = await page.locator('#todayBrief').boundingBox(), sanc = await page.locator('[data-lower=sanctions]').boundingBox();
    assert.ok(brief.width > grid.width * .9 || Math.abs(brief.y - sanc.y) < 2, 'the brief has a neighbor or the row'); await page.close(); }
  // A tablet is wide and still worked by thumb.
  const tablet = await (await browser.newContext({viewport: {width: 820, height: 600}, hasTouch: true, isMobile: true})).newPage();
  await tablet.route(u => u.origin !== base.origin, r => r.abort());
  await tablet.goto(base.href); await tablet.locator('#gnStates li').first().waitFor();
  await tablet.evaluate(() => window.MenaToday.open());
  assert.deepEqual(await tablet.locator('.arrange button:not(.arr-w)').evaluateAll(all => all.filter(b => Math.min(b.getBoundingClientRect().height, b.getBoundingClientRect().width) < 43.5).map(b => b.textContent)), [], 'thumb-sized controls');
  const undoBox = await tablet.locator('.arrange [data-do=undo]').boundingBox();
  assert.ok(undoBox.y + undoBox.height <= 600, 'Undo stays in sight on a short screen');
} finally { await browser.close(); }
