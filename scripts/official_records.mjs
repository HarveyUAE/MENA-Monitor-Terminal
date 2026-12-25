// Sanctions list changes (OFAC, UK, UN, EU) and navigation warnings (US NGA) for the region, from the official files.
// The readers are World Monitor's (third_party/worldmonitor, AGPL-3.0-only). This file, which uses them, is under the same
// licence. It picks the region, keeps the last good copy of each source and writes three files:
//   data/official-records.json   what the page shows
//   data/official-state.json     the names last seen on each list, to tell what was added or removed
//   data/listed-vessels.json     every ship on the lists, wherever it is linked to, for scripts/listed_ships.py
// Usage: node scripts/official_records.mjs [output folder]
import { readFileSync, renameSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseOfacResponse } from "../third_party/worldmonitor/scripts/_ofac-parse.mjs";
import { ingestUkEntries } from "../third_party/worldmonitor/scripts/_uk-sanctions.mjs";
import { ingestUnEntries } from "../third_party/worldmonitor/scripts/_un-sanctions.mjs";
import { ingestEuOfficialJournal } from "../third_party/worldmonitor/scripts/_eu-official-journal.mjs";
import { buildSanctionsChanges } from "../third_party/worldmonitor/scripts/_sanctions-changes.mjs";
import { CHROME_UA } from "../third_party/worldmonitor/scripts/_seed-utils.mjs";
import { fetchNgaWarningEvidence } from "../third_party/worldmonitor/server/_shared/nga-broadcast-warnings.ts";

const DAY = 864e5;
export const RECENT_DAYS = 45;
const OFAC = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/";
export const LISTS = {
  SDN: { by: "OFAC SDN", name: "US sanctions list (SDN)", url: "https://ofac.treasury.gov/recent-actions" },
  CONSOLIDATED: { by: "OFAC non-SDN", name: "US consolidated list (non-SDN)", url: "https://ofac.treasury.gov/recent-actions" },
  "uk-fcdo": { by: "UK", name: "UK sanctions list", url: "https://www.gov.uk/government/publications/the-uk-sanctions-list" },
  "un-sc": { by: "UN", name: "UN Security Council list", url: "https://main.un.org/securitycouncil/en/content/un-sc-consolidated-list" },
};

// The 20 scorecard economies, with Israel and the Palestinian territories.
export const COUNTRIES = new Set("AE SA QA KW BH OM YE IQ IR SY LB JO IL PS EG LY TN DZ MA SD TR".split(" "));
// A programme about the region counts wherever the name is based: an Iran tanker network is often in Hong Kong. ISIL and
// Al-Qaida names are worldwide, so those count by country, or by a regional place in the name when no country is recorded.
const PROGRAMS = /^EU-(?:IRN|SYR|YEM|LBY|IRQ|SDNZ?|HAM|TUN)$|^(?:UK-|UN-)?(?:IRAN|CAATSA - IRAN|IFSR|IFCA|IRGC|HRIT-IR|HRIT-SY|NPWMD-IR|SYRIA|PAARSS|YEMEN|LEBANON|HIFPAA|HIZBALLAH|IRAQ|LIBYA|DARFUR|SUDAN|HAMAS)/;
const PLACES = /\b(?:ARABIAN PENINSULA|IRAQ|LEVANT|SYRIA|SHAM|YEMEN|LIBYA|BENGHAZI|DERNA|TRIPOLI|EGYPT\w*|SINAI|TUNISIA\w*|ALGERIA\w*|MAGHREB|MOROCC\w+|LEBANON|SAUDI ARABIA|SUDAN|TURK\w+)\b/i;
export const regional = row => row.countryCodes.some(c => COUNTRIES.has(c)) || row.programs.some(p => PROGRAMS.test(p))
  || (!row.countryCodes.length && row.programs.some(p => /ISIL|QAIDA|EU-(?:TAQA|EUAQ)/.test(p)) && PLACES.test(row.name));

const slim = ({ id, name, entityType, countryCodes, programs, effectiveAt, listedAt }) => ({ id, name, entityType, countryCodes, programs, effectiveAt, ...(listedAt ? { listedAt } : {}) });
const TYPES = { INDIVIDUAL: "individual", ENTITY: "entity", VESSEL: "vessel", AIRCRAFT: "aircraft" };
const iso = ms => new Date(ms).toISOString().replace(/\.\d+Z$/, "Z");

