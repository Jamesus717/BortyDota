/* /daily/: the day's question from /data/daily.json, the same for everyone (UTC date). The streak and best stay in
   localStorage only. The question itself is question.js. */
const DAILY_KEY = "dotawpa-daily";
if (typeof require !== "undefined") Object.assign(globalThis, require("./question.js"));   // node tests; a page loads it first

const hoursLeft = now => Math.ceil(((utcDay(now) + 1) * 864e5 - now) / 36e5);

/* The saved record, or an empty one: blocked storage, junk, a wrong shape or a day after today. streak counts right
   answers on days in a row, so it is 0 once a day has been missed. */
function readDaily(store, today) {
  const none = { day: null, ok: false, streak: 0, best: 0 };
  try {
    const s = JSON.parse(store().getItem(DAILY_KEY));
    const whole = v => Number.isInteger(v) && v >= 0;
    if (!s || !whole(s.day) || s.day > today || typeof s.ok !== "boolean" || !whole(s.streak) || !whole(s.best)) return none;
    const q = typeof s.q === "string" ? { q: s.q } : {};   // the question answered; older records have none
    return { day: s.day, ok: s.ok, streak: today - s.day > 1 ? 0 : s.streak, best: s.best, ...q };
  } catch { return none; }
}

/* The record after today's answer. saved is false when the browser would not keep it. */
function answerDaily(store, today, ok, q) {
  const was = readDaily(store, today);
  if (was.day === today) return { ...was, saved: true };
  const streak = ok ? was.streak + 1 : 0;   // was.streak is already 0 after a missed day
  const next = { day: today, ok, streak, best: Math.max(was.best, streak), q };
  try { store().setItem(DAILY_KEY, JSON.stringify(next)); return { ...next, saved: true }; } catch { return { ...next, saved: false }; }
}

// No item names: the text must not give the answer away.
const resultText = (day, s, url) =>
  `BortyDota daily item question, ${new Date(day * 864e5).toISOString().slice(0, 10)}: ${s.ok ? "I got it right" : "I missed it"}. Streak ${s.streak}.\n${url}`;

/* clock gives the time now: the page can stay open for hours before the answer. */
function showDaily(root, data, clock) {
  const $ = name => root.querySelector(`[data-${name}]`);
  const today = utcDay(clock()), store = () => localStorage;
  let record = readDaily(store, today);
  const add = (parent, tag, props) => parent.appendChild(Object.assign(document.createElement(tag), props));
  const row = data.q[dayIndex(today, data.q.length)], [hero, a, b] = row, id = `${hero}:${a}:${b}`;
  // Today's answer was to another question: the data was rebuilt during the day.
  const other = () => record.day === today && record.q !== undefined && record.q !== id;
  const next = () => utcDay(clock()) > today ? "Reload the page for the new one." : `New one in ${hoursLeft(clock())}h.`;
  const q = askQuestion(root, data, row, ok => {
    record = answerDaily(store, today, ok, id);
    if (other()) already(); else reveal();
  });

  function already() {
    // dq-done stays: taking its height away here moves everything below.
    $("dq-hero").hidden = true;
    $("dq-picks").textContent = "";
    $("dq-ask").textContent = `You already answered today’s question. Streak ${record.streak}. Best ${record.best}. ${next()}`;
  }

  function reveal() {
    q.reveal(record.ok);
    [[data.items[a][2], data.items[a][0]], [data.items[b][2], data.items[b][0]], [q.heroHref, `Against ${q.heroName}`]]
      .forEach(([href, text], i) => {
        const link = add($("dq-links"), "a", { href });
        add(link, "img", { src: i < 2 ? data.items[[a, b][i]][1] : $("dq-hero").src, alt: "", width: i < 2 ? 33 : 43, height: 24 });
        link.append(text);
      });
    $("dq-score").textContent = `Streak ${record.streak}`;
    $("dq-next").textContent = `Best ${record.best}. ${next()}` +
      (record.saved === false ? " This browser won’t save your streak." : "");
    $("dq-after").hidden = false;
  }

  $("dq-copy").addEventListener("click", () =>
    copyResult(root, resultText(today, record, document.querySelector('link[rel="canonical"]').href)));
  $("daily-play").hidden = false;
  if (other()) already(); else if (record.day === today) reveal();
}

if (typeof document !== "undefined") {
  loadQuestions("daily", 1, { loading: "Loading today’s question…",
    empty: "No clear question in the current data. Check back after the next update.",
    failed: "Today’s question didn’t load. Check your connection and reload the page." },
    (root, data) => showDaily(root, data, Date.now));
}

if (typeof module !== "undefined") module.exports = { utcDay, dayIndex, hoursLeft, readDaily, answerDaily, resultText, DAILY_KEY, DAILY_EPOCH };
