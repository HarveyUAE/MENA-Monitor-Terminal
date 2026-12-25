// Sanctions list changes (OFAC, UK, UN) and navigation warnings (US NGA) for the region, from the official files.
// The readers are World Monitor's (third_party/worldmonitor, AGPL-3.0-only). This file, which uses them, is under the same
// licence. It picks the region, keeps the last good copy of each source and writes two files:
//   data/official-records.json   what the page shows
//   data/official-state.json.gz  the names last seen on each list, to tell what was added or removed
// Usage: node scripts/official_records.mjs [output folder]
import { readFileSync, renameSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { gzipSync, gunzipSync } from "node:zlib";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseOfacResponse } from "../third_party/worldmonitor/scripts/_ofac-parse.mjs";
import { ingestUkEntries } from "../third_party/worldmonitor/scripts/_uk-sanctions.mjs";
import { ingestUnEntries } from "../third_party/worldmonitor/scripts/_un-sanctions.mjs";
import { buildSanctionsChanges } from "../third_party/worldmonitor/scripts/_sanctions-changes.mjs";
import { CHROME_UA } from "../third_party/worldmonitor/scripts/_seed-utils.mjs";
import { fetchNgaWarningEvidence } from "../third_party/worldmonitor/server/_shared/nga-broadcast-warnings.ts";

const DAY = 864e5;
export const RECENT_DAYS = 45;
const OFAC = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/";
export const LISTS = {
  SDN: { by: "OFAC", name: "US sanctions list (SDN)", url: "https://ofac.treasury.gov/recent-actions" },
  CONSOLIDATED: { by: "OFAC", name: "US consolidated list (non-SDN)", url: "https://ofac.treasury.gov/recent-actions" },
  "uk-fcdo": { by: "UK", name: "UK sanctions list", url: "https://www.gov.uk/government/publications/the-uk-sanctions-list" },
  "un-sc": { by: "UN", name: "UN Security Council list", url: "https://main.un.org/securitycouncil/en/content/un-sc-consolidated-list" },
};

// The 20 scorecard economies, with Israel and the Palestinian territories.
export const COUNTRIES = new Set("AE SA QA KW BH OM YE IQ IR SY LB JO IL PS EG LY TN DZ MA SD TR".split(" "));
// A programme about the region counts wherever the name is based: an Iran tanker network is often in Hong Kong.
const PROGRAMS = /^(?:UK-)?(?:IRAN|IFSR|IFCA|IRGC|HRIT-IR|HRIT-SY|NPWMD-IR|SYRIA|PAARSS|YEMEN|LEBANON|HIFPAA|HIZBALLAH|IRAQ|LIBYA|DARFUR|SUDAN|ISIL|HAMAS)/;
export const regional = row => row.countryCodes.some(c => COUNTRIES.has(c)) || row.programs.some(p => PROGRAMS.test(p));

const slim = ({ id, name, entityType, countryCodes, programs, effectiveAt }) => ({ id, name, entityType, countryCodes, programs, effectiveAt });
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

/** Compare the lists just read with the names kept from the last run. `results[list]` is {records, publishedAt} or {error}. */
export function sanctions(results, state, now, shown = {}) {
  const previous = state?.snapshots ?? {}, current = {}, health = {}, lists = {};
  for (const [id, about] of Object.entries(LISTS)) {
    const got = results[id], before = previous[id];
    if (got?.records?.length) {
      // A name that has left the region's filter but is still on the list was not removed, so names seen before are kept.
      const known = new Set((before?.records ?? []).map(r => r.id));
      const seen = new Set();
      const records = got.records.filter(r => (regional(r) || known.has(r.id)) && !seen.has(r.id) && seen.add(r.id)).map(slim);
      // The other names are kept as ids alone, to tell a new listing from an old one that has just gained a regional address.
      const elsewhere = [...new Set(got.records.map(r => r.id))].filter(i => !seen.has(i)).sort();
      current[id] = { fetchedAt: now, publishedAt: got.publishedAt, total: got.records.length, records, elsewhere };
      health[id] = { status: "ok" };
    } else {
      if (before) current[id] = before;
      health[id] = { status: before ? "retained" : "unavailable" };
    }
    const kept = current[id];
    lists[id] = { ...about, ok: health[id].status === "ok", ...(kept ? { checkedAt: health[id].status === "ok" ? iso(now) : shown[id]?.checkedAt ?? iso(kept.fetchedAt), total: kept.total, regional: kept.records.filter(regional).length } : {}),
      ...(kept?.publishedAt ? { publishedAt: iso(kept.publishedAt) } : {}), ...(got?.error ? { error: String(got.error).slice(0, 160) } : {}) };
  }
  const changes = buildSanctionsChanges({ history: state?.changes ?? null, previous, current, health, now });
  const listedBefore = new Set(Object.values(previous).flatMap(l => l.elsewhere ?? []));
  changes.events = changes.events.filter(e => !(e.at === now && e.op === "added" && listedBefore.has(e.id)));
  // Changes we saw ourselves, then entries the list dates to the last weeks. The date also moves when an entry is edited,
  // so those are "dated", never "added".
  const since = now - RECENT_DAYS * DAY, items = new Map();
  for (const e of changes.events) if (e.at >= since) items.set(`${e.id}|${e.op}`, { list: e.list, id: e.id, op: e.op, at: iso(e.at), name: e.name, type: e.et, countries: e.cc, programs: e.pr });
  const added = new Set([...items.values()].filter(i => i.op !== "removed").map(i => i.id));
  for (const [list, kept] of Object.entries(current)) for (const r of kept.records) {
    const at = Number(r.effectiveAt);
    if (at >= since && at <= now + DAY && !added.has(r.id) && regional(r))
      items.set(`${r.id}|dated`, { list, id: r.id, op: "dated", at: iso(at), name: r.name, type: TYPES[r.entityType.split("_").pop()] ?? "entity", countries: r.countryCodes, programs: r.programs });
  }
  return { lists, groups: groups([...items.values()]), state: { snapshots: current, changes } };
}

