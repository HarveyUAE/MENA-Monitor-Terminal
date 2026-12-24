/* The first headlines a visitor sees. data/feed.json is over half a megabyte compressed, so the list on Today would wait
   for all of it. This writes the same rows, chosen by the site's own ranking code, to a file of about 2 KB that the page
   shows until the full feed is ready.
   Run after holds are applied and before the commit, so both files carry the same decisions: node scripts/top_stories.mjs */
import { readFileSync, renameSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const MODULES = ["english-coverage.js", "wire-clusters.js", "story-card.js", "story-model.js", "briefings.js", "events.js"];
export const LIMIT = 8;          // G60_LIMIT in index.html
const WINDOW = 36 * 3600e3;      // the same 36 hours and severity 3 as g60Rows() in index.html
const MIN_SEVERITY = 3;

/** The browser modules in a sandbox that has no page, network or file access. */
export function modules(read = name => readFileSync(new URL("../" + name, import.meta.url), "utf8")) {
  const window = {};
  const document = { readyState: "loading", addEventListener() {}, getElementById: () => null, querySelector: () => null };
  const context = vm.createContext(Object.assign(window, { window, document, URL, URLSearchParams, setTimeout() {}, setInterval() {},
    localStorage: { getItem: () => null, setItem() {} } }));
  for (const name of MODULES) vm.runInContext(read(name), context, { filename: name, timeout: 5000 });
  return window;
}

export function topStories(feed, site = modules(), now = Date.now()) {
  const { MenaEvents: events, MenaStoryCard: card } = site;
  const recent = events.gulfFirst(events.rowsFrom(feed).rows)
    .filter(row => now - Date.parse(row.last) < WINDOW && Number(row.severity || 0) >= MIN_SEVERITY);
  const rows = events.distinctRows(recent, LIMIT, { incidents: true }).map(row => ({
    id: String(row.eventId || row.key), title: row.title, href: events.coverageHref(row) || "#wires",
    theatre: row.origin || row.theatre || "", first: row.first || row.last, last: row.last,
    confirmed: card.normalizeEvidence(row.evidence)?.status === "confirmed",
  }));
  return { version: 1, lastSuccessfulCheck: feed.lastSuccessfulCheck || "", rows };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const at = name => new URL("../data/" + name, import.meta.url);
  const text = JSON.stringify(topStories(JSON.parse(readFileSync(at("feed.json"), "utf8")))) + "\n";
  writeFileSync(at("top.json.tmp"), text);
  renameSync(at("top.json.tmp"), at("top.json"));
  console.log(`top.json: ${JSON.parse(text).rows.length} rows, ${text.length} bytes`);
}
