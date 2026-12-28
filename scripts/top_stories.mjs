/* The first headlines a visitor sees. data/feed.json is over half a megabyte compressed, so the list on Today would wait
   for all of it. This writes the same rows, chosen by the site's own ranking code, to a file of about 3 KB that the page
   shows until the full feed is ready, with the briefing's title and the line on each featured theatre.
   Run after holds are applied and before the commit, so both files carry the same decisions: node scripts/top_stories.mjs */
import { readFileSync, renameSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const MODULES = ["english-coverage.js", "wire-clusters.js", "story-card.js", "story-model.js", "briefings.js", "events.js"];
export const LIMIT = 8;
const HOME = new Set(["hormuz", "redsea", "gulf", "iran", "iraq"]);   // the theatres Today lists (HOME in situation-now.js)
/** The browser modules in a sandbox that has no page, network or file access. */
export function modules(read = name => readFileSync(new URL("../" + name, import.meta.url), "utf8")) {
  const window = {};
  const document = { readyState: "loading", addEventListener() {}, getElementById: () => null, querySelector: () => null };
  const context = vm.createContext(Object.assign(window, { window, document, URL, URLSearchParams, setTimeout() {}, setInterval() {},
    localStorage: { getItem: () => null, setItem() {} } }));
  for (const name of MODULES) vm.runInContext(read(name), context, { filename: name, timeout: 5000 });
  return window;
}

/** The brief's opening, whole sentences up to the length Today shows (clipSentence in today-hub.js). */
const { pure } = createRequire(import.meta.url)("../today-hub.js");
const opening = row => typeof row.bottomLine === "string" ? pure.clipSentence(row.bottomLine, 320) : "";

/** The two other texts at the top of Today: the newest briefing's title and opening, and each featured theatre's current line. */
export function topTexts(desk, aiBrief, taxonomy, now = Date.now()) {
  // Each collection is a list of [id, record].
  const rows = name => (desk?.cols?.[name] || []).map(([, record]) => record);
  const snap = rows("snapshot")[0] || {};
  const ended = row => now - Date.parse(row?.assessedAt || snap.levelsAssessedAt || snap.updated || snap.asOf) > 72 * 3600e3;   // LEVELS_END in index.html
  const brief = [aiBrief?.brief, ...rows("briefs")].filter(row => row?.date && row.title)
    .sort((a, b) => String(b.date).localeCompare(String(a.date)))[0];
  return {
    brief: brief && !brief.wire ? { date: brief.date, title: brief.title, ...(opening(brief) ? { text: opening(brief) } : {}) } : null,
    corridors: (taxonomy.coverageGroups || []).map(({ id, name, theatres }) => ({ id, name,
      line: theatres.map(key => ended(snap.theatres?.[key]) ? "" : snap.theatres?.[key]?.line).find(Boolean) || "" })).filter(row => row.line),
  };
}

export function topStories(feed, site = modules(), now = Date.now()) {
  const { MenaEvents: events, MenaStoryCard: card } = site;
  const listed = events.todayRows(feed, 60, now).filter(row => HOME.has(row.origin || row.theatre) && now - Date.parse(row.newFactAt || row.last) < 864e5).slice(0, LIMIT);
  const rows = listed.map(row => ({
    id: String(row.eventId || row.key), title: row.title, href: events.coverageHref(row) || "#wires",
    theatre: row.origin || row.theatre || "", first: row.first || row.last, last: row.newFactAt || row.last,
    confirmed: card.normalizeEvidence(row.evidence)?.status === "confirmed",
    ...(row.evidence?.withheld ? {caution:"Unconfirmed"} : {}),
    ...(row.evidence?.status === "disputed" ? {caution: row.evidence.contest?.state === "unresolved" ? "Unresolved" : "Disputed"} : {}),
  }));
  return { version: 1, contestChecked: Boolean(feed.events?.length && feed.events.every(e => e.evidence?.contestChecked)), lastSuccessfulCheck: feed.lastSuccessfulCheck || "", rows };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const at = name => new URL("../data/" + name, import.meta.url);
  const read = name => { try { return JSON.parse(readFileSync(at(name), "utf8")); } catch { return null; } };
  // The headlines must be there; the other two texts are left out when their files cannot be read.
  const text = JSON.stringify({ ...topStories(JSON.parse(readFileSync(at("feed.json"), "utf8"))),
    ...topTexts(read("desk.json"), read("ai-brief.json"), read("taxonomy.json") || {}) }) + "\n";
  writeFileSync(at("top.json.tmp"), text);
  renameSync(at("top.json.tmp"), at("top.json"));
  console.log(`top.json: ${JSON.parse(text).rows.length} rows, ${text.length} bytes`);
}
