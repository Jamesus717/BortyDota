/* One item question from /data/daily.json, shared by /daily/ (daily.js) and /quiz/ (quiz.js). copyLink comes from draft.js. */
const DAILY_EPOCH = Date.UTC(2026, 11, 26) / 864e5;

const utcDay = now => Math.floor(now / 864e5);
const dayIndex = (day, n) => (((day - DAILY_EPOCH) % n) + n) % n;   // a finished list wraps round: the day's question

/* Draws one question (a data.q row) into root. onPick gets true or false once; reveal(ok) then shows both numbers. */
function askQuestion(root, data, row, onPick) {
  const $ = name => root.querySelector(`[data-${name}]`);
  const [hero, a, b, adjA, nA, adjB, nB] = row;
  const [heroName, heroImg, heroHref] = data.heroes[hero];
  const sides = [[a, adjA, nA], [b, adjB, nB]];
  const best = adjA > adjB ? a : b;
  const pct = adj => `${adj > 0 ? "+" : adj < 0 ? "−" : ""}${(Math.abs(adj) / 10).toFixed(1)}%`;
  const add = (parent, tag, props) => parent.appendChild(Object.assign(document.createElement(tag), props));
  $("dq-hero").src = heroImg;
  $("dq-ask").textContent = `${heroName} is on the enemy team. Which item gains more win chance against them, compared with its usual?`;
  $("dq-picks").textContent = "";
  $("dq-result").textContent = "";
  let answered = false;

  const buttons = sides.map(([key]) => {
    const btn = add($("dq-picks"), "button", { type: "button" });
    add(btn, "img", { src: data.items[key][1], alt: "", width: 88, height: 64 });
    add(btn, "span", { textContent: data.items[key][0] });
    btn.addEventListener("click", () => { if (!answered) onPick(key === best); });
    return btn;
  });

  function reveal(ok) {
    answered = true;
    sides.forEach(([key, adj, n], i) => {
      buttons[i].setAttribute("aria-disabled", "true");
      buttons[i].classList.toggle("best", key === best);
      add(buttons[i], "b", { className: `num ${adj < 0 ? "down" : "up"}`, textContent: pct(adj) });
      add(buttons[i], "span", { className: "faint num", textContent: `${n.toLocaleString("en-GB")} buys` });
    });
    const [win, lose] = best === a ? sides : [sides[1], sides[0]];
    add($("dq-result"), "p", { className: ok ? "right" : "wrong", textContent: `${ok ? "Right" : "Wrong"}. ${data.items[win[0]][0]} did better against ${heroName}: ` +
      `${pct(win[1])}. ${data.items[lose[0]][0]}: ${pct(lose[1])}.` });
  }

  const [better, worse] = best === a ? [a, b] : [b, a];
  return { reveal, heroName, heroHref, better, worse };
}

/* Copies text; where the browser will not, the text is shown to copy by hand. */
function copyResult(root, text) {
  copyLink(text, navigator.clipboard, root.querySelector("[data-dq-text]"),
    said => { root.querySelector("[data-dq-copied]").textContent = said === "Link copied" ? "Result copied" : "Copy the text below"; });
}

/* Fetches the list for the page marked data-{name} and calls show(root, data). words: loading, empty, failed. */
function loadQuestions(name, min, words, show) {
  const root = document.querySelector(`[data-${name}]`);
  if (!root) return;
  const msg = root.querySelector(`[data-${name}-msg]`);
  msg.textContent = words.loading;
  fetch("/data/daily.json")
    .then(res => { if (!res.ok) throw new Error(res.status); return res.json(); })
    .then(data => {
      if (data.q.length < min) { root.style.minHeight = "0"; msg.textContent = words.empty; return; }
      show(root, data);
      msg.textContent = "";
    })
    .catch(() => {
      root.querySelector(`[data-${name}-play]`).hidden = true;
      root.style.minHeight = "0";   // nothing is coming: give the room back
      msg.textContent = words.failed;
    });
}

if (typeof module !== "undefined") module.exports = { utcDay, dayIndex, DAILY_EPOCH };
