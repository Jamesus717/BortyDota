// relay/stratz-relay.mjs: the STRATZ relay the "your games" report goes through. Run: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { makeHandler, checkInput, secretOk, parseEnv, loadConfig, DailyCap, QUERY } from "../relay/stratz-relay.mjs";

const SECRET = "s".repeat(40);
const dir = mkdtempSync(join(tmpdir(), "relay-"));
const cfg = { token: "tok", secret: SECRET, cap: 2, stateFile: join(dir, "state.json") };

async function serve(fetchFn, opts = {}) {
  const calls = [];
  const lines = [];
  const f = fetchFn ?? (async (url, init) => { calls.push({ url, init }); return new Response('{"data":{}}', { headers: { "content-type": "application/json" } }); });
  const server = createServer(makeHandler(cfg, { fetchFn: f, cap: opts.cap ?? new DailyCap(cfg.cap, join(dir, `s${Math.random()}.json`)), log: (l) => lines.push(l) }));
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const post = (body, secret = SECRET) => fetch(`${base}/report`, {
    method: "POST", headers: secret ? { "x-relay-secret": secret } : {}, body: typeof body === "string" ? body : JSON.stringify(body),
  });
  return { base, post, calls, lines, close: () => server.close() };
}
const good = { id: 307424266, since: 1795564800, take: 20 };

test("sends only the fixed report query with the token, and passes STRATZ's answer through", async () => {
  const s = await serve();
  const r = await s.post(good);
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("x-relay"), "1");
  assert.deepEqual(await r.json(), { data: {} });
  const { url, init } = s.calls[0];
  assert.equal(url, "https://api.stratz.com/graphql");
  assert.equal(init.headers.authorization, "Bearer tok");
  assert.equal(init.headers["user-agent"], "STRATZ_API");
  assert.deepEqual(JSON.parse(init.body), { query: QUERY, variables: good });
  assert.match(QUERY, /gameModeIds: \[22\]/);
  s.close();
});

test("refuses a wrong or missing secret, other paths and methods, without calling STRATZ", async () => {
  const s = await serve();
  assert.equal((await s.post(good, "nope")).status, 401);
  assert.equal((await s.post(good, null)).status, 401);
  assert.equal((await fetch(`${s.base}/report`)).status, 405);
  assert.equal((await fetch(`${s.base}/graphql`, { method: "POST" })).status, 404);
  assert.equal(await (await fetch(`${s.base}/health`)).text(), "ok");
  assert.equal(s.calls.length, 0);
  s.close();
});

test("only takes the three numbers: no query, no extra keys", async () => {
  const s = await serve();
  assert.equal((await s.post({ ...good, query: "{ me { id } }" })).status, 400);
  assert.equal((await s.post({ id: 1, since: 0 })).status, 400);
  assert.equal((await s.post("not json")).status, 400);
  assert.equal((await s.post("x".repeat(5000))).status, 413);
  assert.equal(s.calls.length, 0);
  assert.equal(checkInput({ id: 1.5, since: 0, take: 1 }), null);
  assert.equal(checkInput({ id: 1, since: 0, take: 21 }), null);
  assert.deepEqual(checkInput({ take: 1, id: 1, since: 0 }), { id: 1, since: 0, take: 1 });
  s.close();
});

test("stops at the daily cap, and the count survives a restart", async () => {
  const file = join(dir, "cap.json");
  const s = await serve(undefined, { cap: new DailyCap(2, file) });
  assert.equal((await s.post(good)).status, 200);
  assert.equal((await s.post(good)).status, 200);
  const third = await s.post(good);
  assert.equal(third.status, 429);
  assert.deepEqual(await third.json(), { error: "daily cap" });
  assert.equal(new DailyCap(2, file).take(), false);   // a fresh process reads today's count
  let t = Date.parse("2026-12-09T23:59:00Z");
  const c = new DailyCap(1, join(dir, "roll.json"), () => t);
  assert.equal(c.take(), true);
  assert.equal(c.take(), false);
  t += 120000;   // past midnight UTC
  assert.equal(c.take(), true);
  s.close();
});

test("a STRATZ timeout is a 504 from the relay, and logs carry no token, secret or body", async () => {
  const s = await serve(async () => { const e = new Error("t"); e.name = "TimeoutError"; throw e; });
  const r = await s.post(good);
  assert.equal(r.status, 504);
  assert.equal(r.headers.get("x-relay"), "1");
  const log = s.lines.join("\n");
  assert.ok(!log.includes("tok") && !log.includes(SECRET) && !log.includes("307424266"), log);
  s.close();
});

test("x-relay-unsent marks only the relay's own refusals, not a forwarded STRATZ answer", async () => {
  const s = await serve(async () => new Response("slow down", { status: 429 }), { cap: new DailyCap(1, join(dir, "unsent.json")) });
  assert.equal((await s.post(good, "nope")).headers.get("x-relay-unsent"), "1");
  const forwarded = await s.post(good);
  assert.equal(forwarded.status, 429);
  assert.equal(forwarded.headers.get("x-relay-unsent"), null);
  const capped = await s.post(good);
  assert.equal(capped.status, 429);
  assert.equal(capped.headers.get("x-relay-unsent"), "1");
  s.close();
});

test("config: relay.env values, quotes dropped, and a short secret refused", () => {
  assert.deepEqual(parseEnv('# c\nSTRATZ_TOKEN="abc"\nRELAY_SECRET=x\n'), { STRATZ_TOKEN: "abc", RELAY_SECRET: "x" });
  const file = join(dir, "relay.env");
  writeFileSync(file, `STRATZ_TOKEN=abc\nRELAY_SECRET=${SECRET}\nDAILY_CAP=50\n`);
  const c = loadConfig({}, file);
  assert.equal(c.cap, 50);
  assert.equal(c.host, "127.0.0.1");
  writeFileSync(file, "STRATZ_TOKEN=abc\nRELAY_SECRET=short\n");
  assert.throws(() => loadConfig({}, file), /RELAY_SECRET/);
  assert.equal(secretOk(undefined, SECRET), false);
  assert.equal(secretOk(SECRET, SECRET), true);
});
