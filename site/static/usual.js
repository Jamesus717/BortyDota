/* The usual minute for a buy on this hero in this position: [minute, buys] from report.json's pos_minutes, or
   undefined (no position, or too few buys there). The one copy of the rule: the /me/ cards (report.js,
   reportcard.js) and the repeat habit (functions/_lib/habit.ts) both use it. */
globalThis.usualRow = (posMinutes, hero, position, key) =>
  position ? (posMinutes || {})[`${hero}:${position}:${key}`] : undefined;

/* The hero page tab for a role (the hero pool and the "Before you queue" card on /me/). build_site.py writes
   /heroes/<slug>/pos-<n>/ for every role with an export block except the hero's default (home) role, whose build is
   /heroes/<slug>/ itself. A role_strength row means the role has an export block (both need 300+ games from the same
   hero file), and its home flag mirrors herobuild default_position, so only a row that isn't home links to pos-<n>.
   Anything else (home, a thin role, a role with no games, a hero with no role data) goes to /heroes/<slug>/, which
   always exists: never a 404. */
globalThis.roleHref = (R, slug, hero, pos) => {
  const row = pos && (R.role_strength || {})[`${hero}:${pos}`];
  return row && !row[4] ? `/heroes/${slug}/pos-${pos}/` : `/heroes/${slug}/`;
};

/* One hero + position's timing targets: core items bought in MIN+ of these games that have a usual minute, ordered
   by it. games: each game's core buys [{key, minute}], newest first. you = the player's median minute; late = lateAt+
   whole minutes after the usual one. recent / earlier: the same median in the last 5 games against the ones before,
   only when both sides have MIN+ buys. Shared by heropool.js and the free plan's one target (habit.ts). */
globalThis.timingTargets = (posMinutes, hero, position, games, lateAt) => {
  const MIN = 3, RECENT = 5, items = new Map();
  games.forEach((buys, i) => {
    const seen = new Set();
    for (const b of buys) {
      if (seen.has(b.key) || !usualRow(posMinutes, hero, position, b.key)) continue;
      seen.add(b.key);
      if (!items.has(b.key)) items.set(b.key, []);
      items.get(b.key).push({ game: i, minute: b.minute });
    }
  });
  const median = list => {
    const s = list.map(x => x.minute).sort((a, b) => a - b), mid = s.length >> 1;
    return Math.round(s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2);
  };
  return [...items].filter(([, list]) => list.length >= MIN).map(([key, list]) => {
    const usual = usualRow(posMinutes, hero, position, key)[0], you = median(list);
    const now = list.filter(x => x.game < RECENT), before = list.filter(x => x.game >= RECENT);
    const trend = now.length >= MIN && before.length >= MIN ? { recent: median(now), earlier: median(before) } : {};
    return { key, usual, you, games: list.length, late: you - Math.round(usual) >= lateAt, ...trend };
  }).sort((a, b) => a.usual - b.usual);
};

/* The week's item-time challenge, shown with the goals on /me/ (goals.js; functions/_lib/habit.ts for the free
   plan): one per hero for the n most played, an item bought in 3+ games on that hero and position that has a usual
   minute; of those, the one made on time least often. Picked from games before Monday 00:00 UTC, so it stays put all
   week; with too few of those, from the oldest games that are enough. made / of: this week's games on that hero and
   position. run: the newest of them in a row (any week) that made the minute. games: [{ hero, position, start,
   buys: [{ key, minute }] }]. */
globalThis.weekChallenges = (posMinutes, games, at, n) => {
  const MIN = 3, WEEK = 7 * 86400, FIRST_MONDAY = 4 * 86400;
  const monday = at - ((at - FIRST_MONDAY) % WEEK);
  const oldest = [...games].sort((a, b) => a.start - b.start);
  const bought = (g, key) => g.buys.find(b => b.key === key);
  const made = (g, c) => !!bought(g, c.key) && Math.round(bought(g, c.key).minute) <= c.minute;
  const own = (list, c) => list.filter(g => g.hero === c.hero && g.position === c.pos);
  const pick = list => {
    const played = new Map(), items = new Map();
    for (const g of list) {
      played.set(g.hero, (played.get(g.hero) || 0) + 1);
      for (const { key } of g.buys) {
        const row = usualRow(posMinutes, g.hero, g.position, key);
        if (row) items.set(`${g.hero}:${g.position}:${key}`, { hero: g.hero, pos: g.position, key, minute: Math.round(row[0]) });
      }
    }
    const best = new Map();
    for (const c of items.values()) {
      const mine = own(list, c), of = mine.filter(g => bought(g, c.key)).length;
      if (of < MIN) continue;
      const share = mine.filter(g => made(g, c)).length / mine.length, was = best.get(c.hero);
      if (!was || share < was.share || (share === was.share && of > was.of)) best.set(c.hero, { c, share, of });
    }
    return [...best.values()].sort((a, b) => played.get(b.c.hero) - played.get(a.c.hero)).slice(0, n).map(x => x.c);
  };
  let list = pick(oldest.filter(g => g.start < monday));
  for (let i = MIN; !list.length && i <= oldest.length; i++) list = pick(oldest.slice(0, i));
  return list.map(c => {
    const mine = own(oldest, c), week = mine.filter(g => g.start >= monday);
    let run = 0;
    while (run < mine.length && made(mine[mine.length - 1 - run], c)) run += 1;
    return { ...c, made: week.filter(g => made(g, c)).length, of: week.length, run };
  });
};

