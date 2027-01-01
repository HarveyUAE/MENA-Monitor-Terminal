// While the Worker is down, backup-schedule.yml starts the jobs from the Worker's own table. backup-watch.yml starts it.
import test from "node:test";
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {quarter, settings, standIn} from "../scripts/backup_dispatch.mjs";

const read = path => readFileSync(new URL("../" + path, import.meta.url), "utf8");
const toml = read("worker/wrangler.toml");

test("it reads the Worker's settings and starts what is due, with the alert", async t => {
  assert.deepEqual(settings(toml), {GITHUB_REPO: "HarveyUAE/MENA-Monitor-Terminal", REFRESH_WORKFLOWS: "refresh-headlines.yml"});
  assert.equal(quarter(Date.parse("2026-12-30T08:59:59Z")).toISOString(), "2026-12-30T08:45:00.000Z");
  const asked = [];
  t.mock.method(globalThis, "fetch", async (url, init) => { asked.push([String(url), init.headers.Authorization]); return new Response(null, {status: 204}); });
  assert.deepEqual((await standIn("run-token", toml, Date.parse("2026-12-30T08:47:10Z"))).map(([name]) => name),
    ["refresh-headlines.yml", "refresh-signals.yml", "official-records.yml", "staleness.yml"]);
  assert.equal(asked[0][0], "https://api.github.com/repos/HarveyUAE/MENA-Monitor-Terminal/actions/workflows/refresh-headlines.yml/dispatches");
  assert.ok(asked.every(([, token]) => token === "Bearer run-token"));
  assert.equal((await standIn("t", toml, Date.parse("2026-12-30T10:31:00Z"))).filter(([name]) => name === "staleness.yml").length, 1);
});

test("the jobs it listens to and starts exist", async t => {
  const files = readdirSync(new URL("../.github/workflows/", import.meta.url));
  const names = new Set(files.map(f => read(".github/workflows/" + f).match(/^name: (.+)$/m)[1]));
  for (const file of ["backup-schedule.yml", "backup-watch.yml"]) {
    const listed = read(".github/workflows/" + file).match(/workflows: \[([^\]]+)\]/)[1].split(",").map(s => s.trim());
    for (const name of listed) assert.ok(names.has(name), name);
  }
  t.mock.method(globalThis, "fetch", async () => new Response(null, {status: 204}));
  for (let q = 0; q < 96; q++) for (const [file] of await standIn("t", toml, Date.UTC(2026, 11, 30) + q * 900000)) assert.ok(files.includes(file), file);
});

test("the watch starts the backup on anything but a clear yes from the Worker", t => {
  const script = read(".github/workflows/backup-watch.yml").split("        run: |\n")[1].replace(/^ {10}/gm, "");
  const dir = mkdtempSync(join(tmpdir(), "backup-watch-"));
  t.after(() => rmSync(dir, {recursive: true}));
  const calls = join(dir, "calls");
  // gh is refused as often as GH_REFUSED says, and every call is written down.
  const stub = (name, body) => writeFileSync(join(dir, name), "#!/bin/bash\n" + body, {mode: 0o755});
  stub("python3", 'exit "$ANSWER"\n');
  stub("sleep", "");
  stub("gh", `echo "$*" >> "${calls}"\n[ "$(wc -l < "${calls}")" -gt "$GH_REFUSED" ]\n`);
  const run = (answer, {refused = 0, minutes = 18} = {}) => {
    rmSync(calls, {force: true});
    const {status, stdout} = spawnSync("bash", ["-e", "-c", script], {encoding: "utf8", env: {PATH: dir + ":" + process.env.PATH, ANSWER: answer,
      GH_REFUSED: refused, GITHUB_REPOSITORY: "o/r", STARTED: new Date(Date.now() - minutes * 60000).toISOString()}});
    return {status, stdout, calls: existsSync(calls) ? readFileSync(calls, "utf8").trim().split("\n") : []};
  };
  const well = run(0);
  assert.deepEqual([well.status, well.calls], [0, []]);
  assert.match(well.stdout, /^18 minutes after/);
  assert.doesNotMatch(well.stdout, /No wait timer/);
  for (const answer of [3, 1, 2]) assert.deepEqual(run(answer).calls, ["workflow run backup-schedule.yml --repo o/r --ref main"], answer);
  const again = run(3, {refused: 2});
  assert.deepEqual([again.status, again.calls.length], [0, 3]);
  const refused = run(3, {refused: 9});
  assert.deepEqual([refused.status, refused.calls.length], [1, 3]);
  assert.match(run(0, {minutes: 0}).stdout, /No wait timer/);
});
