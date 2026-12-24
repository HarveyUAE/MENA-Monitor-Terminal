// Today keeps its lower panels behind four tabs, and the map and change tools in two menus. Open them as a reader would.
export async function openPanel(page, key) {
  const tab = page.locator(`#deskPanels [data-panel="${key}"]`);
  await tab.click();
  await page.locator(`#deskPanels [data-panel="${key}"][aria-pressed="true"]`).waitFor();
}
export async function openMenu(page, id) {
  const menu = page.locator("#" + id);
  if (!await menu.evaluate(el => el.open)) await menu.locator(":scope > summary").click();
}
