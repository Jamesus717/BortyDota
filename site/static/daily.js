/* /daily/: the day's question from /data/daily.json, the same for everyone (UTC date). The streak and best stay in
   localStorage only. copyLink comes from draft.js. */
const DAILY_KEY = "dotawpa-daily";
const DAILY_EPOCH = Date.UTC(2026, 11, 26) / 864e5;

const utcDay = now => Math.floor(now / 864e5);
const dayIndex = (day, n) => (((day - DAILY_EPOCH) % n) + n) % n;   // a finished list wraps round
const hoursLeft = now => Math.ceil(((utcDay(now) + 1) * 864e5 - now) / 36e5);

/* The saved record, or an empty one: blocked storage, junk, a wrong shape or a day after today. streak counts right
   answers on days in a row, so it is 0 once a day has been missed. */
function readDaily(store, today) {
  const none = { day: null, ok: false, streak: 0, best: 0 };
  try {
    const s = JSON.parse(store().getItem(DAILY_KEY));
    const whole = v => Number.isInteger(v) && v >= 0;
    if (!s || !whole(s.day) || s.day > today || typeof s.ok !== "boolean" || !whole(s.streak) || !whole(s.best)) return none;
    return { day: s.day, ok: s.ok, streak: today - s.day > 1 ? 0 : s.streak, best: s.best };
  } catch { return none; }
}

/* The record after today's answer. saved is false when the browser would not keep it. */
function answerDaily(store, today, ok) {
  const was = readDaily(store, today);
  if (was.day === today) return { ...was, saved: true };
  const streak = ok ? was.streak + 1 : 0;   // was.streak is already 0 after a missed day
  const next = { day: today, ok, streak, best: Math.max(was.best, streak) };
  try { store().setItem(DAILY_KEY, JSON.stringify(next)); return { ...next, saved: true }; } catch { return { ...next, saved: false }; }
}

// No item names: the text must not give the answer away.
const resultText = (day, s, url) =>
  `BortyDota daily item question, ${new Date(day * 864e5).toISOString().slice(0, 10)}: ${s.ok ? "I got it right" : "I missed it"}. Streak ${s.streak}.\n${url}`;

function showDaily(root, data, now) {
  const $ = name => root.querySelector(`[data-${name}]`);
  const today = utcDay(now), store = () => localStorage;
  const [hero, a, b, adjA, nA, adjB, nB] = data.q[dayIndex(today, data.q.length)];
  const [heroName, heroImg, heroHref] = data.heroes[hero];
  const sides = [[a, adjA, nA], [b, adjB, nB]];
  const best = adjA > adjB ? a : b;
  const pct = adj => `${adj > 0 ? "+" : ""}${(adj / 10).toFixed(1)}%`;
  const add = (parent, tag, props) => parent.appendChild(Object.assign(document.createElement(tag), props));
  $("dq-hero").src = heroImg;
  $("dq-ask").textContent = `${heroName} is on the enemy team. Which item gains more win chance against them, compared with its usual?`;
  let answered = false, record = readDaily(store, today);

  const buttons = sides.map(([key]) => {
    const btn = add($("dq-picks"), "button", { type: "button" });
    add(btn, "img", { src: data.items[key][1], alt: "", width: 88, height: 64 });
    add(btn, "span", { textContent: data.items[key][0] });
    btn.addEventListener("click", () => {
      if (answered) return;
      record = answerDaily(store, today, key === best);
      reveal();
    });
    return btn;
  });

  function reveal() {
    answered = true;
    sides.forEach(([key, adj, n], i) => {
      buttons[i].setAttribute("aria-disabled", "true");
      buttons[i].classList.toggle("best", key === best);
      add(buttons[i], "b", { className: `num ${adj < 0 ? "down" : "up"}`, textContent: pct(adj) });
      add(buttons[i], "span", { className: "faint num", textContent: `${n.toLocaleString("en-GB")} buys` });
    });
    const [win, lose] = best === a ? sides : [sides[1], sides[0]];
    add($("dq-result"), "p", { textContent: `${record.ok ? "Right" : "Wrong"}. ${data.items[win[0]][0]} did better against ${heroName}: ` +
      `${pct(win[1])} against ${pct(lose[1])}.` });
    [[data.items[a][2], data.items[a][0]], [data.items[b][2], data.items[b][0]], [heroHref, `Against ${heroName}`]]
      .forEach(([href, text]) => add($("dq-links"), "a", { href, textContent: text }));
    $("dq-score").textContent = `Streak ${record.streak}, best ${record.best}. New one in ${hoursLeft(now)}h.` +
      (record.saved === false ? " This browser won’t save your streak." : "");
    $("dq-after").hidden = false;
  }

  $("dq-copy").addEventListener("click", () => copyLink(
    resultText(today, record, document.querySelector('link[rel="canonical"]').href), navigator.clipboard, $("dq-text"),
    said => { $("dq-copied").textContent = said === "Link copied" ? "Result copied" : "Copy the text below"; }));
  $("daily-play").hidden = false;
  if (record.day === today) reveal();
}

if (typeof document !== "undefined") {
  const root = document.querySelector("[data-daily]");
  const msg = root?.querySelector("[data-daily-msg]");
  if (root) {
    msg.textContent = "Loading today’s question…";
    fetch("/data/daily.json")
      .then(res => { if (!res.ok) throw new Error(res.status); return res.json(); })
      .then(data => {
        if (!data.q.length) { msg.textContent = "No clear question in the current data. Check back after the next update."; return; }
        showDaily(root, data, Date.now());
        msg.textContent = "";
      })
      .catch(() => {
        root.querySelector("[data-daily-play]").hidden = true;
        msg.textContent = "Today’s question didn’t load. Check your connection and reload the page.";
      });
  }
}

if (typeof module !== "undefined") module.exports = { utcDay, dayIndex, hoursLeft, readDaily, answerDaily, resultText, DAILY_KEY, DAILY_EPOCH };
