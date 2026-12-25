// The readers in third_party/worldmonitor and the regional filter in scripts/official_records.mjs. No network.
import test from "node:test";
import assert from "node:assert/strict";
import {parseOfacResponse} from "../third_party/worldmonitor/scripts/_ofac-parse.mjs";
import {parseUnXmlStream} from "../third_party/worldmonitor/scripts/_un-sanctions.mjs";
import {parseUkXmlStream} from "../third_party/worldmonitor/scripts/_uk-sanctions.mjs";
import {ingestEuOfficialJournal} from "../third_party/worldmonitor/scripts/_eu-official-journal.mjs";
import {EU, euListings, regional, sameState, sanctions, separate, stamp, subject, vessels, warning, warnings, points} from "../scripts/official_records.mjs";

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

test("OFAC gives a ship's IMO and radio numbers", async () => {
  const doc = (id, type, number) => `<IDRegDocument ID="${id}" IDRegDocTypeID="${type}" IdentityID="70"><IDRegistrationNo>${number}</IDRegistrationNo></IDRegDocument>`;
  const xml = `<Sanctions><ReferenceValueSets><IDRegDocTypeValues><IDRegDocType ID="1">Vessel Registration Identification</IDRegDocType><IDRegDocType ID="2">MMSI</IDRegDocType></IDRegDocTypeValues></ReferenceValueSets>
    <IDRegDocuments>${doc(1, 1, "IMO 9187629")}${doc(2, 2, "572469210")}</IDRegDocuments>
    <DistinctParties><DistinctParty FixedRef="7"><Profile ID="7" PartySubTypeID="1"><Identity ID="70"><Alias Primary="true" AliasTypeID="1403">
      <DocumentedName DocNameStatusID="1"><DocumentedNamePart><NamePartValue>ALPHA</NamePartValue></DocumentedNamePart></DocumentedName></Alias></Identity></Profile></DistinctParty></DistinctParties>
    <SanctionsEntries><SanctionsEntry ID="7" ProfileID="7"/></SanctionsEntries></Sanctions>`;
  const {entries} = await parseOfacResponse({body: [Buffer.from(xml)]}, {label: "SDN"}, Date.now());
  assert.deepEqual([entries[0].entityType, entries[0]._identifiers], ["SANCTIONS_ENTITY_TYPE_VESSEL", ["imo:9187629", "mmsi:572469210"]]);
});

test("a UK file that is cut off is an error, not a shorter list", async () => {
  await assert.rejects(parseUkXmlStream("<Designations><Designation><UniqueID>IRN0001</UniqueID>"), /UK_XML_INCOMPLETE/);
});

