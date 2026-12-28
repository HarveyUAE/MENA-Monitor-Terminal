import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { pure } = require('../today-hub.js');

test('attentionSeries slices trailing days and coerces missing counts to zero', () => {
  const days = Array.from({ length: 22 }, (_, i) => ({
    d: `2026-12-${String(i + 1).padStart(2, '0')}`,
    counts: i % 2 === 0 ? { hormuz: i } : {},
  }));
  const series = pure.attentionSeries(days, 'hormuz', 5);
  assert.equal(series.length, 5);
  assert.deepEqual(series[0], { d: '2026-12-18', v: 0 });
  assert.deepEqual(series[1], { d: '2026-12-19', v: 18 });
  assert.deepEqual(pure.attentionSeries(null, 'hormuz'), []);
});

test('attentionSparkSvg supports both {v} objects and [x, v] tuples, and skips empty/zero series', () => {
  assert.equal(pure.attentionSparkSvg([]), '');
  assert.equal(pure.attentionSparkSvg([{ v: 0 }, { v: 0 }]), '');
  const fromObj = pure.attentionSparkSvg([{ v: 2 }, { v: 6 }, { v: 4 }], 'var(--data)');
  assert.match(fromObj, /^<svg class="th-att-spark"/);
  assert.match(fromObj, /latest 4, peak 6/);
  const fromTuple = pure.attentionSparkSvg([[0, 70], [1, 75], [2, 72]], 'var(--amber)');
  assert.match(fromTuple, /stroke="var\(--amber\)"/);
  assert.match(fromTuple, /latest 72, peak 75/);
});

test('a price line uses its own range, so a 4% fall is not drawn flat', () => {
  const heights = svg => [...svg.match(/ d="(M[^"]*)" fill="none"/)[1].matchAll(/[ML][\d.]+ ([\d.]+)/g)].map(m => Number(m[1]));
  const drop = svg => { const y = heights(svg); return y.at(-1) - y[0]; };
  const prices = [[0, 75], [1, 74], [2, 72]];
  assert.ok(drop(pure.attentionSparkSvg(prices, 'var(--data)', true)) > 12);
  assert.ok(drop(pure.attentionSparkSvg(prices)) < 1);
  assert.match(pure.attentionSparkSvg(prices, 'var(--data)', true), /Price \(3d\): latest 72, high 75/);
});

test('formatPortwatchDelta computes signed percentages and handles missing baselines', () => {
  assert.deepEqual(pure.formatPortwatchDelta({ name: 'Hormuz', current: 26, prior: 19 }), {
    name: 'Hormuz',
    current: 26,
    prior: 19,
    pct: ((26 - 19) / 19) * 100,
    dir: 'up',
    text: '+37% vs prior 7d',
  });
  const down = pure.formatPortwatchDelta({ name: 'Bab el-Mandeb', current: 184, prior: 210 });
  assert.equal(down.dir, 'dn');
  assert.equal(down.text, '-12% vs prior 7d');
  // Hormuz at 26 ships in two running weeks is a disrupted strait, not a steady one.
  const shut = pure.formatPortwatchDelta({ name: 'Strait of Hormuz', current: 26, prior: 26, usual: 601, usualYear: 2025 });
  assert.equal(shut.text, '4% of 2025 average · 0% vs prior 7d');
  assert.equal(shut.dir, 'dn');
  assert.equal(pure.formatPortwatchDelta({ name: 'Suez', current: 301, prior: 270, usual: 516, usualYear: 2023 }).text, '58% of 2023 average · +11% vs prior 7d');
  assert.equal(pure.formatPortwatchDelta({ name: 'Suez', current: 100, prior: 0 }).text, '100 transits');
  assert.equal(pure.formatPortwatchDelta({ name: 'Suez' }).text, 'Unavailable');
});

test('buildHoldLabel prefers explicit hold reason and otherwise computes days elapsed', () => {
  assert.equal(
    pure.buildHoldLabel({ reasons: ['Active hold until 28 Dec 2026'], since: '2026-12-01T00:00:00Z' }, Date.parse('2026-12-21T00:00:00Z')),
    'Active hold until 28 Dec 2026'
  );
  assert.equal(
    pure.buildHoldLabel({ since: '2026-12-20T18:00:00Z' }, Date.parse('2026-12-21T00:00:00Z')),
    'Changed in the last 24h'
  );
  assert.equal(
    pure.buildHoldLabel({ since: '2026-12-16T00:00:00Z' }, Date.parse('2026-12-21T00:00:00Z')),
    'At this level for 5 days'
  );
});