const SUBJECTS = [
  [/IRAN|IFSR|IFCA|IRGC|HRIT-IR|NPWMD-IR/, "Iran"], [/SYRIA|HRIT-SY|PAARSS/, "Syria"], [/YEMEN/, "Yemen"], [/LEBANON|HIFPAA|HIZBALLAH/, "Lebanon"],
  [/IRAQ/, "Iraq"], [/LIBYA/, "Libya"], [/DARFUR|SUDAN/, "Sudan"], [/ISIL|QAIDA/, "ISIL and Al-Qaida"], [/SDGT|TERROR|HAMAS|FTO/, "Counter-terrorism"],
  [/RUSSIA|UKRAINE/, "Russia"], [/DRUGS|SDNTK/, "Narcotics"], [/HUMAN-RIGHTS|GLOMAG/, "Human rights"], [/CYBER/, "Cyber"], [/NPWMD/, "Weapons proliferation"],
];
/** The programme in plain words. Codes with no plain name here are shown as they are. */
export const subject = programs => {
  const known = SUBJECTS.find(([codes]) => programs.some(p => codes.test(p)));
  return known ? known[1] : programs.join(", ");
};

/** One row per list, day, kind of change and subject: a single round can name fifty ships. */
export function groups(items) {
  const out = new Map();
  for (const i of items) {
    // The parser puts the list's own name where an entry names no programme.
    const about = subject(i.programs.filter(p => p !== i.list));
    const key = [i.list, i.at.slice(0, 10), i.op, about].join("|");
    const g = out.get(key) ?? { list: i.list, date: i.at.slice(0, 10), op: i.op, subject: about, count: 0, types: {}, countries: {}, names: [] };
    g.count++; g.types[i.type] = (g.types[i.type] ?? 0) + 1;
    for (const c of i.countries) g.countries[c] = (g.countries[c] ?? 0) + 1;
    if (g.names.length < 40) g.names.push({ name: i.name, type: i.type });
    out.set(key, g);
  }
  return [...out.values()].sort((a, b) => b.date.localeCompare(a.date) || b.count - a.count).slice(0, 40);
}

