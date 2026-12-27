// The text helpers behind a story card's summary. The card itself is covered by tests/story_card.test.mjs.
// tidyText lives in index.html's main script, so the test lifts it out of the page source.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const line = name => {
  const found = html.split("\n").find(row => row.startsWith(`const ${name}=`));
  assert.ok(found, `${name} is defined on one line in index.html`);
  return found;
};
const { tidyText } = new Function(`${line("tidyText")}\nreturn {tidyText};`)();

test("tidyText removes the stray space before punctuation that publishers leave in summaries", () => {
  assert.equal(tidyText("The UAE condemned the attack on Kuwait , using drones , in a statement."), "The UAE condemned the attack on Kuwait, using drones, in a statement.");
});

test("tidyText leaves decimals, ellipses and ordinary text alone", () => {
  assert.equal(tidyText("Brent rose 1.5% to $85 ..."), "Brent rose 1.5% to $85 ...");
  assert.equal(tidyText("Talks resume ; no deal yet"), "Talks resume; no deal yet");
  assert.equal(tidyText("a,b"), "a,b");
  assert.equal(tidyText(null), "");
});

test("a story card summary is attributed to its publisher and read from the model, not the page", () => {
  const model = readFileSync(new URL("../story-model.js", import.meta.url), "utf8");
  assert.match(model, /function storyModel\(/, "story-model.js builds one card model for every surface");
  assert.match(model, /by:window\.MenaStoryCard\.publisherCredit\(story\.publisher,wire\)\+/, "a publisher summary names its publisher");
});