async function readOfac(label, file) {
  let error;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const response = await fetch(OFAC + file, { headers: { "User-Agent": CHROME_UA, Accept: "application/xml" }, signal: AbortSignal.timeout(240_000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      let tail = "";
      // The parser logs a cut-off file and carries on, which would read as thousands of names removed.
      const body = { async *[Symbol.asyncIterator]() { for await (const chunk of response.body) { tail = (tail + Buffer.from(chunk).toString("latin1")).slice(-400); yield chunk; } } };
      const { entries, datasetDate } = await parseOfacResponse({ body }, { label }, Date.now());
      if (!/<\/(?:\w+:)?Sanctions>\s*$/.test(tail)) throw new Error("the file is cut off");
      if (!entries.length) throw new Error("the file holds no names");
      return { records: entries, publishedAt: Number(datasetDate) || 0 };
    } catch (e) { error = e; }
  }
  throw error;
}
const ingest = read => async () => {
  const { records, publishedAtMs, error } = await read();
  if (error) throw new Error(error);
  return { records, publishedAt: publishedAtMs };
};
export const READERS = {
  SDN: () => readOfac("SDN", "sdn_advanced.xml"),
  CONSOLIDATED: () => readOfac("CONSOLIDATED", "cons_advanced.xml"),
  "uk-fcdo": ingest(ingestUkEntries),
  "un-sc": ingest(ingestUnEntries),
};

/** Every ship on the lists with its IMO number, which stays with the hull through changes of name and flag, and its radio number. A list that could not be
 *  read, or whose loss of names is waiting to be confirmed, keeps the ships it had. */
export function vessels(results, lists, before, now) {
  const out = { version: 1, lists: {}, ships: [] };
  const numbers = (r, form) => (r._identifiers ?? []).filter(i => form.test(i)).map(i => i.split(":")[1]);
  for (const [list, about] of Object.entries(LISTS)) {
    const got = results[list], fresh = got?.records?.length && !lists[list]?.held;
    const kept = before?.lists?.[list];
    if (!fresh && !kept) continue;
    const ships = !fresh ? before.ships.filter(s => s.list === list) : got.records.filter(r => r.entityType === "SANCTIONS_ENTITY_TYPE_VESSEL").map(r => ({
      id: r.id, list, name: r.name, aka: [...new Set(r._aliases ?? [])].slice(0, 12), imo: numbers(r, /^imo:\d{7}$/), mmsi: numbers(r, /^mmsi:\d{9}$/),
      programs: r.programs, listed: iso(Number(r.listedAt ?? r.effectiveAt) || 0).slice(0, 10) }));
    out.lists[list] = fresh ? { by: about.by, url: about.url, publishedAt: iso(got.publishedAt || 0), readOn: iso(now).slice(0, 10), ships: ships.length } : kept;
    out.ships.push(...ships.sort((a, b) => (a.id < b.id ? -1 : 1)));
  }
  return out;
}

/** A list that suddenly loses many names is more often a bad file than a mass delisting, so it waits for a second read to agree. */
const suspicious = (removed, before) => removed.length > 10 && removed.length > before.length * 0.05;

/** Compare the lists just read with the names kept from the last run. `results[list]` is {records, publishedAt} or {error}. */
export function sanctions(results, state, now, shown = {}, eu = null) {
  const previous = { ...state?.snapshots }, current = {}, health = {}, lists = {}, gone = [];
  const listedBefore = new Set(Object.values(previous).flatMap(l => l.elsewhere ?? []));
  for (const [id, about] of Object.entries(LISTS)) {
    const got = results[id], before = previous[id];
    let held = 0;
    if (got?.records?.length) {
      // A name that has left the region's filter but is still on the list was not removed, so names seen before are kept.
      const known = new Set((before?.records ?? []).map(r => r.id));
      const seen = new Set();
      const records = got.records.filter(r => (regional(r) || known.has(r.id)) && !seen.has(r.id) && seen.add(r.id)).map(slim).sort((a, b) => (a.id < b.id ? -1 : 1));
      // The other names are kept as ids alone, to tell a new listing from an old one that has just gained a regional address.
      const elsewhere = [...new Set(got.records.map(r => r.id))].filter(i => !seen.has(i)).sort();
      const removed = (before?.records ?? []).filter(r => !seen.has(r.id));
      // Agreed only when every name now gone was already gone last time: a second file that is worse still proves nothing.
      const agreed = removed.every(r => before?.pending?.includes(r.id));
      if (suspicious(removed, before?.records ?? []) && !agreed) {
        held = removed.length;
        current[id] = { ...before, pending: removed.map(r => r.id) };
        health[id] = { status: "retained" };
      } else {
        for (const r of removed) gone.push({ at: now, effectiveAt: r.effectiveAt, op: "removed", list: id, id: r.id, name: r.name, et: TYPES[r.entityType.split("_").pop()] ?? "entity", cc: r.countryCodes, pr: r.programs });
        // Removals are recorded here, so World Monitor's comparison, which would drop a large one, sees only the rest.
        if (removed.length) previous[id] = { ...before, records: before.records.filter(r => seen.has(r.id)) };
        current[id] = { fetchedAt: now, publishedAt: got.publishedAt, total: got.records.length, records, elsewhere };
        health[id] = { status: "ok" };
      }
    } else {
      if (before) current[id] = before;
      health[id] = { status: before ? "retained" : "unavailable" };
    }
    const kept = current[id], read = health[id].status === "ok" || held > 0;
    lists[id] = { ...about, ok: read, ...(kept ? { checkedAt: read ? iso(now) : shown[id]?.checkedAt ?? iso(kept.fetchedAt), total: kept.total, regional: kept.records.filter(regional).length } : {}),
      ...(held ? { held } : {}), ...(kept?.publishedAt ? { publishedAt: iso(kept.publishedAt) } : {}), ...(got?.error ? { error: String(got.error).slice(0, 160) } : {}) };
  }
  const changes = buildSanctionsChanges({ history: state?.changes ?? null, previous, current, health, now });
  changes.events = [...changes.events.filter(e => !(e.at === now && e.op === "added" && listedBefore.has(e.id))), ...gone];
  // The day a name was listed is the list's own date, not the day we saw it. OFAC's file has one date for each entry.
  const since = now - RECENT_DAYS * DAY, items = new Map(), rows = new Map();
  const recent = ms => ms >= since && ms <= now + DAY;
  const item = (r, list, op, ms) => ({ list, id: r.id, op, at: iso(ms), name: r.name, type: TYPES[r.entityType.split("_").pop()] ?? "entity", countries: r.countryCodes, programs: r.programs });
  for (const [list, kept] of Object.entries(current)) for (const r of kept.records) {
    rows.set(r.id, r);
    const edited = Number(r.effectiveAt), listed = Number(r.listedAt ?? r.effectiveAt);
    if (!regional(r)) continue;
    if (recent(listed)) items.set(r.id, item(r, list, "listed", listed));
    else if (recent(edited)) items.set(r.id, item(r, list, "edited", edited));
  }
  for (const e of changes.events) {
    // An addition whose listing date is old is an entry that came back or was renumbered, not a new name.
    if (e.at < since || (e.op === "added" && (items.get(e.id)?.op === "listed" || !rows.has(e.id)))) continue;
    items.set(e.op === "removed" ? e.id + "|removed" : e.id, { list: e.list, id: e.id, op: { added: "edited", amended: "amended", removed: "removed" }[e.op], at: iso(e.at), name: e.name, type: e.et, countries: e.cc, programs: e.pr });
  }
  if (eu) lists[EU.id] = eu.about;
  return { lists, groups: groups([...items.values()], eu?.groups), state: { snapshots: current, changes } };
}

/** The EU's own file needs a login since 17 December 2026, so its new names are read from the laws that add them. Removals are not
 *  covered. A law that lists again names from years ago gives their old dates, and those are not new. */
const LAW = /3\d{4}R\d+/;
export const EU = { id: "eu-oj", by: "EU", name: "EU sanctions laws (Official Journal)", url: "https://www.sanctionsmap.eu/" };
// Its reader leaves the country out where the law gives it only in the reasons ("an Emirati company based in Abu Dhabi").
const REASONS = /\b(?:United Arab Emirates|UAE|Emirati|Dubai|Abu Dhabi|Sharjah|Fujairah|Ras Al[- ]Khaimah|Ajman|Saudi|Qatari?|Doha|Kuwaiti?|Bahraini?|Omani?|Muscat|Yemen\w*|Houthis?|Iraqi?|Baghdad|Iran(?:ian)?|Islamic Revolutionary Guard|Tehran|Syrian?|Damascus|Leban\w+|Beirut|Hezbollah|Hizballah|Jordan(?:ian)?|Israeli?|Palestin\w+|Gaza|Hamas|Egypt(?:ian)?|Cairo|Libyan?|Tripoli|Benghazi|Tunisian?|Algerian?|Morocc\w+|Sudan(?:ese)?|Khartoum|Türkiye|Turkey|Turkish|Istanbul)\b/i;
export function euListings(result, now, before = {}) {
  const since = now - RECENT_DAYS * DAY, records = result?.supplement?.records, kept = before.lists?.[EU.id];
  const shown = (before.groups ?? []).filter(g => g.list === EU.id && Date.parse(g.date) >= since);
  const { id, ...about } = EU;
  // Without the index of laws nothing was read; what was shown stays until it is too old.
  if (!result?.supplement || (result.error && !result.supplement.acts.length)) return { about: { ...about, additionsOnly: true, ok: false, ...(kept?.checkedAt ? { checkedAt: kept.checkedAt } : {}), error: String(result?.error ?? "not read").slice(0, 160) },
    groups: shown };
  const items = records.filter(r => Number(r.effectiveAt) >= since && Number(r.effectiveAt) <= now + DAY && (regional(r) || REASONS.test(r.note ?? ""))).map(r => ({ list: id, id: r.id, op: "listed", at: iso(Number(r.effectiveAt)),
    name: r.name, type: TYPES[r.entityType.split("_").pop()] ?? "unspecified", countries: r.countryCodes, programs: r.programs, law: LAW.exec(r.id)?.[0] }));
  // A law that was read before and is not today keeps its rows.
  const missed = new Set((result.unread ?? []).map(u => u.celex)), held = shown.filter(g => missed.has(g.law));
  return { about: { ...about, additionsOnly: true, ok: !result.error, checkedAt: iso(now), laws: result.supplement.acts.length, ...(result.unread?.length ? { unread: result.unread } : {}) }, groups: groups(items, held) };
}

const SUBJECTS = [
  [/IRAN|IFSR|IFCA|IRGC|HRIT-IR|NPWMD-IR|EU-IRN/, "Iran"], [/SYRIA|HRIT-SY|PAARSS|EU-SYR/, "Syria"], [/YEM/, "Yemen"], [/LEBANON|HIFPAA|HIZBALLAH/, "Lebanon"],
  [/IRAQ|EU-IRQ/, "Iraq"], [/LIBYA|EU-LBY/, "Libya"], [/SOUTH.SUDAN|EU-SSD/, "South Sudan"], [/DARFUR|SUDAN|EU-SDN/, "Sudan"], [/ISIL|QAIDA|EU-TAQA|EU-EUAQ/, "ISIL and Al-Qaida"], [/SDGT|TERR|HAMAS|FTO|EU-HAM/, "Counter-terrorism"],
  [/RUSSIA|UKRAINE|EU-(?:UKR|RUS)/, "Russia"], [/EU-BLR/, "Belarus"], [/EU-TUN/, "Tunisia"], [/DRUGS|SDNTK/, "Narcotics"], [/HUMAN-RIGHTS|GLOMAG|EU-HR$/, "Human rights"], [/CYB/, "Cyber"], [/NPWMD/, "Weapons proliferation"],
];
/** The programme in plain words. Codes with no plain name here are shown as they are. */
export const subject = programs => {
  const known = SUBJECTS.find(([codes]) => programs.some(p => codes.test(p)));
  return known ? known[1] : programs.join(", ");
};

/** One row per list, day, kind of change and subject: a single round can name fifty ships. */
export function groups(items, more = []) {
  const out = new Map();
  for (const i of items) {
    // The parser puts the list's own name where an entry names no programme.
    const about = subject(i.programs.filter(p => p !== i.list));
    const key = [i.list, i.at.slice(0, 10), i.op, about, i.law].join("|");
    const g = out.get(key) ?? { list: i.list, date: i.at.slice(0, 10), op: i.op, subject: about, ...(i.law ? { law: i.law } : {}), count: 0, types: {}, countries: {}, names: [] };
    g.count++; g.types[i.type] = (g.types[i.type] ?? 0) + 1;
    for (const c of i.countries) g.countries[c] = (g.countries[c] ?? 0) + 1;
    if (g.names.length < 40) g.names.push({ name: i.name, type: i.type });
    out.set(key, g);
  }
  return [...out.values(), ...more].sort((a, b) => b.date.localeCompare(a.date) || b.count - a.count).slice(0, 60);
}

// Navigation warnings. Boxes are [south, west, north, east]; the first that holds a point of the warning wins.
const AREAS = [
  ["hormuz", "Gulf and Hormuz", [[23.5, 47.5, 30.8, 57.2], [22.2, 56.4, 27, 60.5]], /\b(?:PERSIAN GULF|ARABIAN GULF|STRAIT OF HORMUZ|GULF OF OMAN)\b/],
  ["redsea", "Red Sea and Gulf of Aden", [[11, 32.2, 30, 44], [10.4, 42.5, 16, 53]], /\b(?:RED SEA|GULF OF ADEN|BAB[ -]EL[ -]MANDEB|GULF OF SUEZ|GULF OF AQABA|YEMEN)\b/],
  ["arabian", "Arabian Sea", [[9, 50, 25.5, 62]], /\bARABIAN SEA\b/],
  // South of Crete, then east of Rhodes: the Aegean is Greek firing ranges.
  ["med", "Eastern Mediterranean", [[30.5, 19, 34.7, 36.4], [34.7, 28.5, 36.9, 36.4]], /\b(?:EASTERN MEDITERRANEAN|LEBANON|SYRIA|ISRAEL|EGYPT)\b/],
  // Libya, Tunisia, Algeria, then Morocco on both seas.
  ["maghreb", "North African coast", [[30.2, 10, 34.7, 19], [33, 8, 37.7, 11.6], [35, -2.2, 37.4, 8.7], [35, -5.9, 35.7, -2.2], [27.6, -14, 35.8, -5.9]], /\b(?:LIBYA|TUNISIA|ALGERIA|MOROCCO)\b/],
];
// An attack is checked first: "struck by rocket" also names a rocket. "Exercise caution" is advice, not an exercise.
const ATTACK = /\b(?:SECURITY INCIDENTS?|ATTACK(?:S|ED|ING)?|STRUCK BY|HIT BY|HIJACK\w*|BOARDED|SEIZED|SEIZURE|PIRA(?:CY|TES?|TICAL)|PROJECTILES?|WAR RISK|HOSTIL(?:E|ITIES)|BLOCKADE|MINES?|MINEFIELDS?|UNEXPLODED|LIMPET|EXPLOSIONS?|MISSILES? (?:FIRED|DEBRIS|STRIKES?)|GNSS|GPS|JAMMING|SPOOFING|AIS INTERFERENCE)\b/;
const EXERCISE = /\b(?:GUNNERY|FIRING|EXERCISES?|ROCKETS?|MISSILES?|HAZARDOUS OPERATIONS)\b/;
const THREAT = /\b(?:DRONES?|UAVS?|ARMED|THREATS?)\b/;
export const kindOf = text => {
  const plain = text.replace(/\s+/g, " ").replace(/\bEXERCISE (?:(?:EXTREME|GREAT|DUE|UTMOST) )?(?:CAUTION|CARE|VIGILANCE)\b/g, "");
  return ATTACK.test(plain) ? "threat" : EXERCISE.test(plain) ? "exercise" : THREAT.test(plain) ? "threat" : "hazard";
};

export function points(text) {
  const out = [];
  for (const m of text.matchAll(/\b(\d{1,2})-(\d{2}(?:\.\d+)?)(?:-(\d{2}(?:\.\d+)?))?([NS])\s+(\d{1,3})-(\d{2}(?:\.\d+)?)(?:-(\d{2}(?:\.\d+)?))?([EW])\b/g)) {
    const lat = (+m[1] + m[2] / 60 + (m[3] || 0) / 3600) * (m[4] === "S" ? -1 : 1), lon = (+m[5] + m[6] / 60 + (m[7] || 0) / 3600) * (m[8] === "W" ? -1 : 1);
    if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180) out.push([+lat.toFixed(3), +lon.toFixed(3)]);
  }
  return out;
}
const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
/** "251800Z DEC 26" to a time. A year left out is the one nearest to `near`. */
export function stamp(value, near) {
  const m = /^(\d{2})(\d{2})(\d{2})Z ([A-Z]{3})(?: (\d{2}|\d{4}))?$/.exec(String(value ?? "").trim().toUpperCase());
  const month = m ? MONTHS.indexOf(m[4]) : -1;
  if (month < 0) return 0;
  const at = y => Date.UTC(y, month, +m[1], +m[2], +m[3]);
  if (m[5]) return at(m[5].length === 2 ? 2000 + +m[5] : +m[5]);
  const y = new Date(near).getUTCFullYear();
  return [y - 1, y, y + 1].map(at).sort((a, b) => Math.abs(a - near) - Math.abs(b - near))[0];
}
/** The daily list sometimes lacks the blank line between two notices, so one runs on into the next. */
export function separate(w) {
  const [first, ...rest] = String(w.text ?? "").replace(/\r/g, "").split(/\n(?=\d{6}Z [A-Z]{3} \d{2}\n(?:HYDRO|NAVAREA)[A-Z ]+ \d+\/\d{2})/);
  return [{ ...w, text: first }, ...rest.map(part => {
    const [, issueDate, msgNumber, year, text] = /^(\S+ \S+ \d{2})\n[A-Z ]+ (\d+)\/(\d{2})\S*\n?([^]*)$/.exec(part);
    return { ...w, issueDate, msgNumber: +msgNumber, msgYear: 2000 + +year, text };
  })];
}
export function warning(w, now) {
  const text = String(w.text ?? "").toUpperCase().replace(/\r/g, "").trim();
  const at = points(text), inside = ([, , boxes]) => ([lat, lon]) => boxes.some(([s, west, n, e]) => lat >= s && lat <= n && lon >= west && lon <= e);
  // Coordinates decide when there are any: "EGYPT" also appears in ship names and company names.
  // A security warning outside every box is still placed by the sea it names at the top, so that none is lost.
  const kind = kindOf(text), heading = text.split(/\n(?=.*\d)/)[0];
  const area = at.length ? AREAS.find(a => at.some(inside(a))) ?? (kind === "threat" ? AREAS.find(([, , , words]) => words.test(heading)) : null)
    : AREAS.find(([, , , words]) => words.test(text));
  if (!area || !text) return null;
  const issued = stamp(w.issueDate, now);
  const ends = [...text.matchAll(/CANCEL THIS (?:MSG|MESSAGE)\s+(\d{6}Z [A-Z]{3}(?: \d{2,4})?)/g)].map(m => stamp(m[1], issued || now)).filter(Boolean);
  const until = ends.length ? Math.max(...ends) : 0;
  if (until && until < now) return null;
  const series = { 4: "NAVAREA IV", 12: "NAVAREA XII", A: "HYDROLANT", P: "HYDROPAC", C: "HYDROARC" }[w.navArea] ?? String(w.navArea);
  return { id: `${series} ${w.msgNumber}/${w.msgYear}`, area: area[0], areaName: area[1], kind,
    ...(issued ? { issuedAt: iso(issued) } : {}), ...(until ? { until: iso(until) } : {}), ...(at.length ? { at: at.find(inside(area)) ?? at[0] } : {}), text: text.length > 1200 ? text.slice(0, 1197) + "..." : text };
}
export function warnings(evidence, previous, now) {
  const about = { name: "US National Geospatial-Intelligence Agency", url: "https://msi.nga.mil/NavWarnings" };
  // Every regional warning is in HYDROPAC or HYDROLANT, so a gap in another series does not matter.
  const raw = evidence?.set?.warnings ?? (["P", "A"].every(a => evidence?.areas?.some(x => x.navArea === a)) ? evidence.areas.flatMap(a => a.warnings) : null);
  // Hundreds are always in force worldwide, so an empty answer is a failed one.
  if (!raw?.length) return { ...about, ok: false, ...(previous?.checkedAt ? { checkedAt: previous.checkedAt, asOf: previous.asOf } : {}), items: (previous?.items ?? []).filter(i => !i.until || Date.parse(i.until) > now) };
  const rank = { threat: 0, exercise: 1, hazard: 2 };
  const items = raw.flatMap(separate).map(w => warning(w, now)).filter(Boolean)
    .sort((a, b) => rank[a.kind] - rank[b.kind] || String(b.issuedAt ?? "").localeCompare(String(a.issuedAt ?? "")));
  // While NGA's service is down its daily list is read instead, which can be up to four days old.
  const dated = (evidence.areas ?? []).filter(a => ["P", "A"].includes(a.navArea)).map(a => a.asOfMs).filter(Number.isFinite);
  return { ...about, ok: true, checkedAt: iso(now), asOf: iso(dated.length ? Math.min(...dated) : now), read: raw.length, items: items.slice(0, 60) };
}

