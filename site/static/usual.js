/* The usual minute for a buy on this hero in this position: [minute, buys] from report.json's pos_minutes, or
   undefined (no position, or too few buys there). The one copy of the rule: the /me/ cards (report.js,
   reportcard.js) and the repeat habit (functions/_lib/habit.ts) both use it. */
globalThis.usualRow = (posMinutes, hero, position, key) =>
  position ? (posMinutes || {})[`${hero}:${position}:${key}`] : undefined;
