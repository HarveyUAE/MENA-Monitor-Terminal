// While the Worker is down, backup-schedule.yml starts the jobs from the Worker's own table.
import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync, readdirSync} from "node:fs";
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
  const listed = read(".github/workflows/backup-schedule.yml").match(/workflows: \[([^\]]+)\]/)[1].split(",").map(s => s.trim());
  for (const name of listed) assert.ok(names.has(name), name);
  t.mock.method(globalThis, "fetch", async () => new Response(null, {status: 204}));
  for (let q = 0; q < 96; q++) for (const [file] of await standIn("t", toml, Date.UTC(2026, 11, 30) + q * 900000)) assert.ok(files.includes(file), file);
});
