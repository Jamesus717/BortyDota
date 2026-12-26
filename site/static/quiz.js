/* /quiz/: rounds of 10 from the daily question list, never the day's own question. Best score stays in localStorage only.
   The question itself is question.js. */
if (typeof require !== "undefined") Object.assign(globalThis, require("./question.js"));   // node tests; a page loads it first
const QUIZ_KEY = "dotawpa-quiz";
const ROUND = 10;

/* The list positions for one round: never today's, none twice, ones not in used first. Adds them to used, which
   starts again once the list has run out. */
function pickRound(n, today, used, rand = Math.random) {
  const pool = [...Array(n).keys()].filter(i => i !== today);
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  let order = pool.filter(i => !used.has(i));
  if (order.length < ROUND) {
    used.clear();
    order = order.concat(pool.filter(i => !order.includes(i)));
  }
  const round = order.slice(0, ROUND);
  round.forEach(i => used.add(i));
  return round;
}

/* The best score after this round. A blocked store or a junk value counts as none; saved is false when not kept. */
function saveBest(store, score) {
  let best = score;
  try {
    const was = JSON.parse(store().getItem(QUIZ_KEY));
    if (Number.isInteger(was) && was > score && was <= ROUND) best = was;
  } catch { /* none */ }
  try { store().setItem(QUIZ_KEY, JSON.stringify(best)); return { best, saved: true }; } catch { return { best, saved: false }; }
}

// Score and link only: no answers.
const quizText = (score, total, url) => `BortyDota Dota 2 item quiz: ${score} of ${total}.\n${url}`;

function showQuiz(root, data) {
  const $ = name => root.querySelector(`[data-${name}]`);
  const add = (parent, tag, props) => parent.appendChild(Object.assign(document.createElement(tag), props));
  const used = new Set();
  let round, at, score, done, q;

  function start() {
    const day = utcDay(Date.now());
    round = pickRound(data.q.length, dayIndex(day, data.q.length), used);
    at = 0; score = 0; done = [];
    $("quiz-end").hidden = true;
    $("quiz-play").hidden = false;
    ask();
  }

  function ask() {
    $("quiz-count").textContent = `${at + 1} of ${round.length}`;
    $("quiz-next").hidden = true;
    q = askQuestion(root, data, data.q[round[at]], ok => {
      q.reveal(ok);
      score += ok;
      done.push({ ok, hero: q.heroName, better: q.better, worse: q.worse });
      $("quiz-next").textContent = at + 1 < round.length ? "Next question" : "See your score";
      $("quiz-next").hidden = false;
    });
  }

  function end() {
    const { best, saved } = saveBest(() => localStorage, score);
    $("quiz-play").hidden = true;
    $("quiz-score").textContent = `You got ${score} of ${round.length}`;
    $("quiz-best").textContent = `Best ${best}.` + (saved ? "" : " This browser won\u2019t save your best score.");
    $("quiz-list").textContent = "";
    done.forEach(d => {
      const li = add($("quiz-list"), "li", {});
      const item = key => add(li, "a", { href: data.items[key][2], textContent: data.items[key][0] });
      li.append(`${d.ok ? "Right" : "Wrong"}. ${data.items[d.better][0]} did better than ${data.items[d.worse][0]} against ${d.hero}.`);
      add(li, "br", {});
      item(d.better);
      item(d.worse);
    });
    $("dq-copied").textContent = "";
    $("dq-text").hidden = true;
    $("quiz-end").hidden = false;
    $("quiz-score").focus();
  }

  $("dq-ask").tabIndex = -1;
  $("dq-ask").setAttribute("aria-describedby", "quiz-count");
  $("quiz-next").addEventListener("click", () => {
    if (++at >= round.length) { end(); return; }
    ask();
    $("dq-ask").focus();
  });
  $("quiz-again").addEventListener("click", () => { start(); $("dq-ask").focus(); });
  $("dq-copy").addEventListener("click", () =>
    copyResult(root, quizText(score, round.length, document.querySelector('link[rel="canonical"]').href)));
  start();
}

if (typeof document !== "undefined") {
  loadQuestions("quiz", 2, { loading: "Loading the quiz\u2026",
    empty: "No clear question in the current data. Check back after the next update.",
    failed: "The quiz didn\u2019t load. Check your connection and reload the page." }, showQuiz);
}

if (typeof module !== "undefined") module.exports = { pickRound, saveBest, quizText, QUIZ_KEY, ROUND };
