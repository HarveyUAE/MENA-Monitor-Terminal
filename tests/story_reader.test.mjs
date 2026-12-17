import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const SR = createRequire(import.meta.url)("../story-reader.js");

const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const h = {
  esc, shownPublisher: v => String(v || ""), safeUrl: u => (/^https:\/\//.test(u) ? u : ""),
  timeTag: r => `<time>${esc(r.publishedAt)}</time>`,
  clock: t => ({ day: t.slice(0, 10), date: t.slice(5, 10), hm: t.slice(11, 16), title: t }),
  link: (r, label) => (/^https:\/\//.test(r.url) ? `<a href="${esc(r.url)}">${label}</a>` : label),
};
const src = (n, t, extra = {}) => ({ title: "Report " + n, url: "https://e.test/" + n, publisher: "Outlet " + n, publishedAt: t, kind: "report", ...extra });

test("the timeline reads oldest to newest whatever the input order", () => {
  const model = { sources: [src(3, "2026-12-16T12:00:00Z"), src(1, "2026-12-16T08:00:00Z"), src(2, "2026-12-16T10:00:00Z")] };
  const all = SR.milestones(model);
  assert.deepEqual(all.map(e => e.title), ["Report 1", "Report 2", "Report 3"]);
  assert.equal(all[0].kind, "first");
  assert.equal(all[2].kind, "latest");
  assert.equal(all[1].milestone, false);
  assert.equal(all[0].after, 1);
});

test("collector milestones (kind, delta) mark their reports and one report is first", () => {
  const model = {
    sources: [src(1, "2026-12-16T08:00:00Z"), src(2, "2026-12-16T09:00:00Z"), src(3, "2026-12-16T10:00:00Z"), src(4, "2026-12-16T11:00:00Z")],
    event: { timeline: [{ url: "https://e.test/1", kind: "first" }, { url: "https://e.test/3", kind: "number-change", delta: "casualties 2 to 4" }, { url: "https://e.test/2", kind: "first" }] },
  };
  const all = SR.milestones(model);
  assert.equal(all.filter(e => e.kind === "first").length, 1);
  assert.equal(all[2].kind, "number-change");
  assert.equal(all[2].delta, "casualties 2 to 4");
  const html = SR.timelineHtml(model, h);
  assert.match(html, /Figure changed/);
  assert.match(html, /casualties 2 to 4/);
  assert.match(html, /All reports \(4\)/);
  assert.ok(html.indexOf("Report 1") < html.indexOf("Report 3") && html.indexOf("Report 3") < html.indexOf("Report 4"));
});

test("a single report gets no toggle and says so", () => {
  const html = SR.timelineHtml({ sources: [src(1, "2026-12-16T08:00:00Z")] }, h);
  assert.match(html, /Only one report so far/);
  assert.doesNotMatch(html, /data-rd-tl/);
});

test("hostile text is escaped in every section and unsafe links are not written", () => {
  const evil = `<img src=x onerror=alert(1)> "q"`;
  const model = {
    scope: evil, topic: "x", title: evil,
    sources: [src(1, "2026-12-16T08:00:00Z", { title: evil, publisher: evil, url: "javascript:alert(1)", label: "wire" }), src(2, "2026-12-16T09:00:00Z", { title: evil, publisher: evil, label: "state" })],
    official: [src(9, "2026-12-16T09:00:00Z", { title: evil, publisher: evil, kind: "official" })],
    event: { impact: { theatre: 'a"b', markets: [{ id: evil, why: evil }], countries: ["IQ"] }, timeline: [{ url: "https://e.test/2", kind: "official", delta: evil }] },
  };
  const names = { theatre: evil, market: id => id, set: id => id, country: id => id };
  const out = [SR.timelineHtml(model, h), SR.impactHtml(model, h, names), SR.evidenceHtml(model, h), SR.coverageHtml(model, h)].join("\n");
  assert.doesNotMatch(out, /<img/);
  assert.doesNotMatch(out, /href="javascript/);
  assert.match(out, /&lt;img src=x onerror=alert\(1\)&gt;/);
});

test("source types are counted from report labels", () => {
  const mix = SR.typeMix([{ label: "wire" }, { label: "wire" }, { label: "state" }, { label: "bogus" }, {}]);
  assert.deepEqual(mix.map(m => [m.type, m.count]), [["wire", 2], ["state", 1]]);
});
