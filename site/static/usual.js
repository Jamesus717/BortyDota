/* The usual minute for a buy on this hero in this position: [minute, buys] from report.json's pos_minutes, or
   undefined (no position, or too few buys there). The one copy of the rule: the /me/ cards (report.js,
   reportcard.js) and the repeat habit (functions/_lib/habit.ts) both use it. */
globalThis.usualRow = (posMinutes, hero, position, key) =>
  position ? (posMinutes || {})[`${hero}:${position}:${key}`] : undefined;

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
