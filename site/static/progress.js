/* "Am I improving?" on /me/ (founders): item grades week by week, over all heroes or one of the top 3. The maths is
   plain functions so node can test it (tests/progress.test.mjs); the rest draws the panel.

   report.js calls window.dotawpaProgress({ results, D, R, data, root, compareGame, timelineMarks, kept }) after it
   draws. Grades are reportcard.js's gradeCard and season, late buys are report.js's timelineMarks. Free plans get
   nothing here: "Your week" already compares two weeks, and goals.js's founder line mentions this view. */
"use strict";
(() => {
  if (typeof require === "function") require("./usual.js");

  const MIN_GRADED = 3;   // graded games a week needs for an average and an arrow
  const STEP = 0.5;       // average grade points (A 4 … F 0) a week must move by to count as better or worse

  /* One week's games [{ r: compareGame(), card: gradeCard(), marks: timelineMarks() }] as numbers. */
  function summary(games, season) {
    const s = season(games.map(g => g.r), games.map(g => g.card));
    const paced = games.flatMap(g => g.marks).filter(m => m.pace !== "na");
    const enough = s.graded >= MIN_GRADED;
    return { games: s.games, wins: s.wins, graded: s.graded, grade: enough ? s.grade : null, points: enough ? s.points : null,
             late: paced.filter(m => m.pace === "late").length, paced: paced.length };
  }

  const change = (now, then) => (now - then >= STEP - 1e-9 ? "better" : then - now >= STEP - 1e-9 ? "worse" : "same");

  /* 7-day weeks back from `at` (usual.js weekList) that have games, newest first; hero null = all heroes.
     A week with a grade is compared with the last earlier week that has one (`than`). */
  function progressWeeks(games, at, hero, season) {
    const own = games.filter(g => hero == null || g.hero === hero);
    if (!own.length) return [];
    const weeks = weekList(own, at, false, 0).map((w, i) => ({ i, from: w.from, to: w.to, ...summary(w.games, season) }))
      .filter(w => w.games);
    weeks.forEach((w, n) => {
      const than = w.points != null && weeks.slice(n + 1).find(x => x.points != null);
      Object.assign(w, than ? { than, change: change(w.points, than.points) } : { than: null, change: null });
    });
    return weeks;
  }

  /* The three most played hero ids; a tie goes to the one played more recently (games come newest first). */
  function topHeroes(games) {
    const n = new Map();
    for (const g of games) n.set(g.hero, (n.get(g.hero) || 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]).slice(0, 3).map(x => x[0]);
  }

  const day = t => new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const weekName = w => (w.i === 0 ? "This week" : w.i === 1 ? "Week before" : `${day(w.from)} to ${day(w.to)}`);
  const inWeek = w => (w.i === 0 ? "this week" : w.i === 1 ? "last week" : `the week of ${day(w.from)} to ${day(w.to)}`);
  const WENT = { better: "went up", same: "held steady", worse: "went down" };

  /* The one sentence on top: the newest week that could be compared. */
  function headline(weeks) {
    const w = weeks.find(x => x.change);
    if (!w) return `Not enough games to compare yet. Two weeks need ${MIN_GRADED} graded games each.`;
    const when = w.i > 1 ? `in ${inWeek(w)}` : inWeek(w);
    return `Your item grades ${WENT[w.change]} ${when}, compared with ${inWeek(w.than)}.`;
  }

  if (typeof module !== "undefined") module.exports = { progressWeeks, topHeroes, headline };
  if (typeof window === "undefined") return;

  /* ---- drawing ---- */
  function el(tag, cls, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
  }
  const ARROW = { better: "▲", same: "=", worse: "▼" };

  function row(w) {
    const name = el("th", null, weekName(w));
    name.scope = "row";
    let arrow = null;
    if (w.change) {
      const sign = el("span", null, ARROW[w.change]);
      sign.setAttribute("aria-hidden", "true");
      arrow = el("span", `prog-change ${w.change}`, sign, ` ${w.change}`);
    }
    return el("tr", null, name, el("td", null, String(w.games)), el("td", null, `${w.wins}-${w.games - w.wins}`),
      el("td", null, w.grade ? el("b", null, w.grade) : el("span", "faint", `${w.graded} graded`), arrow),
      el("td", null, w.paced ? `${Math.round((100 * w.late) / w.paced)}%` : "–",
        w.paced ? el("span", "faint prog-of", `${w.late} of ${w.paced}`) : null));
  }

  function draw(D, box, state) {
    const { games, season } = state, top = topHeroes(games);
    if (!top.includes(state.hero)) state.hero = null;
    const weeks = progressWeeks(games, state.at, state.hero, season);
    const hero = el("select", null, ...[null, ...top].map(id => {
      const o = el("option", null, id == null ? "All heroes" : D.heroes.find(h => h[0] === id)?.[1] || "Unknown hero");
      o.value = id == null ? "" : String(id);
      return o;
    }));
    hero.id = "prog-hero";
    hero.value = state.hero == null ? "" : String(state.hero);
    hero.addEventListener("change", () => {
      state.hero = hero.value ? Number(hero.value) : null;
      draw(D, box, state);
      box.querySelector("#prog-hero")?.focus();
    });
    const label = el("label", null, "Show");
    label.htmlFor = "prog-hero";
    const head = el("tr", null, ...["Week", "Games", "W-L", "Grade", "Late items"].map(t => {
      const th = el("th", null, t);
      th.scope = "col";
      return th;
    }));
    box.replaceChildren(el("h3", "hpc-title", "Am I improving?"),
      el("p", "prog-head", headline(weeks)),
      el("div", "prog-filter", label, hero),
      el("table", "prog-table", el("caption", "faint", "Week by week, newest first"), el("thead", null, head),
        el("tbody", null, ...weeks.map(row))),
      el("details", "hpc-targets", el("summary", null, "How weeks and grades are counted"), el("p", "faint hpc-note", `The grade is about your items and their timing, not how well you played. A week needs ${MIN_GRADED} graded games for an average, and better or worse means it moved by at least half a grade. Late items are core items bought 3 or more minutes after the usual time.`),
      el("p", "faint hpc-note", "Only games since the current patch, and since this site started keeping them for you. Weeks are 7 days counted back from today.")));
  }

  function panel(root) {
    let box = root.querySelector("[data-progress]");
    if (!box) {
      box = el("div", "hpc progress");
      box.setAttribute("data-progress", "");
      (root.querySelector("[data-report-builds]") || root.querySelector("[data-report-games]")).before(box);
    }
    return box;
  }

  let run = 0;
  window.dotawpaProgress = async ({ results, D, R, data, root, compareGame, timelineMarks, kept }) => {
    const box = panel(root), mine = ++run, { gradeCard, season } = window.dotawpaGrade || {};
    box.hidden = data.plan !== "premium" || !results.length || !season;
    if (box.hidden) return;
    const slim = r => ({ start: r.game.start, hero: r.game.hero, r, card: gradeCard(D, R, r), marks: timelineMarks(r.game, r.buys) });
    const state = { games: results.map(slim), season, hero: null, at: data.week?.at ?? Math.floor(Date.now() / 1000) };
    draw(D, box, state);
    try {
      const reply = await kept;
      const history = reply?.ok ? await reply.clone().json() : null;
      if (mine !== run || !(history?.games?.length > results.length)) return;
      state.games = history.games.map(g => slim(compareGame(D, R, g)));
      const focus = box.contains(document.activeElement) && document.activeElement.id;
      draw(D, box, state);
      if (focus) box.querySelector(`#${focus}`)?.focus();
    } catch { /* offline or a hang: the latest games stay */ }
  };
})();
