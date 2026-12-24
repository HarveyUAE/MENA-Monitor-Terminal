// A :has() on <html>, :root or <body> makes the browser restyle the whole page on every change.
// Page state goes on <html> as a class instead (see the inline script in index.html).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

const root = new URL("../", import.meta.url);
const read = file => readFileSync(new URL(file, root), "utf8");
/* The part of each selector that applies to the page root itself, up to the first space or comma outside brackets. */
function pageHas(css) {
  const found = [];
  for (const m of css.matchAll(/(?<![\w.#-])(?:html|:root|body)(?=[.:#[])/g)) {
    let end = m.index, depth = 0;
    for (; end < css.length && css[end] !== "{"; end++) {
      if ("([".includes(css[end])) depth++;
      else if (")]".includes(css[end])) depth--;
      else if (!depth && /[\s,>+~]/.test(css[end])) break;
    }
    const own = css.slice(m.index, end);
    if (own.includes(":has(")) found.push(own);
  }
  return found;
}

test("no stylesheet puts :has() on the page root", () => {
  const files = [...readdirSync(root).filter(f => f.endsWith(".css")), "index.html"];
  const found = files.flatMap(f => pageHas(read(f)).map(m => `${f}: ${m}`));
  assert.deepEqual(found, []);
});

test("the guard recognises the forms it replaced", () => {
  for (const css of ["html:has(.x) {", "html.term:has(#mobileNav) {", "body:not(:has(#mobileNav)) #mtabs {", ":root:has(> head > meta) {", ':root:is([data-theme="light"], :has(> head)) {'])
    assert.equal(pageHas(css).length, 1, css);
  assert.deepEqual(pageHas("html.term #feed .sc-act:has(.sc-save) {"), []);
});
