// Run: node --test tests/wakelock.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { screenLock } = createRequire(import.meta.url)("../site/static/draft.js");

function setup({ refuse = false, missing = false, saved = null } = {}) {
  const s = { asked: 0, held: 0, refused: 0, open: true, stored: saved };
  const doc = new EventTarget();
  doc.visibilityState = "visible";
  const api = {
    async request() {
      s.asked++;
      if (refuse) throw new Error("NotAllowedError");
      s.held++;
      const lock = new EventTarget();
      lock.release = async () => { s.held--; lock.dispatchEvent(new Event("release")); };
      return lock;
    },
  };
  const store = { getItem: () => s.stored, setItem: (k, v) => { s.stored = v; } };
  const wake = screenLock(missing ? undefined : api, doc, () => s.open, () => store, () => s.refused++);
  const show = async state => { doc.visibilityState = state; doc.dispatchEvent(new Event("visibilitychange")); await null; };
  return { s, wake, show };
}

test("off by default; on takes the lock and is remembered; off lets go", async () => {
  const { s, wake } = setup();
  await wake.sync();
  assert.deepEqual([wake.on, s.asked], [false, 0]);
  await wake.set(true);
  assert.deepEqual([s.held, s.stored], [1, "1"]);
  await wake.set(false);
  assert.deepEqual([s.held, s.stored], [0, "0"]);
});

test("hidden tab drops the lock, coming back asks again", async () => {
  const { s, wake, show } = setup({ saved: "1" });
  await wake.sync();
  await show("hidden");
  assert.equal(s.held, 0);
  await show("visible");
  assert.deepEqual([s.held, s.asked], [1, 2]);
});

test("a refused request turns the switch off, says so once, and a reload doesn't ask again", async () => {
  const { s, wake } = setup({ refuse: true, saved: "1" });
  await wake.sync();
  assert.deepEqual([wake.on, s.refused, s.asked, s.stored], [false, 1, 1, "0"]);
  const reload = setup({ refuse: true, saved: s.stored });
  await reload.wake.sync();
  assert.deepEqual([reload.wake.on, reload.s.asked, reload.s.refused], [false, 0, 0]);
});

test("a request that fails because the tab was hidden keeps the choice", async () => {
  for (const backFirst of [false, true]) {
    const s = { asked: 0, refused: 0, stored: "1" };
    const doc = Object.assign(new EventTarget(), { visibilityState: "visible" });
    let fail;
    const api = { request: () => (++s.asked === 1 ? new Promise((_, no) => { fail = no; }) : Promise.resolve(new EventTarget())) };
    const wake = screenLock(api, doc, () => true, () => ({ getItem: () => s.stored, setItem: (k, v) => { s.stored = v; } }), () => s.refused++);
    const show = state => { doc.visibilityState = state; doc.dispatchEvent(new Event("visibilitychange")); };
    const pending = wake.sync();
    show("hidden");
    if (backFirst) show("visible");
    fail(new Error("NotAllowedError"));
    await pending;
    if (!backFirst) { show("visible"); await null; }
    assert.deepEqual([wake.on, s.stored, s.refused, s.asked], [true, "1", 0, 2]);
  }
});

test("no wake lock in this browser: unsupported and nothing breaks", async () => {
  const { wake, s } = setup({ missing: true });
  assert.equal(wake.supported, false);
  await wake.set(true);
  assert.equal(s.refused, 0);
});

test("closing the panel lets go, also when it closes while the request is pending", async () => {
  const { s, wake } = setup({ saved: "1" });
  await wake.sync();
  s.open = false;
  await wake.sync();
  assert.equal(s.held, 0);
  s.open = true;
  const pending = wake.sync();
  s.open = false;
  await pending;
  assert.equal(s.held, 0);
});

test("blocked storage still works", async () => {
  const doc = new EventTarget();
  const wake = screenLock({}, doc, () => false, () => { throw new Error("SecurityError"); }, () => {});
  await wake.set(true);
  assert.equal(wake.on, true);
});
