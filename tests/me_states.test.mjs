// Run: node --test tests/me_states.test.mjs   (no install needed, Node 18+)
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../site/static/me.js", import.meta.url), "utf8");
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); };

/* Just enough DOM: one stand-in element per selector, and a record of where focus went. */
function page({ api, search = "", store = {}, local = {}, blocked = false, late = [], window = {} }) {
  const els = new Map(), state = { active: null, calls: [], limits: [] };
  const make = name => ({
    name, hidden: false, textContent: "", dataset: {}, attrs: {}, listeners: {}, kids: [], added: [], parent: null,
    addEventListener(t, f) { this.listeners[t] = f; },
    click() { return this.listeners.click?.(); },
    focus() { state.active = this; },
    setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; },
    put(k) { this.added.push(k); k.parent = this; }, after(k) { this.put(k); }, append(...k) { k.forEach(x => this.put(x)); },
    remove() { if (this.parent) this.parent.added = this.parent.added.filter(k => k !== this); this.parent = null; },
    replaceChildren() {}, querySelectorAll: () => [], classList: { toggle() {} },
  });
  const get = s => els.get(s) || els.set(s, make(s)).get(s);
  for (const s of ["[data-me-error]", "[data-me-ended]", "[data-me-sub]", "[data-me-friends-empty]"]) get(s).hidden = true;
  const panels = ["loading", "out", "in"].map(n => { const p = get(n); p.dataset.meState = n; return p; });
  const storage = data => {
    const check = () => { if (blocked) throw new Error("storage off"); };
    return { getItem: k => (check(), data[k] ?? null), setItem: (k, v) => { check(); data[k] = String(v); }, removeItem: k => { check(); delete data[k]; } };
  };
  vm.runInNewContext(source, {
    document: { get activeElement() { return state.active; }, querySelector: get, querySelectorAll: s => (s === "[data-me-state]" ? panels : s === "script[data-me-late]" ? late.map(src => ({ getAttribute: () => src })) : []), createElement: () => make("new"), head: get("head") },
    location: { search, pathname: "/me/" }, history: { replaceState() {} }, window,
    sessionStorage: storage(store), localStorage: storage(local),
    URL, URLSearchParams, Date, Number, JSON, encodeURIComponent, setTimeout: () => 0,
    AbortSignal: { timeout: ms => { state.limits.push(ms); return {}; } },
    fetch: (url) => {
      state.calls.push(url);
      const a = api(url.split("?")[0]);
      if (a === "offline") return Promise.reject(new Error("offline"));
      if (a instanceof Promise) return a;
      const [status, body] = a;
      return Promise.resolve({ ok: status < 400, status, json: async () => body });
    },
  });
  const retry = s => get(s).added.find(k => k.textContent === "Try again");
  return { get, state, store, local, retry };
}

const user = { steam_id: "1", display_name: "A", avatar_url: "https://x/a.png", plan: "free" };
const me = (extra = {}, plan = "free") => [200, { signedIn: true, user: { ...user, plan }, member: false, ...extra }];
const friends = [200, { friends: [] }];

