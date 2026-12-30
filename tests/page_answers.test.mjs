import {test} from "node:test";
import assert from "node:assert/strict";
import "../page-answers.js";
const {exposure, scores, weakest, scenarios, theatres, levels, since, markets, price, indices, leaders, commodities, above, calendar, fiscal, dubai, hormuz, strait, finance, straits} = globalThis.MenaAnswers;
const now = Date.parse("2026-12-29T12:00:00Z");
const set = {cases: [{id: "a", name: "Armed stalemate", prob: 55}, {id: "b", name: "War", prob: 45}], history: [{d: "2026-12-18", p: {a: 40, b: 60}}, {d: "2026-12-19", p: {a: 46, b: 54}}, {d: "2026-12-27", p: {a: 53, b: 47}}, {d: "2026-12-28", p: {a: 55, b: 45}}]};

test("a scenario set leads with its likeliest case and the change since the day Today uses", () => {
  assert.equal(since(set).d, "2026-12-19");
  assert.equal(scenarios(set), "Armed stalemate is the likeliest outcome at 55%, up 9 points since 19 Dec.");
  assert.equal(scenarios({cases: set.cases, history: []}), "Armed stalemate is the likeliest outcome at 55%.");
  assert.equal(scenarios({cases: [{id: "a", name: "A", prob: 50}, {id: "b", name: "B", prob: 50}]}), "A and B are equally likely, at 50% each.");
  assert.equal(scenarios({}), "");
});
test("theatres lead with how many are at the top level and the latest move", () => {
  const rows = [{name: "Iran", level: 5, prev: 4, changedAt: "2026-12-29T04:00:00Z"}, {name: "Iraq", level: 5}, {name: "Libya", level: 3}];
  assert.equal(theatres(rows, now), "2 of 3 theatres are at 5 of 5, active conflict; Iran rose from 4 to 5 on 29 Dec.");
  assert.equal(theatres([{name: "Libya", level: 3, prev: 2, changedAt: "2026-12-01T04:00:00Z"}], now), "Libya is at 3 of 5, elevated; no level has moved in seven days.");
  assert.equal(theatres([{name: "Libya", level: 0}], now), "");
});
test("three-way ties name all three, and an unrated theatre is not counted silently", () => {
  assert.equal(scenarios({cases: ["Truce", "Saudi–Houthi war", "Attrition"].map((name, i) => ({id: "x" + i, name, prob: 30}))}), "Truce, Saudi–Houthi war and Attrition are equally likely, at 30% each.");
  assert.equal(theatres([{name: "Iran", level: 5}, {name: "Iraq", level: 5}, {name: "Libya", level: 0}], now), "All 2 rated theatres are at 5 of 5, active conflict; no level has moved in seven days.");
});
test("daily levels cover every Dubai day since the scale changed, with the moves inside a day", () => {
  const from = Date.parse("2026-12-25T06:00:00Z"), changes = [{theatre: "nile", from: 3, to: 2, at: "2026-12-27T05:00:00Z"}, {theatre: "nile", from: 2, to: 3, at: "2026-12-27T16:00:00Z"}, {theatre: "iraq", from: 1, to: 2, at: "2026-12-28T00:00:00Z"}];
  const days = levels(changes, "nile", 3, {from, now, changedAt: "2026-12-27T16:00:00Z"});
  assert.deepEqual(days.map(d => d.level), [3, 3, 3, 3, 3]);
  assert.deepEqual(days.map(d => d.moves.length), [0, 0, 2, 0, 0]);
  assert.equal(new Date(days[0].day).toISOString().slice(0, 10), "2026-12-25");
  assert.deepEqual(levels(changes, "iraq", 2, {from, now}).map(d => d.level), [1, 1, 1, 2, 2]);
});
test("a missing or broken record gives no line, never a flat one", () => {
  const one = [{theatre: "iran", from: 4, to: 3, at: "2026-12-27T05:00:00Z"}];
  assert.deepEqual(levels(undefined, "iran", 5, {now}), []);
  assert.deepEqual(levels(one, "iran", 5, {now}), []);
  assert.deepEqual(levels([...one, {theatre: "iran", from: 4, to: 5, at: "2026-12-28T05:00:00Z"}], "iran", 5, {now}), []);
  assert.deepEqual(levels([], "iran", 5, {now, changedAt: "2026-12-29T04:00:00Z"}), []);
  assert.deepEqual(levels(one, "iran", 0, {now}), []);
});
test("exposure names who has no way round, and scores compare the Gulf states", () => {
  const rows = [{name: "Bahrain", oil: .2, way: "None"}, {name: "Kuwait", oil: 2.4, way: "None"}, {name: "Iraq", oil: 3.6, way: "Almost none"}, {name: "UAE", oil: 3.2, way: "Fujairah pipeline"}, {name: "Oman", oil: 0, way: "Not needed"}];
  assert.equal(exposure(rows), "Kuwait and Bahrain have no way round Hormuz for oil, and Iraq almost none.");
  assert.equal(exposure([]), "");
  const all = [{id: "BH", name: "Bahrain", score: 6.3}, {id: "AE", name: "UAE", score: 3.8}, {id: "OM", name: "Oman", score: 3.8}, {id: "IR", name: "Iran", score: 9.5}];
  assert.equal(scores(all, ["BH", "AE", "OM"]), "Bahrain is the most vulnerable GCC state at 6.3 of 10, Oman and UAE the least at 3.8.");
  assert.equal(scores([], ["BH"]), "");
  assert.deepEqual(weakest(all, ["BH", "AE", "OM"]).map(r => r.id), ["BH", "OM", "AE"], "the page opens on the first country its title names");
});
test("Markets leads with gas, Brent and how many stock markets are above their pre-war close", () => {
  const prices = [{id: "ttf", name: "Dutch gas", move: 106.4, month: -20.7}, {id: "brent", name: "Brent", move: 25.81, month: -4.5}];
  const stocks = [{name: "DFM", move: 6.4}, {name: "TASI", move: -9}, {name: "Bahrain", move: -12.4}];
  assert.equal(markets(prices, stocks), "Brent costs 25.8% more than before the war and Dutch gas about double; 1 of 3 regional stock markets is above its last close before the war.");
  assert.match(markets(prices, stocks, 2), /; 1 of the 3 regional stock markets with a recent close is above its last close before the war\.$/, "markets left out are not counted in silence");
  assert.match(indices(stocks, 2), /^Of the 3 markets with a recent close, /);
  assert.match(markets([{id: "brent", name: "Brent", move: 0}], []), /^Brent costs the same as before the war\.$/);
  assert.equal(markets([prices[1]], []), "Brent costs 25.8% more than before the war.");
  assert.equal(markets([], []), "");
  assert.equal(price([{id: "brent", name: "Brent", price: 90.41, day: .29, week: -3.7}], "brent"), "Brent is at $90.41, up 0.3% on the day and down 3.7% in a week.");
  assert.equal(price([{id: "brent", name: "Brent", price: 90.41, day: 0, week: null}], "brent"), "Brent is at $90.41, unchanged on the day.");
  assert.equal(price([], "brent"), "");
  assert.equal(leaders(stocks), "DFM leads at +6.4%, Bahrain trails at −12.4%.");
});
test("each Markets section states its two ends, whichever way they point", () => {
  assert.equal(indices([{name: "DFM", move: 6.4}, {name: "TASI", move: -9}, {name: "Bahrain", move: -12.4}]), "DFM has gained the most since the war began, 6.4%; Bahrain has lost the most, 12.4%.");
  assert.equal(indices([{name: "DFM", move: -1}, {name: "TASI", move: -9}, {name: "Bahrain", move: -12.4}]), "No regional market is above its pre-war close: DFM is down 1.0%, Bahrain down 12.4%.");
  assert.equal(indices([{name: "DFM", move: 6}, {name: "TASI", move: 1}, {name: "Bahrain", move: 2}]), "Every regional market is above its pre-war close, from DFM, up 6.0%, to TASI, up 1.0%.");
  assert.equal(indices([{name: "DFM", move: 6}]), "", "one reading is not a comparison");
  assert.equal(commodities([{name: "Dutch gas", move: 106.4}, {name: "Gold", move: -30.9}, {name: "Silver", move: -53.9}]), "Dutch gas has risen the most since the war began, 106.4%; silver has fallen the most, 53.9%.");
  assert.equal(above([{move: 1}, {move: -1}, {move: null}], "daily prices are above their level before the war"), "1 of 2 daily prices are above their level before the war.");
});
test("budgets, straits and dates read as one sentence and drop what is not known", () => {
  assert.equal(fiscal(91.19, [{name: "Iran", value: 164.8, stuck: true}, {name: "Kuwait", value: 76.7, stuck: true}, {name: "Oman", value: 53.5}, {name: "Libya", value: null}]), "At $91 Brent is above the budget breakeven of 2 of 3 exporters, but Kuwait has almost no way to ship oil except through Hormuz.");
  assert.equal(fiscal(null, [{name: "Iran", value: 164.8}]), "");
  assert.equal(dubai(83.26, 90.41, [{name: "Saudi Arabia", value: 86.6}, {name: "Kuwait", value: 76.7}]), "At Dubai crude's $83, nearer to what Gulf exporters are paid, Saudi Arabia falls short.");
  assert.equal(dubai(83.26, 90.41, [{name: "Kuwait", value: 76.7}]), "", "said only when it changes the count");
  assert.equal(hormuz({status: "Restricted", share: 4, ships: 26}, {current: 206, prior: 155}), "Hormuz is restricted: 26 ships with signals on in the latest week, 4% of usual; a wider count finds 206, up from 155.");
  assert.equal(hormuz({status: "Restricted", share: 3, ships: 17, prior: 26}, {current: 198, prior: 158}), "Hormuz is restricted: 17 ships with signals on in the latest week, down from 26, and 3% of usual; a wider count finds 198, up from 158.");
  assert.equal(hormuz({status: "Restricted", share: null}, null), "Hormuz is restricted.");
  assert.equal(hormuz({status: "", share: null}, null), "");
  assert.equal(strait("A tracker estimates 328 crossings in the week to 27 Dec; vessel strikes sustain risk."), "Vessel strikes sustain risk.");
  assert.equal(strait("Vessels and some energy cargoes continue to transit, but fresh tanker strikes sustain high risk; tracker counts are incomplete."), "Vessels and some energy cargoes continue to transit, but fresh tanker strikes sustain high risk.");
  assert.equal(strait("The prior canal status is retained; no new canal traffic count is supplied."), "");
  assert.equal(strait("A tracker estimates 207 crossings in the week to 28 Dec, including small vessels and lost signals; recent days may rise. Tanker strikes sustain risk."), "Tanker strikes sustain risk.", "what qualifies a count goes with it");
  assert.equal(strait("PortWatch estimates 191 transits in the week to 27 Dec; ships with transponders off are missed. Nearby strikes sustain risk."), "Nearby strikes sustain risk.");
  assert.equal(strait("PortWatch estimates 313 canal transits in the week to 27 Dec; ships with transponders off are missed. Hostilities sustain risk on the wider route."), "Hostilities sustain risk on the wider route.");
  assert.equal(finance("USD 42.5bn in 3Q26, -17.5% q/q; 9M26 >USD 160bn"), "USD 42.5bn in Q3 2026, \u221217.5% on the quarter; the first nine months of 2026 over USD 160bn");
  assert.equal(straits([{name: "Hormuz", status: "Restricted", share: 4}, {name: "Bab el-Mandeb", status: "", share: 39}, {name: "Suez", status: "Open", share: null}]), "Hormuz is restricted, at 4% of a usual week's ships; Bab el-Mandeb is at 39%; Suez is open.", "a strait whose status is out of date still gives its ships");
  assert.equal(calendar([{title: "OPEC+ meeting", when: "3 Jan"}]), "Next on the calendar: OPEC+ meeting, 3 Jan.");
  assert.equal(calendar([]), "");
});
