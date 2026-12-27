// Timing goals (site/static/goals.js). Run with: node --test tests/goals.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

// Just enough DOM for the panel: elements, their text and a few lookups.
class El {
  constructor(tag) { Object.assign(this, { tag, kids: [], attrs: {}, on: {} }); }
  append(...k) { this.kids.push(...k); }
  replaceChildren(...k) { this.kids = k.filter(x => x != null); }
  setAttribute(k, v) { this.attrs[k] = v; }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(k, f) { this.on[k] = f; }
  get all() { return [this, ...this.kids.flatMap(k => (k instanceof El ? k.all : []))]; }
  get text() { return this.kids.map(k => (k instanceof El ? k.text : String(k))).join(""); }
  querySelector(s) { return this.all.find(x => x !== this && x.className?.split(" ").includes(s.slice(1))) ?? null; }
  contains() { return false; }
  get classList() { return { remove: c => { this.className = this.className.split(" ").filter(x => x !== c).join(" "); } }; }
  remove() { this.kids = []; this.className = ""; }
}
const require = createRequire(import.meta.url);
require("../site/static/report.js");   // before the fake window, so it loads as maths only
const heard = {};   // window listeners goals.js adds
globalThis.window = { addEventListener: (k, f) => { heard[k] = f; } };
globalThis.document = { createElement: tag => new El(tag), getElementById: () => null, querySelector: () => null, activeElement: null };

const { loadGoals, saveGoals, tally, goalWeeks, streak, heroItems, freeGoal, suggestions, judge, targetFact } = require("../site/static/goals.js");

const DAY = 86400, AT = 1_800_000_000;
const goal = { hero: 8, key: "bfury", minute: 16 };
const game = (daysAgo, minute, hero = 8) => ({ hero, position: 1, start: AT - daysAgo * DAY,
  buys: minute == null ? [] : [{ key: "bfury", minute }] });

test("hit, late and not bought are counted apart; another hero doesn't count", () => {
  assert.deepEqual(tally(goal, [game(1, 16.4), game(1, 16.6), game(1, null), game(1, 10, 14)]),
    { games: 3, hit: 1, late: 1, notBought: 1, verdict: "missed" });
  assert.equal(tally(goal, [game(1, 15), game(1, 14), game(1, null)]).verdict, "hit");
  assert.equal(tally(goal, [game(1, 15), game(1, 14), game(1, null), game(1, 30)]).verdict, "missed");   // half isn't enough
});

test("under 3 games: counts, no verdict", () => {
  assert.deepEqual(tally(goal, [game(1, 15), game(1, 14)]), { games: 2, hit: 2, late: 0, notBought: 0, verdict: null });
});

test("week edges: a game exactly 7 days old is in the week before only", () => {
  const weeks = goalWeeks(goal, [game(7, 15), game(6.99, 15), game(15, 15)], AT);
  assert.deepEqual(weeks.map(w => w.games), [1, 1, 1]);
});

test("streak: hit weeks in a row, passing over weeks without a verdict", () => {
  const w = verdict => ({ verdict });
  assert.equal(streak([w(null), w("hit"), w(null), w("hit"), w("missed"), w("hit")]), 2);
  assert.equal(streak([w("missed"), w("hit")]), 0);
  assert.equal(streak([]), 0);
});

test("items and typical minutes come from the most played position first", () => {
  const R = { pos_minutes: { "8:1:bfury": [15.7, 900], "8:2:bfury": [19, 200], "8:2:manta": [21.2, 200], "14:4:hook": [9, 100] } };
  assert.deepEqual(heroItems(R, [game(1, 1)], 8), { bfury: 16, manta: 21 });
});

