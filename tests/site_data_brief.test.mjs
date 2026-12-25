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

test("without an AI brief the day shows the headlines that lead Today, with outlets, and a written brief stands", () => {
  const at = h => new Date(Date.now() - h * 36e5).toISOString(), url = n => "https://news.example/" + n;
  const items = [{ url: url(1), source: "Arab News" }];
  const { withTopBrief } = create({ HOUR: 36e5, arr: x => (Array.isArray(x) ? x : []), siteFeed: { items }, safeUrl: u => (/^https:/.test(u) ? u : ""), calendarDate: d => d.toISOString().slice(0, 10) });
  const row = (n, last = 2) => ({ title: "Headline " + n, href: "#event/wire/" + encodeURIComponent(url(n)), last: at(last) });
  const top = { version: 1, lastSuccessfulCheck: at(0.1), rows: [row(1), row(2), row(3), row(4, 30), { title: "Bad", href: "#event/wire/javascript%3Aalert(1)", last: at(1) }] };
  const day = top.lastSuccessfulCheck.slice(0, 10), stub = { date: day, wire: true, bottomLine: "Two holiday stories.", sections: [{ h: "A", points: [] }] };
  window.MenaNewsEvidence = { dispute: r => (r.title === "Headline 2" ? { title: "Denial", source: "AFP", url: url(9) } : null) };
  const brief = withTopBrief({ cols: { briefs: [[day, stub], ["2026-01-01", {}]] } }, top).cols.briefs;
  assert.equal(brief.length, 2);
  assert.deepEqual(brief[0][1].sections[0].points.map(p => p.t), ["Arab News: Headline 1.", "news.example: Headline 2. Another report disputes this.", "news.example: Headline 3."]);
  assert.deepEqual([brief[0][1].sections[0].points[1].s, brief[0][1].sources[2].url], [[1, 2], url(9)]);
  assert.equal(brief[0][1].bottomLine, "3 leading headlines reported in the past 24 hours, ranked as on Today.", "no claim about a file that was not read");
  assert.match(withTopBrief({ cols: { briefs: [] } }, top, true).cols.briefs[0][1].bottomLine, / No AI brief has been written for this day yet\.$/);
  assert.equal(brief[0][1].sources[2].denial, true);
  const written = { cols: { briefs: [[day, { ...stub, wire: false }]] } };
  assert.equal(withTopBrief(written, top), written);
  for (const bad of [null, { ...top, lastSuccessfulCheck: at(5) }, { ...top, rows: top.rows.slice(0, 2) }]) assert.equal(withTopBrief({ cols: { briefs: [] } }, bad).cols.briefs.length, 0);
  delete window.MenaNewsEvidence;
});

test("before the morning brief is due, yesterday's stays in front", t => {
  const dubai = d => new Date(+d + 4 * 36e5).toISOString().slice(0, 10), url = n => "https://news.example/" + n;
  const { withTopBrief } = create({ HOUR: 36e5, arr: x => (Array.isArray(x) ? x : []), siteFeed: { items: [] }, safeUrl: u => u, calendarDate: dubai });
  const written = { bottomLine: "Written.", sections: [{ h: "A", points: [] }] }, stub = { ...written, wire: true };
  const show = (hour, briefs) => {
    const now = Date.UTC(2026, 11, 25, hour - 4); t.mock.timers.reset(); t.mock.timers.enable({ apis: ["Date"], now });
    const at = new Date(now - 6e4).toISOString();
    const rows = [1, 2, 3].map(n => ({ title: n + " killed?", href: "#event/wire/" + encodeURIComponent(url(n)), last: at }));
    return withTopBrief({ cols: { briefs } }, { version: 1, lastSuccessfulCheck: at, rows }, true).cols.briefs;
  };
  assert.deepEqual(show(1, [["2026-12-25", stub], ["2026-12-24", written]]).map(r => r[0]), ["2026-12-24"]);
  const later = show(7, [["2026-12-25", stub], ["2026-12-24", written]]);
  assert.deepEqual(later.map(r => r[0]), ["2026-12-25", "2026-12-24"]);
  assert.equal(later[0][1].sections[0].points[0].t, "news.example: 1 killed?");
  assert.equal(show(1, [["2026-12-24", stub]])[0][0], "2026-12-25", "no written brief yesterday");
});