/** Written only when a name or a change in it differs, not for a new time. One name to a line, so git stores only the lines that change. */
export const sameState = (a, b) => {
  const core = s => JSON.stringify([Object.entries(s?.snapshots ?? {}).map(([id, l]) => [id, l.records, l.elsewhere, l.pending]), s?.changes?.events, s?.changes?.heldSources]);
  return !!a && core(a) === core(b);
};
function save(path, data) { writeFileSync(path + ".tmp", data); renameSync(path + ".tmp", path); }

async function main(folder) {
  mkdirSync(folder, { recursive: true });
  const out = join(folder, "official-records.json"), statePath = join(folder, "official-state.json"), now = Date.now();
  const before = existsSync(out) ? JSON.parse(readFileSync(out, "utf8")) : null;
  const state = existsSync(statePath) ? JSON.parse(readFileSync(statePath, "utf8")) : null;
  const results = {};
  for (const [id, read] of Object.entries(READERS)) {
    try { results[id] = await read(); } catch (e) { results[id] = { error: e.message }; console.log(`::warning title=Sanctions list not read::${LISTS[id].name}: ${e.message}`); }
  }
  const evidence = await fetchNgaWarningEvidence({ userAgent: CHROME_UA, timeoutMs: 60_000 }).catch(() => null);
  const eu = euListings(await ingestEuOfficialJournal({ heldRecords: [], publishedAt: now }).catch(e => ({ error: e.message })), now, before?.sanctions);
  if (!eu.about.ok) console.log(`::warning title=EU sanctions laws::${eu.about.unread ? "not read in full: " + eu.about.unread.map(u => u.celex).join(", ") : eu.about.error}`);
  const lists = sanctions(results, state, now, before?.sanctions?.lists, eu), nav = warnings(evidence, before?.warnings, now);
  if (!nav.ok) console.log("::warning title=Navigation warnings not read::kept the last copy");
  if (!nav.ok && !Object.values(lists.lists).some(l => l.ok)) throw new Error("No official source could be read");
  save(out, JSON.stringify({ version: 1, generatedAt: iso(now), sanctions: { days: RECENT_DAYS, lists: lists.lists, groups: lists.groups }, warnings: nav }, null, 1) + "\n");
  if (!sameState(state, lists.state)) save(statePath, JSON.stringify(lists.state).replace(/\},\{"id"/g, '},\n{"id"').replace(/","(?=(?:SDN|CONSOLIDATED|uk-fcdo|un-sc):)/g, '",\n"') + "\n");
  const shipsPath = join(folder, "listed-vessels.json"), shipsBefore = existsSync(shipsPath) ? JSON.parse(readFileSync(shipsPath, "utf8")) : null;
  const ships = vessels(results, lists.lists, shipsBefore, now);
  if (JSON.stringify(ships) !== JSON.stringify(shipsBefore)) save(shipsPath, JSON.stringify(ships).replace(/\},\{"id"/g, '},\n{"id"') + "\n");
  console.log(`Ships listed: ${Object.values(ships.lists).map(l => `${l.by} ${l.ships}`).join(", ")}; ${ships.ships.filter(s => s.imo.length).length} with an IMO number`);
  for (const l of Object.values(lists.lists)) if (l.held) console.log(`::warning title=Removals held::${l.name}: ${l.held} names are gone; waiting for a second read to agree`);
  for (const l of Object.values(lists.lists)) console.log(`${l.name}: ${l.ok ? "read" : "NOT READ"}, ${l.laws ? `${l.laws} laws` : `${l.total ?? 0} names, ${l.regional ?? 0} regional, list date ${l.publishedAt ?? "unknown"}`}`);
  console.log(`${lists.groups.length} groups of changes; ${nav.read ?? 0} warnings read, ${nav.items.length} regional`);
}
if (process.argv[1] === fileURLToPath(import.meta.url)) await main(process.argv[2] ?? fileURLToPath(new URL("../data", import.meta.url)));
