// The news card's publisher summary: named, dated, tidied, and always followed by a way to the full story.
// cardSummary lives in index.html's main script, so the test lifts it and its helpers out of the page source.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const line = name => {
  const found = html.split("\n").find(row => row.startsWith(`const ${name}=`));
  assert.ok(found, `${name} is defined on one line in index.html`);
  return found;
};
const start = html.indexOf("function cardSummary(");
const body = html.slice(start, html.indexOf("\n}\n", start) + 2);
const make = new Function(`${line("esc")}\n${line("fmtT")}\n${line("fmtAgo")}\n${line("tidyText")}\n${body}\nreturn {cardSummary, tidyText};`);
const { cardSummary, tidyText } = make();
const story = { text: "The UAE condemned the attack on Kuwait , using drones , in a statement.", publisher: "Gulf News",
  url: "https://gulfnews.com/a", title: "UAE condemns attack", t: new Date(Date.now() - 2 * 3600e3).toISOString() };

test("the summary names its publisher, says how old the report is and tidies stray spaces", () => {
  const out = cardSummary(story, "#event/wire/x");
  assert.match(out, /card-summary-by">Gulf News</);
  assert.match(out, /<time datetime="[^"]+"[^>]*>2h ago<\/time>/);
  assert.match(out, /Kuwait, using drones, in a statement\./);
});

test("Read more opens the story page and is left out when there is no story page", () => {
  assert.match(cardSummary(story, "#event/wire/x"), /<a class="card-summary-more" href="#event\/wire\/x"[^>]*>Read more<\/a>/);
  assert.doesNotMatch(cardSummary(story, ""), /Read more/);
  assert.doesNotMatch(cardSummary({ ...story, t: undefined }, ""), /<time/);
});

test("tidyText leaves decimals, ellipses and ordinary text alone", () => {
  assert.equal(tidyText("Brent rose 1.5% to $85 ..."), "Brent rose 1.5% to $85 ...");
  assert.equal(tidyText("Talks resume ; no deal yet"), "Talks resume; no deal yet");
  assert.equal(tidyText("a,b"), "a,b");
});
