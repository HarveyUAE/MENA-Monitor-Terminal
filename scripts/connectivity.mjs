// Countries where far fewer networks than usual answer from outside, for the map's internet outage layer: a shutdown, a power cut or
// damage look the same. From IODA (Georgia Tech), with World Monitor's reader (third_party/worldmonitor, AGPL-3.0-only, as is this file).
// World Monitor calls a drop of 5% of either signal a problem. Here it takes a fifth of the networks that answer pings, for three
// hours. The second signal, networks announced in the global routing table, is only reported: a shutdown can leave it standing.
// Usage: node scripts/connectivity.mjs [output folder]
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { BASELINE_DAYS, computeBaseline, indexSeriesByCountry, rawSignalsBatchUrl } from "../third_party/worldmonitor/scripts/lib/ioda-connectivity.mjs";

export const COUNTRIES = "AE SA QA KW BH OM YE IQ IR SY LB JO IL PS EG LY TN DZ MA SD TR".split(" ");
export const LOW = 0.8, HOURS = 3, FEWEST = 100;   // FEWEST: Yemen has some 20 measured blocks, where one is 5%
const HOUR = 36e5, MAX_AGE = 6 * HOUR;
const iso = ms => new Date(ms).toISOString().replace(/\.\d+Z$/, "Z");
const readings = s => (s?.values ?? []).map((v, i) => [(+s.from + i * +s.step) * 1000, v]).filter(([t, v]) => Number.isFinite(t) && Number.isFinite(v));

/** One country. `before` is its last row: while it is down, its usual level stays what it was, or a long shutdown would become normal. */
export function country(probes, routes, before, now) {
  const known = readings(probes), last = known.at(-1);
  const median = computeBaseline(probes).baseline;
  if (!last || now - last[0] > MAX_AGE || !(median > 0)) return { state: "unknown" };
  const usual = before?.state === "low" && before.usual > median ? before.usual : median;
  if (usual < FEWEST) return { state: "too few" };
  const recent = known.filter(([t]) => t > last[0] - HOURS * HOUR), low = ([, v]) => v < LOW * usual;
  const share = v => Math.round(v / usual * 100);
  const row = { usual: Math.round(usual), share: share(last[1]), at: iso(last[0]) };
  if (recent.length < HOURS || !recent.every(low)) return { state: "normal", ...row };
  let first = known.length - 1;
  while (first > 0 && low(known[first - 1])) first--;
  const announced = readings(routes).at(-1), route = computeBaseline(routes).baseline;
  // When all four weeks are low the start is earlier than what was read, so an earlier note of it is kept.
  const since = before?.state === "low" ? before.since : iso(known[first][0]);
  return { state: "low", ...row, since, ...(announced && route > 0 ? { announced: Math.round(announced[1] / route * 100) } : {}) };
}

async function read(codes, source, now) {
  const response = await fetch(rawSignalsBatchUrl(codes, source, now, BASELINE_DAYS), { headers: { Accept: "application/json" }, signal: AbortSignal.timeout(80_000) });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return indexSeriesByCountry(await response.json(), source);
}

export async function build(before, now, get = read) {
  const series = { "ping-slash24": new Map(), bgp: new Map() };
  for (const source of Object.keys(series)) for (let i = 0; i < COUNTRIES.length; i += 20) {   // IODA's limit for a request of this length
    const found = await get(COUNTRIES.slice(i, i + 20), source, now);
    for (const [code, s] of found) series[source].set(code, s);
  }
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
