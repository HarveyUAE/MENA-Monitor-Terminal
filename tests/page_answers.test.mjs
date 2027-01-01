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
  assert.equal(theatres([{name: "Libya", level: 3}], now, "2026-12-29T04:00:00Z"), "Libya is at 3 of 5, elevated.");
  assert.equal(theatres([{name: "Libya", level: 3}], now, "2026-12-01T04:00:00Z"), "Libya is at 3 of 5, elevated; no level has moved in seven days.");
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

test("the News pages open on what is in the list below", () => {
  const {news, wire, saved, timeline, sources, notice, calm} = globalThis.MenaAnswers;
  const rows = [["Hormuz", true], ["Hormuz", false], ["Iran", true], ["Iraq", false]].map(([place, confirmed], i) => ({place, confirmed, at: Date.UTC(2026, 11, 29, 10, 50 - i * 20)}));
  assert.equal(news(rows), "4 stories, none of them serious; 2 are confirmed.");
  const grave = rows.map((r, i) => ({...r, serious: i < 3}));
  assert.equal(news(grave), "4 stories. 3 are serious, 2 of them on Hormuz; 2 of the 3 are confirmed.");
  assert.equal(news(grave.slice(1, 2), {place: "Hormuz"}), "Hormuz: 1 story. 1 is serious; it is not confirmed.");
  assert.equal(news(grave, {narrowed: true}), "4 stories with these filters. 3 are serious; 2 of the 3 are confirmed.", "a filtered list claims no leader");
  assert.equal(news([]), "");
  const clock = at => new Date(at).toISOString().slice(11, 16), now = Date.UTC(2026, 11, 29, 11);
  assert.equal(wire(rows, {now, clock}), "3 stories updated in the past hour, 2 of them on Hormuz; the newest came at 10:50.");
  assert.equal(wire(rows, {now: now + 9e7, clock}), "No story updated in the past hour; the newest came at 10:50.");
  assert.equal(saved([{kept: true}, {}]), "2 saved stories, 1 of them no longer on the wire.");
  assert.equal(timeline([{place: "Hormuz", at: now}, {place: "Hormuz", at: 1}, {place: "Red Sea and the Houthis", at: 2}], {span: "the past 7 days", clock}), "3 developments in the past 7 days, 2 of them on Hormuz; the latest on 11:00.");
  assert.equal(timeline([{place: "Hormuz", at: now}], {span: "the past hour", clock}), "1 development in the past hour on Hormuz; the latest on 11:00.");
  assert.equal(sources({ships: 6, warnings: 1}), "6 ships on a sanctions list crossed Hormuz in the past 7 days; 1 security warning is in force at sea.");
  assert.equal(sources({ships: null, warnings: 0}), "No security warnings are in force at sea.", "a file that could not be read is left out, not counted as none");
  assert.equal(sources({ships: null, warnings: null}), "");
  assert.deepEqual(notice("UKMTO #276 \u00b7 Attack \u00b7 Central Arabian Gulf"), {title: "Attack on a ship reported in the central Arabian Gulf", number: "276"});
  assert.equal(notice("UKMTO #9 \u00b7 Suspicious Activity \u00b7 Gulf of Aden").title, "Suspicious activity reported in the Gulf of Aden");
  assert.equal(notice("Tanker struck off Oman"), null);
  assert.equal(calm("M/V AL TARF SUFFERED A SECURITY INCIDENT, AND IS ON FIRE IN 24-52.56N 056-32.83E."), "M/V Al Tarf suffered a security incident, and is on fire in 24-52.56N 056-32.83E.");
  assert.equal(calm("VESSEL ADRIFT IN GULF OF ADEN."), "Vessel adrift in Gulf of Aden.");
});

