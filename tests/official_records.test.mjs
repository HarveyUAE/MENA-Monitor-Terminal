// The readers in third_party/worldmonitor and the regional filter in scripts/official_records.mjs. No network.
import test from "node:test";
import assert from "node:assert/strict";
import {parseOfacResponse} from "../third_party/worldmonitor/scripts/_ofac-parse.mjs";
import {parseUkXmlStream} from "../third_party/worldmonitor/scripts/_uk-sanctions.mjs";
import {regional, sameState, sanctions, separate, stamp, subject, warning, warnings, points} from "../scripts/official_records.mjs";

const DAY = 864e5, now = Date.UTC(2026, 11, 25, 6);
const entry = (n, over = {}) => ({id: "SDN:" + n, name: "Name " + n, entityType: "SANCTIONS_ENTITY_TYPE_ENTITY", countryCodes: ["AE"], programs: ["IRAN-EO13902"], effectiveAt: "0", ...over});
const many = Array.from({length: 40}, (_, i) => entry(i + 1));
const read = records => ({SDN: {records, publishedAt: now - DAY}});

test("OFAC's file is parsed: name, type, country, programme and date", async () => {
  const xml = `<Sanctions><DateOfIssue><Year>2026</Year><Month>12</Month><Day>18</Day></DateOfIssue><ReferenceValueSets>
    <AreaCodeValues><AreaCode ID="1" Description="United Arab Emirates">AE</AreaCode></AreaCodeValues>
    <FeatureTypeValues><FeatureType ID="25">Location</FeatureType></FeatureTypeValues></ReferenceValueSets>
    <Locations><Location ID="9"><LocationAreaCode AreaCodeID="1"/></Location></Locations>
    <DistinctParties><DistinctParty FixedRef="7"><Profile ID="7" PartySubTypeID="3"><Identity ID="70"><Alias Primary="true" AliasTypeID="1403">
      <DocumentedName DocNameStatusID="1"><DocumentedNamePart><NamePartValue>Example Shipping LLC</NamePartValue></DocumentedNamePart></DocumentedName></Alias></Identity>
      <Feature FeatureTypeID="25"><FeatureVersion><VersionLocation LocationID="9"/></FeatureVersion></Feature></Profile></DistinctParty></DistinctParties>
    <SanctionsEntries><SanctionsEntry ID="7" ProfileID="7"><EntryEvent><Date><Year>2026</Year><Month>12</Month><Day>18</Day></Date></EntryEvent>
      <SanctionsMeasure><Comment>IRAN-EO13902</Comment></SanctionsMeasure></SanctionsEntry></SanctionsEntries></Sanctions>`;
  const {entries} = await parseOfacResponse({body: [Buffer.from(xml)]}, {label: "SDN"}, Date.now());
  assert.equal(entries.length, 1);
  assert.deepEqual([entries[0].name, entries[0].countryCodes, entries[0].programs, +entries[0].effectiveAt],
    ["Example Shipping LLC", ["AE"], ["IRAN-EO13902"], Date.UTC(2026, 11, 18)]);
});

test("a UK file that is cut off is an error, not a shorter list", async () => {
  await assert.rejects(parseUkXmlStream("<Designations><Designation><UniqueID>IRN0001</UniqueID>"), /UK_XML_INCOMPLETE/);
});

test("the region is a country or a programme about it", () => {
  assert.ok(regional(entry(1, {programs: ["SDGT"]})));
  assert.ok(regional(entry(1, {countryCodes: ["HK"]})), "an Iran entry in Hong Kong");
  assert.ok(!regional(entry(1, {countryCodes: ["RU"], programs: ["RUSSIA-EO14024"]})));
  assert.ok(!regional(entry(1, {countryCodes: ["SS"], programs: ["SOUTH SUDAN"]})));
});

test("the first run reports no additions; later runs report what changed", () => {
  const first = sanctions(read(many), null, now - DAY);
  assert.deepEqual(first.groups, []);
  const same = sanctions(read(many), first.state, now);
  assert.deepEqual(same.groups, []);
  assert.ok(sameState(first.state, same.state), "a run with nothing new does not rewrite the state");
  const next = sanctions(read([...many.slice(1), entry(99, {effectiveAt: String(now - DAY)})]), first.state, now);
  assert.ok(!sameState(first.state, next.state));
  assert.deepEqual(next.groups.map(g => [g.op, g.names[0].name]).sort(), [["added", "Name 99"], ["removed", "Name 1"]], "an addition is not also listed as dated");
});

test("an entry that leaves the regional filter but stays listed is not reported as removed", () => {
  const first = sanctions(read(many), null, now - DAY);
  const moved = sanctions(read([entry(1, {countryCodes: ["RU"]}), ...many.slice(1)]), first.state, now);
  assert.deepEqual(moved.groups, []);
});

test("a name listed earlier that gains a regional address is not reported as added", () => {
  const abroad = entry(50, {countryCodes: ["RU"], programs: ["RUSSIA-EO14024"]});
  const first = sanctions(read([...many, abroad]), null, now - DAY);
  const moved = sanctions(read([...many, {...abroad, countryCodes: ["RU", "AE"]}]), first.state, now);
  assert.deepEqual(moved.groups, []);
  assert.deepEqual(sanctions(read([...many, {...abroad, countryCodes: ["RU", "AE"]}]), moved.state, now + DAY).groups, [], "nor on the next run");
});

