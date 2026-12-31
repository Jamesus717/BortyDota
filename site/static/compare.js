/* The /compare/ picker. Loads after site.js, which holds the helpers it shares. */

"use strict";

/* Hero compare: the form is hidden until JS runs. Any two heroes, drawn from /assets/compare-data.json (head to head)
   and compare-pick-data.json (aggregates only). Without JS the page links to pre-built popular pairs. */
document.querySelectorAll("[data-compare]").forEach(form => {
  const out = document.querySelector("[data-compare-result]");
  let data = null, pick = null;
  const el = (tag, text, cls) => { const x = document.createElement(tag); if (text != null) x.textContent = text; if (cls) x.className = cls; return x; };
  /* The pair page (compare_answer and compare_table in build_site.py), from the HTML and wording the build wrote. */
  function draw(a, b) {
    const A = data.heroes[a], B = data.heroes[b], say = pick.say;
    out.replaceChildren();
    keepPair(data.heroes, a, b);
    if (a === b) { out.append(el("p", "Pick two different heroes.")); return; }
    const [X, Y] = [pick.heroes[a], pick.heroes[b]], R = X[1], S = Y[1];
    const scale = Math.max(0, ...[R, S].filter(Boolean).flat().map(Math.abs)) * 1.05 || 1;
    /* Same verdict rule as compare_verdict() in sitekit/compare.py: a real difference only when the ranges don't overlap. */
    const fill = (x, y) => say.above.replace("{a}", () => x).replace("{b}", () => y);
    const verdict = !R || !S ? say.thin : R[1] > S[2] ? fill(A[0], B[0]) : S[1] > R[2] ? fill(B[0], A[0]) : say.overlap;
    const sides = [X, Y].map(([side, r]) => `<li>${side}${r ? bar(r, scale, r[1] > 0 ? "helps" : r[2] < 0 ? "hurts" : "unsure") : ""}</li>`).join("");
    const h = data.h2h[`${a}|${b}`], v = !h ? "" : h[2] > 50 ? "helps" : h[3] < 50 ? "hurts" : "unsure";
    const head = el("span");
    if (h) head.append(`${A[0]} wins `, el("strong", `${h[1].toFixed(1)}%`), ` of games with ${B[0]} on the other team (likely range ${h[2].toFixed(1)}% to ${h[3].toFixed(1)}%, ${h[0].toLocaleString("en-US")} games).`);
    else head.append(`Fewer than ${data.min} games with these two on opposite teams, so we show no matchup.`);
    const vs = head.cloneNode(true);
    vs.prepend("Head to head: ");
    if (v) vs.append(" ", el("span", v === "unsure" ? "Not sure yet" : `${(v === "helps" ? A : B)[0]} clearly ahead`, `v ${v}`));
    const rows = pick.rows.map((label, n) => `<tr><th scope="row">${label}</th>${[[A, X], [B, Y]].map(([H, P]) => `<td data-l="${H[0]}"${label === "Games" ? ' class="num"' : ""}>${P[2][n + 1]}</td>`).join("")}</tr>`).join("");
    const box = el("div"), table = el("div", null, "table-wrap pair"), go = el("p", null, "qa-go"), note = el("p");
    box.innerHTML = `<div class="qa qa-pair qa-heroes" role="region" aria-labelledby="qa-pick"><h2 class="qa-h" id="qa-pick">Who wins more: ${A[0]} or ${B[0]}?</h2>` +
      `<p class="qa-vs">${vs.innerHTML}</p><p class="qa-verdict"><strong>${verdict}</strong></p><ol class="qa-list">${sides}</ol>` +
      `${R || S ? `<p class="qa-note">${say.key}</p>` : ""}<p class="qa-go"><a class="btn line" href="/draft/?hero=${A[1]}&amp;vs=${B[1]}">Counter items against ${B[0]}</a></p></div>`;
    table.innerHTML = `<table><thead><tr><th scope="col">Measure</th><th scope="col">${X[2][0]}</th><th scope="col">${Y[2][0]}</th></tr></thead>` +
      `<tbody>${rows}<tr><th scope="row">Head to head</th><td colspan="2">${head.innerHTML}</td></tr></tbody></table>`;
    const grade = el("a", "Grade your game", "btn primary");
    grade.href = pick.grade; go.append(grade);
    note.innerHTML = pick.note;
    out.append(box.firstChild, copyRow(), table, go, note);
  }
  /* The picker shows at once. A linked pair is drawn when the data arrives, above the rest of the page: what sits
     below the result is held unseen till then, 1.5 s at most. If the data is later than that, the result holds 49vh
     (set while the page below is still unseen), so late data moves nothing in view and no hole is over half a screen. */
  const below = [];
  for (let x = out.nextElementSibling; x; x = x.nextElementSibling) below.push(x);
  const unseen = on => below.forEach(x => { x.style.visibility = on ? "hidden" : ""; });
  const wait = () => { out.textContent = "Loading the comparison…"; };
  const linking = /[?&]a=/.test(location.search);
  const hold = () => { if (linking) out.style.minHeight = "49vh"; unseen(false); };
  if (linking) { wait(); unseen(true); setTimeout(hold, 1500); }
  form.hidden = false;
  const sels = form.querySelectorAll("select");
  let touched = false, asked = false;   // what the visitor did before the data came still counts
  const faces = () => showFaces(form.querySelectorAll(".vs-side"));
  const redraw = () => { touched = true; faces(); if (data && out.firstChild) draw(sels[0].value, sels[1].value); };   // once shown, follow the picks
  form.addEventListener("change", redraw);
  addEventListener("pageshow", faces);   // the browser may put old picks back after Back or reload
  form.querySelector("[data-swap]").addEventListener("click", () => { [sels[0].value, sels[1].value] = [sels[1].value, sels[0].value]; redraw(); });
  form.addEventListener("submit", ev => { ev.preventDefault(); if (data) return draw(sels[0].value, sels[1].value); asked = true; out.style.minHeight = "49vh"; if (pick !== false) wait(); });
  /* No data after 8 s, or the request failed: say so and offer another go. Data that still arrives replaces the message. */
  const slow = () => {
    const p = el("p", "The hero data has not loaded. "), again = el("button", "Try again", "btn line");
    again.type = "button";
    again.addEventListener("click", () => { pick = null; wait(); load(); });
    p.append(again); out.replaceChildren(p);
    pick = false;   // the page below is shown by the 1.5 s timer, also when the request fails at once
  };
  let timer;
  const load = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { if (!data) slow(); }, 8000);
    Promise.all(["compare-data", "compare-pick-data"].map(f => fetch(`/assets/${f}.json`, FRESH).then(r => r.json()))).then(([d, p]) => {
      if (data) return;   // an earlier try got there first
      clearTimeout(timer);
      if (pick === false) out.style.minHeight ||= `${out.offsetHeight}px`;   // no pair to draw: the message's space stays
      data = d; pick = p;
      const linked = pairFromSearch(location.search, data.heroes);
      if (linked && !touched) [sels[0].value, sels[1].value] = linked;
      out.textContent = "";
      if (linked || asked) draw(sels[0].value, sels[1].value);
      faces();
      unseen(false);
    }).catch(() => { clearTimeout(timer); if (!data) slow(); });
  };
  load();
});