test("free: one game judged late, made or not bought", () => {
  const R = { pos_minutes: { "8:1:bfury": [15.7, 900], "8:1:manta": [21, 900] } };
  const played = buys => ({ hero: 8, position: 1, buys: buys.map(([key, minute]) => ({ key, minute })) });
  const line = (target, ...buys) => judge("X", freeGoal(R, target, played(buys)));
  const target = { hero: 8, pos: 1, key: "bfury", usual: 15.7, late: true };
  assert.equal(line(target, ["bfury", 18 + 20 / 60]), "X at 18 min. Goal 16 min: 2 min late.");
  assert.equal(line(target, ["manta", 20]), "X: not bought in this game. Goal 16 min.");
  // no target and no habit: nothing; a target on another hero or one that is on time is no suggestion either
  assert.equal(freeGoal(R, undefined, played([["bfury", 10], ["manta", 20]])), null);
  assert.equal(freeGoal(R, { ...target, hero: 14 }, played([["bfury", 15]])), null);
  assert.equal(freeGoal(R, { ...target, late: false }, played([["bfury", 15]])), null);
});

const memory = text => { let v = text; return { getItem: () => v, setItem: (_, x) => { v = x; } }; };
const blocked = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };

test("broken or blocked storage reads as no goals and never throws", () => {
  for (const s of [null, blocked, memory("{nope"), memory('{"a":1}'), memory(null)]) assert.deepEqual(loadGoals(s), []);
  assert.deepEqual(loadGoals(memory(JSON.stringify([null, { hero: "8" }, goal, goal, goal, goal]))), [goal, goal, goal]);
  assert.equal(saveGoals(blocked, [goal]), false);
  const s = memory(null);
  assert.equal(saveGoals(s, [goal]), true);
  assert.deepEqual(loadGoals(s), [goal]);
});

test("one rule for both plans: just under, on and just over the goal", () => {
  const R = { pos_minutes: { "8:1:bfury": [16, 900] } };
  for (const [minute, hit, text] of [[15.4, true, "made it with 1 min to spare"], [15.9, true, "right on time"],
    [16, true, "right on time"], [16 + 20 / 60, true, "right on time"], [16.5, false, "1 min late"], [17, false, "1 min late"]]) {
    const g = game(1, minute);
    assert.equal(tally(goal, [g]).hit, hit ? 1 : 0, `founder ${minute}`);
    const line = judge("X", freeGoal(R, { hero: 8, pos: 1, key: "bfury", usual: 16, late: true }, g));
    assert.ok(line.includes(text), `free ${minute}: ${line}`);
    assert.equal(/late/.test(line), !hit);
  }
});

