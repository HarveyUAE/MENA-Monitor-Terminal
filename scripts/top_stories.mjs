/* The first headlines a visitor sees. data/feed.json is over half a megabyte compressed, so the list on Today would wait
   for all of it. This writes the same rows, chosen by the site's own ranking code, to a file of about 3 KB that the page
   shows until the full feed is ready, with the briefing's title and the line on each featured theatre.
   Run after holds are applied and before the commit, so both files carry the same decisions: node scripts/top_stories.mjs */
import { readFileSync, renameSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const MODULES = ["page-answers.js", "english-coverage.js", "wire-clusters.js", "story-card.js", "story-model.js", "briefings.js", "events.js"];
export const LIMIT = 10;         // as many as Main developments lists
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

/** `escalation`: data/escalation.json when there is one. Its lead story goes first, as on Today. */
export function topStories(feed, site = modules(), now = Date.now(), escalation = null) {
  const { MenaEvents: events, MenaStoryCard: card, MenaAnswers: answers } = site;
  const near = row => HOME.has(row.origin || row.theatre) && now - Date.parse(row.newFactAt || row.last) < 864e5;
  const pin = events.pinned(answers.escalation(escalation, now)?.leadEventId, feed, now);
  const listed = events.main(events.todayRows(feed, 400, now).filter(near), LIMIT, now, pin && near(pin) ? pin : null);
  const rows = listed.map(row => ({
    id: String(row.eventId || row.key), title: answers.notice(row.title, row.summary?.text || "")?.title || row.title, href: events.coverageHref(row) || "#wires",
    theatre: row.origin || row.theatre || "", first: row.first || row.last, last: row.newFactAt || row.last,
    confirmed: card.normalizeEvidence(row.evidence)?.status === "confirmed",
    ...(row.evidence?.withheld ? {caution:"Unconfirmed"} : {}),
    ...(row.evidence?.status === "disputed" ? {caution: row.evidence.contest?.state === "unresolved" ? "Unresolved" : "Disputed"} : {}),
  }));
  return { version: 1, contestChecked: Boolean(feed.events?.length && feed.events.every(e => e.evidence?.contestChecked)), lastSuccessfulCheck: feed.lastSuccessfulCheck || "", rows };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const at = name => new URL("../data/" + name, import.meta.url);
  let escalation = null;   // not there until the first escalation check has run
  try { escalation = JSON.parse(readFileSync(at("escalation.json"), "utf8")); } catch {}
  const text = JSON.stringify(topStories(JSON.parse(readFileSync(at("feed.json"), "utf8")), modules(), Date.now(), escalation)) + "\n";
  writeFileSync(at("top.json.tmp"), text);
  renameSync(at("top.json.tmp"), at("top.json"));
  console.log(`top.json: ${JSON.parse(text).rows.length} rows, ${text.length} bytes`);
}
