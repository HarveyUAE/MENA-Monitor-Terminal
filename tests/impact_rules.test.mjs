// data/impact-rules.json is read by the collector (Python re) and by implications.js (JavaScript RegExp).
// Both must pick the same indicator and market rules for the same text: the fixture is shared with scripts/test_news_index.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const rules = JSON.parse(readFileSync(new URL("../data/impact-rules.json", import.meta.url), "utf8"));
const parity = JSON.parse(readFileSync(new URL("./fixtures/impact-parity.json", import.meta.url), "utf8"));
const taxonomy = JSON.parse(readFileSync(new URL("../data/taxonomy.json", import.meta.url), "utf8"));

test("every rule compiles as a JavaScript regular expression", () => {
  for (const rule of [...rules.indicators, ...rules.markets]) new RegExp(rule.text, "i");
  for (const rule of rules.indicators) new RegExp(rule.name, "i");
  new RegExp(rules.oil, "i");
  new RegExp(rules.lowerText, "i");
});

test("JavaScript picks the same rules as the collector on the shared fixture", () => {
  for (const c of parity.cases) {
    const indicators = rules.indicators.filter((r) => new RegExp(r.text, "i").test(c.text)).map((r) => r.id);
    const markets = rules.markets.filter((r) => new RegExp(r.text, "i").test(c.text)).map((r) => r.id);
    assert.deepEqual(indicators, c.indicators, c.text);
    assert.deepEqual(markets, c.markets, c.text);
  }
});

test("indicator rules only name scenario sets the taxonomy knows", () => {
  const sets = new Set(taxonomy.theatres.map((t) => t.scenario).filter(Boolean));
  for (const rule of rules.indicators) assert.ok(sets.has(rule.set), rule.id);
  for (const family of Object.values(rules.calendarFamily)) for (const id of family) assert.ok(taxonomy.theatres.some((t) => t.id === id), id);
});
