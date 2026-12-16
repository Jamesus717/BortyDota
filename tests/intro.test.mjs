// First-visit intro and site tour (D2, docs/design/intro-concepts.md).
// - site/static/intro-boot.js (inlined in the home <head>): run in a vm with a fake window, so the once-only rule, the
//   skips, reduced motion, the 2.5 s cap, the end reasons and the replay are tested without a browser.
// - site/static/intro.js: the pure helpers (step order, where the prompt goes, focus trap, frames, what follows).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const require = createRequire(import.meta.url);
const { stepAfter, pickTarget, placePrompt, trapNext, frameTime, afterIntro } = require("../site/static/intro.js");
const BOOT = readFileSync(new URL("../site/static/intro-boot.js", import.meta.url), "utf8");
const CSS = readFileSync(new URL("../site/static/intro.css", import.meta.url), "utf8");

/** Runs the boot once against a fake page. Returns what it did and handles to drive it. */
function boot({ search = "", hash = "", seen = null, cookie = "", reduce = false, blocked = false } = {}) {
  const cls = new Set(["js"]);
  const attrs = {};
  const html = {
    classList: { add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c) },
    setAttribute: (k, v) => { attrs[k] = String(v); },
    removeAttribute: (k) => { delete attrs[k]; },
    offsetWidth: 0,
  };
  const store = new Map(seen ? [["dotawpa.intro", seen]] : []);
  const guard = () => { if (blocked) throw new Error("SecurityError"); };
  const listeners = new Map();
  const events = [];
  const timers = [];
  const win = {
    location: { search, hash },
    localStorage: { getItem: (k) => (guard(), store.has(k) ? store.get(k) : null), setItem: (k, v) => (guard(), store.set(k, v)) },
    document: { cookie },
    matchMedia: (q) => ({ matches: reduce && q.includes("reduce") }),
    addEventListener: (t, f, o) => listeners.set(t, { f, o }),
    removeEventListener: (t, f) => { if (listeners.get(t)?.f === f) listeners.delete(t); },
    setTimeout: (f, ms) => timers.push({ f, ms, live: true }),
    clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].live = false; },
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init.detail; } },
    dispatchEvent: (ev) => events.push(ev),
  };
  vm.runInNewContext(BOOT, { document: { documentElement: html }, window: win });
  return {
    cls, attrs, store, listeners, events, timers, win,
    fire: (type, ev) => listeners.get(type)?.f(ev),
    runTimers: () => timers.filter((t) => t.live).forEach((t) => t.f()),
  };
}
const skipButton = { closest: (s) => (s === "[data-intro-skip]" ? {} : null) };
const pageText = { closest: () => null };

test("boot: a first visit plays the intro once, for 2.5 s at most, and marks it seen", () => {
  const b = boot();
  assert.ok(b.cls.has("intro-on"));
  assert.equal(b.attrs["data-intro"], "first");
  assert.equal(b.store.get("dotawpa.intro"), "seen");
  assert.deepEqual([...b.listeners.keys()].sort(), ["click", "keydown", "touchmove", "wheel"]);
  for (const { o } of b.listeners.values()) assert.ok(o.capture === true && o.passive === true, "passive: never blocks a scroll");
  assert.equal(b.timers.length, 1);
  assert.ok(b.timers[0].ms <= 2500, "the intro never holds anyone longer than 2.5 s");
});

test("boot: no intro on the second visit, with an #anchor, a ?tour= link, signed in, or storage blocked", () => {
  for (const opts of [{ seen: "seen" }, { hash: "#main" }, { search: "?tour=2" }, { cookie: "a=b; wpa_hint=1" }, { blocked: true }]) {
    const b = boot(opts);
    assert.ok(!b.cls.has("intro-on") && !b.cls.has("intro-calm"), JSON.stringify(opts));
    assert.equal(b.listeners.size, 0);
    assert.equal(b.timers.length, 0);
  }
  assert.equal(boot({ cookie: "wpa_hint=1" }).store.get("dotawpa.intro"), "seen", "signed in: never shown later either");
  assert.equal(boot({ hash: "#main" }).store.get("dotawpa.intro"), undefined, "a deep link doesn't use up the intro");
  assert.ok(boot({ cookie: "xwpa_hint=1" }).cls.has("intro-on"), "only the real cookie name counts");
});

