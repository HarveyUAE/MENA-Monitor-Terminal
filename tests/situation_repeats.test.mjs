// situation.js: entries that are likely one incident are shown together. No network.
import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const source = readFileSync(new URL("../situation.js", import.meta.url), "utf8");
const window = {};
vm.runInNewContext(source.slice(source.indexOf("  const PLAIN"), source.indexOf("  const windows = {")), {window, Set, Map, Date, Math, String});
const entry = (id, title, hour, over = {}) => ({id, title, scope: "hormuz", precision: "minute", publishedAt: `2026-12-24T${hour}:00Z`, reports: [{kind: "report"}], ...over});
const pairs = events => [...window.MenaSituationRepeats(events).under].filter(([, list]) => list.length).map(([id, list]) => [id, ...list.map(e => e.id)].join());

test("two outlets on one incident are put together, and nothing is dropped", () => {
  const events = [entry("a", "Two Indian crew missing after tankers struck off Oman coast", "16:04"), entry("b", "UKMTO #269 Attack Strait of Hormuz", "15:50", {reports: [{kind: "official"}]}),
    entry("c", "Three Indian sailors injured and two missing after attack on tanker off Oman", "15:48")];
  assert.deepEqual(pairs(events), ["a,c"]);
  assert.equal(window.MenaSituationRepeats(events).kept.length, 2);
});

test("similar but separate reports stay apart", () => {
  for (const [one, two, over] of [
    ["Two more ships attacked in Hormuz as Iran remains defiant", "Three More Ships Attacked as Gulf Shipping Security Crisis Deepens"],
    ["Two LNG Tanker Attacks Near Hormuz Jolt European Gas Market", "Tanker Attacks Mount Off Iraq as Gulf Shipping Faces Sustained Onslaught"],
    ["Iran says tanker catches fire after hitting sea mine in Hormuz", "IRGC says two oil tankers caught fire after hitting mines, sea traffic slows"],
    ["Tanker catches fire after hitting naval mine east of Oman coast", "Another tanker catches fire after hitting naval mine off Oman coast"],
    ["Gas tanker on fire after projectile strike off UAE, maritime agency says", "Tanker on fire after projectile strike off the coast of Iraq, maritime agency says"],
    ["Second tanker burning after projectile strike near Khor Fakkan", "Third tanker burning after projectile strike near Khor Fakkan"],
    ["Iran war live: IRGC says 2 tankers on fire after hitting mines in Hormuz", "Iran war live: IRGC says 3 tankers on fire after hitting mines"],
    ["Two Indian crew missing after tankers struck off Oman coast", "Indian crew missing after tanker struck off Oman", {publishedAt: "2026-12-26T16:04:00Z"}],
    ["Two Indian crew missing after tankers struck off Oman coast", "Indian crew missing after tanker struck off Oman", {scope: "redsea"}]])
    assert.deepEqual(pairs([entry("a", one, "16:04"), entry("b", two, "15:48", over)]), [], two);
});
