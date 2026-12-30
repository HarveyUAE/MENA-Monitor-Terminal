// The shared story card: markup for every variant, escaping of hostile text, right-to-left titles, missing fields.
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const SC = require("../story-card.js");

const now = Date.parse("2026-12-16T12:00:00Z");
const iso = minutesAgo => new Date(now - minutesAgo * 60e3).toISOString();
const model = (extra = {}) => ({
  key: "k1", eventId: "e1", idx: 4, title: "Tanker sinks after attack off Djibouti", url: "https://gcaptain.test/a", href: "#event/wire/x",
  theatre: { id: "redsea", name: "Red Sea and the Houthis", short: "Red Sea" }, topic: "Shipping", sev: 4,
  summary: { text: "A tanker sank after being struck.", by: "gCaptain", kind: "publisher" },
  evidence: { status: "confirmed", newsrooms: 2, outlets: 6, independent: 5, tip: "Independent newsrooms confirm the event." },
  reports: 6, outlets: ["gCaptain", "Maritime Executive", "Gulf News"], independent: 5, time: iso(12), first: iso(130), updated: true,
  spark: [1, 0, 2, 1, 3, 1, 0, 1], sparkTitle: "6 reports over 2 hours",
  chips: [{ kind: "theatre", text: "Red Sea and the Houthis", href: "#wires?theatre=redsea" }, { kind: "market", text: "Brent", href: "#markets" }],
  also: ["Maritime Executive", "Gulf News"], alsoMore: 3, read: false, isNew: true, saved: false, watch: false, lead: "gCaptain", ...extra,
});
const render = (m, o = {}) => SC.render(m, { now, ...o });