test('computeBreakevenRows sorts high-to-low and flags projected breakevens above Brent futures', () => {
  const rows = pure.computeBreakevenRows(
    { SA: 91, AE: 52, BH: 124, QA: null },
    [['SA', 'Saudi Arabia'], ['AE', 'UAE'], ['BH', 'Bahrain'], ['QA', 'Qatar']],
    74
  );
  assert.deepEqual(rows.map(r => r.id), ['BH', 'SA', 'AE']);
  assert.equal(rows[0].over, true);
  assert.equal(rows[0].diff, -50);
  assert.equal(rows[2].over, false);
  assert.equal(rows[2].diff, 22);
  const equal = pure.computeBreakevenRows({ SA: 86.6 }, [['SA', 'Saudi Arabia']], 86.6);
  assert.equal(equal[0].over, false);
  const unavailable = pure.computeBreakevenRows({ SA: 86.6 }, [['SA', 'Saudi Arabia']], null);
  assert.equal(unavailable[0].diff, null);
  assert.equal(unavailable[0].over, false);
});

test('filterOsintItems filters Spectator Index vs institutional leads cleanly', () => {
  const items = [
    { source: 'spectatorindexen.bsky.social', title: 'Iran gas alert' },
    { source: 'ukmto', title: 'Advisory notice' },
    { source: 'other', title: '   ' },
  ];
  const sourcesById = {
    'spectatorindexen.bsky.social': { name: 'The Spectator Index' },
    ukmto: { name: 'UKMTO' },
  };
  assert.equal(pure.filterOsintItems(items, sourcesById, 'all').length, 2);
  assert.deepEqual(pure.filterOsintItems(items, sourcesById, 'spectator').map(x => x.source), ['spectatorindexen.bsky.social']);
  assert.deepEqual(pure.filterOsintItems(items, sourcesById, 'institutional').map(x => x.source), ['ukmto']);
});

test('filterImpactKeys and filterImpactText narrow scenario exposure rows', () => {
  const keys = ['GCC banks', 'M&A and IPO deals', 'Sovereign spreads', 'FX & pegs'];
  assert.deepEqual(pure.filterImpactKeys(keys, 'all'), keys);
  assert.deepEqual(pure.filterImpactKeys(keys, 'banks'), ['GCC banks']);
  assert.deepEqual(pure.filterImpactKeys(keys, 'deals'), ['M&A and IPO deals']);
  assert.deepEqual(pure.filterImpactKeys(keys, 'fx'), ['FX & pegs']);
  assert.deepEqual(pure.filterImpactKeys(keys, 'sovereigns'), ['Sovereign spreads']);
  assert.deepEqual(pure.filterImpactKeys(['General'], 'banks'), ['General']);
  assert.equal(pure.filterImpactText('Saudi PIF and Riyadh issuance slow', 'sa'), true);
  assert.equal(pure.filterImpactText('Egypt EGP pressure rises', 'ae'), false);
  assert.equal(pure.filterImpactText('Egypt EGP pressure rises', 'eg'), true);
});

test('assembleDossier normalizes schema and preserves potentially unsafe text for downstream esc()', () => {
  const d = pure.assembleDossier({
    id: 'hormuz',
    name: 'Hormuz',
    levelObj: { level: 0, line: '<script>alert(1)</script>' },
    shadow: { published: 4, gulf: { channel: 'Energy', text: 'Tanker insurance spike' }, reasons: ['Hold until 24 Dec'] },
    guide: { question: 'Can shipping stay open?', chapters: [{ id: 'summary', entries: [] }], sources: { s1: { title: 'EIA' } } },
    context: { deskView: 'Elevated risk', actors: [{ name: 'IRGC' }], disagree: [{ who: 'IMF', view: 'Contained' }] },
    stories: [{ title: '1' }, { title: '2' }, { title: '3' }, { title: '4' }],
    research: [],
    reports: [{ id: 'r1' }],
  });
  assert.equal(d.level, 4);
  assert.equal(d.line, '<script>alert(1)</script>');
  assert.equal(d.holdLabel, 'Hold until 24 Dec');
  assert.equal(d.gulf.channel, 'Energy');
  assert.equal(d.stories.length, 3);
  assert.equal(d.disagree[0].who, 'IMF');
  assert.ok(d.chapters.summary);
});

test('possessive handles plural nouns ending in s without doubling apostrophe-s', () => {
  assert.equal(pure.possessive("Iran's Revolutionary Guards"), "Iran's Revolutionary Guards'");
  assert.equal(pure.possessive('Hamas'), "Hamas'");
  assert.equal(pure.possessive('UAE'), "UAE's");
  assert.equal(pure.possessive("Iran's"), "Iran's");
  assert.equal(pure.possessive(''), '');
});

test('clipSentence trims cleanly at sentence boundaries and avoids dangling prepositions', () => {
  assert.equal(
    pure.clipSentence('Tanker transits fell 14% this week. Insurers raised war-risk premiums across the Gulf corridor while charterers paused bookings.', 90),
    'Tanker transits fell 14% this week.'
  );
  const noPeriod = pure.clipSentence('Gulf central banks monitor liquidity across interbank desks ahead of the Federal Reserve policy announcement in January', 75);
  assert.ok(noPeriod.endsWith('…'));
  assert.doesNotMatch(noPeriod, /\s(?:of|to|in|the|and|for|with|ahead)…$/i);
});