test("Country data and Research open on what they hold", () => {
  const {economies, growth, research} = globalThis.MenaAnswers;
  assert.equal(economies([{exports: true, peg: true}, {exports: true, peg: true}, {exports: false, peg: false}]), "2 of 3 economies export oil or gas, and 2 peg their currency to the dollar.");
  assert.equal(economies([{exports: true, peg: true}]), "", "one country is not a comparison");
  assert.equal(growth([{name: "Libya", value: 7.04}, {name: "Iran", value: -6.1}, {name: "Syria", value: null}], 2026), "Libya grows fastest in 2026, at 7.0%, and Iran shrinks most, at \u22126.1%, in IMF projections.");
  assert.equal(growth([{name: "Libya", value: 7}, {name: "Oman", value: 1.2}], 2026), "Libya grows fastest in 2026, at 7.0%, and Oman slowest, at 1.2%, in IMF projections.");
  assert.equal(research([{place: "Iran", date: "2026-12-29"}, {place: "Iran", date: "2026-12-28"}, {place: "Iraq", date: "2026-12-27"}, {place: "Iraq", date: "2026-12-20"}], "2026-12-29"), "3 pieces of outside research came out in the past 7 days, led by Iran with 2.");
  assert.equal(research([{place: "Iraq", date: "2026-12-20"}], "2026-12-29"), "1 piece of outside research, the newest from 20 Dec.");
  assert.equal(growth([{name: "Yemen", value: -1.5}, {name: "Iraq", value: -16}], 2026, "these"), "Iraq and Yemen both shrink in 2026: Yemen least, at \u22121.5%, and Iraq most, at \u221216.0%, in IMF projections.", "two or three countries are named, for they are not a region");
  assert.equal(growth(["Oman", "Qatar", "Kuwait", "Bahrain"].map((name, i) => ({name, value: -1 - i})), 2026, "the GCC"), "No economy in the GCC grows in 2026: Oman shrinks least, at \u22121.0%, and Bahrain most, at \u22124.0%, in IMF projections.");
  assert.equal(growth([{name: "Oman", value: 4.1}, {name: "Qatar", value: -8}, {name: "UAE", value: 1}, {name: "Kuwait", value: 0}], 2026, "the GCC"), "In the GCC, Oman grows fastest in 2026, at 4.1%, and Qatar shrinks most, at \u22128.0%, in IMF projections.");
  assert.equal(research([{place: "Iran", date: "2026-12-29"}, {place: "Iran", date: "2026-12-28"}, {place: "Red Sea", date: "2026-12-27"}, {place: "Red Sea", date: "2026-12-27"}], "2026-12-29"), "4 pieces of outside research came out in the past 7 days, led by Iran and by the Red Sea, 2 each.");
  assert.equal(research([]), "");
});
test("the map, the rules and the watchlist each say what they hold", () => {
  const {map, alerts, watching} = globalThis.MenaAnswers;
  assert.equal(map(["Shipping", "Shipping", "Conflict", "Other"], "the past 7 days"), "4 developments mapped in the past 7 days, 2 of them on shipping and 1 on conflict.");
  assert.equal(map([], "the past day"), "");
  assert.equal(map(["Conflict", "Conflict"], "the past 24 hours", 5), "2 developments mapped in the past 24 hours, 2 of them on conflict, beside 5 other items.", "aircraft and earthquakes are not developments");
  assert.equal(map([], "the past 24 hours", 1), "1 item on the map, and no news story in the past 24 hours.");
  assert.equal(alerts([], 11), "None of the 11 rules is breached.");
  const rule = (label, since) => ({label, since});
  assert.equal(alerts([], 5, 3), "No rule with a current reading is breached, and 2 of 5 have none.");
  assert.equal(alerts([], 5, 0), "None of the 5 rules has a current reading to check.");
  assert.equal(alerts([rule("Brent above 90")], 11), "1 of 11 rules is breached: Brent above 90.");
  assert.equal(alerts([rule("Fewer than 30 ships", "2026-12-29T08:00:00Z"), rule("Brent above 90", "2026-12-28T08:00:00Z")], 11), "2 of 11 rules are breached: fewer than 30 ships; Brent above 90.");
  assert.equal(alerts([rule("A", "2026-12-01T08:00:00Z"), rule("B", "2026-12-29T08:00:00Z"), rule("C", "2026-12-02T08:00:00Z")], 11), "3 of 11 rules are breached, the newest: B.", "the newest breach, whatever the order of the rules");
  assert.equal(alerts(["A", "B", "C"].map(l => rule(l, "2026-12-29T08:00:00Z")), 11), "3 of 11 rules are breached: A; B; and 1 more.", "breaches seen at one moment have no newest");
  assert.equal(watching(0, false), "Follow a country, a strait or a word to collect its news here.");
  assert.equal(watching(1, true), "1 update in the past 72 hours matches what you follow.");
  assert.equal(watching(0, true), "Nothing in the past 72 hours matches what you follow.");
});
test("a sea notice says where it happened, in the words of the notice", () => {
  const {notice} = globalThis.MenaAnswers, at = (text, sea = "Strait of Hormuz") => notice(`UKMTO #276 \u00b7 Attack \u00b7 ${sea}`, text).title;
  assert.equal(at("UKMTO has received a report of an incident in the Jizan refinery, Saudi Arabia. A verified source reports", "Southern Red Sea"), "Attack on a ship reported at the Jizan refinery, Saudi Arabia");
  assert.equal(at("UKMTO has received a report of an incident in the vicinity of Shinas, Oman. A verified source"), "Attack on a ship reported near Shinas, Oman");
  assert.equal(at("UKMTO has received a report of an incident within 5NM of Fujairah, UAE. A verified source"), "Attack on a ship reported within 5 nautical miles of Fujairah, UAE");
  assert.equal(at("UKMTO WARNING 276-26 - ATTACK UKMTO has received a report of an incident 7NM north of Khasab, Oman. A verified source"), "Attack on a ship reported 7 nautical miles north of Khasab, Oman");
  assert.equal(at("UKMTO has received a report of an incident south of Basra, Iraq. The CSO", "Northern Arabian Gulf"), "Attack on a ship reported south of Basra, Iraq");
  assert.equal(at("UKMTO has received a report of an incident 11NM west of Khasab, Oman within the Strait of Hormuz. The"), "Attack on a ship reported 11 nautical miles west of Khasab, Oman");
  for (const text of ["", "UKMTO has received a report of an incident within the Strait of Hormuz. A verified source", "UPDATE 001: UKMTO has confirmed with the CSO that the tanker was not struck.", "UKMTO has received a report from the CSO that a Tanker was approached by one small skiff"]) assert.equal(at(text), "Attack on a ship reported in the Strait of Hormuz", text);
});
test("a navigation warning keeps what is wrong when its position moves out of the line", () => {
  const {warning} = globalThis.MenaAnswers, said = text => warning(text).title;
  assert.deepEqual(warning("STRAIT OF HORMUZ.\nOMAN.\nDIDAMAR LIGHT IN 26-28.60N 056-32.30E.\nUNLIT AND RACON INOPERATIVE."), {title: "Didamar light unlit and radar beacon inoperative", at: "26-28.60N 056-32.30E"});
  assert.equal(said("EASTERN MEDITERRANEAN SEA.\nCYPRUS.\nDNC 10.\nODAS BUOY 33-33.41N 031-55.09E REPORTED MISSING."), "ODAS buoy reported missing");
  assert.equal(said("NORTH ATLANTIC.\nMOROCCO.\n1. HAZARDOUS OPERATIONS 300001Z TO 302359Z DEC\n   IN AREAS BOUND BY:\n   A. 29-53.00N 010-15.00W, 30-13.15N 010-15.05W."), "Hazardous operations 30 Dec 0001Z to 2359Z");
  assert.equal(said("ARABIAN SEA.\nPAKISTAN.\n1. HAZARDOUS OPERATIONS 0300Z TO 1900Z DAILY\n   01 THRU 29 JAN 27 EXCEPT SATURDAYS AND SUNDAYS\n   IN AREAS BOUND BY:\n   A. 24-24.30N 066-42.00E."), "Hazardous operations 0300Z to 1900Z daily 1 to 29 Jan 2027 except Saturdays and Sundays");
  assert.equal(said("PERSIAN GULF.\nKUWAIT.\nNAVIGATION PROHIBITED UNTIL FURTHER NOTICE\nIN AREA WITHIN 600 METERS OF 29-13.10N 048-44.42E."), "Navigation prohibited until further notice in area within 600 meters of a point");
});
test("late data sets are named as they are, apart from those with no date", () => {
  const {freshness} = globalThis.MenaAnswers;
  assert.equal(freshness(17, [], []), "All 17 data sets with a schedule are on time.");
  assert.equal(freshness(17, [], ["Geoeconomic calendar"]), "16 of 17 data sets with a schedule are on time; no date: Geoeconomic calendar.");
  assert.equal(freshness(17, ["Country scores", "Iran war"], ["TV metadata"]), "14 of 17 data sets with a schedule are on time; late: Country scores and Iran war; no date: TV metadata.");
});