for (const [name, broken] of [["500", [500, { error: "x" }]], ["no network", "offline"], ["a timed-out call", "offline"]]) {
  test(`/api/me ${name}: message and Try again, which reruns the check and keeps focus`, async () => {
    let answer = broken;
    const p = page({ api: u => (u === "/api/me" ? answer : friends) });
    await settle();
    assert.match(p.get("[data-me-error]").textContent, /Sign-in isn't working/);
    const button = p.retry("[data-me-error]");
    assert.ok(button);
    assert.equal(p.get(".me-signin").hidden, true);
    assert.equal(p.state.limits[0], 10000);
    button.focus();
    await button.click();   // still broken: same button, still focused
    assert.equal(p.retry("[data-me-error]"), button);
    assert.equal(p.state.active, button);
    answer = me();
    await button.click();
    await settle();
    assert.equal(p.retry("[data-me-error]"), undefined);
    assert.equal(p.get("in").hidden, false);
    assert.equal(p.get("[data-me-error]").hidden, true);
    assert.equal(p.state.active, p.get("[data-me-name]"));
  });
}

test("a second press while the check is running starts nothing; a signed-out answer focuses sign-in", async () => {
  let answer = "offline", done;
  const p = page({ api: () => answer });
  await settle();
  answer = new Promise(r => { done = r; });
  const button = p.retry("[data-me-error]");
  button.focus();
  const first = button.click();
  button.click();
  assert.equal(p.state.calls.length, 2);
  done({ ok: true, json: async () => ({ signedIn: false }) });
  await first;
  assert.equal(p.get("out").hidden, false);
  assert.equal(p.get(".me-signin").hidden, false);
  assert.equal(p.state.active, p.get(".me-steam"));
});

test("friends that don't load get their own Try again", async () => {
  let answer = "offline";
  const p = page({ api: u => (u === "/api/me" ? me() : answer) });
  await settle();
  const button = p.retry("[data-me-friends-empty]");
  assert.ok(button);
  answer = friends;
  await button.click();
  assert.equal(p.retry("[data-me-friends-empty]"), undefined);
});

test("membership that doesn't load gets Try again", async () => {
  let answer = "offline";
  const p = page({ api: u => (u === "/api/me" ? me({ member: true }, "premium") : u === "/api/friends" ? friends : answer) });
  await settle();
  const button = p.retry("[data-me-sub]");
  assert.ok(button);
  answer = [200, { member: true, cancelling: false, renews: null }];
  await button.click();
  assert.equal(p.retry("[data-me-sub]"), undefined);
  assert.match(p.get("[data-me-sub-text]").textContent, /Membership active/);
});

const endedShown = async opts => {
  const p = page(opts);
  await settle();
  return !p.get("[data-me-ended]").hidden;
};
const apiOf = answer => u => (u === "/api/me" ? answer : u === "/api/checkout" ? [200, { status: "complete" }] : friends);

test("an ended member is told so", async () => {
  assert.equal(await endedShown({ api: apiOf(me({ ended: true })) }), true);
});

test("never paid, or an active or cancelled-but-paid founder: nothing about ending", async () => {
  assert.equal(await endedShown({ api: apiOf(me({ ended: false })) }), false);
  assert.equal(await endedShown({ api: apiOf(me({ ended: false }, "premium")) }), false);
});

test("just paid and waiting for confirmation, also after a refresh: nothing about ending", async () => {
  const store = {};
  for (const search of ["?founder=1&session_id=cs_x", ""]) {
    const p = page({ api: apiOf(me({ ended: true })), search, store });
    await settle();
    assert.equal(p.get("[data-me-ended]").hidden, true);
  }
});

const paid = (minutesAgo, id = "1") => ({ "dotawpa-paid": JSON.stringify({ t: Date.now() - minutesAgo * 60000, id }) });
const visit = async (opts = {}) => {
  const p = page({ api: apiOf(me({ ended: true })), ...opts });
  await settle();
  return { ...p, ended: !p.get("[data-me-ended]").hidden, note: p.get("[data-me-error]").textContent };
};

test("a new tab within the hour of paying: the waiting text, not the ended line", async () => {
  const local = {};
  await visit({ search: "?founder=1&session_id=cs_x", local });
  const tab = await visit({ local });
  assert.equal(tab.ended, false);
  assert.match(tab.note, /Payment received, but founder status/);
  assert.equal((await visit({ local: paid(59) })).ended, false);
});

test("after the hour, or with a bad or future stamp: the ended line as usual", async () => {
  const bad = ["junk", "null", "123", "{}", JSON.stringify({ t: "soon", id: "1" })].map(v => ({ "dotawpa-paid": v }));
  for (const local of [paid(61), paid(-5), ...bad]) {
    const tab = await visit({ local });
    assert.equal(tab.ended, true, local["dotawpa-paid"]);
    assert.equal(tab.note, "");
  }
});

test("storage blocked: the page still works", async () => {
  for (const search of ["", "?founder=1&session_id=cs_x"]) {
    const tab = await visit({ search, blocked: true });
    assert.equal(tab.get("in").hidden, false);
    assert.equal(tab.ended, search === "");
  }
});

test("another account on the same browser is not told a payment was received", async () => {
  const tab = await visit({ local: paid(5, "2") });
  assert.equal(tab.ended, true);
  assert.equal(tab.note, "");
});

test("premium clears the stamp, and so does a failed payment", async () => {
  const local = paid(5);
  await visit({ api: apiOf(me({}, "premium")), local });
  assert.deepEqual(local, {});
  const failed = paid(5);
  await visit({ api: u => (u === "/api/me" ? me({ ended: true }) : u === "/api/checkout" ? [200, { status: "open" }] : friends), search: "?founder=1&session_id=cs_x", local: failed });
  assert.deepEqual(failed, {});
});

test("the ended line sits above the games report, not at the bottom", () => {
  const build = readFileSync(new URL("../site/build_site.py", import.meta.url), "utf8");
  const members = readFileSync(new URL("../site/sitekit/members.py", import.meta.url), "utf8");
  assert.match(members, /def ended_note\(\)[\s\S]*?data-me-ended/);
  assert.ok(build.indexOf("{ended_note()}") > 0);
  assert.ok(build.indexOf("{ended_note()}") < build.indexOf("{report_block()}"));
});

test("queue card states: no games or under 3 on every hero shows nothing, one hero shows one row", async () => {
  const { createRequire } = await import("node:module");
  const { queueHeroes } = createRequire(import.meta.url)("../site/static/report.js");
  const games = n => Array.from({ length: n }, (_, i) => ({ hero: 8, won: true, start: i }));
  const picks = list => queueHeroes({ items: {} }, {}, list, [], null, false);
  assert.deepEqual(picks([]), []);
  assert.deepEqual(picks(games(2)), []);
  assert.equal(picks(games(3)).length, 1);
});

test("report scripts load only once signed in, in order, and the report is drawn after them", async () => {
  const late = ["/assets/draft.js", "/assets/report.js"], drawn = [];
  const window = { dotawpaReport: u => drawn.push(u.steam_id) };
  const out = page({ api: () => [200, { signedIn: false }], late, window });
  await settle();
  assert.equal(out.get("head").added.length, 0);
  const p = page({ api: u => (u === "/api/me" ? me() : friends), late, window });
  await settle();
  const tags = p.get("head").added;
  assert.deepEqual(tags.map(t => [t.src, t.async]), [["/assets/draft.js", false], ["/assets/report.js", false]]);
  assert.equal(drawn.length, 0);
  assert.equal(p.get("loading").hidden, false);   // the profile waits for them, so nothing jumps
  tags[0].onload();
  tags[1].onerror();   // a script that fails still leaves the rest working
  await settle();
  assert.deepEqual(drawn, ["1"]);
  assert.equal(p.get("loading").hidden, true);
});

test("the sign-in intro shows only once signed out is known", async () => {
  for (const [api, shown] of [[() => [200, { signedIn: false }], true], [() => me(), false], [() => "offline", false]]) {
    const p = page({ api });
    p.get("[data-me-intro]").attrs.style = "visibility:hidden";   // as the page is built
    await settle();
    assert.equal(!("style" in p.get("[data-me-intro]").attrs), shown);
  }
});

test("a failed sign-in check leaves no room held for the intro; a signed-out retry brings it back", async () => {
  let answer = "offline";
  const p = page({ api: () => answer });
  await settle();
  assert.equal(p.get("[data-me-intro]").hidden, true);
  answer = [200, { signedIn: false }];
  await p.retry("[data-me-error]").click();
  await settle();
  assert.equal(p.get("[data-me-intro]").hidden, false);
});
