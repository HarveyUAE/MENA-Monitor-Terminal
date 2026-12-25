// Countries where far fewer networks than usual answer from outside, for the map's internet outage layer: a shutdown, a power cut or
// damage look the same. From IODA (Georgia Tech), with World Monitor's reader (third_party/worldmonitor, AGPL-3.0-only, as is this file).
// World Monitor calls a drop of 5% of either signal a problem. Here it takes half of the networks that answer pings, for three hours.
// Run over May 2025 to December 2026, a fifth gave months of false alarm in Bahrain and Tunisia, whose networks had shrunk for good;
// half gave Iran's three long shutdowns and nothing else. Short cuts, as on exam days in Iraq, are missed. The second signal, networks
// announced in the global routing table, is only reported: it stayed above 85% in Iran's shutdowns.
// Usage: node scripts/connectivity.mjs [output folder]
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { BASELINE_DAYS, computeBaseline, indexSeriesByCountry, rawSignalsBatchUrl } from "../third_party/worldmonitor/scripts/lib/ioda-connectivity.mjs";

export const COUNTRIES = "AE SA QA KW BH OM YE IQ IR SY LB JO IL PS EG LY TN DZ MA SD TR".split(" ");
export const LOW = 0.5, HOURS = 3, LASTING = 30, CUT_OFF = 0.2, FEWEST = 100;   // FEWEST: Yemen has some 20 measured blocks, where one is 5%
const HOUR = 36e5, DAY = 24 * HOUR, MAX_AGE = 6 * HOUR;
const iso = ms => new Date(ms).toISOString().replace(/\.\d+Z$/, "Z");
const readings = s => (s?.values ?? []).map((v, i) => [(+s.from + i * +s.step) * 1000, v]).filter(([t, v]) => Number.isFinite(t) && Number.isFinite(v));

/** One country. `before` is its last row. While it is down its usual level and its start stay what they were, or a long shutdown would
 *  become normal. A network that shrinks for good is different, so after 30 days only a near-total loss keeps the old level. */
export function country(probes, routes, before, now) {
  const held = before?.since && (before.state === "low" || before.state === "unknown") ? before : null;
  const known = readings(probes), last = known.at(-1), median = computeBaseline(probes).baseline;
  // Not measured is not recovered: the start and the old level wait for the next answer.
  const unknown = { state: "unknown", ...(before?.usual ? { usual: before.usual } : {}), ...(held ? { since: held.since } : {}) };
  if (!last || now - last[0] > MAX_AGE) return unknown;
  if (!(median > 0) && !before?.usual) return unknown;   // four weeks of zero are read against the level kept from before
  const lasting = held && now - Date.parse(held.since) > LASTING * DAY && median >= CUT_OFF * held.usual;
  // Just after a long shutdown the median is still the shutdown's, and would hide a second one.
  const after = !held && before?.usual && median < LOW * before.usual;
  const usual = (held && !lasting) || after ? Math.max(before.usual, median ?? 0) : median;
  if (usual < FEWEST) return { state: "too few" };
  const recent = known.filter(([t]) => t >= last[0] - HOURS * HOUR), low = ([, v]) => v < LOW * usual;
  const row = { usual: Math.round(usual), share: Math.round(last[1] / usual * 100), at: iso(last[0]) };
  // It takes three hours of low readings to begin and three hours of better ones to end.
  // Gaps are not evidence of either, so nearly all of the three hours must have been measured.
  const enough = recent.length >= HOURS * HOUR / (+probes.step * 1000);
  const down = held && !lasting;
  if (!enough && !down) return unknown;
  if (!(down ? recent.some(low) || !enough : recent.every(low))) return { state: "normal", ...row };
  let first = known.length - 1;
  while (first > 0 && low(known[first - 1])) first--;
  const announced = readings(routes).at(-1), route = computeBaseline(routes).baseline;
  return { state: "low", ...row, since: held?.since ?? iso(known[first][0]), ...(announced && route > 0 ? { announced: Math.round(announced[1] / route * 100) } : {}) };
}

async function read(codes, source, now) {
  const response = await fetch(rawSignalsBatchUrl(codes, source, now, BASELINE_DAYS), { headers: { Accept: "application/json" }, signal: AbortSignal.timeout(20_000) });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return indexSeriesByCountry(await response.json(), source);
}

export async function build(before, now, get = read) {
  const series = { "ping-slash24": new Map(), bgp: new Map() }, asks = [];
  for (const source of Object.keys(series)) for (let i = 0; i < COUNTRIES.length; i += 20)   // IODA's limit for a request of this length
    asks.push(get(COUNTRIES.slice(i, i + 20), source, now).then(found => { for (const [code, s] of found) series[source].set(code, s); },
      error => { if (source !== "bgp") throw error; }));   // the routes are only reported, so they can be missing
  await Promise.all(asks);
  const countries = Object.fromEntries(COUNTRIES.map(c => [c, country(series["ping-slash24"].get(c), series.bgp.get(c), before?.countries?.[c], now)]));
  if (Object.values(countries).filter(c => c.state !== "unknown").length < COUNTRIES.length / 2) throw new Error("too few countries measured");
  return { version: 1, generatedAt: iso(now), source: "IODA, Georgia Tech", url: "https://ioda.inetintel.cc.gatech.edu/", countries };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const path = join(process.argv[2] ?? fileURLToPath(new URL("../data", import.meta.url)), "connectivity.json");
  try {
    const doc = await build(existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : null, Date.now());
    writeFileSync(path + ".tmp", JSON.stringify(doc, null, 1) + "\n");
    renameSync(path + ".tmp", path);
    console.log(Object.entries(doc.countries).map(([c, r]) => `${c} ${r.share ?? r.state}${r.state === "low" ? " LOW" : ""}`).join(", "));
  } catch (error) {   // the last copy stays and its own date shows its age
    console.log(`::warning title=Internet connectivity::not read: ${error.message}`);
  }
}
