#!/usr/bin/env node
// SecretStats STRATZ relay: the site's "your games" report goes through here because STRATZ refuses calls
// from Cloudflare Workers (403 "You can only use one Steam Account."). See relay/README.md.
//
// POST /report   header x-relay-secret: <RELAY_SECRET>   body {"id": <account id>, "since": <unix s>, "take": 1..20}
//   → STRATZ's answer to the one fixed report query (report_query.json), same status and body.
// GET  /health   → "ok" (says nothing else; for the tunnel and for checks).
//
// Locked down: the secret is checked in constant time, only that one query is ever sent, inputs are
// checked, a per-day call cap (UTC, kept on disk) and a small in-flight limit, timeouts both ways.
// Logs one line per request (status, ms): never the token, the secret, the account id or any body.
// Node 18+ and no packages. Settings come from relay.env next to this file (or the environment).
import { createServer } from "node:http";
import { readFileSync, writeFileSync, existsSync, renameSync } from "node:fs";
import { timingSafeEqual, createHash } from "node:crypto";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
export const STRATZ_URL = "https://api.stratz.com/graphql";
export const QUERY = JSON.parse(readFileSync(join(HERE, "report_query.json"), "utf8")).lines.join("\n");
const MAX_BODY = 1024;
const UPSTREAM_MS = 12000;   // the site gives up at 15 s, so answer before that

/** KEY=value lines; # comments; surrounding quotes dropped. Values never printed. */
export function parseEnv(text) {
  const out = {};
  for (const line of text.split(/\r?\n/)) {
    const m = /^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/.exec(line);
    if (m && !line.trim().startsWith("#")) out[m[1]] = m[2].replace(/^(['"])(.*)\1$/, "$2");
  }
  return out;
}

export function loadConfig(env = process.env, file = join(HERE, "relay.env")) {
  const f = existsSync(file) ? parseEnv(readFileSync(file, "utf8")) : {};
  const get = (k, d) => (env[k] ?? f[k] ?? d);
  const cfg = {
    token: String(get("STRATZ_TOKEN", "")).trim(),
    secret: String(get("RELAY_SECRET", "")).trim(),
    host: get("HOST", "127.0.0.1"),
    port: Number(get("PORT", 8787)),
    cap: Number(get("DAILY_CAP", 300)),
    stateFile: get("STATE_FILE", join(HERE, "relay-state.json")),
  };
  if (!cfg.token) throw new Error("STRATZ_TOKEN is missing (relay.env)");
  if (cfg.secret.length < 32) throw new Error("RELAY_SECRET is missing or shorter than 32 characters (relay.env)");
  if (!Number.isInteger(cfg.cap) || cfg.cap < 0) throw new Error("DAILY_CAP must be a whole number");
  return cfg;
}

/** The three inputs, checked, or null. */
export function checkInput(body) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  const keys = Object.keys(body).sort().join(",");
  if (keys !== "id,since,take") return null;
  const { id, since, take } = body;
  if (!Number.isInteger(id) || id < 1 || id > 0xffffffff) return null;
  if (!Number.isInteger(since) || since < 0 || since > 4102444800) return null;
  if (!Number.isInteger(take) || take < 1 || take > 20) return null;
  return { id, since, take };
}

const digest = (s) => createHash("sha256").update(s).digest();
/** Constant-time compare (hashing first makes the lengths equal). */
export const secretOk = (given, secret) => typeof given === "string" && timingSafeEqual(digest(given), digest(secret));

/** A per-UTC-day counter saved to disk, so a restart doesn't reset the cap. */
export class DailyCap {
  constructor(limit, file, now = () => Date.now()) {
    this.limit = limit; this.file = file; this.now = now;
    try { this.state = JSON.parse(readFileSync(file, "utf8")); } catch { this.state = { day: "", calls: 0 }; }
  }
  today() { return new Date(this.now()).toISOString().slice(0, 10); }
  take() {
    const day = this.today();
    if (this.state.day !== day) this.state = { day, calls: 0 };
    if (this.state.calls >= this.limit) return false;
    this.state.calls++;
    try { writeFileSync(this.file + ".tmp", JSON.stringify(this.state)); renameSync(this.file + ".tmp", this.file); } catch { /* keep counting in memory */ }
    return true;
  }
}

export function makeHandler(cfg, { fetchFn = fetch, cap = new DailyCap(cfg.cap, cfg.stateFile), log = console.log } = {}) {
  let inFlight = 0;
  const send = (res, status, body, type = "application/json") => {
    res.writeHead(status, { "content-type": type, "cache-control": "no-store", "x-relay": "1" });
    res.end(body);
  };
  return (req, res) => {
    const t0 = Date.now();
    const done = (status, body, type) => { send(res, status, body, type); log(`${new Date().toISOString()} ${req.method} ${status} ${Date.now() - t0}ms`); };
    // Refused here, STRATZ never called: the header tells the site to give its counted call back.
    const refuse = (status, body) => { res.setHeader("x-relay-unsent", "1"); done(status, body); };
    const path = (req.url || "").split("?")[0];
    if (req.method === "GET" && path === "/health") return done(200, "ok", "text/plain");
    if (path !== "/report") return done(404, '{"error":"not found"}');
    if (req.method !== "POST") return done(405, '{"error":"POST only"}');
    if (!secretOk(req.headers["x-relay-secret"], cfg.secret)) return refuse(401, '{"error":"bad secret"}');

    let size = 0; const chunks = [];
    req.on("data", (c) => {
      size += c.length;
      if (size <= MAX_BODY) return chunks.push(c);
      if (!res.headersSent) { done(413, '{"error":"too big"}'); req.destroy(); }
    });
    req.on("error", () => {});
    req.on("end", async () => {
      if (size > MAX_BODY) return;
      let input;
      try { input = checkInput(JSON.parse(Buffer.concat(chunks).toString("utf8"))); } catch { input = null; }
      if (!input) return done(400, '{"error":"bad input"}');
      if (inFlight >= 2) return refuse(429, '{"error":"busy"}');
      if (!cap.take()) return refuse(429, '{"error":"daily cap"}');
      inFlight++;
      try {
        const r = await fetchFn(STRATZ_URL, {
          method: "POST",
          headers: { authorization: `Bearer ${cfg.token}`, "user-agent": "STRATZ_API", "content-type": "application/json" },
          body: JSON.stringify({ query: QUERY, variables: input }),
          signal: AbortSignal.timeout(UPSTREAM_MS),
        });
        const text = await r.text();
        done(r.status, text, r.headers.get("content-type") || "text/plain");
      } catch (e) {
        done(e?.name === "TimeoutError" ? 504 : 502, '{"error":"stratz unreachable"}');
      } finally {
        inFlight--;
      }
    });
  };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const cfg = loadConfig();
  const server = createServer(makeHandler(cfg));
  server.requestTimeout = 20000;
  server.headersTimeout = 10000;
  server.listen(cfg.port, cfg.host, () => console.log(`relay listening on ${cfg.host}:${cfg.port}, daily cap ${cfg.cap}`));
}
