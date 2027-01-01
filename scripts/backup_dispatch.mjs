// Starts the jobs due in this quarter hour, from the Worker's own table, so the two cannot drift apart. Used by
// backup-schedule.yml while the Worker does not. GITHUB_TOKEN is the token of the run.
import {readFileSync} from "node:fs";
import {pathToFileURL} from "node:url";
import {dispatchRefresh} from "../worker/src/index.js";

export const quarter = now => new Date(Math.floor(now / 900000) * 900000);

// The Worker's settings, so a job added there is started here as well.
export function settings(toml) {
  const read = name => toml.match(new RegExp(`^${name}\\s*=\\s*"([^"]*)"`, "m"))?.[1];
  return {GITHUB_REPO: read("GITHUB_REPO"), REFRESH_WORKFLOWS: read("REFRESH_WORKFLOWS")};
}

export async function standIn(token, toml, now = Date.now()) {
  const vars = settings(toml), at = quarter(now);
  const started = await dispatchRefresh({...vars, GITHUB_TOKEN: token}, at);
  // The hourly check says that the Worker is down. It is started at half past only, so ask for it at once as well.
  if (at.getUTCMinutes() !== 30) started.push(...await dispatchRefresh({...vars, REFRESH_WORKFLOWS: "staleness.yml", GITHUB_TOKEN: token}));
  // The owner's alerts follow a headline run, but GitHub lets nothing follow a run that was started with the token of a run.
  // Started beside it, they carry what the turn before changed.
  started.push(...await dispatchRefresh({...vars, REFRESH_WORKFLOWS: "owner-alerts.yml", GITHUB_TOKEN: token}));
  return started;
}

if (import.meta.url === pathToFileURL(process.argv[1] || "").href) {
  const started = await standIn(process.env.GITHUB_TOKEN, readFileSync(new URL("../worker/wrangler.toml", import.meta.url), "utf8"));
  for (const [workflow, status] of started) console.log(`${workflow} ${status}`);
  if (!started.length || started.every(([, status]) => status !== 204)) process.exit(1);
}