// Navigation warnings. Boxes are [south, west, north, east]; the first that holds a point of the warning wins.
const AREAS = [
  ["hormuz", "Gulf and Hormuz", [[23.5, 47.5, 30.8, 57.2], [22.2, 56.4, 27, 60.5]], /\b(?:PERSIAN GULF|ARABIAN GULF|STRAIT OF HORMUZ|GULF OF OMAN)\b/],
  ["redsea", "Red Sea and Gulf of Aden", [[11, 32.2, 30, 44], [10.4, 42.5, 16, 53]], /\b(?:RED SEA|GULF OF ADEN|BAB[ -]EL[ -]MANDEB|GULF OF SUEZ|GULF OF AQABA|YEMEN)\b/],
  ["arabian", "Arabian Sea", [[14, 53, 25.5, 62]], /\bARABIAN SEA\b/],
  // South of Crete, then east of Rhodes: the Aegean is Greek firing ranges.
  ["med", "Eastern Mediterranean", [[30.5, 19, 34.7, 36.4], [34.7, 28.5, 36.9, 36.4]], /\b(?:EASTERN MEDITERRANEAN|LIBYA|LEBANON|SYRIA|ISRAEL|EGYPT)\b/],
];
const EXERCISE = /\b(?:GUNNERY|FIRING|(?:NAVAL|MILITARY) EXERCISES?|EXERCISES? (?:IN PROGRESS|AREA)|ROCKET|MISSILE (?:OPERATIONS|FIRING|LAUNCH\w*)|HAZARDOUS OPERATIONS)\b/;
const THREAT = /\b(?:SECURITY INCIDENTS?|MISSILES?|DRONES?|UAVS?|PROJECTILES?|MINES?|MINEFIELDS?|ATTACK\w*|HOSTIL\w*|PIRA\w+|ARMED|BOARDED|SEIZ\w+|WAR RISK|GNSS|GPS|JAMMING|SPOOFING|AIS INTERFERENCE|THREATS?)\b/;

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
  const area = at.length ? AREAS.find(a => at.some(inside(a)))
    : AREAS.find(([, , , words]) => words.test(text));
  if (!area || !text) return null;
  const issued = stamp(w.issueDate, now);
  const ends = [...text.matchAll(/CANCEL THIS (?:MSG|MESSAGE)\s+(\d{6}Z [A-Z]{3}(?: \d{2,4})?)/g)].map(m => stamp(m[1], issued || now)).filter(Boolean);
  const until = ends.length ? Math.max(...ends) : 0;
  if (until && until < now) return null;
  const series = { 4: "NAVAREA IV", 12: "NAVAREA XII", A: "HYDROLANT", P: "HYDROPAC", C: "HYDROARC" }[w.navArea] ?? String(w.navArea);
  return { id: `${series} ${w.msgNumber}/${w.msgYear}`, area: area[0], areaName: area[1], kind: EXERCISE.test(text) ? "exercise" : THREAT.test(text) ? "threat" : "hazard",
    ...(issued ? { issuedAt: iso(issued) } : {}), ...(until ? { until: iso(until) } : {}), ...(at.length ? { at: at.find(inside(area)) } : {}), text: text.length > 1200 ? text.slice(0, 1197) + "..." : text };
}
export function warnings(evidence, previous, now) {
  const about = { name: "US National Geospatial-Intelligence Agency", url: "https://msi.nga.mil/NavWarnings" };
  // Every regional warning is in HYDROPAC or HYDROLANT, so a gap in another series does not matter.
  const raw = evidence?.set?.warnings ?? (["P", "A"].every(a => evidence?.areas?.some(x => x.navArea === a)) ? evidence.areas.flatMap(a => a.warnings) : null);
  if (!raw) return { ...about, ok: false, ...(previous?.checkedAt ? { checkedAt: previous.checkedAt } : {}), items: (previous?.items ?? []).filter(i => !i.until || Date.parse(i.until) > now) };
  const rank = { threat: 0, exercise: 1, hazard: 2 };
  const items = raw.flatMap(separate).map(w => warning(w, now)).filter(Boolean)
    .sort((a, b) => rank[a.kind] - rank[b.kind] || String(b.issuedAt ?? "").localeCompare(String(a.issuedAt ?? "")));
  return { ...about, ok: true, checkedAt: iso(now), read: raw.length, items: items.slice(0, 60) };
}

/** The state is a 150 KB binary in git, so it is written only when a name or a change in it differs, not for a new time. */
export const sameState = (a, b) => {
  const core = s => JSON.stringify([Object.entries(s?.snapshots ?? {}).map(([id, l]) => [id, l.records, l.elsewhere]), s?.changes?.events, s?.changes?.heldSources]);
  return !!a && core(a) === core(b);
};
function save(path, data) { writeFileSync(path + ".tmp", data); renameSync(path + ".tmp", path); }

async function main(folder) {
  mkdirSync(folder, { recursive: true });
  const out = join(folder, "official-records.json"), statePath = join(folder, "official-state.json.gz"), now = Date.now();
  const before = existsSync(out) ? JSON.parse(readFileSync(out, "utf8")) : null;
  const state = existsSync(statePath) ? JSON.parse(gunzipSync(readFileSync(statePath)).toString("utf8")) : null;
  const results = {};
  for (const [id, read] of Object.entries(READERS)) {
    try { results[id] = await read(); } catch (e) { results[id] = { error: e.message }; console.log(`::warning title=Sanctions list not read::${LISTS[id].name}: ${e.message}`); }
  }
  const evidence = await fetchNgaWarningEvidence({ userAgent: CHROME_UA, timeoutMs: 60_000 }).catch(() => null);
  const lists = sanctions(results, state, now, before?.sanctions?.lists), nav = warnings(evidence, before?.warnings, now);
  if (!nav.ok) console.log("::warning title=Navigation warnings not read::kept the last copy");
  if (!nav.ok && !Object.values(lists.lists).some(l => l.ok)) throw new Error("No official source could be read");
  save(out, JSON.stringify({ version: 1, generatedAt: iso(now), sanctions: { days: RECENT_DAYS, lists: lists.lists, groups: lists.groups }, warnings: nav }, null, 1) + "\n");
  if (!sameState(state, lists.state)) save(statePath, gzipSync(JSON.stringify(lists.state), { level: 9 }));
  for (const l of Object.values(lists.lists)) console.log(`${l.name}: ${l.ok ? "read" : "NOT READ"}, ${l.total ?? 0} names, ${l.regional ?? 0} regional, list date ${l.publishedAt ?? "unknown"}`);
  console.log(`${lists.groups.length} groups of changes; ${nav.read ?? 0} warnings read, ${nav.items.length} regional`);
}
if (process.argv[1] === fileURLToPath(import.meta.url)) await main(process.argv[2] ?? fileURLToPath(new URL("../data", import.meta.url)));