test('curateUpcoming deduplicates recurring series to next occurrence and prioritizes high relevance', () => {
  const curated = pure.curateUpcoming([
    { date: '2026-12-23', title: 'U.S. weekly petroleum inventories', relevance: 'medium' },
    { date: '2026-12-30', title: 'U.S. weekly petroleum inventories', relevance: 'medium' },
    { date: '2026-12-31', title: 'UNIFIL mandate expires under Resolution 2790', relevance: 'high' },
    { date: '2027-01-05', title: 'Saudi Aramco crude prices for February', relevance: 'high' },
  ]);
  assert.equal(curated.length, 3);
  assert.deepEqual(
    curated.map(e => [e.date, e.title]),
    [
      ['2026-12-31', 'UNIFIL mandate expires under Resolution 2790'],
      ['2027-01-05', 'Saudi Aramco crude prices for February'],
      ['2026-12-23', 'U.S. weekly petroleum inventories'],
    ]
  );
});

test('formatOperatorNote splits multi-sentence notes into bold lead and collapsible detail', () => {
  const split = pure.formatOperatorNote('War-risk premiums remain elevated for Hormuz transits. Charterers should verify notice windows with underwriters before fixing vessels.');
  assert.equal(split.lead, 'War-risk premiums remain elevated for Hormuz transits.');
  assert.equal(split.rest, 'Charterers should verify notice windows with underwriters before fixing vessels.');
  const single = pure.formatOperatorNote('Check current OFAC SDN updates before clearing counterparties.');
  assert.equal(single.lead, 'Check current OFAC SDN updates before clearing counterparties.');
  assert.equal(single.rest, '');
});


test("coverage groups retain each assessment and select distinct reports by publication date",()=>{
  const {coverageGroups, theatres}=require("../data/taxonomy.json");
  const [gulf,south]=coverageGroups;
  assert.deepEqual(gulf.theatres,["hormuz","iran"]);
  assert.deepEqual(south.theatres,["redsea"]);
  for(const g of coverageGroups)for(const id of g.theatres)assert.ok(theatres.some(t=>t.id===id));
  const report=(theatre,eventKey,d,countries=[])=>({theatre,eventKey,countries,title:eventKey,
    url:"https://example.com/"+eventKey,t:"2026-01-0"+d+"T10:00:00Z"});
  const items=[report("iran","same",1),report("iran","same",6),report("iran","other",5),
    report("iran","third",4),report("hormuz","ship",2),report("gulf","Yemen",3,["YE"]),
    report("redsea","port",1),report("levant","unrelated",9),
    {...report("iran","unsafe",8),url:"javascript:void(0)"},report("iran","invalid","x")];
  const rows=pure.theatreStories(items,gulf);
  assert.deepEqual(rows.map(s=>s.row.title),["same","other","third","ship"]);
  assert.deepEqual(pure.theatreLeads(rows,gulf).map(s=>s.row.title),["same","other","ship"]);
  assert.deepEqual(pure.theatreStories(items,south).map(s=>s.row.title),["Yemen","port"]);
  assert.equal(pure.theatreStories(items,{theatres:["hormuz"]}).length,1);
  // An accident or a story no theatre rule matched is news, not theatre intelligence.
  assert.deepEqual(pure.theatreStories([{...report("iran","crash",9),offTheatre:true},report("iran","talks",2)],gulf).map(s=>s.row.title),["talks"]);
  // A routine item leads only when nothing weightier is left.
  const ranked=pure.theatreStories([{...report("iran","warehouse",9),severity:1},{...report("iran","raid",3),severity:4}],gulf);
  assert.deepEqual(ranked.map(s=>s.row.title),["warehouse","raid"]);
  assert.deepEqual(pure.theatreLeads([...ranked,...pure.theatreStories([{...report("hormuz","mine",1),severity:4},
    {...report("hormuz","convoy",2),severity:3}],gulf)],gulf).map(s=>s.row.title),["raid","convoy","mine"]);
});

test('reasonText says how a level was set in plain words and leaves unknown notes alone', () => {
  assert.equal(pure.reasonText(['held at 5: criterion last met 2026-12-26, hold until 2026-12-31']), 'Held at 5: last met on 26 Dec. It can fall after 31 Dec if nothing as serious happens.');
  assert.equal(pure.reasonText(['highest of its countries: SA, KW', 'criterion 4 met']), "Set by its highest country: Saudi Arabia, Kuwait. This week's reports meet level 4.");
  assert.equal(pure.reasonText(['A new note']), 'A new note');
});
