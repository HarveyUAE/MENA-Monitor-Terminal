// Today keeps everything below its first screens in one closed section, with four tabs inside, and the map and change tools
// in two menus. Open them as a reader would.
export async function openRest(page) {
  const rest = page.locator("#todayMore");
  if (!await rest.evaluate(el => el.open)) await rest.locator(":scope > summary").click();
}
export async function openPanel(page, key) {
  await openRest(page);
  const tab = page.locator(`#deskPanels [data-panel="${key}"]`);
  await tab.click();
  await page.locator(`#deskPanels [data-panel="${key}"][aria-pressed="true"]`).waitFor();
}
export async function openMenu(page, id) {
  const menu = page.locator("#" + id);
  if (await menu.evaluate(el => !!el.closest("#todayMore"))) await openRest(page);
  if (!await menu.evaluate(el => el.open)) await menu.locator(":scope > summary").click();
}