test("boot: reduced motion gets the still welcome (intro-calm), no animation, no timer, no listeners", () => {
  const b = boot({ reduce: true });
  assert.ok(b.cls.has("intro-calm") && !b.cls.has("intro-on"));
  assert.equal(b.listeners.size, 0);
  assert.equal(b.timers.length, 0);
  assert.equal(b.store.get("dotawpa.intro"), "seen");
});

test("boot: ?intro=1 and ?guide=1 play it again; ?intro=frame-N freezes it for screenshots", () => {
  const again = boot({ search: "?intro=1", seen: "seen" });
  assert.ok(again.cls.has("intro-on"));
  assert.equal(again.attrs["data-intro"], "first");
  const guide = boot({ search: "?guide=1", seen: "seen" });
  assert.equal(guide.attrs["data-intro"], "guide");
  const frame = boot({ search: "?intro=frame-3", reduce: true });
  assert.ok(frame.cls.has("intro-on"), "frames show even under reduced motion (they are still images)");
  assert.equal(frame.attrs["data-intro-frame"], "3");
  assert.equal(frame.timers.length, 0);
  assert.equal(frame.listeners.size, 0);
});

test("boot: it ends by itself, by Skip, by Esc or by any input, once, and says why", () => {
  const cases = [
    ["done", (b) => b.runTimers()],
    ["skip", (b) => b.fire("click", { target: skipButton })],
    ["esc", (b) => b.fire("keydown", { target: pageText, key: "Escape" })],
    ["input", (b) => b.fire("keydown", { target: pageText, key: "Tab" })],
    ["input", (b) => b.fire("click", { target: pageText })],
    ["input", (b) => b.fire("wheel", { target: pageText })],
    ["input", (b) => b.fire("touchmove", { target: pageText })],
  ];
  for (const [why, act] of cases) {
    const b = boot();
    act(b);
    assert.ok(!b.cls.has("intro-on"), why);
    assert.equal(b.attrs["data-intro-end"], why);
    assert.equal(b.listeners.size, 0, "listeners removed");
    assert.ok(b.timers.every((t) => !t.live) || why === "done", "the timer is cleared");
    assert.deepEqual(b.events.map((e) => [e.type, e.detail]), [["dotawpa:intro-end", why]]);
    b.win.dotawpaIntroEnd("input");
    assert.equal(b.events.length, 1, "ending twice fires once");
  }
});

test("boot: the Site tour button replays it in guide mode; reduced motion skips straight on", () => {
  const b = boot({ seen: "seen" });
  assert.equal(b.win.dotawpaIntro("guide"), "play");
  assert.ok(b.cls.has("intro-on"));
  assert.equal(b.attrs["data-intro"], "guide");
  b.runTimers();
  assert.equal(b.attrs["data-intro-end"], "done");
  assert.equal(b.win.dotawpaIntro("guide"), "play", "it can be replayed again");
  assert.equal(b.attrs["data-intro-end"], undefined, "a replay clears the last end");
  assert.equal(boot({ seen: "seen", reduce: true }).win.dotawpaIntro("guide"), "calm");
});

test("css: the intro layer lives under 2.5 s and lets clicks through; Skip is the one thing it catches", () => {
  const life = /animation:\s*in-life\s+([\d.]+)s/.exec(CSS);
  assert.ok(life && Number(life[1]) <= 2.5, "in-life <= 2.5 s");
  assert.match(CSS, /html\.intro-on \.intro\s*\{[^}]*pointer-events:\s*none/);
  assert.match(CSS, /\.in-skip\s*\{[^}]*pointer-events:\s*auto/);
  assert.doesNotMatch(CSS, /<audio|\.mp3|\.ogg/);
});

