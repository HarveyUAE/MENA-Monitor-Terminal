import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
globalThis.window = { MenaEnglish: { text: () => true } };
const { create } = require("../site-data.js");
const { withAiBrief } = create({ HOUR: 36e5, arr: x => (Array.isArray(x) ? x : []) });

const made = new Date(Date.now() - 36e5).toISOString();
const draft = { generatedAt: made, model: "gemini", brief: { date: "2026-12-23", bottomLine: "Draft", sections: [{ h: "A", points: [] }],
  keyJudgments: [{ t: "Armed stalemate at 46 per cent." }], sources: [] } };

test("the desk's published copy of today's draft wins, so its synced scenario odds show", () => {
  const edition = { ...draft.brief, generatedAt: made, aiModel: "gemini", keyJudgments: [{ t: "Armed stalemate at 51 per cent." }] };
  const desk = { cols: { briefs: [["2026-12-23", edition]] } };
  assert.equal(withAiBrief(desk, draft), desk);
});

test("a newer draft than the desk's edition still replaces it", () => {
  const older = { ...draft.brief, generatedAt: new Date(Date.now() - 5 * 36e5).toISOString(), aiModel: "gemini" };
  const desk = { cols: { briefs: [["2026-12-23", older]] } };
  const out = withAiBrief(desk, draft);
  assert.equal(out.cols.briefs[0][1].keyJudgments[0].t, "Armed stalemate at 46 per cent.");
  assert.equal(out.cols.briefs[0][1].generatedAt, made);
});
