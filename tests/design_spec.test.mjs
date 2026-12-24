// Keeps every stylesheet on docs/DESIGN-SPEC.md: one spacing scale, one type scale, one set of screen sizes.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

const root = new URL("../", import.meta.url);
const files = [...readdirSync(root).filter(f => /\.(css|js)$/.test(f)), "index.html", "trust/index.html"];
const SPACING = new Set([0, 2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80]);
const TYPE = new Set([11, 12, 14, 16, 20, 24, 32]);
const RADIUS = new Set([0, 2, 4, 8, 99, 999]);
const MIN_WIDTHS = new Set([376, 600, 840, 1024, 1200, 1600]);
const px = (n, unit) => Math.round(n * (unit === "rem" ? 16 : 1) * 100) / 100;

function offScale(text, property, allowed, value = /(?<![\w.#-])(-?)(\d*\.?\d+)(px|rem)\b/g) {
  const bad = [];
  for (const [decl, body] of text.matchAll(new RegExp(`(?<![\\w-])(?:${property})\\s*:\\s*([^;}"'\`\\n]+)`, "g")))
    for (const [, sign, n, unit] of body.replace(/var\(--mobile-nav-height,[^)]*\)/g, "").matchAll(value)) {
      const size = px(+n, unit);
      if (!allowed.has(size) && !(sign && size === 1) && size <= 80) bad.push(decl.trim());
    }
  return bad;
}
const side = "(?:-(?:top|right|bottom|left|inline|block)(?:-(?:start|end))?)?";
const each = check => files.flatMap(f => check(readFileSync(new URL(f, root), "utf8")).map(d => `${f}: ${d}`));

test("padding, margin and gap use the one spacing scale", () =>
  assert.deepEqual(each(t => offScale(t, `(?:padding|margin)${side}|(?:row-|column-)?gap`, SPACING)), []));

test("text uses the type scale", () =>
  assert.deepEqual(each(t => offScale(t, "font(?:-size)?", TYPE, /(?<![\w./-])()(\d*\.?\d+)(px|rem)\b/g)), []));

test("corners use the radius scale", () =>
  assert.deepEqual(each(t => offScale(t, "border(?:-(?:top|bottom|start|end)-(?:left|right|start|end))?-radius", RADIUS)), []));

test("layouts change only at the agreed screen sizes", () =>
  assert.deepEqual(each(t => [...t.matchAll(/@media[^{]+|matchMedia\??\.?\([^;\n]{0,120}/g)].flatMap(([q]) =>
    [...q.matchAll(/\((min|max)-width:\s*([\d.]+)px\)/g)]
      .filter(([, kind, n]) => !MIN_WIDTHS.has(kind === "max" ? +n + 1 : +n)).map(() => q.trim()))), []));
