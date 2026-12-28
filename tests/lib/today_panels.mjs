// The panels under Today's first screen. On a phone each starts closed (phone-folds.js); open them as a reader would.
export async function openRest(page) {
  await page.locator("#todayMore").waitFor();
  // Opened panels leave the list, so always take the first one left.
  const closed = page.locator('#todayMore > [data-pf="closed"] .pf-btn:visible');
  while (await closed.count()) await closed.first().click();
}
export async function openMenu(page, id) {
  const menu = page.locator("#" + id);
  if (await menu.evaluate(el => !!el.closest("#todayMore"))) await openRest(page);
  if (!await menu.evaluate(el => el.open)) await menu.locator(":scope > summary").click();
}
