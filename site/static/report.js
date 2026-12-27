/* "Your games" report on /me/. The maths is plain functions so node can test it
   (tests/report.test.mjs); the rest draws the page.

   D = /data/draft.json (the counter build tool's ΔW per hero + item, with enemy adjustments),
   R = /data/report.json (site/report_data.py), game = one entry from /api/games.
   ΔW values are tenths of a win chance point, like draft.json. */
"use strict";
(() => {
  if (typeof require === "function") require("./usual.js");
  const draft = typeof scoreDraft === "function" ? { scoreDraft, signedTenths, myHeroes, enemyParts, groupRows, topItems } : require("./draft.js");

  const PART_SECONDS = 180;   // a part built straight into its bigger item shows as the bigger item (site rule)
  const MIN_GAP = 5;          // tenths: a smaller difference isn't worth pointing out
  const COST_RANGE = [0.6, 1.25];  // a swap has to be a similar price...
  const MINUTE_RANGE = 5;     // ...that players on this hero usually buy around then, for a similar job
  const CITE_BUYS = 100;      // an enemy adjustment is only shown with this many buys behind it
  const LATE_MINUTES = 3;
  const DW_SD = 116;          // tenths: spread of one buy's ΔW; the noise of an enemy adjustment comes from it
  const NOISE_TIMES = 3;      // the best of ~20 items is picked, so twice the noise passes by luck too often
  // Items that build into another but that players finish and use as they are. Any other such item is never named.
  const KEEP_PARTS = new Set(["ancient_janggo", "armlet", "basher", "blink", "cyclone", "diffusal_blade", "dragon_lance",
    "echo_sabre", "force_staff", "heavens_halberd", "helm_of_the_dominator", "invis_sword", "lesser_crit", "maelstrom",
    "mekansm", "meteor_hammer", "orchid", "phylactery", "rod_of_atos", "specialists_array", "travel_boots",
    "ultimate_scepter", "vanguard", "veil_of_discord", "vladmir", "witch_blade"]);
  const SAME_VISIT = 6 * 60 * 60;

  /* The player's core item buys in this game, in order. */
  function coreBuys(D, R, game) {
    const buys = game.buys
      .map(([id, t], i) => ({ key: R.ids[String(id)], t, lead: game.leads?.[i] }))
      .filter(b => b.key && D.items[b.key]);
    return buys.filter(b => !buys.some(big =>
      (R.parts[big.key] || []).includes(b.key) && big.t >= b.t && big.t - b.t <= PART_SECONDS));
  }

  /* Hero + item scores against these enemies, only where the sample is big enough. */
  function eligibleScores(D, R, hero, enemies, pos) {
    return new Map(draft.scoreDraft(D, hero, enemies, pos)
      .filter(r => r.n >= R.min_hero_buys && (D.item_all[r.key] || [0, 0])[1] >= R.min_item_buys)
      .map(r => [r.key, r]));
  }

  /* A curve point's minute: its bin when the data has one ([low, high|null]), else its median. */
  function boughtAt(minute, edge) {
    if (!edge) return `around ${Math.round(minute)} min`;
    return edge[1] == null ? `at ${edge[0]}+ min` : `at ${edge[0]}-${edge[1]} min`;
  }

  /* The timing curve point nearest the minute bought, and the curve's highest point. Points: [minute, dW, buys, edge?]. */
  function timing(R, hero, key, minute) {
    const own = R.curves.hero_item[`${hero}:${key}`];
    const points = own || R.curves.item[key];
    if (!points || !points.length) return null;
    const near = points.reduce((a, b) => (Math.abs(b[0] - minute) < Math.abs(a[0] - minute) ? b : a));
    const solid = points.filter(p => p[2] >= CITE_BUYS);
    const top = solid.length ? solid.reduce((a, b) => (b[1] > a[1] ? b : a)) : null;
    const at = p => ({ minute: p[0], dw: p[1], ...(p[3] && { edge: p[3] }) });
    return { onHero: !!own, here: at(near), top: top && at(top) };
  }

  /* An item for the same job that the player didn't get, linked to a bigger ΔW against the same enemies, or null.
     An item with no job listed (config/item_roles.json) is never swapped: no swap beats a strange one. */
  function swapFor(D, R, scores, buy, owned) {
    const cost = D.items[buy.key][2] || 0;
    const role = R.roles[buy.key];
    if (!role) return null;
    let best = null;
    for (const r of scores.values()) {
      const price = D.items[r.key][2] || 0;
      if (r.tier === null || owned.has(r.key) || R.roles[r.key] !== role) continue;   // never one the counter build wouldn't list
      if ((R.parts[r.key] || []).includes(buy.key)) continue;   // an upgrade of it isn't a swap
      if (price < cost * COST_RANGE[0] || price > cost * COST_RANGE[1]) continue;
      if (Math.abs(r.minute - buy.minute) > MINUTE_RANGE) continue;
      if (r.score - buy.score < MIN_GAP) continue;
      if (!best || r.score > best.score) best = r;
    }
    return best && { key: best.key, score: best.score, gap: best.score - buy.score, typical: best.minute,
                     small: best.n < R.small_hero_buys };
  }

  function compareGame(D, R, game) {
    const core = coreBuys(D, R, game);
    const scores = eligibleScores(D, R, game.hero, game.enemies);
    const owned = new Set(core.flatMap(b => [b.key, ...(R.parts[b.key] || [])]));
    const buys = core.map(b => {
      const minute = Math.max(0, b.t / 60), s = scores.get(b.key);
      if (!s) return { key: b.key, minute, compared: false };
      const usual = usualRow(R.pos_minutes, game.hero, game.position, b.key);
      const { tags, rest } = draft.enemyParts(s, CITE_BUYS);
      const buy = { key: b.key, minute, compared: true, score: s.score, base: s.base, n: s.n,
                    typical: usual ? usual[0] : s.minute,   // this position's usual minute, else all roles
                    small: s.n < R.small_hero_buys,
                    adj: tags, rest,
                    timing: timing(R, game.hero, b.key, minute) };
      buy.swap = swapFor(D, R, scores, buy, owned);
      return buy;
    });
    const compared = buys.filter(b => b.compared);
    const worst = compared.filter(b => b.swap).sort((a, b) => b.swap.gap - a.swap.gap)[0] || null;
    const top = compared.slice().sort((a, b) => b.score - a.score)[0] || null;
    return { game, buys, compared, worst, best: top && top !== worst && top.score > 0 ? top : null };
  }

  /* The item the data favours on your hero and role (row.hero, row.pos) against one enemy (row {id, n, hero, pos}),
     or null. Scored as the counter build page does for those picks, and only from its top 3, so the two agree: the first
     there whose enemy lift is clear (CITE_BUYS behind it, MIN_GAP or more, over NOISE_TIMES its noise, shrunk by
     draft.json's k_enemy as the lift is). Never a part of a bigger item unless it is in KEEP_PARTS. No role, or no
     per-role numbers (D.roles), names nothing. games (founders only) adds in how many of your games on that hero
     against them you bought it. */
  function enemyPlan(D, R, row, games) {
    if (row.n < 3 || !row.hero || !row.pos || !D.roles) return null;
    const parts = new Set(Object.values(R.parts).flat());
    const lift = r => r.adj[0].v;
    const noise = r => DW_SD * Math.sqrt(r.adj[0].n) / (r.adj[0].n + D.method.k_enemy);
    const page = draft.groupRows(draft.scoreDraft(D, row.hero, [row.id], String(row.pos))).best;
    const best = draft.topItems(page).find(r => (!parts.has(r.key) || KEEP_PARTS.has(r.key))
      && r.adj[0].n >= CITE_BUYS && lift(r) >= MIN_GAP && lift(r) > NOISE_TIMES * noise(r));
    if (!best) return null;
    const plan = { hero: row.hero, key: best.key };
    if (!games) return plan;
    const mine = games.filter(g => g.hero === row.hero && g.enemies?.includes(row.id) && g.buys.length);
    return { ...plan, of: mine.length, bought: mine.filter(g => g.buys.some(([id]) => R.ids[String(id)] === best.key)).length };
  }

  const mean = list => (list.length ? list.reduce((s, v) => s + v, 0) / list.length : 0);

  function summarize(results) {
    const buys = results.flatMap(r => r.compared.map(b => ({ ...b, hero: r.game.hero })));
    const group = (list, id) => {
      const out = new Map();
      for (const x of list) { const k = id(x); if (!out.has(k)) out.set(k, []); out.get(k).push(x); }
      return [...out.values()];
    };
    const items = group(buys, b => b.key).map(g => ({
      key: g[0].key, times: g.length, score: mean(g.map(b => b.score)), late: mean(g.map(b => b.minute - b.typical)),
      small: g.some(b => b.small),
    }));
    return {
      games: results.length,
      wins: results.filter(r => r.game.won).length,
      comparedGames: results.filter(r => r.compared.length).length,
      buys: buys.length,
      average: mean(buys.map(b => b.score)),
      swappable: buys.filter(b => b.swap).length,
      late: mean(buys.map(b => b.minute - b.typical)),
      strongest: items.filter(i => i.score > 0).sort((a, b) => b.score - a.score || b.times - a.times).slice(0, 3),
      swaps: group(buys.filter(b => b.swap), b => `${b.hero}:${b.key}:${b.swap.key}`)
        .filter(g => g.length > 1)
        .map(g => ({ hero: g[0].hero, key: g[0].key, other: g[0].swap.key, times: g.length, gap: mean(g.map(b => b.swap.gap)),
                     small: g.some(b => b.small || b.swap.small) }))
        .sort((a, b) => b.times - a.times || b.gap - a.gap).slice(0, 3),
      slow: items.filter(i => i.times > 1 && i.late >= LATE_MINUTES).sort((a, b) => b.late - a.late).slice(0, 3),
    };
  }

  /* "Your builds vs ΔW": the core items bought on each hero across these games, next to the hero's ΔW
     (the hero page number, D.hero) and the average enemy-adjusted ΔW the game cards show. The verdict uses
     those same scores and swaps, so it never calls a buy "good" that a card above flagged with a swap.
       good: average ΔW against your enemies GOOD_BUY or more, and no swap in any game.
       weak: average ΔW below 0, or under GOOD_BUY with a same-job swap in at least half the games it was bought in.
       ok:   everything in between. unknown: too few buys on the hero to compare. */
  const GOOD_BUY = 10;        // tenths: +1.0
  const BUILD_ITEMS = 10;     // per hero, the most-bought first

  function buildsByHero(D, R, results) {
    const heroes = new Map();
    for (const r of results) {
      const h = r.game.hero;
      if (!heroes.has(h)) heroes.set(h, { hero: h, games: 0, wins: 0, items: new Map() });
      const g = heroes.get(h);
      g.games += 1; g.wins += r.game.won ? 1 : 0;
      const seen = new Set();
      for (const b of r.buys) {
        if (seen.has(b.key)) continue;
        seen.add(b.key);
        if (!g.items.has(b.key)) g.items.set(b.key, []);
        g.items.get(b.key).push(b);
      }
    }
    return [...heroes.values()].map(g => {
      const items = [...g.items.entries()].map(([key, buys]) => {
        const compared = buys.filter(b => b.compared);
        const row = (D.hero[g.hero] || {})[key];
        const out = { key, times: buys.length, minute: mean(buys.map(b => b.minute)),
                      heroDw: row ? row[0] : null, compared: compared.length };
        if (!compared.length) return { ...out, verdict: "unknown" };
        const swaps = compared.filter(b => b.swap);
        const common = group => [...group.reduce((m, b) => m.set(b.swap.key, (m.get(b.swap.key) || 0) + 1), new Map())]
          .sort((a, b) => b[1] - a[1])[0];
        const top = swaps.length ? common(swaps) : null;
        const score = mean(compared.map(b => b.score));
        const swap = top && { key: top[0], times: top[1],
                              score: mean(swaps.filter(b => b.swap.key === top[0]).map(b => b.swap.score)) };
        const shown = Math.round(score);   // judged as printed
        const verdict = shown < 0 || (shown < GOOD_BUY && swaps.length * 2 >= compared.length) ? "weak"
          : shown >= GOOD_BUY && !swaps.length ? "good" : "ok";
        return { ...out, score, typical: mean(compared.map(b => b.typical)), n: compared[0].n,
                 small: compared.some(b => b.small), swap, verdict };
      }).sort((a, b) => b.times - a.times || (b.score ?? -1e9) - (a.score ?? -1e9));
      return { hero: g.hero, games: g.games, wins: g.wins, items: items.slice(0, BUILD_ITEMS),
               more: Math.max(0, items.length - BUILD_ITEMS) };
    }).sort((a, b) => b.games - a.games);
  }

  /* "3 min later than", "2 min earlier than", "about when" */
  function paceText(diff) {
    const m = Math.round(Math.abs(diff));
    return m < 1 ? "about when" : `${m} min ${diff > 0 ? "later" : "earlier"} than`;
  }

  /* The compact minute timeline on each game card: where each buy sits (0–100 % of the game), its pace against
     the usual minute on the hero ("late" LATE_MINUTES+ later, "ok", or "na" when not compared), and a lane so
     buys close together stack instead of overlapping (as many lanes as it takes). gap is in % of the track: 10% of
     the narrowest one (about 550px) is wider than the widest label. */
  function timelineMarks(game, buys, gap = 10) {
    const end = Math.max((game.duration || 0) / 60, ...buys.map(b => b.minute), 1);
    const lanes = [];
    return buys.map(b => {
      const x = Math.min(100, (b.minute / end) * 100);
      let lane = lanes.findIndex(last => x - last >= gap);
      if (lane < 0) lane = lanes.length;
      lanes[lane] = x;
      const diff = b.compared ? Math.round(b.minute) - Math.round(b.typical) : null;   // as shown, in whole minutes
      return { key: b.key, minute: b.minute, x, lane, diff, pace: diff == null ? "na" : diff >= LATE_MINUTES ? "late" : "ok" };
    });
  }

  /* /draft/ filled in with this game's hero, enemies and role, or null without a known hero and at least one known
     enemy. Games carry hero ids, the draft page reads slugs. Opening it spends nothing: that waits for Go. */
  function counterLink(D, game) {
    const slugs = new Map(D.heroes.map(h => [h[0], h[2]]));
    const hero = slugs.get(game.hero);
    const vs = (game.enemies || []).map(id => slugs.get(id)).filter(Boolean);
    if (!hero || !vs.length) return null;
    const p = new URLSearchParams({ hero, vs: vs.join(",") });
    if (game.position) p.set("pos", game.position);
    return `/draft/?${p}`;
  }

  // The "Playing now" link for the most played hero in these games (a tie goes to the newest), or null.
  function playingLink(D, results) {
    const played = new Map();
    for (const r of results) played.set(r.game.hero, (played.get(r.game.hero) || 0) + 1);
    const [top] = [...played].sort((a, b) => b[1] - a[1]);
    const hero = top && D.heroes.find(h => h[0] === top[0]);
    return hero ? { href: `/draft/?hero=${hero[2]}`, text: `Playing ${hero[1]} now? See what to buy next` } : null;
  }

  /* The fold's title. row is the most lost to enemy (usual.js sorts by losses), so the number is losses. */
  function enemyTitle(name, row, count) {
    const lost = row.n - row.won;
    return `Enemies you keep meeting${count ? ` (${count})` : ""}: ` +
      (lost ? `most lost to ${name}, ${lost} ${lost === 1 ? "time" : "times"}` : "no losses to them yet");
  }

  /* "Enemies you keep meeting": for each row {id, n}, the recent hero with the best public matchup into it (draft.js
     myHeroes over C = compare-data.json; null: no pair with enough games), the enemy's matchups page (null: unknown
     hero) and a /draft/ link. The link has no role, so /draft/ only fills the picks: no build is drawn, no free one spent. */
  function enemyLines(D, C, rows, games) {
    return rows.map(row => {
      const top = C && draft.myHeroes(C, games, [row.id])[0];
      const slug = D.heroes.find(h => h[0] === row.id)?.[2];
      const [n, wr] = (top && C.h2h[`${top.id}|${row.id}`]) || [];
      const best = top ? { id: top.id, games: n, wr, usual: C.heroes[top.id][3] } : null;
      const href = !slug ? null : (best && counterLink(D, { hero: best.id, enemies: [row.id] })) || `/draft/?vs=${slug}`;
      return { ...row, best, href, page: slug ? `/heroes/${slug}/matchups/` : null };
    });
  }

  // A missing or junk start time gives "" and drops out of the line, separator and all.
  const date = t => {
    const d = new Date(t * 1000);
    return t > 0 && !isNaN(d) ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "";
  };
  const meta = (start, ...rest) => [date(start), ...rest].filter(Boolean).join(" · ");

  // A link or address that points at a game opens its fold and brings it into view. Any other hash does nothing.
  function openGame(doc, hash) {
    const card = /^#game-\d+$/.test(hash) && doc.querySelector(hash);
    if (!card) return;
    const fold = card.querySelector(":scope > .rg-fold");
    if (fold) fold.open = true;
    const earlier = card.closest?.(".rg-earlier");
    if (earlier) earlier.open = true;
    card.scrollIntoView();
  }

  const gamesWord = n => `${n} ${n === 1 ? "game" : "games"}`;

  const ofText = c => `${c.late}\u00a0of\u00a0${c.of}`;   // never split over two lines

  /* The "Your week" blocks, note and item line from a weekSummary, or null: nothing to show. Counts only, never a verdict. */
  function weekLines(s, itemName) {
    const { last, before } = s;
    if (!last.games && (before ? !before.games : s.why !== "games")) return null;
    const side = (label, w) => ({ label, games: w.games ? gamesWord(w.games) : "no games", won: w.games ? `${w.won} won` : "" });
    const weeks = [side(s.lastCut === "games" ? "Your latest games" : s.lastCut ? "Since the patch" : "Last 7 days", last)];
    if (before) weeks.push(side("7 days before", before));
    const note = before ? ""
      : s.lastCut === "games" ? "All in the last 7 days, so the week before isn't shown."
      : s.why === "games" ? "From your latest 20 games, so the week before isn't shown."
      : "The week before goes back past this patch, so it isn't shown.";
    const { last: now, before: then } = s.habit || {};
    const habit = now && itemName ? `${itemName} late ${ofText(now)}${then ? ` (before: ${ofText(then)})` : ""}` : "";
    return { weeks, note, habit };
  }

  /* One item's {late, of} over these games: late = LATE_MINUTES+ whole minutes after the usual one. */
  function itemCounts(D, R, games) {
    const out = new Map();
    for (const g of games) {
      const seen = new Set();
      for (const b of coreBuys(D, R, g)) {
        const usual = usualRow(R.pos_minutes, g.hero, g.position, b.key);
        if (!usual || seen.has(b.key)) continue;
        seen.add(b.key);
        const id = `${g.hero} ${b.key}`, c = out.get(id) || { hero: g.hero, key: b.key, late: 0, of: 0 };
        out.set(id, c);
        c.of += 1;
        if (Math.round(Math.max(0, b.t / 60)) - Math.round(usual[0]) >= LATE_MINUTES) c.late += 1;
      }
    }
    return [...out.values()];
  }

  /* Founders: one item's count across heroes, for the card's habit line. */
  const oneItem = (D, R, key) => games => itemCounts(D, R, games).filter(c => c.key === key)
    .reduce((s, c) => ({ late: s.late + c.late, of: s.of + c.of }), { late: 0, of: 0 });

  /* Founders: every whole week with games, and in it each hero's core items bought in 3+ games. */
  function weekRows(D, R, games, week) {
    return weekList(games, week.at, week.full, week.patch).map((w, i) => ({
      i, from: w.from, to: w.to, cut: w.cut, games: w.games.length, won: w.games.filter(g => g.won).length,
      items: itemCounts(D, R, w.games).filter(c => c.of >= 3).sort((a, b) => a.hero - b.hero || b.of - a.of),
    })).filter(w => !w.cut && w.games);
  }

  /* Does this game's advice swap the item out? A buy with a same-job swap, or `said`: the item its "behind or ahead"
     line (behind.js) favours another one over. Such an item is neither praised nor pushed. */
  const swappedOut = (buys, said, key) => key === said || buys.some(b => b.key === key && b.swap);

  /* "Before you queue": the 3 most played heroes (3+ games; a tie goes to the newest) and one thing to do on each:
     the item furthest behind its usual minute (usual.js timingTargets, as the goal and hero pool boxes), else the item
     against an enemy from the enemy box (rows) lost to more than beaten, else neither. games: newest first.
     target: the free plan's one target (data.target); founders pass null and it is worked out here.
     fix (founders): the hero pool says to swap the late item, so the card says that and not "buy it sooner".
     An item the latest game swaps out (swappedOut) gets no "buy it sooner" either, unless fix already says the swap. */
  function queueHeroes(D, R, games, rows, target, founder, said) {
    const heroes = new Map();
    for (const g of games) {
      const h = heroes.get(g.hero) || { hero: g.hero, games: 0, wins: 0 };
      heroes.set(g.hero, h);
      h.games += 1;
      h.wins += g.won ? 1 : 0;
    }
    const latest = games.find(g => g.buys);   // free: locked rows carry no buys
    let latestBuys;   // worked out only when a late item needs them
    const pool = typeof window === "undefined" ? require("./heropool.js") : window.dotawpaPoolMaths;
    return [...heroes.values()].filter(h => h.games >= 3).sort((a, b) => b.games - a.games).slice(0, 3).map(h => {
      const own = games.filter(g => g.hero === h.hero);
      // The role played most on this hero, ties as the hero pool orders its rows. Free: locked rows carry none.
      const roles = [1, 2, 3, 4, 5].map(pos => { const at = own.filter(g => g.position === pos);
        return { pos, n: at.length, won: at.filter(g => g.won).length }; }).sort((a, b) => b.n - a.n || b.won - a.won);
      const fixFor = key => founder && pool?.poolFix(R, own.map(g => compareGame(D, R, g)), h.hero, key);
      h.pos = target?.hero === h.hero ? target.pos : roles[0].n ? roles[0].pos : null;
      const late = (founder ? [...new Set(own.map(g => g.position).filter(Boolean))].flatMap(pos =>
        timingTargets(R.pos_minutes, h.hero, pos, own.filter(g => g.position === pos).map(g =>
          coreBuys(D, R, g).map(({ key, t }) => ({ key, minute: Math.max(0, t / 60) }))), LATE_MINUTES))
        : target?.hero === h.hero ? [target] : [])
        .filter(t => t.late && D.items[t.key]
          && !(latest?.hero === h.hero && swappedOut(latestBuys ||= compareGame(D, R, latest).buys, said, t.key) && !fixFor(t.key)))
        .sort((a, b) => (b.you - b.usual) - (a.you - a.usual))[0];
      const fix = late && fixFor(late.key);
      if (late) return fix ? { ...h, late, fix } : { ...h, late };
      for (const row of rows) {
        if (row.hero !== h.hero || row.n - row.won <= row.won) continue;
        const plan = enemyPlan(D, R, row);
        if (plan) return { ...h, enemy: { id: row.id, n: row.n, lost: row.n - row.won, key: plan.key } };
      }
      return h;
    });
  }

  // Under the queue card: free only, when a hero has no line. An ended member has the note above the report instead.
  const queueNote = (picks, founder, ended) => !founder && !ended && picks.some(p => !p.late && !p.enemy)
    ? "Founders get a tip for each of these heroes when their games show one." : null;

  /* A box redrawn from the longer history takes the old one's place, open state and id (the jump link's target). */
  function swap(box, next) {
    next.id = box.id;
    next.open = box.open;
    box.replaceWith(next);
  }

  /* /data/changes.json (site/changes.py) for the player's own heroes, most played first (a tie: newest game).
     Free gets the most played one that has changes. null = no box: none of theirs, or not the expected file. */
  function changeRows(D, changes, games, founder) {
    if (!/^\d{4}-\d\d-\d\d$/.test(changes?.old) || !changes.heroes) return null;
    const played = new Map();
    [...games].sort((a, b) => b.start - a.start).forEach(g => played.set(g.hero, (played.get(g.hero) || 0) + 1));
    const heroes = [...played].sort((a, b) => b[1] - a[1]).flatMap(([hero]) => {
      const items = ["up", "down"].flatMap(way => {
        const list = changes.heroes[hero]?.[way];
        return (Array.isArray(list) ? list : []).filter(c => Array.isArray(c) && D.items[c[0]] && Number.isFinite(c[1]) && Number.isFinite(c[2]))
          .map(([key, old, now]) => ({ key, old, now, way }));
      });
      return items.length ? [{ hero, items }] : [];
    });
    if (!heroes.length) return null;
    const [from, to] = Array.isArray(changes.patch) ? changes.patch : [];
    return {
      since: new Date(changes.old).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }),
      patch: from && to && from !== to ? `Patch ${from} to ${to}.` : "",
      heroes: founder ? heroes : heroes.slice(0, 1),
    };
  }

  /* The founders' "Your week": closed details for the long part, with the share button outside it so it is
     seen and reached by Tab without opening. */
  function weekFrame(el, title, button) {
    const body = el("details", "rg-more rg-week-fold", el("summary", null, title));
    return { box: el("div", "rg-list rg-week", body, button), body };
  }

  if (typeof module !== "undefined") module.exports = { weekFrame, queueHeroes, queueNote, changeRows, enemyPlan, swap, enemyLines, enemyTitle, weekLines, weekRows, oneItem, openGame, counterLink, playingLink, coreBuys, eligibleScores, swapFor, compareGame, summarize, buildsByHero, swappedOut, timing, boughtAt, paceText, timelineMarks, gamesWord, date, meta, LATE_MINUTES, visit, seenAfter, sinceText, jumpTo };
  if (typeof window === "undefined") return;
  window.dotawpaReportMaths = { coreBuys, eligibleScores, swapFor, swappedOut, timelineMarks, boughtAt, gamesWord };   // reportcard.js and behind.js, loaded after this file
  window.dotawpaDate = date;   // reportcard.js, loaded after this file
  window.addEventListener("hashchange", () => { openGame(document, location.hash); showPanel(document, location.hash); });

  /* ---- drawing ---- */
  function el(tag, cls, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
  }
  /* Long detail, closed: the summary says the main number. */
  const folded = (cls, summary, ...kids) => el("details", `rg-more ${cls}`, el("summary", null, summary), ...kids);
  function img(src, w, h, alt = "") {
    const i = el("img");
    i.src = src; i.alt = alt; i.width = w; i.height = h; i.loading = "lazy";
    return i;
  }
  const dwText = v => el("b", v > 0 ? "dw helps" : v < 0 ? "dw hurts" : "dw", draft.signedTenths(v));

  /* A heading over a group of boxes in the report. */
  function groupHead(id, text) {
    const h = el("h2", "rg-group", text);
    h.dataset.g = id;
    return h;
  }

  /* A link to a panel (#me-week) opens the folds around its heading, brings it into view and moves focus there,
     so the keyboard carries on from there and not from the top. Any other hash does nothing. */
  function showPanel(doc, hash) {
    const box = /^#me-\w+$/.test(hash) && doc.querySelector(hash), head = box && box.querySelector("h2, h3, summary");
    if (!head) return false;
    for (let fold = head.closest("details"); fold; fold = fold.parentElement.closest("details")) fold.open = true;
    box.scrollIntoView();
    if (head.tagName !== "SUMMARY") head.tabIndex = -1;
    head.focus({ preventScroll: true });
    return true;
  }
  function jumpTo(doc, loc, hash) {
    if (showPanel(doc, hash)) loc.hash = hash;
  }

  function draw(D, R, root, data) {
    const H = new Map(D.heroes.map(h => [h[0], { name: h[1], img: h[3] }]));
    const hero = id => H.get(id) || { name: "Unknown hero", img: "data:," };
    const item = key => ({ name: D.items[key][0], img: D.items[key][1] });
    const itemImg = key => img(item(key).img, 40, 29);
    // Marks a comparison resting on fewer than R.small_hero_buys buys on the hero.
    const tag = small => (small ? el("span", "rg-small", "smaller sample") : null);
    const add = (node, small) => { if (small) node.append(" ", tag(true)); return node; };
    const results = data.games.map(g => compareGame(D, R, g));

    function callouts(r) {
      const box = el("div", "rg-calls");
      if (r.best) {
        box.append(add(el("p", "rg-call good", el("span", "rg-tag", "Strongest buy"),
          ` ${item(r.best.key).name} at ${Math.round(r.best.minute)} min: against these heroes it was linked to ΔW `,
          dwText(r.best.score), "."), r.best.small));
      }
      if (r.worst) {
        box.append(add(el("p", "rg-call swap", el("span", "rg-tag", "Biggest gap"),
          ` You bought ${item(r.worst.key).name} at ${Math.round(r.worst.minute)} min (`, dwText(r.worst.score),
          `). Against these heroes ${item(r.worst.swap.key).name} was linked to a bigger ΔW: `, dwText(r.worst.swap.score), "."), r.worst.small || r.worst.swap.small));
      } else if (r.compared.length) {
        box.append(el("p", "rg-call faint", "No item for the same job was linked to a clearly bigger ΔW than what you bought."));
      }
      if (r.buys.length && !r.compared.length) {
        box.append(el("p", "rg-call faint", `No buys in this game have enough data on ${H.get(r.game.hero)?.name || "this hero"} to compare.`));
      }
      return box;
    }

    function buyRow(r, b) {
      const li = el("li", "rb", itemImg(b.key));
      const text = el("div", "rb-text", el("b", null, item(b.key).name));
      li.append(text);
      if (!b.compared) {
        text.append(el("span", "faint", `Bought at ${Math.round(b.minute)} min · not enough games to compare`));
        return li;
      }
      text.append(el("span", "faint",
        `Bought at ${Math.round(b.minute)} min, ${paceText(Math.round(b.minute) - Math.round(b.typical))} usual on ${hero(r.game.hero).name} ` +
        `(${Math.round(b.typical)} min) · ${b.n.toLocaleString("en-GB")} buys`));
      if (b.small) text.append(tag(true));
      if (b.timing) {
        const who = b.timing.onHero ? `on ${hero(r.game.hero).name}` : "across all heroes";
        const line = el("span", "faint", `Timing ${who}: bought ${boughtAt(b.timing.here.minute, b.timing.here.edge)} it was linked to `,
          dwText(b.timing.here.dw));
        if (b.timing.top && b.timing.top.minute !== b.timing.here.minute) {
          line.append(`, highest ${boughtAt(b.timing.top.minute, b.timing.top.edge)} (`, dwText(b.timing.top.dw), ")");
        }
        line.append(".");
        text.append(line);
      }
      const chips = el("span", "rb-adj", el("span", "faint rb-adj-k",
        `Usually ${draft.signedTenths(b.base)}.` + (b.adj.length ? " Against single enemies:" : "")));
      b.adj.forEach(a => {
        const e = hero(Number(a.id)), chip = el("span", `ac ${a.v > 0 ? "helps" : "hurts"}`, img(e.img, 28, 16, `against ${e.name}`), draft.signedTenths(a.v));
        chip.title = `Against ${e.name}: ${a.n.toLocaleString("en-GB")} buys`;
        chips.append(chip);
      });
      if (b.rest) chips.append(el("span", `ac rest ${b.rest > 0 ? "helps" : "hurts"}`, `other enemies ${draft.signedTenths(b.rest)}`));
      text.append(chips);
      if (b.swap) {
        text.append(add(el("span", "rb-swap", `${item(b.swap.key).name} does the same job and was linked to a bigger ΔW against these enemies: `, dwText(b.swap.score)), b.swap.small));
      }
      const score = el("div", "rb-score", dwText(b.score), el("span", "faint", "vs your enemies"));
      li.append(score);
      return li;
    }

    /* Every buy on one minute line: cyan when within LATE_MINUTES of the usual minute on the hero, ember when
       later, grey dashed when there's too little data to compare. Text in each mark, so it reads without colour. */
    function timeline(r) {
      if (!r.buys.length) return null;
      // No duration from the game: the line ends at the last buy.
      const g = r.game, end = Math.round((g.duration || Math.max(...r.buys.map(b => b.minute)) * 60) / 60), name = hero(g.hero).name;
      const marks = timelineMarks(g, r.buys);
      const lanes = Math.max(...marks.map(m => m.lane)) + 1;
      const track = el("ol", "tl-track", ...marks.map((m, i) => {
        const pace = m.pace === "late" ? `${m.diff} min later than usual on ${name}`
          : m.pace === "ok" ? (m.diff <= -LATE_MINUTES ? `${-m.diff} min earlier than usual` : "about the usual time")
          : "not enough games to compare";
        const li = el("li", `tl-buy ${m.pace}`, itemImg(m.key),
          el("span", "tl-m", `${Math.round(m.minute)}′`, m.pace === "late" ? el("b", null, ` +${m.diff}`) : null),
          el("span", "sr-only", `${item(m.key).name} at ${Math.round(m.minute)} min, ${pace}.`));
        li.title = `${item(m.key).name}: ${Math.round(m.minute)} min, ${pace}`;
        li.style.cssText = `--x:${m.x.toFixed(2)};--lane:${m.lane};--j:${i}`;
        return li;
      }));
      track.setAttribute("aria-label", "Your item buys by minute");
      track.style.setProperty("--lanes", lanes);
      const ticks = el("div", "tl-axis", ...[0, 10, 20, 30, 40, 50, 60].filter(t => t < end - 3).concat(end).map(t => {
        const s = el("span", null, `${t}`);
        s.style.setProperty("--x", ((t / Math.max(end, 1)) * 100).toFixed(2));
        return s;
      }));
      ticks.setAttribute("aria-hidden", "true");
      const late = marks.filter(m => m.pace === "late").length;
      const key = el("p", "tl-key faint", el("span", "tl-sw ok"), " within 3 min of the usual time ",
        el("span", "tl-sw late"), " 3+ min later (+min) ", el("span", "tl-sw na"), " too few games to compare");
      const line = el("div", "tl-in", track, ticks);
      line.setAttribute("role", "group");
      line.setAttribute("aria-label", `Buy timeline, ${name}`);
      return el("div", "tl", el("p", "tl-h", el("b", null, "Buy timeline"), ` · ${late ? `${late} of ${marks.length} buys` : "no buys"} 3+ min later than usual, minutes into the game`),
        line, key);
    }

    function gameCard(r, open, i) {
      const g = r.game, h = hero(g.hero);
      const enemies = el("span", "rg-vs", el("span", "faint", "vs"), ...g.enemies.map(id => img(hero(id).img, 36, 20, hero(id).name)));
      const head = el("div", "rg-head", el("span", `rg-result ${g.won ? "won" : "lost"}`, g.won ? "Won" : "Lost"), img(h.img, 64, 36),
        el("div", "rg-who", el("h3", null, h.name),
          el("span", "faint", meta(g.start, g.duration && `${Math.round(g.duration / 60)} min`, g.kda.join("/"), g.position && `pos ${g.position}`))),
        enemies);
      const card = el("article", "rg", head, timeline(r), callouts(r));
      card.id = `game-${g.id}`;
      card.style.setProperty("--i", Math.min(i, 6));
      const href = counterLink(D, g);
      if (href) {
        const link = el("a", "rg-counter", "Counter build for this game");
        link.href = href;
        card.append(link);
      }
      if (r.buys.length) {
        const more = el("details", "rg-more", el("summary", null, `All item buys (${r.buys.length})`),
          el("ol", "rg-buys", ...r.buys.map(b => buyRow(r, b))));
        more.open = open;
        card.append(more);
      } else {
        card.append(el("p", "faint", "No core item buys recorded in this game."));
      }
      return card;
    }

    function summary() {
      const s = summarize(results);
      const tile = (big, small) => el("div", "rg-tile", el("b", null, big), el("span", "faint", small));
      const tiles = el("div", "rg-tiles",
        tile(String(s.games), `ranked ${s.games === 1 ? "game" : "games"}, ${s.wins} won`),
        tile(String(s.buys), "item buys compared"),
        tile(s.buys ? draft.signedTenths(s.average) : "–", "average ΔW of your buys, vs your enemies"),
        tile(s.buys ? `${s.swappable} of ${s.buys}` : "–", "buys where an item for the same job was linked to a bigger ΔW"));
      const box = el("div", "rg-summary", tiles);
      if (!s.buys) return box;
      const list = (title, rows, none) => el("div", "rg-list", el("h3", null, title),
        rows.length ? el("ul", null, ...rows) : el("p", "faint", none));
      box.append(el("div", "rg-lists",
        list("Your strongest buys", s.strongest.map(i => el("li", null, itemImg(i.key),
          add(el("span", null, `${item(i.key).name}, bought ${i.times}×: linked to `, dwText(i.score)), i.small))), "Nothing stood out yet."),
        list("Swaps that keep coming up", s.swaps.map(w => el("li", null, itemImg(w.other),
          add(el("span", null, `On ${hero(w.hero).name} you bought ${item(w.key).name} in ${w.times} games where ${item(w.other).name} was linked to a bigger ΔW (by `,
            dwText(w.gap), " on average)."), w.small))), "No swap came up more than once."),
        list("Timings", [
          el("li", null, el("span", null, `On average you buy your core items ${paceText(s.late)} other players on the same hero.`)),
          ...(s.slow.length ? s.slow.map(i => el("li", null, itemImg(i.key),
            el("span", null, `${item(i.key).name}: ${paceText(i.late)} usual across ${i.times} games.`)))
            : [el("li", null, el("span", "faint", "No item was 3+ min later than usual in more than one game."))]),
        ], "")));
      return box;
    }

    /* The one repeat habit (/api/games "habit", functions/_lib/habit.ts). Founders get links to those games;
       free gets the founder button from the locked box. */
    function habitBox(h) {
      const box = el("div", "rg-list rg-habit", el("h3", null, "Your repeat habit"),
        el("p", "rg-habit-line", itemImg(h.key), el("span", null, el("b", null, item(h.key).name),
          `: later than usual in ${h.late} of ${h.of} games, about ${h.minutes} min later on average in those.`)),
        el("p", "faint", `Looked at ${h.looked} games. Usual means the typical minute for the same hero and position.`));
      if (h.ids) {
        box.append(el("ul", "rg-habit-games", ...results.filter(r => h.ids.includes(r.game.id)).map(r => {
          const a = el("a", "rg-counter", [hero(r.game.hero).name, date(r.game.start)].filter(Boolean).join(", "));
          a.href = `#game-${r.game.id}`;
          a.addEventListener("click", () => openGame(document, a.hash));   // also when the hash is already this one
          return el("li", null, a);
        })));
      } else {
        const cta = root.querySelector("[data-report-locked] .premium > .btn")?.cloneNode(true);
        if (cta) {
          box.append(el("p", "faint", "Founders see which games."));
          if (!cta.disabled) cta.textContent = "See which games";
          box.append(cta);
        }
      }
      return box;
    }

    /* "Before you queue" (queueHeroes), above the latest game. Hidden when no hero has 3+ games. */
    function queueBox(full, said) {
      const founder = data.plan === "premium";
      const games = [...full, ...(data.locked || [])].sort((a, b) => b.start - a.start);
      const rows = founder ? enemiesMet(full).slice(0, 5) : data.enemies?.top || [];
      const picks = queueHeroes(D, R, games, rows, data.target, founder, said);
      if (!picks.length) return null;
      const list = el("ul", null, ...picks.map(p => {
        const h = hero(p.hero), slug = D.heroes.find(x => x[0] === p.hero)?.[2];
        const text = el("span", null, el("b", null, h.name),
          el("span", "faint", `${gamesWord(p.games)}, ${p.wins} won`));
        if (p.fix) {
          text.append(el("span", null, ...window.dotawpaPoolMaths.swapWords(D, p.fix, dwText)));
        } else if (p.late) {
          text.append(el("span", null, `${item(p.late.key).name} by ${Math.round(p.late.usual)} min. You're usually at ${p.late.you}.`));
        } else if (p.enemy) {
          text.append(el("span", null, `Buy ${item(p.enemy.key).name} against ${hero(p.enemy.id).name}. ` +
            `You've lost ${p.enemy.lost} of ${p.enemy.n} games against them.`));
        }
        if (slug) {
          const role = R.role_strength?.[`${p.hero}:${p.pos}`];   // none: no role page, so don't name the role
          const a = el("a", "rg-counter", `${h.name} ${role ? `pos ${p.pos} ` : ""}build`);
          a.href = roleHref(R, slug, p.hero, p.pos);
          text.append(a);
        }
        return el("li", null, img(h.img, 48, 27), text);
      }));
      const box = el("div", "rg-list rg-queue", el("h3", null, "Before you queue"),
        el("p", "faint", `In your last ${gamesWord(games.length)}.`), list);
      const note = queueNote(picks, founder, document.querySelector("[data-me-ended]")?.hidden === false);   // me.js sets it first
      if (note) box.append(el("p", "faint", note));
      return box;
    }

    /* "Share your week" (weekshare.js, fetched on the first click). */
    let weekScript;
    function weekShare(facts) {
      const b = el("button", "btn line rc-share", "Share your week");
      b.type = "button";
      b.addEventListener("click", () => {
        weekScript ||= new Promise((done, fail) => {
          const script = el("script");
          script.src = "/assets/weekshare.js";
          script.onload = done;
          script.onerror = () => { script.remove(); weekScript = null; fail(); };
          document.head.append(script);
        });
        weekScript.then(() => window.dotawpaWeekShare(D, facts, b), () => {
          b.textContent = "Couldn't make the image";
          setTimeout(() => { b.textContent = "Share your week"; }, 3000);
        });
      });
      return b;
    }

    /* "Your week". Free: counted on the server (data.week). Founders: counted here, first from the latest games,
       then from the kept ones when /api/history answers. */
    function weekBox(games) {
      const week = data.week, key = data.habit && D.items[data.habit.key] ? data.habit.key : null;
      const founder = data.plan === "premium";
      const s = founder ? weekSummary(games, week.at, week.full, week.patch, key && oneItem(D, R, key)) : week;
      const lines = weekLines(s, key && item(key).name);
      if (!lines) return null;
      const allNew = data.since?.games && data.since.games === s.last.games;   // then the since line is not shown
      const habit = key && { name: item(key).name, late: data.habit.late, of: data.habit.of, looked: data.habit.looked };
      const button = s.last.games
        ? weekShare({ label: lines.weeks[0].label, games: s.last.games, won: s.last.won, results, week: s.habit?.last, habit,
          starts: [...games, ...(data.locked || [])].map(g => g.start) }) : null;
      const { box, body } = weekFrame(el, `Your week: ${gamesWord(s.last.games)}, ${s.last.won} won`, button);
      body.append(
        el("div", "rg-weeks", ...lines.weeks.map(w => el("p", null,
          el("span", "faint", w.label), el("b", null, w.games), el("span", null, w.won)))));
      const note = [lines.note, allNew && "All new since your last visit."].filter(Boolean).join(" ");
      if (note) body.append(el("p", "faint", note));
      if (allNew) box.setAttribute("data-all-new", "");
      // The repeat habit box below already says it when the counts are the same.
      if (lines.habit && !(s.habit.last.late === data.habit.late && s.habit.last.of === data.habit.of)) {
        body.append(el("p", null, lines.habit));
      }
      const rows = founder ? weekRows(D, R, games, week) : [];
      if (rows.length) {
        const day = t => new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
        body.append(el("details", "rg-more", el("summary", null, "Week by week, every core item"),
          el("p", "faint", "Items bought in 3 or more games on one hero. Older weeks come from games saved on your visits, so some may be missing."),
          ...rows.flatMap(w => [
            el("h4", null, w.i === 0 ? "Last 7 days" : w.i === 1 ? "7 days before" : `${day(w.from)} to ${day(w.to)}`),
            el("p", "faint", `${gamesWord(w.games)}, ${w.won} won`),
            ...[...new Set(w.items.map(c => c.hero))].flatMap(h => [el("h5", null, hero(h).name),
              el("ul", null, ...w.items.filter(c => c.hero === h).map(c => el("li", null, itemImg(c.key),
                el("span", null, `${item(c.key).name} late ${ofText(c)}`))))]),
          ])));
      }
      return box;
    }

    /* Free: the one enemy the server counted (data.enemies). Founders: top 5 counted here, with their own W-L,
       first from the latest games, then from the kept ones. Nobody met 3+ times: one line saying so. */
    function enemyBox(games) {
      const founder = data.plan === "premium";
      const rows = founder ? enemiesMet(games).slice(0, 5) : data.enemies?.top || [];
      if (!rows.length) return el("div", "rg-list rg-enemies", el("h3", null, "Enemies you keep meeting"),
        el("p", "faint", "Not enough games yet. An enemy shows here after you've met them in 3 games."));
      const list = el("ul");
      const fill = C => list.replaceChildren(...enemyLines(D, C, rows, [...games, ...(data.locked || [])]).map(r => {
        const h = hero(r.id), b = r.best;
        const text = el("span", null, el("b", null, h.name), `: met ${r.n} times`,
          `, you won ${r.won} and lost ${r.n - r.won}`,
          C && el("span", "faint", b
            ? `Best of your recent heroes into them: ${hero(b.id).name}, ${b.wr.toFixed(1)}% in ${b.games.toLocaleString("en-GB")} public games (usual ${b.usual.toFixed(1)}%).`
            : "Your recent heroes into them: too few games."));
        const plan = enemyPlan(D, R, r, founder && games);
        if (plan) {
          const mine = hero(plan.hero).name;
          text.append(el("span", null, `On your ${mine}, against ${h.name} the data favours ${item(plan.key).name}.`,
            plan.of > 0 && ` You bought it in ${plan.bought} of ${plan.of} ${mine} ${plan.of === 1 ? "game" : "games"} against them.`));
        }
        // With an item named, the link opens the same hero, role and enemy it was scored for.
        const href = plan ? counterLink(D, { hero: plan.hero, position: r.pos, enemies: [r.id] }) : r.href;
        const links = [[href, `Counter build vs ${h.name}`], [r.page, `${h.name} matchups`]].filter(([to]) => to).map(([to, words]) => {
          const a = el("a", "rg-counter", words);
          a.href = to;
          return a;
        });
        if (links.length) text.append(el("div", "rg-links", ...links));
        return el("li", null, img(h.img, 48, 27), text);
      }));
      fill(null);
      // Asked for once, shared with the hero pool coach (newhero.js).
      (window.dotawpaPairs ||= fetch("/assets/compare-data.json", { signal: AbortSignal.timeout(10000) }).then(r => (r.ok ? r.json() : null)).catch(() => null))
        .then(C => C && fill(C));
      const note = el("div", null, el("p", "faint", `In your last ${founder ? games.length : data.enemies.of} games.`),
        rows.some(r => r.n <= 6) && el("p", "faint", "3 to 6 games is a small sample."));
      return folded("rg-list rg-enemies", enemyTitle(hero(rows[0].id).name, rows[0], founder && rows.length), note, list);
    }

    /* "What changed for your heroes". No file is the normal case. Fetched after the report is drawn, and any
       failure just means no box. */
    function changesBox() {
      if (!root.hasAttribute("data-changes")) return;   // this build wrote no file
      const founder = data.plan === "premium";
      fetch("/data/changes.json", { signal: AbortSignal.timeout(10000) }).then(r => (r.ok ? r.json() : null)).then(changes => {
        const c = changeRows(D, changes, [...data.games, ...(data.locked || [])], founder);
        if (!c || !games.children.length) return;
        const blocks = c.heroes.map(h => el("div", null, el("h4", null, hero(h.hero).name),
          el("ul", null, ...h.items.map(i => el("li", null, itemImg(i.key), el("span", null, el("b", null, item(i.key).name),
            `: ${draft.signedTenths(i.old)}\u00a0→\u00a0${draft.signedTenths(i.now)}\u00a0ΔW,\u00a0${i.way}`))))));
        const rest = blocks.slice(2);
        const box = el("div", "rg-list rg-changes", el("h3", null, `Since ${c.since}: what changed for your heroes`),
          el("p", "faint", [c.patch, "These numbers are all-role averages from public games, not your own games.",
            !founder && "Founders see this for all the heroes they play."].filter(Boolean).join(" ")),
          ...blocks.slice(0, 2),
          rest.length > 0 && folded("", `Show ${rest.length} more ${rest.length === 1 ? "hero" : "heroes"}`, ...rest));
        const next = games.querySelector('[data-g="doing"], [data-g="games"]');
        if (next) next.before(box);
        else games.append(box);
        if (!games.querySelector('[data-g="work"]')) box.before(groupHead("work", "What to work on"));
        jumpLinks(root, games, founder);
        if (location.hash === "#me-changes") showPanel(document, location.hash);   // this box arrives last
      }).catch(() => {});
    }

    /* Free only: the games that aren't in the preview ("locked" from /api/games: hero, result, date and K/D/A,
       nothing else). The founder button is the locked box's, right under this list. */
    function otherGames(others) {
      const SHOWN = 3;
      const rows = others.map((g, i) => {
        const h = hero(g.hero);
        const li = el("li", null, img(h.img, 48, 27), el("b", "rg-other-hero", h.name),
          el("span", `rg-result ${g.won ? "won" : "lost"}`, g.won ? "Won" : "Lost"),
          el("span", "faint", meta(g.start, g.kda.join("/"))), el("span", "rg-lock", "Locked"));
        li.hidden = i >= SHOWN;
        return li;
      });
      const list = el("ul", null, ...rows);
      list.id = "rg-others-list";
      const box = folded("rg-list rg-others", `Your other ${others.length === 1 ? "game" : `${others.length} games`}`,
        el("p", "faint", "For each of these, the founder report adds your item timings, any item for the same job that was linked to a bigger ΔW, and takeaways."),
        list);
      if (rows.length > SHOWN) {
        box.append(foldButton(list.id, `Show all ${rows.length}`, "Show fewer",
          open => rows.forEach((li, i) => { li.hidden = !open && i >= SHOWN; })));
      }
      return box;
    }

    const VERDICT = { good: "Good buy", weak: "Weak buy", ok: "Fine", unknown: "Not enough data" };
    function buildsWhy(h, i) {
      const name = hero(h).name;
      if (i.verdict === "unknown") return `Too few buys on ${name} to judge it yet.`;
      const vs = ["Against your enemies it was linked to ", dwText(Math.round(i.score)), " on average"];
      if (i.swap) {
        const n = i.swap.times === i.compared ? (i.compared === 1 ? "that game" : i.compared === 2 ? "both games" : `all ${i.compared} games`)
          : `${i.swap.times} of ${i.compared} games`;
        return [...vs, `. ${item(i.swap.key).name} does the same job and was linked to a bigger ΔW (`, dwText(Math.round(i.swap.score)), `) in ${n}.`];
      }
      if (i.verdict === "good") return [...vs, ", a clear gain, and nothing for the same job did clearly better."];
      if (i.verdict === "weak") return [...vs, ", so it tended to cost you win chance there."];
      return [...vs, ": no clear gain or loss."];
    }

    function builds() {
      const list = buildsByHero(D, R, results);
      const box = el("div", "yb");
      box.append(el("p", "faint yb-lead", "The core items you bought on each hero in these games. On this hero is the ΔW on the hero's page; " +
          "vs your enemies is the same number averaged over your games, taking the enemy heroes you faced into account. The verdict goes by that second number."));
      if (!list.length) return null;
      list.forEach(b => {
        const h = hero(b.hero);
        const head = el("div", "yb-head", img(h.img, 64, 36),
          el("div", null, el("h4", null, h.name), el("span", "faint", `${b.games} ${b.games === 1 ? "game" : "games"}, ${b.wins} won`)));
        const rows = b.items.map(i => {
          const text = el("div", "yb-text", el("b", null, item(i.key).name),
            el("span", "faint", `Bought in ${i.times} of ${b.games} ${b.games === 1 ? "game" : "games"}, around ${Math.round(i.minute)} min` +
              (i.typical != null ? ` (usual ${Math.round(i.typical)} min)` : "")),
            add(el("span", "yb-why", ...[].concat(buildsWhy(b.hero, i))), i.small));
          const nums = el("div", "yb-nums",
            el("span", null, i.heroDw == null ? el("b", "dw", "–") : dwText(i.heroDw), el("span", "faint", "on this hero")),
            el("span", null, i.score == null ? el("b", "dw", "–") : dwText(Math.round(i.score)), el("span", "faint", "vs your enemies")));
          return el("li", `yb-row ${i.verdict}`, itemImg(i.key), text, nums, el("span", `yb-verdict ${i.verdict}`, VERDICT[i.verdict]));
        });
        const card = el("div", "yb-hero", head, el("ul", "yb-items", ...rows));
        if (b.more) card.append(el("p", "faint", `Plus ${b.more} more ${b.more === 1 ? "item" : "items"} you bought less often.`));
        box.append(card);
      });
      return box;
    }

    root.querySelector(".rg-others")?.remove();
    if (data.locked?.length) root.querySelector("[data-report-locked]").before(otherGames(data.locked));

    const premium = data.plan === "premium";
    let buildsBox = root.querySelector("[data-report-builds]");
    if (!buildsBox) {
      buildsBox = el("details", "yb-wrap xp", el("summary", null, "Your builds vs ΔW"), el("div", null));
      buildsBox.setAttribute("data-report-builds", "");
      buildsBox.lastChild.setAttribute("data-report-builds-body", "");
      (root.querySelector("[data-report-note]") || root.querySelector("[data-report-games]")).before(buildsBox);
    }
    const buildsView = builds();
    const buildsBody = buildsBox.querySelector("[data-report-builds-body]") || buildsBox;
    buildsBody.replaceChildren(...(buildsView ? [buildsView] : []));
    buildsBox.hidden = !buildsView;
    const heroes = new Set(results.map(r => r.game.hero)).size;
    const hint = buildsBox.querySelector("[data-report-builds-n]");
    if (hint) hint.textContent = `${heroes} ${heroes === 1 ? "hero" : "heroes"}, item by item`;
    const sum = root.querySelector("[data-report-summary]"), games = root.querySelector("[data-report-games]");
    sum.replaceChildren();
    // Held before the games are redrawn: arrange() moves these in under the latest game.
    const about = [root.querySelector("[data-report-status]"), root.querySelector("[data-report-key]"),
      root.querySelector(".rg-about") || root.querySelector(".head p")];
    games.replaceChildren(...results.map((r, i) => gameCard(r, false, i)));
    root.querySelector(".rg-play")?.remove();
    const play = playingLink(D, results);
    if (play) {
      const a = el("a", null, play.text);
      a.href = play.href;
      games.before(el("p", "more rg-play", a));
    }
    // One /api/history request, shared with the hero pool coach. 403, 500 or a hang: the latest games stay.
    const kept = data.plan === "premium" ? fetch("/api/history", { credentials: "same-origin", signal: AbortSignal.timeout(10000) }) : null;
    kept?.catch(() => {});
    root.querySelector(".rg-week")?.remove();
    const week = data.week && weekBox(data.games);
    if (week) {
      games.before(week);
      kept?.then(r => (r.ok ? r.clone().json() : null)).then(h => {
        if (!(h?.games?.length > data.games.length)) return;
        const next = weekBox(h.games);
        if (!next) return;
        const fold = week.querySelector(".rg-week-fold");
        if (fold) next.querySelector(".rg-week-fold").open = fold.open;
        swap(week, next);
      }).catch(() => {});
    }
    root.querySelector(".rg-enemies")?.remove();
    let enemies = enemyBox(data.games);
    if (enemies) games.before(enemies);
    if (data.plan === "premium") {
      kept?.then(r => (r.ok ? r.clone().json() : null)).then(h => {
        if (!(h?.games?.length > data.games.length)) return;
        const next = enemyBox(h.games);
        if (!next) return;
        if (enemies) swap(enemies, next);
        else (games.querySelector(".rg-habit") || games.lastElementChild).before(next);
        enemies = next;
      }).catch(() => {});
    }
    root.querySelector(".rg-habit")?.remove();
    if (data.habit && D.items[data.habit.key]) games.before(habitBox(data.habit));
    if (premium && results.length) {
      const s = summarize(results);
      sum.append(folded("rg-patterns", `Patterns in your buys` +
        (s.buys ? `: average ${draft.signedTenths(s.average)} ΔW` : ""), summary()));
      sum.hidden = false;
    }
    root.querySelector("[data-report-note]").hidden = !results.length;
    const key = root.querySelector("[data-report-key]");
    if (key) key.hidden = !results.length;
    games.classList.add("rg-in");   // the report reveal (motion in jarvis.css, none with reduced motion)
    if (!premium && data.total > 1) {
      root.querySelector("[data-report-locked-title]").textContent = `${gamesWord(data.total - results.length).replace(" ", " more ")} ${data.total - results.length === 1 ? "is" : "are"} in your full report`;
    }
    // Match report card (reportcard.js). An add-on: if it ever throws, the report above still counts as loaded.
    try { window.dotawpaCard?.(results, D, R, data); } catch (e) { console.error("[report card]", e); }
    window.dotawpaPool?.({ results, D, R, data, root, compareGame, kept });   // hero pool coach (heropool.js)
    window.dotawpaProgress?.({ results, D, R, data, root, compareGame, timelineMarks, kept });   // founders: week by week (progress.js)
    window.dotawpaGoals?.({ results, D, R, data, root, compareGame, kept });   // timing goals (goals.js)
    // Only the newest game is open; older ones fold under their result and grade note, so 20 games stay scannable.
    [...games.children].slice(1).forEach((card, i) => {
      const head = card.querySelector(".rg-head"), note = card.querySelector(".rc-sub");
      if (note) head.after(note);
      const n = results[i + 1].buys.length;
      const fold = el("details", "rg-more rg-fold", el("summary", null, `Takeaways, timeline and ${n} item ${n === 1 ? "buy" : "buys"}`));
      fold.append(...[...card.children].filter(c => c !== head && c !== note));
      card.append(fold);
    });
    arrange(root, games, results, premium, about);
    // Before the list, not in it: behind.js takes the list's first child as the latest game.
    root.querySelector(".rg-queue")?.remove();
    let queue = queueBox(data.games), queued = data.games, told;   // told: behind.js's item, once it has answered
    if (queue) games.before(queue);
    const redrawQueue = () => {
      const next = queue && queueBox(queued, told);
      if (next) { swap(queue, next); queue = next; }
    };
    if (queue && data.plan === "premium") {
      kept?.then(r => (r.ok ? r.clone().json() : null)).then(h => {
        if (!(h?.games?.length > data.games.length)) return;
        queued = h.games;
        redrawQueue();
      }).catch(() => {});
    }
    // "Behind or ahead?" (behind.js). Like the box below, it arrives late and must not hold up or break the report.
    window.dotawpaBehind?.({ D, R, data, games, buys: results[0]?.buys, el, img, folded, groupHead })?.then(said => {
      // The latest card and the queue card neither praise nor push the item that line is about.
      if (!said) return;
      window.dotawpaCardSaid?.(said);
      told = said;
      redrawQueue();
      window.dotawpaGoalsSaid?.(said);   // the timing goal (free) or the goal suggestion (founders) drops it too
    }).catch(e => console.error("[behind]", e));
    changesBox();   // last: it must not hold up the report
  }

  /* Latest game first, then what the report is, then three groups: what to work on, how you're doing, your games.
     Moved in the DOM, not by CSS, so keyboard and screen reader order match what is seen. */
  function arrange(root, games, results, premium, [status, key, about]) {
    root.querySelector(".rg-jump")?.remove();
    const latest = games.firstElementChild;
    if (!latest) return;
    const find = sel => root.querySelector(sel);
    const older = [...games.children].filter(c => c !== latest && c.matches(".rg"));
    let earlier = null, season = find("[data-rc-season]");
    if (older.length) {
      const won = results.slice(1).filter(r => r.game.won).length;
      earlier = folded("rg-earlier", `${older.length} earlier ${older.length === 1 ? "game" : "games"}, ${won} won`, ...older);
    }
    if (season) {
      const grade = season.querySelector(".rc-season-head > span")?.textContent;
      season = folded("rg-season", `Season card: average grade ${grade}`, season);
    }
    about?.classList.add("rg-about");
    latest.after(...[find(".rg-play"), status, key, about].filter(Boolean));
    const group = (id, text, ...boxes) => {
      const there = boxes.filter(Boolean);
      games.append(...(there.some(b => !b.hidden) ? [groupHead(id, text)] : []), ...there);
    };
    group("work", "What to work on", find("[data-goals]"), find(".rg-habit"), find(".rg-enemies"));
    // Short boxes first; the hero pool is the longest, so it ends the group.
    group("doing", "How you're doing", find(".rg-week"), find("[data-progress]"),
      season, find("[data-report-summary]"), find("[data-pool]"));
    group("games", "Your games", earlier, find("[data-report-builds]"));
    jumpLinks(root, games, premium);
  }

  /* "On this page". Drawn again when a box arrives late, so there is a link only for a box that is there. */
  function jumpLinks(root, games, premium) {
    root.querySelector(".rg-jump")?.remove();
    const find = sel => root.querySelector(sel);
    const links = [["goals", premium ? "Goals" : "Goal", find("[data-goals]")], ["changes", "What changed", find(".rg-changes")], ["week", "Your week", find(".rg-week")],
      ["improving", "Am I improving?", find("[data-progress]")], ["pool", premium ? "Hero pool" : "Timing target", find("[data-pool]")],
      ["earlier", "Earlier games", find(".rg-earlier")], ["others", "Other games", find(".rg-others")]]
      .filter(([, , box]) => box && !box.hidden)
      .map(([id, text, box]) => {
        box.id = `me-${id}`;
        const a = el("a", null, text);
        a.href = `#me-${id}`;
        a.addEventListener("click", e => {
          if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
          e.preventDefault();
          jumpTo(document, location, a.hash);
        });
        return a;
      });
    if (links.length < 2) return;
    const nav = el("nav", "jump rg-jump", ...links);
    nav.setAttribute("aria-label", "On this page");
    // At the top of the report. On the first draw "Before you queue" isn't there yet and lands under this.
    (find(".rg-queue") || games).before(nav);
  }

  window.dotawpaCompare = compareGame;   // /grade/ (grade.js) scores a typed-in game with it
  function statusText(data) {
    if (data.private) {
      return "STRATZ can't see your matches. In Dota 2, open Settings → Options → Advanced Options and turn on Expose Public Match Data, " +
        "play a ranked game, then check back in half an hour.";
    }
    if (!data.total) return "No analysed ranked All Pick games on this patch yet. Play one, then check back in about six hours.";
    const at = new Date(data.fetched_at * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    const saved = data.stale ? ` We couldn't refresh just now, so this is your saved report from ${at}.` : ` Fetched ${at}; new games show up after about six hours.`;
    if (data.plan === "premium") return `${data.total === 1 ? "Your latest analysed ranked game" : `Your last ${data.total} analysed ranked games, newest first`}.${saved}`;
    return `Free preview: one of your recent games.${saved}`;
  }

  /* No game to show (none yet, private, or the load failed): a retry button if trying again can help, and the
     made-up example from the signed-out page, so the held room isn't left blank. */
  function noGames(root, status, retry, signedOut, premium) {
    status.classList.add("me-empty");
    const example = document.querySelector(".me-eg-row");
    const main = premium ? "btn primary" : "btn line";   // free already has the founder button below
    let button;
    if (retry) {
      button = el("button", "btn primary", "Try again");
      button.type = "button";
      button.addEventListener("click", retry);
    } else {
      button = el("a", signedOut ? "btn primary" : main, signedOut ? "Sign in with Steam" : "Open Counter build");
      button.href = signedOut ? "/auth/steam/login" : "/draft/";
    }
    status.after(button);
    let grade = null;
    if (!retry && !signedOut) {   // private or no games: grading a typed-in game needs no match data
      grade = el("a", "btn line", "Grade a game");
      grade.href = "/grade/";
      button.after(grade);
    }
    let box = null;
    if (example) {
      const row = example.cloneNode(true);
      row.querySelectorAll("[id], [aria-labelledby]").forEach(n => { n.removeAttribute("id"); n.removeAttribute("aria-labelledby"); });
      const title = "Example report, not your games";
      box = el("div", "me-eg rg-eg", el("h3", null, title), row);
      box.setAttribute("role", "region");
      box.setAttribute("aria-label", title);
      root.append(box);
    }
    // Says whether focus was on "Try again", so the next attempt's button can take it.
    return () => {
      const focused = !!retry && document.activeElement === button;
      status.classList.remove("me-empty"); button.remove(); grade?.remove(); box?.remove();
      return focused;
    };
  }

  /* "Since your last visit". The browser keeps { at, newest, prev } per Steam id: this visit's time and the start
     of the newest game it showed, and the same pair from the visit before. `prev.newest` decides what is new (so a
     game that reaches the report late still counts, once); `prev.at` only names the day. Within 6 hours it is still
     the same visit, so a reload keeps the line.
     Known limit: a late game that started before the newest one already shown is not counted. */
  function visit(raw, now) {
    let saved;
    try { saved = JSON.parse(raw); } catch { /* junk: start again */ }
    const time = t => Number.isInteger(t) && t > 0 && t <= now;
    const pair = p => (time(p?.at) && time(p?.newest) ? { at: p.at, newest: p.newest } : null);
    const last = pair(saved);
    if (last && now - last.at < SAME_VISIT) return { ...last, prev: pair(saved.prev) };
    return { at: now, newest: last?.newest ?? null, prev: last };
  }

  /* What to keep after showing a report; null (keep nothing) when it has no games. Free: the locked list too. */
  function seenAfter(seen, data) {
    const starts = [...data.games, ...(data.locked ?? [])].map(g => g.start);
    return starts.length ? { ...seen, newest: Math.max(seen.newest ?? 0, ...starts) } : null;
  }

  function sinceText(block, total, itemName, since, now, free) {
    if (!block?.games) return "";
    const then = new Date(since * 1000), days = (now - since) / 86400;
    const when = then.toDateString() === new Date(now * 1000).toDateString() ? "earlier today"
      : days < 6 ? then.toLocaleDateString("en-GB", { weekday: "long" })
      : then.toLocaleDateString("en-GB", { day: "numeric", month: "long" });
    // The report holds 20 games at most: when all of them are new, there may be more.
    const count = block.games === total && total >= 20 ? `your latest ${total} games are all new`
      : `${block.games} new ${block.games === 1 ? "game" : "games"}`;
    // Free's habit count covers only the one game it sees in full (functions/api/games.ts), so say that, not "0 of 1".
    const late = !(block.habit?.of >= 1 && itemName) ? ""
      : free ? ` ${itemName} was ${block.habit.late ? "" : "not "}later than usual in the full game in your free report.`
      : ` ${itemName} later than usual in ${block.habit.late} of ${block.habit.of}.`;
    return `Since ${when}: ${count}, ${block.won} won.${late}`;
  }

  // Founders' cards of the newer games are marked "new"; free has only the line.
  function showSince(root, D, data, prev, now) {
    const text = !data.stale && prev && sinceText(data.since, data.total, D.items[data.habit?.key]?.[0], prev.at, now, !!data.locked);
    if (!text) return;
    if (!root.querySelector(".rg-week[data-all-new]")) {
      const line = el("p", null, text);
      line.setAttribute("data-report-since", "");
      root.querySelector("[data-report-games]").before(line);
    }
    if (data.plan !== "premium") return;
    for (const g of data.games) {
      if (g.start > prev.newest) root.querySelector(`#game-${g.id} .rg-who .faint`)?.append(" · ", el("b", null, "new"));
    }
  }

  /* The locked box's list starts as its bold names only, in two columns; the button shows every line in full. */
  function shortGets(locked) {
    const list = locked.querySelector(".rg-gets");
    if (!list || locked.querySelector(".fold")) return;   // a retry keeps the one button
    list.classList.add("short");
    list.after(foldButton(list.id, "Show the detail", "Hide the detail", open => list.classList.toggle("short", !open)));
  }

  window.dotawpaReport = async user => {
    const root = document.querySelector("[data-report]");
    if (!root) return;
    const status = root.querySelector("[data-report-status]"), locked = root.querySelector("[data-report-locked]");
    const premium = user && user.plan === "premium";
    // Nothing below the status line shows until the whole report is drawn in one go, and the room is held
    // meanwhile (.rg-loading in site.css), so the founder box and footer don't jump down.
    locked.hidden = true;
    shortGets(locked);
    root.classList.add("rg-loading");
    const refocus = root.rgClear?.();   // a retry takes the last attempt's extras away
    root.querySelector("[data-report-since]")?.remove();
    const now = Math.floor(Date.now() / 1000), seenKey = `dotawpa-seen:${user?.steam_id}`;
    let seen = null;   // stays null when storage is blocked or there is no Steam id: no line
    try { if (user?.steam_id) seen = visit(localStorage.getItem(seenKey), now); } catch { /* blocked */ }
    let canRetry = true, signedOut = false;
    status.textContent = "Loading your games… your report appears here.";
    const limit = () => ({ signal: AbortSignal.timeout(10000) });
    try {
      // Each body is read as soon as its answer is in: a fetch's time limit also kills a body still unread.
      const read = (url, opts) => fetch(url, opts).then(async x => ({ ok: x.ok, status: x.status, body: await x.json().catch(e => { if (x.ok) throw e; return {}; }) }));   // an error page may not be JSON
      // A data file that fails must not hide what /api/games says, so it only counts after that is checked.
      const file = url => read(url, { signal: AbortSignal.timeout(18000) }).catch(() => ({ ok: false }));
      const [d, r, g] = await Promise.all([
        file("/data/draft.json"), file("/data/report.json"), read(seen?.prev ? `/api/games?since=${seen.prev.newest}` : "/api/games", { credentials: "same-origin", signal: AbortSignal.timeout(18000) }),   // the server waits up to 15 s for STRATZ
      ]);
      const data = g.ok ? g.body : g.body || {};
      if (!g.ok) {
        signedOut = g.status === 401;
        canRetry = !signedOut;
        status.textContent = g.status === 401
          ? "You've been signed out. Refresh the page and sign in with Steam again."
          : data.error === "busy"
          ? "Couldn't get your games just now. Try again in a few minutes."
          : data.error === "offline"
            ? "The games report is offline right now. We're on it: check back later."
            : data.error === "cap"
              ? "We've fetched as many reports as we can today. Reports are back after midnight UTC."
              : "The games report isn't available right now. Try again later.";
        return;
      }
      if (!d.ok || !r.ok) throw new Error("data");
      const D = d.body;
      const split = await fetch("/data/draft-roles.json", limit()).then(x => x.json()).catch(() => null);
      D.all = split?.all;   // buy shares
      D.roles = split?.roles;   // per-role numbers, for the enemy box
      draw(D, r.body, root, data);
      if (seen) showSince(root, D, data, seen.prev, now);
      // Only a fresh report with games counts as seen, so a saved or empty one doesn't use up the new games.
      const keep = seen && !data.stale && seenAfter(seen, data);
      if (keep) {
        try { localStorage.setItem(seenKey, JSON.stringify(keep)); } catch { /* full or blocked */ }
      }
      locked.hidden = data.plan === "premium";
      canRetry = false;
      status.textContent = statusText(data);
    } catch {
      status.textContent = "Your games report didn't load. Try again.";
    } finally {
      if (!root.querySelector("[data-report-games] > *")) root.rgClear = noGames(root, status, canRetry && (() => window.dotawpaReport(user)), signedOut, premium);
      root.classList.remove("rg-loading");
      // Focus was on "Try again": to the new one, else to the heading over what came, unless it has moved meanwhile.
      if (refocus && document.activeElement === document.body) {
        const next = canRetry ? status.nextElementSibling : root.querySelector("h2");
        if (next && !canRetry) next.tabIndex = -1;
        next?.focus({ preventScroll: !canRetry });
      }
      openGame(document, location.hash);   // the games weren't there when the browser looked for the anchor
      showPanel(document, location.hash);   // nor were the panels
      if (locked.hidden && !premium && !root.querySelector("[data-report-games] > *")) locked.hidden = false;
    }
  };
})();