test("the region is a country or a programme about it", () => {
  assert.ok(regional(entry(1, {programs: ["SDGT"]})));
  assert.ok(regional(entry(1, {countryCodes: ["HK"]})), "an Iran entry in Hong Kong");
  assert.ok(!regional(entry(1, {countryCodes: ["RU"], programs: ["RUSSIA-EO14024"]})));
  for (const p of ["UN-IRAN", "UN-YEMEN", "UN-LIBYA", "UK-IRAN", "CAATSA - IRAN"]) assert.ok(regional(entry(1, {countryCodes: [], programs: [p]})), p);
  for (const p of ["UN-AL-QAIDA", "UK-ISIL-DA-ESH-AND-AL-QA", "UK-SOUTH-SUDAN"]) assert.ok(!regional(entry(1, {countryCodes: ["ML"], programs: [p]})), p);
  assert.ok(regional(entry(1, {countryCodes: [], programs: ["UN-AL-QAIDA"], name: "AL-QAIDA IN THE ARABIAN PENINSULA (AQAP)"})));
  assert.ok(!regional(entry(1, {countryCodes: [], programs: ["UN-AL-QAIDA"], name: "ABU SAYYAF GROUP"})));
  assert.equal(subject(["UK-SOUTH-SUDAN"]), "South Sudan");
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
  assert.deepEqual(next.groups.map(g => [g.op, g.names[0].name]).sort(), [["listed", "Name 99"], ["removed", "Name 1"]]);
  assert.equal(next.groups.find(g => g.op === "listed").date, new Date(now - DAY).toISOString().slice(0, 10), "the list's own date, not the day it was seen");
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

test("many removals at once wait for a second read, then are reported in full", () => {
  const first = sanctions(read(many), null, now - DAY);
  const extra = entry(99, {effectiveAt: String(now - DAY)});
  const held = sanctions(read([...many.slice(20), extra]), first.state, now);
  assert.deepEqual([held.groups, held.lists.SDN.held, held.lists.SDN.ok], [[], 20, true]);
  const again = sanctions(read([...many.slice(20), extra]), held.state, now + DAY / 4);
  assert.deepEqual(again.groups.map(g => [g.op, g.count]).sort(), [["listed", 1], ["removed", 20]]);
  assert.equal(again.lists.SDN.held, undefined);
  const later = sanctions(read([...many.slice(20), extra]), again.state, now + DAY);
  assert.deepEqual(later.groups.map(g => [g.op, g.count]).sort(), [["listed", 1], ["removed", 20]], "kept, and not repeated");
  const worse = sanctions(read(many.slice(35)), held.state, now + DAY / 4);
  assert.deepEqual([worse.groups, worse.lists.SDN.held], [[], 35], "a second file that is worse confirms nothing");
  const back = sanctions(read(many), held.state, now + DAY / 4);
  assert.deepEqual(back.groups, [], "a bad file that comes right leaves no trace");
});

test("a name that comes back with an old date is not shown as listed", () => {
  const old = entry(1, {effectiveAt: String(now - 900 * DAY)}), first = sanctions(read(many.slice(1)), null, now - DAY);
  assert.deepEqual(sanctions(read([old, ...many.slice(1)]), first.state, now).groups.map(g => g.op), ["edited"]);
});

test("a small list can lose a few names without waiting", () => {
  const few = many.slice(0, 12), first = sanctions(read(few), null, now - DAY);
  assert.equal(sanctions(read(few.slice(3)), first.state, now).groups[0].count, 3);
});

test("an old entry that was edited is not shown as listed", async () => {
  const uk = await parseUkXmlStream(`<Designations><DateGenerated>23/12/2026</DateGenerated><Designation><UniqueID>AQD0001</UniqueID><RegimeName>The Iran (Sanctions) Regulations 2023</RegimeName>
    <DateDesignated>06/10/2011</DateDesignated><LastUpdated>11/12/2026</LastUpdated><Names><Name><Name6>Example</Name6><NameType>Primary Name</NameType></Name></Names></Designation></Designations>`);
  const un = await parseUnXmlStream(`<CONSOLIDATED_LIST dateGenerated="2026-12-25T00:00:00Z"><INDIVIDUALS><INDIVIDUAL><DATAID>5</DATAID><FIRST_NAME>Example</FIRST_NAME><UN_LIST_TYPE>Yemen</UN_LIST_TYPE>
    <LISTED_ON>2014-11-07</LISTED_ON><LAST_DAY_UPDATED><VALUE>2026-12-10</VALUE></LAST_DAY_UPDATED></INDIVIDUAL></INDIVIDUALS><ENTITIES></ENTITIES></CONSOLIDATED_LIST>`);
  const {groups} = sanctions({"uk-fcdo": {records: uk.records}, "un-sc": {records: un.records}}, null, now);
  assert.deepEqual(groups.map(g => [g.list, g.op, g.date, g.subject]), [["uk-fcdo", "edited", "2026-12-11", "Iran"], ["un-sc", "edited", "2026-12-10", "Yemen"]]);
});

test("recent listings are grouped by day and subject", () => {
  const at = String(now - 3 * DAY);
  const {groups} = sanctions(read([entry(1, {effectiveAt: at}), entry(2, {effectiveAt: at, programs: ["IFSR"]}), entry(3, {effectiveAt: at, programs: ["SDN"]}), entry(4, {effectiveAt: String(now - 90 * DAY)})]), null, now);
  assert.deepEqual(groups.map(g => [g.op, g.subject, g.count]), [["listed", "Iran", 2], ["listed", "", 1]]);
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
  assert.equal(kind("SURVEY. EXERCISE\nEXTREME CAUTION"), "hazard");
  assert.equal(kind("SURVEY BY M/V PIRAEUS STAR"), "hazard");
  for (const attack of ["M/V X STRUCK BY ROCKET", "ATTACKED BY MISSILE LAUNCHED FROM YEMEN", "TANKER HIJACKED", "UNEXPLODED ORDNANCE", "BLOCKADE IN FORCE", "PIRATE ATTACK", "SUFFERED A SECURITY\nINCIDENT", "STRUCK\n   BY MISSILE", "MISSILES FIRED AT SHIP", "EXPLOSION REPORTED"]) assert.equal(kind(attack), "threat", attack);
});

test("no part of the region's sea is missed, and an attack outside every box is placed by its heading", () => {
  const at = (text) => warning(nav(text), now)?.area;
  assert.equal(at("LIBYA.\nWRECK IN 33-00.00N 013-12.00E."), "maghreb");
  assert.equal(at("ARABIAN SEA.\nWRECK IN 13-00.00N 055-00.00E."), "arabian");
  assert.equal(at("ARABIAN SEA.\nPIRATE ATTACK REPORTED IN 08-00.00N 064-00.00E."), "arabian");
  assert.equal(at("ARABIAN SEA.\nGUNNERY IN 08-00.00N 074-00.00E."), undefined);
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
  assert.equal(warnings({set: {warnings: []}}, null, now).ok, false, "an empty answer is not an all-clear");
  const asOfMs = now - 3 * DAY, memo = [{navArea: "P", asOfMs, warnings: [nav("RED SEA.\nX.")]}, {navArea: "A", asOfMs: now, warnings: [nav("RED SEA.\nY.")]}];
  assert.equal(warnings({areas: memo}, null, now).asOf, new Date(asOfMs).toISOString().replace(".000", ""), "the daily list keeps its own time");
  const partial = {coverage: "partial", areas: [{navArea: "P", warnings: [nav("RED SEA.\nX.")]}]};
  assert.equal(warnings(partial, null, now).ok, false, "without HYDROLANT the Mediterranean would look clear");
});

test("every listed ship is kept with its IMO number, and a list that fails or is held keeps its last ships", () => {
  const ship = (n, over = {}) => entry(n, {entityType: "SANCTIONS_ENTITY_TYPE_VESSEL", countryCodes: [], programs: ["RUSSIA-EO14024"], effectiveAt: String(now), _aliases: ["OLD NAME"], _identifiers: ["imo:9187629", "mmsi:572469210", "uk:RUS1"], ...over});
  const ok = {SDN: {}, "uk-fcdo": {}};
  const first = vessels({SDN: {records: [ship(2), ship(1), entry(3)], publishedAt: now}, "uk-fcdo": {records: [ship(9, {id: "uk-fcdo:R9"})], publishedAt: now}}, ok, null, now);
  assert.deepEqual(first.ships.map(s => [s.id, s.imo[0], s.aka[0]]), [["SDN:1", "9187629", "OLD NAME"], ["SDN:2", "9187629", "OLD NAME"], ["uk-fcdo:R9", "9187629", "OLD NAME"]], "not only the regional ones");
  const next = vessels({SDN: {error: "down"}, "uk-fcdo": {records: [entry(1)], publishedAt: now}}, {...ok, "uk-fcdo": {held: 1}}, first, now + DAY);
  assert.deepEqual(next, first);
  assert.deepEqual([first.ships[0].mmsi, first.lists.SDN.readOn], [["572469210"], "2026-12-25"]);
});

const euRow = (n, over = {}) => entry(n, {id: "eu-oj:oj-32026R1-2-" + n, programs: ["EU-UKR"], effectiveAt: String(now - 2 * DAY), _aliases: [], ...over});
const euRead = (records, over = {}) => ({error: null, unread: [], supplement: {acts: [{celex: "32026R1"}], records}, ...over});

test("EU names come from the laws that add them, by their own date, and only for the region", () => {
  const eu = euListings(euRead([euRow(1), euRow(2, {countryCodes: ["CN"]}), euRow(3, {countryCodes: ["RU"], programs: ["EU-IRN"]}),
    euRow(4, {effectiveAt: String(now - 900 * DAY)}), euRow(5, {effectiveAt: "0"})]), now);
  assert.deepEqual(eu.groups.map(g => [g.list, g.op, g.subject, g.count]), [[EU.id, "listed", "Russia", 1], [EU.id, "listed", "Iran", 1]], "a name listed again from years ago is not new");
  for (const p of ["EU-TAQA", "EU-EUAQ"]) assert.deepEqual(["Example Iraq Branch", "Example Mali Branch"].map(name => regional(euRow(1, {name, countryCodes: [], programs: [p]}))), [true, false]);
  const told = note => euListings(euRead([euRow(1, {countryCodes: [], note})]), now).groups.length;
  assert.deepEqual(["X is an Emirati company based in Abu Dhabi.", "X is a unit of the Islamic Revolutionary Guard Corps.", "X is a Turkish company.", "X is based in Moscow and claims to be independent.", "X is in Haiti."].map(told), [1, 1, 1, 0, 0], "a country given only in the reasons");
  const doc = sanctions(read(many), null, now, {}, eu);
  assert.deepEqual([doc.lists[EU.id].ok, doc.lists[EU.id].laws, doc.groups.length, doc.state.snapshots[EU.id]], [true, 1, 2, undefined]);
  assert.deepEqual(["EU-TAQA", "EU-TERR", "EU-SDNZ", "EU-HR", "EU-CYB", "EU-BLR", "EU-SYR"].map(p => subject([p])), ["ISIL and Al-Qaida", "Counter-terrorism", "Sudan", "Human rights", "Cyber", "Belarus", "Syria"]);
});

test("an EU law that cannot be read is named, and no index at all keeps the earlier rows and their time", () => {
  const before = {lists: {[EU.id]: {checkedAt: "2026-12-24T00:00:00Z"}}, groups: euListings(euRead([euRow(1)]), now).groups};
  const partly = euListings(euRead([euRow(2)], {error: "EU_OJ_ACTS_UNREAD", unread: [{celex: "32026R1", title: "T"}, {celex: "32026R9", title: "U"}], supplement: {acts: [{celex: "32026R2"}], records: [euRow(2, {id: "eu-oj:oj-32026R2-2-1"})]}}), now, before);
  assert.deepEqual([partly.about.ok, partly.about.unread[1].celex, partly.groups.map(g => [g.law, g.names[0].name])], [false, "32026R9", [["32026R2", "Name 2"], ["32026R1", "Name 1"]]], "rows of a law read earlier stay");
  for (const nothing of [{error: "down"}, {error: "HTTP 503", supplement: {acts: [], records: []}}]) {
    const kept = euListings(nothing, now, before);
    assert.deepEqual([kept.about.ok, kept.about.checkedAt, kept.groups.length], [false, "2026-12-24T00:00:00Z", 1]);
    assert.equal(euListings(nothing, now + 60 * DAY, before).groups.length, 0, "not for ever");
  }
  assert.equal(euListings(euRead([], {supplement: {acts: [], records: []}}), now, before).about.ok, true, "no new law is an answer");
});

test("the EU reader looks back 60 days and never throws on a refused index", async () => {
  let asked = "";
  const result = await ingestEuOfficialJournal({heldRecords: [], publishedAt: now, fetchFn: async (url, options) => { asked += decodeURIComponent(String(url)) + decodeURIComponent(String(options?.body ?? "")); return new Response("no", {status: 503}); }}).catch(e => ({error: e.message}));
  assert.ok(result.error);
  assert.match(asked, /2026-10-2\d/);
});
