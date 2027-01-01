// While the Worker is down, backup-schedule.yml starts the jobs from the Worker's own table. backup-watch.yml starts it.
import test from "node:test";
import assert from "node:assert/strict";
import {spawn, spawnSync} from "node:child_process";
import {createServer} from "node:http";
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
    ["refresh-headlines.yml", "refresh-signals.yml", "official-records.yml", "staleness.yml", "owner-alerts.yml"]);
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
  stub("python3", '[ "$*" = "scripts/check_staleness.py --worker" ] || exit 9\nexit "$ANSWER"\n');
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
  for (const answer of [3, 1, 127]) assert.deepEqual(run(answer).calls, ["workflow run backup-schedule.yml --repo o/r --ref main"], answer);
  const again = run(3, {refused: 2});
  assert.deepEqual([again.status, again.calls.length], [0, 3]);
  const refused = run(3, {refused: 9});
  assert.deepEqual([refused.status, refused.calls.length], [1, 3]);
  assert.match(run(0, {minutes: 0}).stdout, /No wait timer/);
});

test("the backup asks for its next turn before it waits, and again after the wait when GitHub refused", t => {
  const script = read(".github/workflows/backup-schedule.yml").split("        run: |\n").at(-1).replace(/^ {10}/gm, "");
  const dir = mkdtempSync(join(tmpdir(), "backup-turn-"));
  t.after(() => rmSync(dir, {recursive: true}));
  const calls = join(dir, "calls");
  const stub = (name, body) => writeFileSync(join(dir, name), `#!/bin/bash\necho "${name} $*" >> "${calls}"\n${body}\n`, {mode: 0o755});
  stub("sleep", "");
  stub("gh", `[ "$(grep -c ^gh "${calls}")" -gt "$GH_REFUSED" ]`);
  const run = (turn, refused = 0) => {
    rmSync(calls, {force: true});
    const {status} = spawnSync("bash", ["-e", "-c", script], {env: {PATH: dir + ":" + process.env.PATH, TURN: turn, GH_REFUSED: refused, GITHUB_REPOSITORY: "o/r"}});
    return [status, existsSync(calls) ? readFileSync(calls, "utf8").trim().split("\n").map(line => line.replace(/^sleep \d+$/, "sleep")) : []];
  };
  const next = turn => "gh workflow run backup-schedule.yml --repo o/r --ref main -f turn=" + turn;
  assert.deepEqual(run(""), [0, [next(1), "sleep"]]);
  assert.deepEqual(run("08"), [0, [next(9), "sleep"]]);
  assert.deepEqual(run("3", 1), [0, [next(4), "sleep", next(4)]]);
  assert.deepEqual(run("3", 2), [1, [next(4), "sleep", next(4)]]);
  assert.deepEqual(run("96"), [0, []]);
});

test("the watch is left behind when a headline run is asked for, and its environment holds it", () => {
  const text = read(".github/workflows/backup-watch.yml");
  for (const line of ["    workflows: [Refresh headlines]", "    types: [requested]", "    if: github.event.workflow_run.event == 'workflow_dispatch'", "      name: backup-watch", "  actions: write"])
    assert.ok(text.split("\n").includes(line), line);
  // One turn runs and one waits: with no group the next turn would not wait, and cancelling would end the turn that stands in.
  const turns = read(".github/workflows/backup-schedule.yml").split("\n");
  for (const line of ["      group: backup-schedule", "      cancel-in-progress: false"]) assert.ok(turns.includes(line), line);
  const staleness = read(".github/workflows/staleness.yml");
  for (const part of ["CHECK_WATCH: ${{", "backup-watch.yml/runs?", 'select(.conclusion != "skipped")', "{created_at, updated_at, conclusion}"])
    assert.ok(staleness.includes(part), part);
});

// What the watch and the backup ask, against a Worker of our own.
test("one missed start is enough for the backup, and a start in time is not", async t => {
  const script = new URL("../scripts/check_staleness.py", import.meta.url).pathname;
  let health;
  const server = createServer((request, response) => {
    response.writeHead(health ? 200 : 503, {"Content-Type": "application/json"});
    response.end(JSON.stringify(request.url === "/health" ? health || {paused: true} : {ac: []}));
  });
  await new Promise(ready => server.listen(0, "127.0.0.1", ready));
  t.after(() => server.close());
  const ask = (minutes, more = {}) => {
    health = minutes === null ? null : {refresh: true, lastDispatch: {at: new Date(Date.now() - minutes * 60000).toISOString(), failed: 0, total: 1, ...more}};
    return new Promise(done => spawn("python3", [script, "--worker"], {stdio: "ignore", env: {PATH: process.env.PATH, no_proxy: "127.0.0.1",
      CHECK_WORKER: `http://127.0.0.1:${server.address().port}`}}).on("close", done));
  };
  assert.deepEqual([await ask(3), await ask(15.2), await ask(17), await ask(3, {failed: 1}), await ask(null)], [0, 0, 3, 3, 3]);
});