async function draw(plan, storage) {
  const box = new El("div");
  window.localStorage = storage;
  const D = { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"] } };
  const R = { pos_minutes: { "8:1:bfury": [15.7, 900] } };
  const results = [{ game: game(1), buys: [{ key: "bfury", minute: 15 }] }];
  await window.dotawpaGoals({ results, D, R, root: { querySelector: () => box }, compareGame: null, kept: null,
    data: { plan, week: { at: AT }, target: { hero: 8, pos: 1, key: "bfury", usual: 15.7, late: true } } });
  return box;
}

test("free: the one game judged, one locked line, no weekly verdict, no form", async () => {
  const box = await draw("free", memory(JSON.stringify([{ ...goal, minute: 5 }])));
  assert.match(box.text, /Battle Fury on Juggernaut by 16 min/);
  assert.match(box.text, /Battle Fury at 15 min\. Goal 16 min: made it with 1 min to spare\./);
  assert.doesNotMatch(box.text, /This week|verdict|Under 3/);
  assert.match(box.text, /Founders pick up to 3 goals/);
  assert.doesNotMatch(box.text, /£|by 5 min/);
  assert.equal(box.all.find(x => x.tag === "a").href, "/premium/");
  assert.equal(box.all.filter(x => x.tag === "form").length, 0);
});

test("founder: saved goals with a streak and a labelled form; blocked storage still draws", async () => {
  const box = await draw("premium", memory(JSON.stringify([goal])));
  assert.match(box.text, /Battle Fury on Juggernaut by 16 min/);
  assert.match(box.text, /Streak: 0 weeks/);
  assert.match(box.text, /saved on this device/);
  assert.equal(box.all.filter(x => x.tag === "label").length, 3);
  const off = await draw("premium", blocked);
  assert.match(off.text, /couldn't be saved on this device/);
  const item = off.all.find(x => x.id === "goal-item");   // on time in the one game: nothing suggested, so picked by hand
  item.value = "bfury";
  item.on.change();
  off.all.find(x => x.tag === "form").on.submit({ preventDefault() {} });
  assert.match(off.text, /Battle Fury on Juggernaut by 16 min/);
});

test("free: the timing target about the goal's item is said by the goal, so it shows once; another item's isn't", () => {
  const target = { hero: 8, pos: 1, key: "bfury", usual: 15, you: 19, games: 7, late: true };
  assert.equal(targetFact(target, { hero: 8, key: "bfury" }),
    "Over your 7 games at pos 1: others usually buy it at 15 min, your middle minute is 19 (late).");
  assert.equal(targetFact(target, { hero: 8, key: "manta" }), null);
  assert.equal(targetFact(target, { hero: 14, key: "bfury" }), null);
  assert.equal(targetFact(undefined, { hero: 8, key: "bfury" }), null);
  assert.equal(targetFact(target, null), null);
});

test("free: hiding the timing target panel keeps its three definitions on the page, once", () => {
  require("../site/static/heropool.js");
  const boxes = { "[data-pool]": new El("div"), "[data-goals]": new El("div") };
  const D = { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"] } };
  const R = { pos_minutes: { "8:1:bfury": [15.7, 900] } };
  const args = { results: [{ game: game(1), buys: [{ key: "bfury", minute: 15 }] }], D, R, compareGame: null, kept: null,
    root: { querySelector: s => boxes[s] },
    data: { plan: "free", week: { at: AT }, target: { hero: 8, pos: 1, key: "bfury", usual: 15, you: 19, games: 7, late: true } } };
  window.dotawpaPool(args);
  window.dotawpaGoals(args);
  const shown = Object.values(boxes).filter(b => !b.hidden).map(b => b.text).join("");
  for (const words of ["not a proven best time", "Late: your middle minute is 3+ min after it", "Items need 3+ of your games"]) {
    assert.equal(shown.split(words).length - 1, 1, words);
  }
});

test("free: the item behind.js favours another one over keeps its minutes, with no goal and no Late", () => {
  require("../site/static/heropool.js");
  const boxes = { "[data-pool]": new El("div"), "[data-goals]": new El("div") };
  const D = { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"] } };
  const R = { pos_minutes: { "8:1:bfury": [15, 900] } };
  const args = { results: [{ game: game(1), buys: [{ key: "bfury", minute: 19 }] }], D, R, compareGame: null, kept: null,
    root: { querySelector: s => boxes[s] },
    data: { plan: "free", week: { at: AT }, target: { hero: 8, pos: 1, key: "bfury", usual: 15, you: 19, games: 7, late: true } } };
  window.dotawpaPool(args);
  window.dotawpaGoals(args);
  assert.match(boxes["[data-goals]"].text, /by 15 min.*4 min late.*\(late\)/);
  window.dotawpaGoalsSaid("bfury");
  const shown = Object.values(boxes).filter(b => !b.hidden).map(b => b.text).join("");
  assert.match(shown, /Battle Fury on Juggernaut/);
  assert.match(shown, /at 19 min.*usually buy it at 15 min, your middle minute is 19\./);
  assert.doesNotMatch(shown, /by 15 min|min late|\(late\)|Goal/);
  assert.equal(shown.split("not a proven best time").length - 1, 1);
  assert.doesNotMatch(shown, /Late:/);
  assert.match(shown, /Items need 3\+ of your games/);
  window.dotawpaGoalsSaid("manta");   // a line about another item: the goal as before
  assert.match(boxes["[data-goals]"].text, /by 15 min.*4 min late/);
});

test("free: the target panel left beside a goal about another item loses its Late mark too", () => {
  require("../site/static/heropool.js");
  const boxes = { "[data-pool]": new El("div"), "[data-goals]": new El("div") };
  const D = { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"], manta: ["Manta Style"] } };
  const R = { pos_minutes: { "8:1:bfury": [15, 900], "8:1:manta": [21, 900] } };
  const args = { results: [{ game: game(1), buys: [{ key: "manta", minute: 30 }] }], D, R, compareGame: null, kept: null,
    root: { querySelector: s => boxes[s] },
    data: { plan: "free", week: { at: AT }, habit: { key: "manta", late: 4, of: 5 },
      target: { hero: 8, pos: 1, key: "bfury", usual: 15, you: 19, games: 7, late: true } } };
  window.dotawpaPool(args);
  window.dotawpaGoals(args);
  assert.match(boxes["[data-pool]"].text, /Late$|Late[A-Z]/);
  window.dotawpaGoalsSaid("bfury");
  assert.equal(boxes["[data-pool]"].querySelector(".hpc-mark"), null);
  assert.match(boxes["[data-pool]"].text, /usual 15 min, you 19/);
  assert.doesNotMatch(boxes["[data-pool]"].text, /Late:/);
});

test("free: an on-time target has no Late mark, so no sentence saying what Late means", () => {
  require("../site/static/heropool.js");
  const boxes = { "[data-pool]": new El("div") };
  window.dotawpaPool({ results: [{}], D: { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"] } }, R: {},
    root: { querySelector: s => boxes[s] },
    data: { plan: "free", target: { hero: 8, pos: 1, key: "bfury", usual: 15, you: 16, games: 7, late: false } } });
  assert.match(boxes["[data-pool]"].text, /On time.*not a proven best time\. Items need 3\+/);
  assert.doesNotMatch(boxes["[data-pool]"].text, /Late/);
});

const PICK_R = { pos_minutes: { "8:1:bfury": [15, 900], "8:1:manta": [21, 900], "8:1:abyssal": [30, 900] } };
const pickGame = buys => ({ hero: 8, position: 1, start: AT - DAY, buys: buys.map(([key, minute]) => ({ key, minute })) });
// bfury: late in 4 of 5. manta: the bigger gap. abyssal (first in the list): always on time.
const PICK = [0, 1, 2, 3, 4].map(i => pickGame([["abyssal", 29], ["bfury", i ? 20 : 14], ["manta", 35]]));
const HABIT = { key: "bfury", late: 4, of: 5 };
async function drawPick(goals, habit, after, games = PICK) {
  const box = new El("div");
  window.localStorage = memory(JSON.stringify(goals));
  await window.dotawpaGoals({ results: games.map(g => ({ game: g, buys: g.buys })), R: PICK_R, compareGame: null, kept: null,
    D: { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"], manta: ["Manta Style"], abyssal: ["Abyssal Blade"] } },
    root: { querySelector: () => box }, data: { plan: "premium", week: { at: AT }, habit } });
  after?.();
  const by = id => box.all.find(x => x.id === id);
  const seen = { item: by("goal-item").value, minute: by("goal-minute").value,
    why: box.all.find(x => x.className === "faint goal-why")?.text };
  // The whole panel's text, outside deepEqual's view.
  return Object.defineProperty(seen, "text", { value: box.text });
}

test("the form suggests the habit item and says why", async () => {
  assert.deepEqual(await drawPick([], HABIT), { item: "bfury", minute: "15", why: "You were late on this in 4 of 5 games" });
});

test("habit item has a goal already: the next one; on-time items never", async () => {
  assert.deepEqual(await drawPick([{ hero: 8, key: "bfury", minute: 15 }], HABIT),
    { item: "manta", minute: "21", why: "You were late on this in 5 of 5 games" });
  const none = await drawPick([{ hero: 8, key: "bfury", minute: 15 }, { hero: 8, key: "manta", minute: 21 }], HABIT);
  assert.equal(none.why, undefined);
  assert.deepEqual([none.item, none.minute], ["", ""]);   // nothing left to suggest: empty
});

test("no habit: the biggest gap with 3+ games; under 3 games, nothing", async () => {
  assert.equal((await drawPick([], undefined)).item, "manta");
  assert.deepEqual(suggestions(PICK_R, PICK.slice(0, 2), undefined), []);
});

test("free: the habit item when this game or the target shows it late, with the habit's counts only", () => {
  const late = pickGame([["bfury", 20], ["manta", 35]]);
  const got = freeGoal(PICK_R, undefined, late, HABIT);
  assert.deepEqual([got.key, got.why], ["bfury", "You were late on this in 4 of 5 games"]);
  const onTime = pickGame([["bfury", 14], ["manta", 35]]);
  assert.equal(freeGoal(PICK_R, undefined, onTime, HABIT), null);
  assert.equal(freeGoal(PICK_R, undefined, late), null);
});

// The free target as the server makes it (functions/_lib/habit.ts freeTarget), over n games buying bfury at `minute`.
function freeAfter(n, minute) {
  const g = pickGame([["bfury", minute]]);
  const [t] = timingTargets(PICK_R.pos_minutes, 8, 1, Array(n).fill(g.buys), 3);
  return freeGoal(PICK_R, t && { hero: 8, pos: 1, ...t }, g);
}

test("free, no habit: no suggestion from 1 or 2 games, one from 3", () => {
  assert.equal(freeAfter(1, 20), null);
  assert.equal(freeAfter(2, 20), null);
  assert.deepEqual(freeAfter(3, 20), { hero: 8, key: "bfury", minute: 15, bought: 20 });
});

test("free, no habit: an item on time in all games is never suggested", () => {
  assert.equal(freeAfter(3, 14), null);
});

test("free with a habit not late in this game: no one-game pick, the 3+ games target still counts", () => {
  const g = pickGame([["abyssal", 29], ["bfury", 14], ["manta", 35]]);
  assert.equal(freeGoal(PICK_R, undefined, g, HABIT), null);
  const target = { hero: 8, pos: 1, key: "manta", usual: 21, late: true };
  assert.equal(freeGoal(PICK_R, target, g, HABIT).key, "manta");
  assert.equal(freeGoal(PICK_R, { ...target, late: false }, g, HABIT), null);
});

test("free with nothing to suggest: the card says so, with no goal and no reason line", async () => {
  const box = new El("div");
  await window.dotawpaGoals({ results: [{ game: game(1), buys: [{ key: "bfury", minute: 20 }] }], R: PICK_R, compareGame: null, kept: null,
    D: { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"] } }, root: { querySelector: () => box }, data: { plan: "free", week: { at: AT } } });
  assert.match(box.text, /No timing goal to suggest for the game in your free report\./);
  assert.match(box.text, /Founders pick up to 3 goals/);
  assert.doesNotMatch(box.text, /Battle Fury|A suggested goal|late/);
});

test("founder: the form is folded behind a button, with or without a goal", async () => {
  for (const saved of ["[]", JSON.stringify([goal])]) {
    const box = await draw("premium", memory(saved));
    const add = box.all.find(x => x.id === "goal-add"), form = box.all.find(x => x.tag === "form");
    assert.deepEqual([add.attrs["aria-expanded"], form.hidden], ["false", true]);
  }
});

test("founder: an item the latest game swaps out is not suggested; a goal already set stays", async () => {
  // behind.js favours another item over the habit item: the next suggestion, then none.
  await drawPick([], HABIT);
  const box = await drawPick([], HABIT, box => { window.dotawpaGoalsSaid("bfury"); });
  assert.deepEqual([box.item, box.why], ["manta", "You were late on this in 5 of 5 games"]);
  // A same-job swap on the latest game's buy does the same.
  const swapped = PICK.map((g, i) => (i ? g : { ...g, buys: g.buys.map(b => (b.key === "bfury" ? { ...b, swap: {} } : b)) }));
  assert.equal((await drawPick([], HABIT, null, swapped)).item, "manta");
  const both = swapped.map((g, i) => (i ? g : { ...g, buys: g.buys.map(b => (b.key === "manta" ? { ...b, swap: {} } : b)) }));
  assert.deepEqual(await drawPick([], HABIT, null, both), { item: "", minute: "", why: undefined });
  const kept = await drawPick([{ hero: 8, key: "bfury", minute: 15 }], HABIT, () => window.dotawpaGoalsSaid("bfury"), swapped);
  assert.match(kept.text, /Battle Fury on Juggernaut by 15 min/);
});

test("free: a same-job swap on the latest game drops the goal and Late, keeps the minutes", async () => {
  const game = { ...pickGame([]), buys: [{ key: "bfury", minute: 20, swap: {} }] };
  const box = new El("div");
  await window.dotawpaGoals({ results: [{ game, buys: game.buys }], R: PICK_R, compareGame: null, kept: null,
    D: { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"] } }, root: { querySelector: s => (s === "[data-goals]" ? box : null) },
    data: { plan: "free", target: { hero: 8, pos: 1, key: "bfury", games: 5, usual: 15, you: 20, late: true } } });
  assert.match(box.text, /Your timing target.*Battle Fury at 20 min/);
  assert.doesNotMatch(box.text, /Timing goal|\(late\)|by 15 min/);
});

test("founder: nothing to suggest leaves the item empty and required; picking one fills its usual minute", async () => {
  const onTime = [pickGame([["abyssal", 29], ["bfury", 14]])];
  const box = new El("div");
  window.localStorage = memory("[]");
  await window.dotawpaGoals({ results: onTime.map(g => ({ game: g, buys: g.buys })), R: PICK_R, compareGame: null, kept: null,
    D: { heroes: [[8, "Juggernaut"]], items: { bfury: ["Battle Fury"], manta: ["Manta Style"], abyssal: ["Abyssal Blade"] } },
    root: { querySelector: () => box }, data: { plan: "premium", week: { at: AT } } });
  const by = id => box.all.find(x => x.id === id), send = () => box.all.find(x => x.tag === "form").on.submit({ preventDefault() {} });
  assert.deepEqual([by("goal-item").value, by("goal-minute").value, by("goal-item").required], ["", "", true]);
  assert.equal(by("goal-item").kids[0].text, "Choose an item");
  assert.doesNotMatch(box.text, /Typical on this hero/);
  send();
  assert.doesNotMatch(box.text, /Streak/);
  by("goal-item").value = "manta";
  by("goal-item").on.change();
  assert.deepEqual([by("goal-item").value, by("goal-minute").value], ["manta", "21"]);
  send();
  assert.match(box.text, /Manta Style on Juggernaut by 21 min/);
});

test("founder, two tabs: a goal saved in the other tab survives this tab's next save", async () => {
  const storage = memory("[]");
  const box = await draw("premium", storage);
  saveGoals(storage, [{ hero: 8, key: "manta", minute: 20 }]);   // the other tab
  heard.storage?.({ key: "dotawpa-goals" });
  const item = box.all.find(x => x.id === "goal-item");
  item.value = "bfury";
  item.on.change();
  box.all.find(x => x.tag === "form").on.submit({ preventDefault() {} });
  assert.deepEqual(loadGoals(storage).map(g => g.key), ["manta", "bfury"]);
});

test("founder: changing a goal keeps its own hero and item when the games loaded have neither", async () => {
  const mine = { hero: 14, key: "manta", minute: 22 };   // every game loaded is on hero 8
  const storage = memory(JSON.stringify([mine]));
  const box = await draw("premium", storage);
  box.all.find(x => x.id === "goal-change-0").on.click();
  const by = id => box.all.find(x => x.id === id);
  assert.deepEqual([by("goal-hero").value, by("goal-item").value, by("goal-minute").value], ["14", "manta", "22"]);
  box.all.find(x => x.tag === "form").on.submit({ preventDefault() {} });
  assert.deepEqual(loadGoals(storage), [mine]);
});
