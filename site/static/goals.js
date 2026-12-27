/* Timing goals on /me/: pick an item time to work on and see each week whether you made it. The maths is plain
   functions so node can test it (tests/goals.test.mjs); the rest draws the panel.

   report.js calls window.dotawpaGoals({ results, D, R, data, root, compareGame, kept }) after it draws.
   Free: one suggested goal, judged on the one full game the free report shows (no weeks).
   Founders: up to 3 goals of their own, every week of the games /api/history kept. Goals stay in localStorage. */
"use strict";
(() => {
  if (typeof require === "function") require("./usual.js");

  const KEY = "dotawpa-goals", MAX = 3, MIN_GAMES = 3, MAX_MINUTE = 120;
  const LATE_MINUTES = 3;   // as functions/_lib/habit.ts
  const POSITIONS = [1, 2, 3, 4, 5];

  const valid = g => !!g && Number.isInteger(g.hero) && typeof g.key === "string" &&
    Number.isInteger(g.minute) && g.minute >= 1 && g.minute <= MAX_MINUTE;

  /* storage: localStorage, or null. Blocked storage or broken JSON reads as no goals. */
  function loadGoals(storage) {
    try {
      const list = JSON.parse(storage.getItem(KEY));
      return Array.isArray(list) ? list.filter(valid).slice(0, MAX) : [];
    } catch {
      return [];
    }
  }

  function saveGoals(storage, goals) {
    try {
      storage.setItem(KEY, JSON.stringify(goals));
      return true;
    } catch {
      return false;
    }
  }

  /* The one hit/late rule, for both plans: whole minutes, as the rest of /me/ shows them. Over 0 is late. */
  const minutesLate = (goal, buy) => Math.round(buy.minute) - goal.minute;

  /* One goal over some games [{ hero, start, buys: [{ key, minute }] }]. Games on other heroes aren't counted.
     A week is hit when the time was made in more than half of the games, not bought included. */
  function tally(goal, games) {
    const out = { games: 0, hit: 0, late: 0, notBought: 0, verdict: null };
    for (const g of games) {
      if (g.hero !== goal.hero) continue;
      const buy = g.buys.find(b => b.key === goal.key);
      out.games += 1;
      if (!buy) out.notBought += 1;
      else if (minutesLate(goal, buy) <= 0) out.hit += 1;
      else out.late += 1;
    }
    if (out.games >= MIN_GAMES) out.verdict = out.hit * 2 > out.games ? "hit" : "missed";
    return out;
  }

  /* 7-day weeks back from `at` (usual.js weekList), newest first. */
  const goalWeeks = (goal, games, at) =>
    weekList(games, at, false, 0).map((w, i) => ({ i, from: w.from, to: w.to, ...tally(goal, w.games) }));

  /* Hit weeks in a row, newest first. A week with no verdict (under 3 games) is passed over. */
  function streak(weeks) {
    let n = 0;
    for (const w of weeks) {
      if (w.verdict === "missed") break;
      if (w.verdict === "hit") n += 1;
    }
    return n;
  }

  /* The positions played on this hero, most played first; all five when the games don't say. */
  function positions(games, hero) {
    const n = new Map();
    for (const g of games) if (g.hero === hero && g.position) n.set(g.position, (n.get(g.position) || 0) + 1);
    return n.size ? [...n].sort((a, b) => b[1] - a[1]).map(x => x[0]) : POSITIONS;
  }

  /* The hero's core items with a typical minute: { key: minute }, from the most played position that has one. */
  function heroItems(R, games, hero) {
    const out = {}, own = positions(games, hero);
    for (const pos of [...own, ...POSITIONS.filter(p => !own.includes(p))]) {
      const prefix = `${hero}:${pos}:`;
      for (const [id, row] of Object.entries(R.pos_minutes || {})) {
        if (!id.startsWith(prefix)) continue;
        const key = id.slice(prefix.length);
        if (!(key in out)) out[key] = Math.round(row[0]);
      }
    }
    return out;
  }

  const lateBy = (buy, usual) => Math.round(buy.minute) - Math.round(usual);
  const why = n => `You were late on this in ${n.late} of ${n.of} games`;

  /* What to suggest, best first: the repeat habit item on the hero and position it is most often late on, then the
     biggest gaps over 3+ games. An item mostly bought on time on that hero and position is never in either list.
     out(hero, key): items never suggested. */
  function suggestions(R, games, habit, out = () => false) {
    const groups = new Map(), habits = [], gaps = [];
    for (const g of games) {
      const id = `${g.hero}:${g.position}`;
      if (!groups.has(id)) groups.set(id, []);
      groups.get(id).push(g);
    }
    for (const list of groups.values()) {
      const { hero, position } = list[0], seen = new Map();
      for (const g of list) {
        for (const key of new Set(g.buys.map(b => b.key))) {
          const usual = usualRow(R.pos_minutes, hero, position, key)?.[0];
          if (usual == null) continue;
          const n = seen.get(key) || { hero, key, minute: Math.round(usual), late: 0, of: 0 };
          seen.set(key, n);
          n.of += 1;
          if (lateBy(g.buys.find(b => b.key === key), usual) >= LATE_MINUTES) n.late += 1;
        }
      }
      for (const n of seen.values()) {
        if (n.late * 2 >= n.of && n.key === habit?.key) habits.push(n);
      }
      for (const t of timingTargets(R.pos_minutes, hero, position, list.map(g => g.buys), LATE_MINUTES)) {
        if (t.late) gaps.push({ ...seen.get(t.key), gap: t.you - t.usual });
      }
    }
    habits.sort((a, b) => b.late - a.late);
    gaps.sort((a, b) => b.gap - a.gap);
    // The habit's reason is the habit card's own counts, so the two agree.
    const list = [...habits.map(n => ({ ...n, why: why(habit) })), ...gaps.map(n => ({ ...n, why: why(n) }))];
    return list.filter(s => !out(s.hero, s.key));
  }

  /* The free card: one goal judged on one game. The repeat habit item when this game or data.target shows it late on
     this hero and position; else data.target's item (3+ games) when it is late there (it may be missing from this
     game). null otherwise: one game is too few to pick an item from. */
  function freeGoal(R, target, game, habit) {
    const at = key => {
      const buy = game.buys.find(b => b.key === key);
      return buy ? buy.minute : null;
    };
    let key, minute, reason;
    const aimed = target?.late && target.hero === game.hero && target.pos === game.position;
    const row = habit && usualRow(R.pos_minutes, game.hero, game.position, habit.key);
    const lateHere = row && at(habit.key) != null && lateBy({ minute: at(habit.key) }, row[0]) >= LATE_MINUTES;
    if (lateHere || (aimed && target.key === habit?.key)) {
      [key, minute, reason] = [habit.key, Math.round(row ? row[0] : target.usual), why(habit)];
    } else if (aimed) {
      [key, minute] = [target.key, Math.round(target.usual)];
    } else {
      return null;
    }
    return { hero: game.hero, key, minute, bought: at(key), ...(reason && { why: reason }) };
  }

  function judge(name, g) {
    if (g.bought == null) return `${name}: not bought in this game. Goal ${g.minute} min.`;
    const late = minutesLate(g, { minute: g.bought });
    const verdict = late > 0 ? `${late} min late` : late < 0 ? `made it with ${-late} min to spare` : "made it, right on time";
    return `${name} at ${Math.round(g.bought)} min. Goal ${g.minute} min: ${verdict}.`;
  }

  /* The hero pool's free timing target (data.target) when it is about the goal's item, as one sentence; else null.
     The goal card then says it, so the item isn't named in two panels. plain: the minutes without the verdict. */
  function targetFact(target, goal, plain) {
    if (!goal || !target || target.hero !== goal.hero || target.key !== goal.key) return null;
    const trend = target.recent != null ? ` Last 5 games ${target.recent}, earlier ${target.earlier}.` : "";
    return `Over your ${target.games} games at pos ${target.pos}: others usually buy it at ${target.usual} min, ` +
      `your middle minute is ${target.you}${plain ? "" : ` (${target.late ? "late" : "on time"})`}.${trend}`;
  }

  /* report.js swappedOut over the latest game: such an item is never pushed. */
  const swapped = (game, said, key) => (window.dotawpaReportMaths || require("./report.js")).swappedOut(game.buys, said, key);

  if (typeof module !== "undefined") module.exports = { loadGoals, saveGoals, tally, goalWeeks, streak, heroItems, freeGoal, suggestions, judge, targetFact };
  if (typeof window === "undefined") return;

  /* ---- drawing ---- */
  function el(tag, cls, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
  }
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const day = t => new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const weekName = w => (w.i === 0 ? "This week" : w.i === 1 ? "Week before" : `${day(w.from)} to ${day(w.to)}`);
  const VERDICT = { hit: "Hit", missed: "Missed" };

  const ABOUT = "This checks item timing, not how well you played, and making a time doesn't mean you'll win more.";

  function counts(t) {
    if (!t.games) return "No games on this hero.";
    return [`Hit ${t.hit} of ${plural(t.games, "game")}`, t.late && `late in ${t.late}`, t.notBought && `not bought in ${t.notBought}`]
      .filter(Boolean).join(" · ");
  }

  const mark = t => (t.games ? el("span", `goal-mark ${t.verdict || "few"}`, VERDICT[t.verdict] || "Under 3 games: no verdict") : null);
  const weekLine = w => el("li", "goal-week", el("span", null, el("b", null, weekName(w)), `: ${counts(w)}`), mark(w));

  function names(D) {
    const H = new Map(D.heroes.map(h => [h[0], h[1]]));
    return { hero: id => H.get(id) || "Unknown hero", item: key => (D.items[key] || [key])[0] };
  }
  const goalTitle = (n, g) => el("b", "goal-title", `${n.item(g.key)} on ${n.hero(g.hero)} by ${g.minute} min`);

  /* said: the item the "behind or ahead" line (behind.js) favours another one over. For it, and for an item the game
     has a same-job swap for, the minutes stay, the goal and the "Late" go, so the page doesn't answer twice. note: the pool panel's note on "usual" and "late". */
  /* The week's challenge (usual.js weekChallenges), on top of the goals; an item the latest game's advice swaps out
     is left out. list: [null] = too few games. */
  function challenges(n, list, latest, said) {
    const shown = list.filter(c => !c || !(latest && c.hero === latest.hero && swapped(latest, said, c.key)));
    return shown.length ? el("div", "week-challenge", ...shown.map(c => (c ? el("div", null,
      el("b", "goal-title", `This week: ${n.item(c.key)} on ${n.hero(c.hero)} by ${c.minute} min`),
      el("p", "goal-result", (c.of ? `Made it in ${c.made} of ${plural(c.of, "game")} this week at pos ${c.pos}.`
        : `No games on this hero at pos ${c.pos} yet this week.`) + (c.run > 1 ? ` ${c.run} games running.` : ""))) :
      el("p", "faint", "This week's challenge needs an item you bought in 3 games on one hero and role."))),
      list[0] && el("p", "faint hpc-note", "The minute is when others usually buy it. Making it doesn't mean you'll win more.")) : null;
  }

  function free(n, R, box, data, game, pool, note, said) {
    if (data.target && data.target.hero === game?.hero && swapped(game, said, data.target.key)) {
      // The pool panel is still shown when the goal below is about another item.
      pool?.querySelector(".hpc-mark")?.remove();
      pool?.querySelector(".late")?.classList.remove("late");
      note?.querySelector(".hpc-late")?.remove();   // no mark, so no "Late:" sentence either
    }
    const goal = game && freeGoal(R, data.target, game, data.habit);
    const link = el("a", null, "See what founders get");
    link.href = "/premium/";
    const locked = el("p", "faint goal-locked", "Founders pick up to 3 goals of their own, kept week by week with a streak, and see whether their item grades are improving. ", link);
    const plain = !!goal && swapped(game, said, goal.key);
    const parts = [el("h3", "hpc-title", plain ? "Your timing target" : "Timing goal")];
    if (plain) {
      const fact = targetFact(data.target, goal, true);
      parts.push(el("b", "goal-title", `${n.item(goal.key)} on ${n.hero(goal.hero)}`),
        el("p", "goal-result", `${n.item(goal.key)} at ${Math.round(goal.bought)} min in the game in your free report. ` +
          (fact || `Others usually buy it at ${goal.minute} min.`)), fact && note);
      if (fact && pool) pool.hidden = true;
    } else if (goal) {
      const fact = targetFact(data.target, goal);
      parts.push(el("p", "faint hpc-lead", `A suggested goal, checked against the full game in your free report (${n.hero(goal.hero)}).`),
        goalTitle(n, goal), el("p", "goal-result", judge(n.item(goal.key), goal)), fact && el("p", "goal-result", fact));
      // The pool panel goes; its note saying what "usual" and "late" mean moves here with the fact.
      if (fact && pool) pool.hidden = true;
      parts.push(el("details", "hpc-targets", ...[el("summary", null, "Why this goal"), goal.why && el("p", "faint goal-why", goal.why),
        fact && note, el("p", "faint hpc-note", `The goal is the typical time others buy it. ${ABOUT}`)].filter(Boolean)));
    } else {
      parts.push(el("p", "faint hpc-lead", "No timing goal to suggest for the game in your free report."));
    }
    if (data.challenge !== undefined) parts.splice(1, 0, challenges(n, [data.challenge], game, said));
    box.replaceChildren(...parts.filter(Boolean), locked);
  }

  function founder(n, D, R, box, state) {
    const { goals, games } = state;
    const heroes = [...new Set(games.map(g => g.hero))].filter(id => Object.keys(heroItems(R, games, id)).length)
      .sort((a, b) => n.hero(a).localeCompare(n.hero(b)));
    const AFTER = "#goal-add, #goal-hero";   // the button when the form is folded, else the form's first field
    const redraw = focus => {
      founder(n, D, R, box, state);
      if (focus) box.querySelector(focus)?.focus();
    };
    const store = () => { state.saved = saveGoals(state.storage, goals); };
    const button = (text, label, id, act) => {
      const b = el("button", "btn line", text);
      b.type = "button";
      b.id = id;
      b.setAttribute("aria-label", label);
      b.addEventListener("click", act);
      return b;
    };

    const cards = goals.map((g, i) => {
      const weeks = goalWeeks(g, games, state.at), played = weeks.filter(w => w.games), run = streak(weeks);
      const title = `${n.item(g.key)} on ${n.hero(g.hero)}`;
      const older = played.filter(w => w.i > 0);
      return el("li", "goal",
        goalTitle(n, g),
        el("span", "goal-streak", `Streak: ${plural(run, "week")} hit in a row`),
        el("ul", "goal-weeks", weekLine(weeks[0])),
        older.length ? el("details", "hpc-targets", el("summary", null, `Earlier weeks (${older.length})`),
          el("ul", "goal-weeks", ...older.map(weekLine))) : null,
        el("div", "goal-actions",
          button("Change", `Change goal: ${title}`, `goal-change-${i}`, () => {
            Object.assign(state, { auto: false, edit: i, hero: g.hero, key: g.key, minute: g.minute });
            redraw("#goal-hero");
          }),
          button("Remove", `Remove goal: ${title}`, `goal-remove-${i}`, () => {
            goals.splice(i, 1);
            Object.assign(state, { auto: true, edit: null });
            store();
            state.open = false;
            redraw(AFTER);
          })));
    });

    function form() {
      if (state.edit == null && goals.length >= MAX) return el("p", "faint", `You have ${MAX} goals. Change or remove one to set another.`);
      // A goal being changed keeps its own hero and item in the lists, also when these games have neither.
      const own = state.edit == null ? null : goals[state.edit];
      const picks = own && !heroes.includes(own.hero) ? [...heroes, own.hero] : heroes;
      if (!picks.length) return el("p", "faint", "A goal needs a hero with a known typical item time. Play a few games and check back.");
      const taken = new Set(goals.map(g => g.key));
      // Nothing the latest game's advice swaps out is suggested. A goal already set stays.
      const out = (hero, key) => state.latest.hero === hero && swapped(state.latest, state.said, key);
      const list = suggestions(R, state.games, state.habit, out);
      const ideas = list.filter(s => !taken.has(s.key) && picks.includes(s.hero));
      // Until the form is touched it follows the best suggestion, also when the kept games arrive.
      if (state.auto) Object.assign(state, { hero: ideas[0]?.hero ?? picks[0], key: null });
      if (!picks.includes(state.hero)) state.hero = picks[0];
      const items = heroItems(R, games, state.hero);
      const idea = ideas.find(s => s.hero === state.hero);
      if (idea) items[idea.key] = idea.minute;
      if (own?.hero === state.hero) items[own.key] ??= own.minute;
      const keys = Object.keys(items).sort((a, b) => n.item(a).localeCompare(n.item(b)));
      // No suggestion: the item and minute stay empty. "" is kept, so a minute already typed survives a redraw.
      if (state.key !== "" && !(state.key in items)) {
        const key = idea?.key ?? "";
        Object.assign(state, { key, minute: items[key] ?? "" });
      }
      const field = (label, input, id) => {
        input.id = id;
        const l = el("label", null, label);
        l.htmlFor = id;
        return el("div", "goal-field", l, input);
      };
      const select = (ids, name, value) => {
        const s = el("select", null, ...ids.map(id => {
          const o = el("option", null, name(id));
          o.value = String(id);
          return o;
        }));
        s.value = String(value);
        return s;
      };
      const hero = select(picks, n.hero, state.hero);
      hero.addEventListener("change", () => { Object.assign(state, { auto: false, hero: Number(hero.value), key: null }); redraw("#goal-hero"); });
      const item = select(["", ...keys], k => (k ? n.item(k) : "Choose an item"), state.key);
      item.required = true;
      item.addEventListener("change", () => { state.auto = false; state.key = item.value; state.minute = items[item.value] ?? ""; redraw("#goal-item"); });
      const minute = el("input");
      minute.type = "number";
      minute.min = 1;
      minute.max = MAX_MINUTE;
      minute.required = true;
      minute.value = String(state.minute);
      minute.addEventListener("input", () => { state.auto = false; state.minute = Number(minute.value); });
      const submit = el("button", "btn line", state.edit == null ? "Add goal" : "Save goal");
      submit.type = "submit";
      const f = el("form", "goal-form", field("Hero", hero, "goal-hero"), field("Item", item, "goal-item"),
        field("Buy it by (minute)", minute, "goal-minute"), submit,
        state.edit == null ? null : button("Cancel", "Cancel the change", "goal-cancel", () => { Object.assign(state, { auto: true, edit: null }); redraw(AFTER); }),
        idea?.key === state.key ? el("p", "faint goal-why", idea.why) : null,
        state.key ? el("p", "faint goal-typical", `Typical on this hero: ${items[state.key]} min.`) : null);
      f.addEventListener("submit", e => {
        e.preventDefault();
        const goal = { hero: state.hero, key: state.key, minute: state.minute };
        if (!state.key || !valid(goal)) return;
        if (state.edit == null) goals.push(goal);
        else goals[state.edit] = goal;
        Object.assign(state, { auto: true, edit: null });
        store();
        state.open = false;
        redraw(AFTER);
      });
      // A new goal's form is folded behind a button. "Change" shows the form itself.
      if (state.edit != null) return f;
      f.id = "goal-form";
      f.hidden = !state.open;
      const add = foldButton(f.id, "Add a goal", "Close", open => {
        state.open = open;
        f.hidden = !open;
        if (open) hero.focus();
      }, state.open);
      add.id = "goal-add";
      return el("div", "goal-add", add, f);
    }

    const week = weekChallenges(R.pos_minutes, games, state.at, 3);
    box.replaceChildren(...[el("h3", "hpc-title", "Timing goals"),
      challenges(n, week.length ? week : [null], state.latest, state.said),
      el("p", "faint hpc-lead", `Pick up to ${MAX} item times to work on. A week is Hit when you made the time in more than half of your games on that hero. A week with under 3 games gets no verdict.`),
      cards.length ? el("ul", "goal-list", ...cards) : null,
      form(),
      el("p", "faint hpc-note", state.saved ? "Your goals are saved on this device." : "Your goals couldn't be saved on this device, so they last until you leave the page."),
      el("p", "faint hpc-note", `${ABOUT} Weeks are 7 days counted back from today. Older weeks come from games saved on your visits, so some may be missing.`)].filter(Boolean));
  }

  function panel(root) {
    let box = root.querySelector("[data-goals]");
    if (!box) {
      box = el("div", "hpc goals");
      box.setAttribute("data-goals", "");
      (root.querySelector("[data-report-builds]") || root.querySelector("[data-report-games]")).before(box);
    }
    return box;
  }

  let run = 0, redraw = null, sync = null;
  // Another tab saved goals: take them over, or the next save here would drop them.
  window.addEventListener?.("storage", e => { if (e.key === KEY) sync?.(); });
  window.dotawpaGoalsSaid = said => redraw?.(said);   // report.js, once behind.js has drawn its line
  window.dotawpaGoals = async ({ results, D, R, data, root, compareGame, kept }) => {
    const box = panel(root), mine = ++run, n = names(D), at = data.week?.at ?? Math.floor(Date.now() / 1000);
    const slim = r => ({ start: r.game.start, hero: r.game.hero, position: r.game.position, buys: r.buys });
    box.hidden = !results.length;
    redraw = sync = null;
    if (!results.length) return;
    if (data.plan !== "premium") {
      const pool = root.querySelector("[data-pool]"), note = pool?.querySelector(".hpc-note");
      redraw = said => free(n, R, box, data, slim(results[0]), pool, note, said);
      redraw();
      return;
    }
    let storage = null, saved = false;
    try { storage = window.localStorage; storage.getItem(KEY); saved = true; } catch { /* blocked */ }
    const state = { storage, goals: loadGoals(storage), saved, games: results.map(slim), latest: slim(results[0]), at, edit: null, auto: true, habit: data.habit };
    const again = () => {
      const focus = box.contains(document.activeElement) && document.activeElement.id;
      founder(n, D, R, box, state);
      if (focus) box.querySelector(`#${focus}`)?.focus();
    };
    redraw = said => { state.said = said; again(); };
    sync = () => { Object.assign(state, { goals: loadGoals(storage), auto: true, edit: null }); again(); };
    founder(n, D, R, box, state);
    try {
      const reply = await kept;
      const history = reply?.ok ? await reply.clone().json() : null;
      if (mine !== run || !(history?.games?.length > results.length)) return;
      state.games = history.games.map(g => slim(compareGame(D, R, g)));
      again();
    } catch { /* offline or a hang: the latest games stay */ }
  };
})();
