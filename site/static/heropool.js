/* Hero pool coach on /me/ (premium feature 2): ranks your heroes and roles with a plain verdict.
   "Keep", "Fix the build", "Try another role", "Fine" or "Too few games". The maths is plain functions so node
   can test it (tests/heropool.test.mjs); the rest draws the panel.

   report.js calls window.dotawpaPool({ results, D, R, data, root, compareGame }) after it draws.
   results[i] = compareGame() for data.games[i]. D = /data/draft.json, R = /data/report.json
   (R.role_strength["hero:pos"] = [games, win rate %, low, high, home]). ΔW values are tenths, like draft.json.
   Premium: the games kept this patch from /api/history (up to 200), falling back to the /api/games list.
   Free: only the one timing target /api/games picked (data.target). */
"use strict";
(() => {
  if (typeof require === "function") require("./usual.js");
  const draft = typeof signedTenths === "function" ? { signedTenths } : require("./draft.js");

  const MIN_GAMES = 3;        // fewer games in a group → "Too few games"
  const KEEP_DW = 8;          // tenths: +0.8 average ΔW...
  const KEEP_FLAGS = 1 / 3;   // ...and fewer than a third of the compared buys flagged → Keep
  const FIX_FLAGS = 1 / 2;    // half or more flagged (or an average under 0) → Fix the build
  const EVEN = 50;            // win rate %: a role is "behind" when its interval tops out under this,
                              // and another role is "ahead" when its interval starts over it
  // Late flag: the same rule as the match report card (reportcard.js timingMiss), so the two never disagree.
  const OFF_MINUTES = 3, WINDOW = 8, OFF_DW = 5, CITE_BUYS = 100;

  const mean = list => (list.length ? list.reduce((s, v) => s + v, 0) / list.length : null);

  /* Minutes after its best ΔW window a buy was made, or null when it isn't flagged late.
     The window is the highest point with CITE_BUYS+ buys on the hero's curve (all roles) within WINDOW minutes
     of the usual minute (this position's from R.pos_minutes when there is one, else the hero's). */
  function lateBy(R, game, buy) {
    if (!buy.compared) return null;
    const points = (R.curves && R.curves.hero_item[`${game.hero}:${buy.key}`]) || [];
    if (!points.length) return null;
    const pos = usualRow(R.pos_minutes, game.hero, game.position, buy.key);
    const usual = pos ? pos[0] : buy.typical;
    if (Math.round(buy.minute) <= Math.round(usual)) return null;
    const solid = points.filter(p => p[2] >= CITE_BUYS && Math.abs(p[0] - usual) <= WINDOW);
    if (!solid.length) return null;
    const top = solid.reduce((a, b) => (b[1] > a[1] ? b : a));
    const here = points.reduce((a, b) => (Math.abs(b[0] - buy.minute) < Math.abs(a[0] - buy.minute) ? b : a));
    if (here[2] < CITE_BUYS) return null;
    const off = buy.minute - top[0];
    return off >= OFF_MINUTES && top[1] - here[1] >= OFF_DW ? off : null;
  }

  /* The other role on this hero that's clearly ahead (interval over EVEN), when this one is clearly behind. */
  function betterRole(R, hero, pos) {
    const rs = R.role_strength || {};
    const own = pos && rs[`${hero}:${pos}`];
    if (!own || own[3] >= EVEN) return null;
    let best = null;
    for (const p of ["1", "2", "3", "4", "5"]) {
      const row = rs[`${hero}:${p}`];
      if (String(pos) === p || !row || row[2] <= EVEN) continue;
      if (!best || row[1] > best.wr) best = { pos: Number(p), games: row[0], wr: row[1] };
    }
    return best && { own: { pos: Number(pos), games: own[0], wr: own[1] }, other: best };
  }

  /* The item with the most flagged buys in a group: late (minutes, games) or a same-job swap (the commonest one). */
  function worstItem(buys) {
    const byKey = new Map();
    for (const b of buys) {
      if (!byKey.has(b.key)) byKey.set(b.key, { key: b.key, games: new Set(), late: [], swaps: [] });
      const x = byKey.get(b.key);
      x.games.add(b.game);
      if (b.late != null) x.late.push(b);
      if (b.swap) x.swaps.push(b);
    }
    let pick = null;
    for (const x of byKey.values()) {
      const flagged = new Set([...x.late, ...x.swaps].map(b => b.game)).size;
      if (!flagged) continue;
      if (!pick || flagged > pick.flagged || (flagged === pick.flagged && x.games.size > pick.of)) {
        pick = { key: x.key, flagged, of: x.games.size, x };
      }
    }
    if (!pick) return null;
    const { x } = pick;
    if (x.late.length >= x.swaps.length) {
      return { key: x.key, kind: "late", times: new Set(x.late.map(b => b.game)).size, of: pick.of,
               minutes: Math.round(mean(x.late.map(b => b.late))) };
    }
    const common = [...x.swaps.reduce((m, b) => m.set(b.swap.key, (m.get(b.swap.key) || 0) + 1), new Map())]
      .sort((a, b) => b[1] - a[1])[0][0];
    const with_ = x.swaps.filter(b => b.swap.key === common);
    return { key: x.key, kind: "swap", other: common, times: new Set(with_.map(b => b.game)).size, of: pick.of,
             score: Math.round(mean(with_.map(b => b.swap.score))), small: with_.some(b => b.swap.small) };
  }

  /* The verdict for one group, in the spec's order. */
  function verdict(g) {
    if (g.games < MIN_GAMES) return "few";
    if (g.role) return "role";
    if (!g.compared) return "unknown";
    if (g.average >= KEEP_DW && g.flagShare < KEEP_FLAGS) return "keep";
    if (g.average < 0 || g.flagShare >= FIX_FLAGS) return "fix";
    return "fine";
  }

  /* compareGame() results → one group per hero + position (null position: "any role"), most played first. */
  function poolGroups(R, results) {
    const groups = new Map();
    results.forEach((r, i) => {
      const g = r.game, k = `${g.hero}:${g.position || 0}`;
      if (!groups.has(k)) groups.set(k, { hero: g.hero, pos: g.position || null, games: 0, wins: 0, buys: [], core: [] });
      const x = groups.get(k);
      x.core.push(r.buys);
      x.games += 1; x.wins += g.won ? 1 : 0;
      for (const b of r.compared) x.buys.push({ ...b, game: i, late: lateBy(R, g, b) });
    });
    return [...groups.values()].map(x => {
      const flagged = x.buys.filter(b => b.swap || b.late != null).length;
      const out = { hero: x.hero, pos: x.pos, games: x.games, wins: x.wins, compared: x.buys.length,
                    average: x.buys.length ? Math.round(mean(x.buys.map(b => b.score))) : null, flagged,   // judged as printed
                    flagShare: x.buys.length ? flagged / x.buys.length : 0,
                    small: x.buys.some(b => b.small), role: betterRole(R, x.hero, x.pos), worst: worstItem(x.buys),
                    targets: x.pos ? timingTargets(R.pos_minutes, x.hero, x.pos, x.core, OFF_MINUTES) : [] };
      return { ...out, verdict: verdict(out) };
    }).sort((a, b) => b.games - a.games || b.wins - a.wins || a.hero - b.hero || (a.pos || 9) - (b.pos || 9));
  }

  /* The hero's "Fix the build" row that says to swap this item, or null. "Before you queue" (report.js) says the same. */
  const poolFix = (R, results, hero, key) => poolGroups(R, results)
    .find(g => g.hero === hero && g.verdict === "fix" && g.worst?.kind === "swap" && g.worst.key === key)?.worst || null;

  /* That swap in words, for the pool row and the queue card. dw draws the ΔW number. */
  function swapWords(D, w, dw) {
    const name = key => (D.items[key] || [key])[0];
    return [`${name(w.key)}: ${name(w.other)} does the same job and was linked to a bigger ΔW (`, dw(w.score),
            `) in ${w.times} of ${w.of} ${w.of === 1 ? "game" : "games"}.`];
  }

  /* The kept games from /api/history when it has more than the latest ones, else null (403, 503, offline). */
  async function keptGames(get, latest) {
    try {
      const r = await get();
      if (!r.ok) return null;
      const h = await r.json();
      return h.games && h.games.length > latest ? h.games : null;
    } catch {
      return null;
    }
  }

  if (typeof module !== "undefined") module.exports = { lateBy, betterRole, worstItem, verdict, poolGroups, poolFix, swapWords, roleHref, keptGames };
  if (typeof window === "undefined") return;
  window.dotawpaPoolMaths = { poolFix, swapWords };   // report.js, at draw time

  /* ---- drawing ---- */
  function el(tag, cls, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
  }
  const dwText = v => el("b", v > 0 ? "dw helps" : v < 0 ? "dw hurts" : "dw", draft.signedTenths(v));
  const LABEL = { keep: "Keep", fix: "Fix the build", role: "Try another role", fine: "Fine", few: "Too few games",
                  unknown: "Not enough data" };
  const plural = (n, one, many) => `${n.toLocaleString("en-GB")} ${n === 1 ? one : many}`;
  const posText = p => (p ? `pos ${p}` : "any role");

  /* "Battle Fury: usual 15.7 min, you 19 (5 games)", then Late (triangle + word) or On time. */
  function targetLine(D, t) {
    const trend = t.recent != null ? ` Last 5 games ${t.recent}, earlier ${t.earlier}.` : "";
    return el("li", t.late ? "hpc-target late" : "hpc-target",
      el("span", null, el("b", null, (D.items[t.key] || [t.key])[0]),
        `: usual ${t.usual} min, you ${t.you} (${plural(t.games, "game", "games")}).${trend}`),
      el("span", "hpc-mark", t.late ? "Late" : "On time"));
  }

  function targetsView(D, list) {
    if (!list.length) return null;
    const late = list.filter(t => t.late).length;
    return el("details", "hpc-targets",
      el("summary", null, `Your timing targets: ${plural(list.length, "item", "items")}${late ? `, ${late} late` : ""}`),
      el("ul", null, ...list.map(t => targetLine(D, t))));
  }

  function rowsView(D, R, groups) {
    const H = new Map(D.heroes.map(h => [h[0], { name: h[1], slug: h[2], img: h[3] }]));
    const hero = id => H.get(id) || { name: "Unknown hero", slug: "", img: "data:," };
    const item = key => (D.items[key] || [key])[0];
    const small = on => (on ? el("span", "rg-small", "smaller sample") : null);
    const builds = g => [`Your builds were linked to `, dwText(g.average), " on average against your enemies"];

    function why(g) {
      const h = hero(g.hero);
      if (g.verdict === "few") return [`Not enough games here to judge yet: ${MIN_GAMES}+ needed.`];
      if (g.verdict === "unknown") return [`None of your buys here have enough data on ${h.name} to compare.`];
      if (g.verdict === "role") {
        const { own, other } = g.role;
        const link = el("a", null, `${h.name} pos ${other.pos} builds`);
        link.href = roleHref(R, h.slug, g.hero, other.pos);
        return [`${h.name} wins ${own.wr.toFixed(1)}% at pos ${own.pos} in our data (${plural(own.games, "game", "games")}), ` +
                `${other.wr.toFixed(1)}% at pos ${other.pos} (${plural(other.games, "game", "games")}). `, link, "."];
      }
      const flagged = `${g.flagged} of ${plural(g.compared, "buy", "buys")} ${g.flagged === 1 ? "was" : "were"} flagged (late, or a same-job item did better)`;
      if (g.verdict === "keep") return [...builds(g), g.flagged ? `, and only ${flagged}.` : ", and none were flagged."];
      // The item flagged most often, in words, or null.
      const worst = () => {
        const w = g.worst;
        if (!w) return null;
        const games = `in ${w.times} of ${plural(w.of, "game", "games")}`;
        return w.kind === "late" ? [`${item(w.key)} ${w.minutes} min late ${games} (after its best ΔW window on ${h.name}, all roles). `]
          : [...swapWords(D, w, dwText), " "];
      };
      if (g.verdict === "fix") {
        const link = el("a", null, `See the ${h.name} ${posText(g.pos)} build`);
        link.href = roleHref(R, h.slug, g.hero, g.pos);
        return [...(worst() || [...builds(g), ". "]), link, "."];
      }
      // Fine: a decent average with a third or more flagged, or a small average.
      const most = g.flagged ? ["Most often: ", ...worst()] : [];
      if (g.average >= KEEP_DW) return [...builds(g), `, but ${flagged}. `, ...most];
      return [...builds(g), g.flagged ? `: no clear gain or loss, and ${flagged}. ` : ": no clear gain or loss. ", ...most];
    }

    return groups.map(g => {
      const h = hero(g.hero);
      const pic = el("img");
      pic.src = h.img; pic.alt = ""; pic.width = 64; pic.height = 36; pic.loading = "lazy";
      const sample = `Based on ${g.games} of your games, ${g.wins} won` +
        (g.compared ? ` · ${plural(g.compared, "buy", "buys")} compared` : "");
      const text = el("div", "hpc-text", el("b", null, `${h.name} `, el("span", "faint", posText(g.pos))),
        el("span", "hpc-why", ...why(g)), el("span", "faint hpc-sample", sample, " ", small(g.small && g.verdict !== "few")), targetsView(D, g.targets));
      return el("li", `hpc-row ${g.verdict}`, pic, text, el("span", `hpc-verdict ${g.verdict}`, LABEL[g.verdict]));
    });
  }

  const LEAD = "Your heroes and roles, most played first, judged on how your item builds did against the data, plus where " +
    "another role on that hero is clearly ahead. It judges builds and roles, not how you played.";
  const NOTE = `A buy is flagged when an item for the same job was linked to a bigger ΔW against the same enemies, or when it ` +
    `came ${OFF_MINUTES}+ min after that item's best ΔW window on the hero. Keep: +${KEEP_DW / 10}% or more on average and under a third ` +
    `flagged. Fix the build: under 0 on average, or half or more flagged. Try another role: this role's win rate range in our data ` +
    `stays under ${EVEN}% and another role's stays over it. Timing curves cover the hero in all roles.`;

  const USUAL = `Usual is the typical minute others buy it on that hero and position, not a proven best time. `;
  const LATE = `Late: your middle minute is ${OFF_MINUTES}+ min after it. `, NEEDS = "Items need 3+ of your games.";

  function panel(root) {
    let box = root.querySelector("[data-pool]");
    if (!box) {
      box = el("div", "hpc");
      box.setAttribute("data-pool", "");
      const builds = root.querySelector("[data-report-builds]") || root.querySelector("[data-report-games]");
      builds.before(box);
    }
    return box;
  }

  /* Free plan: no second upsell (the report's founders box already lists the coach), only the one timing target
     the server picked. No target: the panel stays hidden. */
  function free(D, box, t) {
    const hero = t && D.heroes.find(h => h[0] === t.hero);
    box.replaceChildren(...(hero ? [el("h3", "hpc-title", "Your timing target"),
      el("p", "faint hpc-lead", `Your most played hero: ${hero[1]} ${posText(t.pos)}.`),
      el("ul", "hpc-free", targetLine(D, t)), 
      el("p", "faint hpc-note", USUAL, t.late && el("span", "hpc-late", LATE), NEEDS)] : []));
    box.hidden = !hero;
  }

  function show(D, R, box, results, source) {
    const groups = poolGroups(R, results), rows = rowsView(D, R, groups), list = el("ul", "hpc-rows", ...rows);
    list.id = "hpc-rows";
    // Over 6 heroes: the first 5, the rest behind the button. It stays open when the kept games redraw the list.
    const open = !!box.querySelector('.fold[aria-expanded="true"]');
    const hide = on => rows.forEach((li, i) => { li.hidden = !on && i >= 5; });
    let more = null;
    if (rows.length > 6) {
      hide(open);
      more = foldButton(list.id, `Show all ${rows.length}`, "Show fewer", hide, open);
    }
    box.replaceChildren(el("h3", "hpc-title", "Your hero pool"), el("p", "faint hpc-lead", LEAD),
      el("p", "faint hpc-source", source), ...[list, more].filter(Boolean),
      el("details", "hpc-targets", el("summary", null, "How the coach decides"), el("p", "faint hpc-note", NOTE),
        groups.some(g => g.targets.length) ? el("p", "faint hpc-note", USUAL + LATE + NEEDS) : null));
    box.hidden = !groups.length;
    window.dotawpaNewHero?.(D, R, box, results.map(r => r.game));   // founders: heroes to add (newhero.js)
  }

  let run = 0;
  window.dotawpaPool = async ({ results, D, R, data, root, compareGame, kept: reply }) => {
    const box = panel(root), mine = ++run;
    if (data.plan !== "premium") { free(D, box, data.target); return; }
    show(D, R, box, results, `From your latest ${plural(results.length, "analysed game", "analysed games")}.`);
    const kept = await keptGames(async () => (await reply).clone(), results.length);   // report.js asked
    if (!kept || mine !== run) return;   // the latest games above stay
    show(D, R, box, kept.map(g => compareGame(D, R, g)),
      `From ${plural(kept.length, "analysed game", "analysed games")} we've kept for you this patch (up to 200). The graded games on this page are your latest ${results.length}.`);
  };
})();