test("stepAfter: Back stops at the first step, Next past the last ends the tour", () => {
  assert.equal(stepAfter(0, -1, 6), 0);
  assert.equal(stepAfter(0, 1, 6), 1);
  assert.equal(stepAfter(4, 1, 6), 5);
  assert.equal(stepAfter(5, 1, 6), -1);
  assert.equal(stepAfter(3, -1, 6), 2);
});

test("pickTarget: the first selector on screen wins, with its phone wording", () => {
  const onScreen = new Set([".grid"]);
  const find = (s) => (onScreen.has(s) ? { sel: s } : null);
  assert.deepEqual(pickTarget([[".box", ""], [".grid", "Tap a hero"]], find), { el: { sel: ".grid" }, alt: "Tap a hero" });
  assert.deepEqual(pickTarget([[".grid", ""]], find), { el: { sel: ".grid" }, alt: "" });
  assert.equal(pickTarget([[".box", ""]], find), null);
  assert.equal(pickTarget(undefined, find), null);
});

test("placePrompt: phones dock; else below, above, beside, and dock when nothing fits", () => {
  const box = { w: 380, h: 200 };
  assert.deepEqual(placePrompt({ top: 100, left: 20, bottom: 160, right: 300 }, box, 375, 812), { dock: true });
  assert.deepEqual(placePrompt({ top: 100, left: 300, bottom: 160, right: 700 }, box, 1440, 900),
    { dock: false, top: 174, left: 300 });
  assert.deepEqual(placePrompt({ top: 600, left: 300, bottom: 860, right: 700 }, box, 1440, 900),
    { dock: false, top: 386, left: 300 });
  const tall = placePrompt({ top: 50, left: 300, bottom: 850, right: 700 }, box, 1440, 900);
  assert.equal(tall.left, 714);
  const huge = placePrompt({ top: 20, left: 20, bottom: 880, right: 1420 }, box, 1440, 900);
  assert.deepEqual(huge, { dock: true });
  const edge = placePrompt({ top: 100, left: 1300, bottom: 160, right: 1430 }, box, 1440, 900);
  assert.equal(edge.left, 1440 - 380 - 12, "never off the right edge");
});

test("trapNext: Tab wraps inside the prompt in both directions", () => {
  const [skip, back, next] = ["skip", "back", "next"];
  const list = [skip, back, next];
  assert.equal(trapNext(list, next, false), skip);
  assert.equal(trapNext(list, skip, true), next);
  assert.equal(trapNext(list, back, false), null, "the browser moves to the next one itself");
  assert.equal(trapNext(list, "box", false), skip, "from the prompt itself: the first button");
  assert.equal(trapNext(list, "box", true), next);
  assert.equal(trapNext([], "box", false), null);
});

test("frameTime: frames follow the storyboard and clamp", () => {
  assert.equal(frameTime(0), 0);
  assert.ok(frameTime(1) < frameTime(2) && frameTime(2) < frameTime(6));
  assert.equal(frameTime(9), frameTime(6));
  assert.equal(frameTime(-1), 0);
  assert.ok(frameTime(6) < 2500);
});

test("afterIntro: the offer only when the intro ran out or Skip was pressed; guide mode goes on to the tour", () => {
  assert.equal(afterIntro("first", "done"), "offer");
  assert.equal(afterIntro("first", "skip"), "offer");
  assert.equal(afterIntro("first", "input"), "none");
  assert.equal(afterIntro("first", "esc"), "none");
  assert.equal(afterIntro("guide", "done"), "tour");
  assert.equal(afterIntro("guide", "skip"), "tour");
  assert.equal(afterIntro("guide", "input"), "tour");
  assert.equal(afterIntro("guide", "esc"), "none");
});