/* "Your week" on /me/ (report.js, functions/api/games.ts): 7-day weeks back from `at` (unix seconds), by a game's
   start. A game exactly 7 days old is in the older week only. full: the list is cut to the newest N games, so weeks
   older than its oldest game are unknown; games from before `patch` are never fetched. cut says which, if either. */
globalThis.weekList = (games, at, full, patch) => {
  const WEEK = 7 * 86400, oldest = Math.min(...games.map(g => g.start)), out = [];
  for (let i = 0; i < 2 || at - i * WEEK > oldest; i++) {
    const from = at - (i + 1) * WEEK;
    out.push({ from, to: from + WEEK, games: games.filter(g => g.start > from && (!i || g.start <= from + WEEK)),
               cut: full && oldest > from ? "games" : from < patch ? "patch" : null });
  }
  return out;
};

/* The last two weeks as numbers only. A cut week before is null. count: one item's {late, of} in a list of games,
   kept only when it was bought in 3+ of them. */
globalThis.weekSummary = (games, at, full, patch, count) => {
  const [last, before] = weekList(games, at, full, patch);
  const side = w => ({ games: w.games.length, won: w.games.filter(g => g.won).length });
  const item = w => { const c = count?.(w.games); return c && c.of >= 3 ? c : undefined; };
  return { last: side(last), lastCut: last.cut, before: before.cut ? null : side(before), why: before.cut,
           habit: { last: item(last), before: before.cut ? undefined : item(before) } };
};

/* "Enemies you keep meeting" (report.js, functions/api/games.ts): enemy hero ids met in 3+ of these games, most lost to
   first (then the lower win rate, then the one met more recently), with the player's wins in those games and the hero they played
   most in them (a tie goes to the one played more recently), and the role they had most on it there (pos, left out when none is known). */
globalThis.enemiesMet = games => {
  const met = new Map();
  for (const g of games) for (const id of new Set(g.enemies || [])) {
    const m = met.get(id) || { id, n: 0, won: 0, last: 0, mine: new Map() };
    met.set(id, m);
    const h = m.mine.get(g.hero) || { n: 0, last: 0, roles: new Map() };
    m.mine.set(g.hero, h);
    h.n += 1;
    h.last = Math.max(h.last, g.start);
    if (g.position) {
      const p = h.roles.get(g.position) || { n: 0, last: 0 };
      h.roles.set(g.position, { n: p.n + 1, last: Math.max(p.last, g.start) });
    }
    m.n += 1;
    m.won += g.won ? 1 : 0;
    m.last = Math.max(m.last, g.start);
  }
  return [...met.values()].filter(m => m.n >= 3).sort((a, b) => (b.n - b.won) - (a.n - a.won) || a.won / a.n - b.won / b.n || b.last - a.last || a.id - b.id)
    .map(({ id, n, won, mine }) => {
      const most = map => [...map].sort(([, a], [, b]) => b.n - a.n || b.last - a.last)[0];
      const [hero, { roles }] = most(mine), pos = most(roles)?.[0];
      return { id, n, won, hero, ...(pos && { pos }) };
    });
};

/* The /me/ "show the rest" button: a real button that keeps aria-expanded and its words. toggle(open) shows or
   hides what it controls. Used by the other games (report.js), the hero pool and the goal form. */
globalThis.foldButton = (id, more, less, toggle, open = false) => {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn line fold";
  b.setAttribute("aria-controls", id);
  const set = on => {
    b.setAttribute("aria-expanded", String(on));
    b.textContent = on ? less : more;
  };
  set(open);
  b.addEventListener("click", () => {
    const on = b.getAttribute("aria-expanded") !== "true";
    set(on);
    toggle(on);
  });
  return b;
};
