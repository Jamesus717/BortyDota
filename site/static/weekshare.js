/* "Share your week" on /me/: a 1200×630 picture of the week card. Loaded by report.js on the first click; drawing
   basics and save/share come from reportcard.js. Only facts the page already shows this player: no name, id or
   match number, and a free player's picture is made from free data only. */
"use strict";
(() => {
  const LATE = 3;   // report.js LATE_MINUTES

  /* The words on the picture. games/won: the week card's "last" block. results: compareGame() of the games that
     have a card. starts: every game's start, locked ones too (the newest `games` of them are this week's).
     week: the card's {late, of} for the habit item. habit: {name, late, of, looked} from the repeat habit box, or null. */
  function weekModel(D, { label, games, won, results, week, habit, starts = results.map(r => r.game.start) }) {
    const from = [...starts].sort((a, b) => b - a).slice(0, games).at(-1);   // the week's oldest game
    const recent = results.filter(r => r.game.start >= from).sort((a, b) => b.game.start - a.game.start);
    let work = null;
    if (habit && week?.late) work = { item: habit.name, text: `Late in ${week.late} of ${week.of} ${week.of === 1 ? "game" : "games"}`, sub: label };
    else if (habit?.late) work = { item: habit.name, text: `Late in ${habit.late} of ${habit.of} games`, sub: `In your latest ${habit.looked} games` };
    let best = null;
    for (const r of recent) {
      for (const b of r.compared) {
        const at = Math.round(b.minute), usual = Math.round(b.typical), name = D.items[b.key][0];
        const ahead = usual - at;
        if (ahead <= -LATE || ahead < 0 || name === work?.item || (best && ahead <= best.ahead)) continue;
        const hero = (D.heroes.find(h => h[0] === r.game.hero) || [0, "Unknown hero"])[1];
        best = { ahead, item: name, text: `${at} min, usual ${usual} min`, sub: hero };
      }
    }
    return { record: `${won}–${games - won}`, count: `${games} ${games === 1 ? "game" : "games"}`, label,
             blocks: [best && { kind: "best", head: "Best on-time item", ...best },
                      work && { kind: "work", head: "One thing to work on", ...work }].filter(Boolean) };
  }

  if (typeof module !== "undefined") module.exports = { weekModel };
  if (typeof window === "undefined") return;
  const { share, wrap, roundRect, C, DISPLAY, BODY, BRAND, SITE_HOST, FILE_SLUG } = window.dotawpaShare;

  /* One line at the biggest size from `size` down that fits; cut with "…" only below `min`. */
  function fit(ctx, text, x, y, width, weight, size, min, family) {
    for (; size > min; size -= 2) {
      ctx.font = `${weight} ${size}px ${family}`;
      if (ctx.measureText(text).width <= width) break;
    }
    ctx.font = `${weight} ${size}px ${family}`;
    ctx.fillText(wrap(ctx, text, width, 1)[0], x, y);
  }

  function draw(canvas, m) {
    canvas.width = 1200; canvas.height = 630;
    const ctx = canvas.getContext("2d");
    const say = (colour, ...args) => { ctx.fillStyle = colour; fit(ctx, ...args); };
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, 1200, 630);
    ctx.fillStyle = C.gold; ctx.fillRect(0, 0, 1200, 10);
    say(C.gold, BRAND, 56, 82, 500, 700, 38, 30, DISPLAY);
    ctx.textAlign = "right"; say(C.text, "My week in Dota 2", 1144, 80, 560, 600, 32, 24, BODY);
    // the record: left of the blocks, or alone in the middle
    const alone = !m.blocks.length, x = alone ? 600 : 266, width = alone ? 1088 : 420;
    ctx.textAlign = "center";
    say(C.text, m.record, x, 310, width, 800, alone ? 200 : 136, 60, DISPLAY);
    say(C.text, `wins and losses, ${m.count}`, x, 376, width, 600, 32, 22, BODY);
    say(C.haze, m.label, x, 420, width, 500, 30, 22, BODY);
    ctx.textAlign = "left";
    const height = 188, gap = 24;
    let y = 122 + (2 - m.blocks.length) * (height + gap) / 2;
    for (const b of m.blocks) {
      roundRect(ctx, 504, y, 640, height, 18);
      ctx.fillStyle = C.panel; ctx.fill();
      ctx.fillStyle = b.kind === "best" ? C.helps : C.hurts; ctx.fillRect(504, y + 18, 8, height - 36);
      say(b.kind === "best" ? C.helps : C.hurts, b.head, 540, y + 40, 576, 600, 24, 20, BODY);
      say(C.text, b.item, 540, y + 94, 576, 700, 44, 28, DISPLAY);
      say(C.text, b.text, 540, y + 136, 576, 600, 32, 24, BODY);
      say(C.haze, b.sub, 540, y + 170, 576, 500, 24, 20, BODY);
      y += height + gap;
    }
    ctx.fillStyle = C.line; ctx.fillRect(56, 546, 1088, 2);   // 24 under the lower box, as between the two
    ctx.textAlign = "center"; say(C.gold, SITE_HOST, 600, 600, 1088, 700, 40, 28, DISPLAY);
    ctx.textAlign = "left";
    return canvas;
  }

  window.dotawpaWeekShare = (D, facts, button) => {
    const m = weekModel(D, facts);
    share({ ...m, draw, title: "My week in Dota 2", text: `My week on ${BRAND}: ${m.record}` }, `${FILE_SLUG}-week.png`, button);
  };
})();