test("a list that fails keeps its last names, says so and reports no removals", () => {
  const first = sanctions(read(many), null, now - DAY);
  const failed = sanctions({SDN: {error: "HTTP 503"}}, first.state, now, {SDN: {checkedAt: "2026-12-24T12:00:00Z"}});
  assert.deepEqual(failed.groups, []);
  assert.deepEqual([failed.lists.SDN.ok, failed.lists.SDN.checkedAt, failed.lists.SDN.total], [false, "2026-12-24T12:00:00Z", 40]);
  assert.equal(failed.lists["un-sc"].checkedAt, undefined);
});

test("a list that suddenly loses many names is held back", () => {
  const first = sanctions(read(many), null, now - DAY);
  assert.deepEqual(sanctions(read(many.slice(20)), first.state, now).groups, []);
});

test("recent dates on the list are 'dated', grouped by day and subject", () => {
  const at = String(now - 3 * DAY);
  const {groups} = sanctions(read([entry(1, {effectiveAt: at}), entry(2, {effectiveAt: at, programs: ["IFSR"]}), entry(3, {effectiveAt: at, programs: ["SDN"]}), entry(4, {effectiveAt: String(now - 90 * DAY)})]), null, now);
  assert.deepEqual(groups.map(g => [g.op, g.subject, g.count]), [["dated", "Iran", 2], ["dated", "", 1]]);
  assert.equal(subject(["NEW-CODE"]), "NEW-CODE");
});

const nav = (text, over = {}) => ({navArea: "P", msgNumber: 1772, msgYear: 2026, issueDate: "182134Z JUN 2026", text, ...over});
test("a warning is placed by its coordinates, and by its words only without them", () => {
  assert.deepEqual(points("26-24.58N 056-20.67E"), [[26.41, 56.344]]);
  assert.equal(warning(nav("STRAIT OF HORMUZ.\nMINE REPORTED IN 26-24.58N 056-20.67E."), now).area, "hormuz");
  assert.equal(warning(nav("SEA OF OKHOTSK.\nM/V RED SEA IN 51-34.92N 143-00.00E."), now), null);
  assert.equal(warning(nav("RED SEA.\nLIGHTS UNRELIABLE."), now).area, "redsea");
  assert.equal(warning(nav("AEGEAN SEA.\nMISSILE OPERATIONS IN 35-36.00N 024-07.00E."), now), null);
});

test("'exercise extreme caution' is not an exercise", () => {
  const kind = text => warning(nav(text + " 26-24.58N 056-20.67E."), now).kind;
  assert.equal(kind("VESSEL SUFFERED A SECURITY INCIDENT. EXERCISE EXTREME CAUTION"), "threat");
  assert.equal(kind("GPS, GNSS, AND AIS INTERFERENCE REPORTED"), "threat");
  assert.equal(kind("MISSILE OPERATIONS 0530Z TO SUNSET"), "exercise");
  assert.equal(kind("SURVEY OPERATIONS. EXERCISE CAUTION"), "hazard");
});

test("two notices run together are separated, so one does not take the other's end date", () => {
  const joined = nav("STRAIT OF HORMUZ.\n1. MINE REPORTED IN 26-24.58N 056-20.67E.\n220924Z MAY 26\nHYDROPAC 1516/26.\nSEA OF OKHOTSK.\n1. OPERATIONS IN 51-34.92N 143-00.00E.\n2. CANCEL THIS MSG 010001Z JAN 27.");
  const parts = separate(joined);
  assert.deepEqual(parts.map(p => [p.msgNumber, p.issueDate]), [[1772, "182134Z JUN 2026"], [1516, "220924Z MAY 26"]]);
  assert.equal(warning(parts[0], now).until, undefined);
  assert.equal(warnings({set: {warnings: [joined]}}, null, now).items.length, 1);
});

test("a warning past its own cancel time is dropped, also across the new year", () => {
  const text = d => `PERSIAN GULF.\n1. SURVEY 26-24.58N 056-20.67E.\n2. CANCEL THIS MSG ${d}.`;
  assert.equal(warning(nav(text("240001Z DEC 26")), now), null);
  assert.equal(warning(nav(text("010001Z JAN 27")), now).until, "2027-01-01T00:01:00Z");
  assert.equal(stamp("020001Z JAN", Date.UTC(2026, 11, 30)), Date.UTC(2027, 0, 2, 0, 1));
});

test("when the warnings cannot be read the last copy stays, without expired ones and without a new time", () => {
  const kept = warnings(null, {checkedAt: "2026-12-24T00:00:00Z", items: [{id: "a", until: "2026-12-24T01:00:00Z"}, {id: "b"}]}, now);
  assert.deepEqual([kept.ok, kept.checkedAt, kept.items.map(i => i.id)], [false, "2026-12-24T00:00:00Z", ["b"]]);
  const partial = {coverage: "partial", areas: [{navArea: "P", warnings: [nav("RED SEA.\nX.")]}]};
  assert.equal(warnings(partial, null, now).ok, false, "without HYDROLANT the Mediterranean would look clear");
});