test("every variant renders a list item that carries the story key, severity and headline link", () => {
  for (const variant of ["lead", "row", "wire", "compact"]) {
    const html = render(model(), { variant });
    assert.match(html, /^<li class="sc sc-\w+ sev4/, variant);
    assert.ok(html.endsWith("</li>"), variant);
    assert.match(html, /data-news-key="k1"/, variant);
    assert.match(html, /data-event-id="e1"/, variant);
    assert.match(html, /data-sev="4"/, variant);
    assert.match(html, /<a class="sc-title" href="#event\/wire\/x" data-wire-url="https:\/\/gcaptain\.test\/a" dir="auto">Tanker sinks/, variant);
  }
});

test("a story card shows the evidence chip in plain words, the sources and the impact chips", () => {
  const html = render(model(), { variant: "row" });
  assert.match(html, /class="ev-chip sc-ev ev-confirmed" title="Independent newsrooms confirm the event\."[^>]*>Confirmed by 2</);
  assert.match(html, /6 outlets|3 outlets/);
  assert.match(html, /<a class="sc-chip sc-theatre" href="#wires\?theatre=redsea"/);
  assert.match(html, /<a class="sc-chip sc-market" href="#markets"/);
  assert.match(html, /<p class="sc-sum" dir="auto"><span class="sc-by">gCaptain<\/span> A tanker sank/);
  assert.match(html, /Serious/, "severity 4 carries its word");
  assert.match(html, /<svg class="sc-spark"/);
});

test("evidence wording never invents verification", () => {
  const e = (status, extra = {}) => SC.evidenceShort({ status, ...extra }, 3).text;
  assert.equal(e("confirmed", { newsrooms: 4 }), "Confirmed by 4");
  assert.equal(e("confirmed", { official: true }), "Official record");
  assert.equal(e("attributed"), "One side\u2019s account");
  assert.equal(e("attributed", { speaker: "Iran" }), "One side\u2019s account");
  assert.equal(e("claimed", { partisanOnly: true }), "Partisan or state media only");
  assert.equal(e("claimed", { partisanOnly: true, sourceScope: "State media only" }), "State media only");
  assert.equal(SC.evidenceShort({ status: "reported", newsrooms: 1 }, 1).text, "Single source");
  assert.equal(SC.evidenceShort({ status: "reported", newsrooms: 1 }, 3).text, "One original report");
  assert.equal(SC.evidenceShort(null, 1).text, "Single source");
  // UKMTO takes its reports from the ships: neither a side's account nor a bare claim, whoever repeats it.
  assert.equal(SC.evidenceShort({ status: "attributed", speaker: "UKMTO", newsrooms: 5 }, 9).text, "Reported by UKMTO");
  const cited = title => SC.normalizeEvidence({ status: "reported", newsrooms: 1 }, title).ukmto === true;
  assert.ok(cited("Another tanker hit in Hormuz: UKMTO issues fresh warning") && cited("Tanker struck in Strait of Hormuz: UKMTO"));
  assert.ok(!cited("Iran rejects UKMTO account of tanker attack"));
  for (const [status, speaker, title] of [["claimed", "Houthis", "Houthis claim attack on tanker in Red Sea after UKMTO reports incident"], ["attributed", "Iran", "Iran denies role after UKMTO reports tanker attack"], ["claimed", "", "Tanker hit a mine, UKMTO reports"]])
    assert.equal(SC.normalizeEvidence({ status, speaker }, title).ukmto, undefined, title);
  assert.ok(!SC.normalizeEvidence({ status: "claimed", speaker: "IRGC", newsrooms: 1 }, "IRGC says tanker hit mine, UKMTO reports explosion").ukmto, "a side's claim stays a claim");
  assert.equal(SC.normalizeEvidence({ status: "claimed", partisanOnly: true, speaker: "UKMTO" }).ukmto, undefined, "state media alone stays state media alone");
  assert.equal(SC.evidenceShort(null, 5).text, "5 reports");
  assert.equal(SC.severityLabel(5), "Critical");
  assert.equal(SC.severityLabel(9), "Critical");
  assert.equal(SC.severityLabel(0), "");
});

test("titles, summaries and chips are escaped", () => {
  const hostile = `<img src=x onerror=alert(1)> "quoted" & 'single'`;
  const html = render(model({ title: hostile, summary: { text: hostile, by: hostile }, why: hostile, chips: [{ kind: "x", text: hostile, href: "#a" }], lead: hostile, outlets: [hostile] }), { variant: "lead" });
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /&quot;quoted&quot; &amp; &#39;single&#39;/);
  assert.match(html, /class="sc-why"/);
});

test("only internal routes and https links are written as hrefs", () => {
  const bad = render(model({ href: "javascript:alert(1)", url: "javascript:alert(1)", chips: [{ text: "x", href: "javascript:alert(1)" }] }), { variant: "row" });
  assert.doesNotMatch(bad, /href="javascript/i);
  assert.match(bad, /<button class="sc-title" type="button" data-rd="n:4"/, "without a story page the headline opens the quick read");
  assert.doesNotMatch(render(model({ url: "http://insecure.test/a" }), { variant: "row" }), /href="http:\/\/insecure/);
  assert.equal(SC.link("#wires?theatre=redsea&topic=Energy"), "#wires?theatre=redsea&topic=Energy");
  assert.equal(SC.link("https://a.test/b"), "https://a.test/b");
  assert.equal(SC.link("//evil.test"), "");
});

test("right-to-left titles take their own direction", () => {
  const html = render(model({ title: "\u0627\u0644\u062d\u0648\u062b\u064a\u0648\u0646 \u064a\u0633\u062a\u0647\u062f\u0641\u0648\u0646 \u0646\u0627\u0642\u0644\u0629" }), { variant: "row" });
  assert.match(html, /dir="auto">\u0627\u0644\u062d\u0648\u062b\u064a\u0648\u0646/);
  assert.match(html, /<p class="sc-sum" dir="auto">/);
});

test("missing fields leave the card valid: no summary, evidence, theatre, time or sources", () => {
  const bare = { key: "k2", title: "Headline only", idx: -1, url: "", href: "", sev: 0, reports: 1, outlets: [], chips: [] };
  for (const variant of ["lead", "row", "wire", "compact"]) {
    const html = render(bare, { variant });
    assert.match(html, /Headline only/, variant);
    assert.doesNotMatch(html, /undefined|null|NaN/, variant);
    assert.doesNotMatch(html, /sc-sum/, variant);
    assert.doesNotMatch(html, /<time/, variant);
  }
  const row = render(bare, { variant: "row" });
  assert.match(row, /<span class="sc-title" dir="auto">Headline only<\/span>/, "no link and no row index: plain text");
  assert.match(row, /Single source/);
  assert.match(row, /sev0/);
  assert.match(row, /Severity not rated/);
});

test("read, new, saved and watchlist state show on the card", () => {
  const html = render(model({ read: true, isNew: true, saved: true, watch: true }), { variant: "row" });
  assert.match(html, /class="sc sc-row sev4 read new hit"/);
  assert.doesNotMatch(html, /sc-new/, "a read story carries no new marker");
  assert.match(html, /data-save="4"[^>]*aria-pressed="true"[^>]*aria-label="Remove from saved"/);
  assert.match(html, /Watchlist/);
  assert.match(render(model({ isNew: true }), { variant: "row" }), /<span class="sc-new"[^>]*>New<\/span>/);
});

test("the source count separates the outlets that report the headline from the rest of the story", () => {
  const outlets = ["A", "B", "C", "D", "E"];
  const text = (evidence, independent) => render(model({ evidence, independent, outlets }), { variant: "lead" }).replace(/<[^>]*>/g, "");
  assert.match(text({ status: "confirmed", outlets: 3, independentCount: 2 }, 2), /3 of 5 outlets report this/);
  assert.match(render(model({ evidence: { status: "confirmed", outlets: 3, independentCount: 2 }, outlets }), { variant: "lead" }), /The other 2 react to it, cover another part of the story or could not be matched to this headline/);
  assert.match(text({ status: "confirmed", outlets: 5, independentCount: 3 }, 3), /5 outlets, 3 independent/);
  // Five newsrooms repeating one side's claim are not five independent confirmations.
  assert.doesNotMatch(text({ status: "claimed", outlets: 5, independentCount: 4 }, 4), /4 independent/);
});

test("the Wire row lists outlets inline and the compact row takes an event toggle and detail", () => {
  const wire = render(model(), { variant: "wire" });
  assert.match(wire, /gCaptain \u00b7 Maritime Executive \u00b7 Gulf News/);
  const compact = render(model(), { variant: "compact", cls: "ev", titleClass: "ev-title", tail: '<button class="ev-tg">6</button>', detail: '<div class="ev-detail"></div>', showOutlet: true });
  assert.match(compact, /class="sc sc-compact sev4 new ev"/);
  assert.match(compact, /class="sc-title ev-title"/);
  assert.match(compact, /<button class="ev-tg">6<\/button><div class="ev-detail"><\/div><\/li>$/);
  assert.match(compact, /Red Sea</, "compact rows use the short theatre name");
});

test("ages read like the rest of the terminal", () => {
  assert.equal(SC.fmtAge(iso(0.2), now), "now");
  assert.equal(SC.fmtAge(iso(12), now), "12m");
  assert.equal(SC.fmtAge(iso(59.8), now), "1h");
  assert.equal(SC.fmtAge(iso(180), now), "3h");
  assert.match(SC.fmtAge(iso(60 * 24 * 5), now), /^\d{1,2} \w{3}$/);
  assert.equal(SC.fmtAge("not a date", now), "");
});

test("the sparkline needs a real shape and says what it shows", () => {
  assert.equal(SC.sparkline([0, 0, 1], "t"), "");
  assert.equal(SC.sparkline([1, 1], "t"), "");
  assert.match(SC.sparkline([1, 2, 0, 3], "4 reports"), /aria-label="4 reports"/);
  assert.equal(SC.sparkline([4, 0, 0, 0, 0, 0, 0, 0]), "", "one busy bucket is not a trend");
});

test("a state-only tanker warning keeps its severity without asserting confirmation", () => {
  const evidence = {status:"confirmed", partisanOnly:true, sourceScope:"State media only", independentCount:0, newsrooms:5};
  for (const variant of ["lead","row","wire","compact"]) {
    const html = render(model({evidence,independent:0,summary:null}), {variant});
    assert.match(html,/Serious if confirmed/);
    assert.match(html,/Potential consequences/);
    assert.match(html,/State media only/);
    assert.match(html,/Unverified claim · State media only · 0 independent reporting origins/);
    assert.doesNotMatch(html,/Confirmed ·|ev-confirmed/);
  }
  for (const independentCount of [0,1]) {
    assert.equal(SC.evidenceShort({status:"confirmed",newsrooms:5,independentCount}).status,"reported");
  }
});

test("grounded impact note and Gulf direct micro-badge show on lead and high-severity rows", () => {
  const html = render(model({ sev: 4, exposure: "gulf-direct", why: "Raises Gulf tanker war-risk premiums." }), { variant: "row" });
  assert.match(html, /class="sc-why"/);
  assert.match(html, /Raises Gulf tanker war-risk premiums\./);
  assert.match(html, /class="sc-chip sc-gulf"/);
  const low = render(model({ sev: 2, exposure: "gulf-direct", why: "Minor routine update." }), { variant: "row" });
  assert.doesNotMatch(low, /class="sc-why"/);
  assert.doesNotMatch(low, /class="sc-chip sc-gulf"/);
});

test("coverage from other sources cannot inflate the count displayed on a provenance card", () => {
  const evidence = {status:"reported", provenance:true, independentCount:1};
  assert.equal(SC.evidenceShort(evidence,5).text,"One original report");
  assert.equal(SC.evidenceShort({...evidence,unverifiedFigures:["injured"]},4).text,"Figures unconfirmed");
  assert.equal(SC.evidenceShort({status:"confirmed",official:true,independentCount:0,provenance:true},1).text,"Official record");
});

test("a wire summary retains both the credited origin and the host", () => {
  assert.equal(SC.publisherCredit("Al-Monitor","Reuters"),"Reuters via Al-Monitor");
  assert.equal(SC.publisherCredit("Reuters","Reuters"),"Reuters");
  assert.equal(SC.publisherCredit("Al-Monitor",""),"Al-Monitor");
});
