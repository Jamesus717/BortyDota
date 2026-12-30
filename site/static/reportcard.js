/* Match report card on /me/ (premium feature 1): a grade and up to 3 plain lines per game, a 1200×630
   share image, and (premium) a Season card. The maths is plain functions so node can test it
   (tests/reportcard.test.mjs); the rest draws on top of the cards report.js has just drawn.

   report.js calls window.dotawpaCard(results, D, R, data) after it draws. results[i] = compareGame() for
   data.games[i], in the same order as the game cards. D = /data/draft.json, R = /data/report.json.
   ΔW values are tenths of a win chance point, like draft.json.
   The server decides how many games a plan gets (/api/games): free has one card, premium has all of them. */
"use strict";
(() => {
  const draft = typeof signedTenths === "function" ? { signedTenths } : require("./draft.js");
  const { swappedOut, timelineMarks, boughtAt, gamesWord } = typeof window === "undefined" ? require("./report.js") : window.dotawpaReportMaths;

  const GRADES = [[15, "A"], [8, "B"], [0, "C"], [-8, "D"]];   // average ΔW (tenths) at or above → letter, else F
  const LETTERS = ["A", "B", "C", "D", "F"];
  const MIN_GRADED = 2;       // fewer compared buys → no grade
  const OFF_MINUTES = 3;      // a timing line needs the buy this far after the best window...
  const WINDOW = 8;           // the best window: within this many minutes of the usual buy minute
  const OFF_DW = 5;           // ...and the curve where it was bought this far (tenths) under the peak
  const CITE_BUYS = 100;      // both curve points need this many buys (same floor as report.js timing())
  const DROP_LATE = 2;        // this many late buys → one letter lower
  const SUBTITLE = "Grades your item choices against the data, not how you played or who won.";

  const mean = list => list.reduce((s, v) => s + v, 0) / list.length;
  const n = v => Number(v).toLocaleString("en-GB");
  const min = v => `${Math.round(v)} min`;

  /* The letter for an average ΔW in tenths. */
  function letter(avg) {
    for (const [cut, l] of GRADES) if (avg >= cut) return l;
    return "F";
  }

  /* The minute players usually buy this item: on this position (R.pos_minutes, 100+ buys there),
     else across all roles on the hero (draft.json, the number the buy list shows). */
  function usual(R, game, buy) {
    const row = usualRow(R.pos_minutes, game.hero, game.position, buy.key);
    return row ? { minute: row[0], pos: game.position, n: row[1] } : { minute: buy.typical, pos: null, n: buy.n };
  }

  /* A late buy, or null. Curves are per hero (all roles), so only the player's own hero's curve counts.
     The best window is the highest curve point with CITE_BUYS+ buys within WINDOW minutes of the usual minute.
     Flagged when the buy is OFF_MINUTES+ after it and the curve where it was bought is OFF_DW+ under it,
     and it was also later than usual: a buy at or before the usual minute is never called late.
     Only late buys: most curves climb again at 40+ min (fewer, longer games), so an "early" flag would tell
     players to sit on a 25-min Blink until 42 min. The window limit keeps those far-off peaks out too. */
  function timingMiss(R, game, buy) {
    if (!buy.compared) return null;
    const points = R.curves.hero_item[`${game.hero}:${buy.key}`] || [];
    if (!points.length) return null;
    const u = usual(R, game, buy);
    if (Math.round(buy.minute) <= Math.round(u.minute)) return null;   // compared as shown, in whole minutes
    const solid = points.filter(p => p[2] >= CITE_BUYS && Math.abs(p[0] - u.minute) <= WINDOW);
    if (!solid.length) return null;
    const top = solid.reduce((a, b) => (b[1] > a[1] ? b : a));
    const here = points.reduce((a, b) => (Math.abs(b[0] - buy.minute) < Math.abs(a[0] - buy.minute) ? b : a));
    if (here[2] < CITE_BUYS) return null;
    const off = buy.minute - top[0];
    if (off < OFF_MINUTES || top[1] - here[1] < OFF_DW) return null;
    // off is shown next to the rounded minutes in the text ("19 min" vs "around 12 min"), so it subtracts those
    return { key: buy.key, minute: buy.minute, late: true, off: Math.round(buy.minute) - Math.round(top[0]), gap: top[1] - here[1],
             here: { minute: here[0], dw: here[1], n: here[2], ...(here[3] && { edge: here[3] }) },
             top: { minute: top[0], dw: top[1], n: top[2], ...(top[3] && { edge: top[3] }) },
             usual: u, small: buy.small };
  }

  /* The card for one compareGame() result: { grade, average, compared, late, misses, drop, lines }.
     drop says why the letter is one lower than the average gives (null: it isn't). grade is null with fewer than MIN_GRADED compared buys. Lines: the biggest timing miss, the biggest
     same-job swap (report.js worst), the strongest buy (report.js best).
     An item the game's advice swaps out (report.js swappedOut; `said` is behind.js's) gets no timing line and is not the
     strongest buy (the next one is, if any), so no card says both "sooner" or "strongest" and "buy something else". */
  function gradeCard(D, R, r, said) {
    const hero = heroName(D, r.game.hero);
    const misses = r.compared.map(b => timingMiss(R, r.game, b)).filter(Boolean).sort((a, b) => b.gap - a.gap || b.off - a.off);
    const late = misses.filter(m => m.late).length;
    const average = r.compared.length ? mean(r.compared.map(b => b.score)) : null;
    let grade = null, drop = null;
    if (r.compared.length >= MIN_GRADED) {
      grade = letter(Math.round(average));   // judged as printed
    }
    const item = key => (D.items[key] || [key])[0];
    if (grade && grade !== "F" && late >= DROP_LATE) {
      grade = LETTERS[LETTERS.indexOf(grade) + 1];
      drop = `${grade}, one letter down: ${late} items bought late.`;
    }
    const heroBuys = key => ((D.hero[r.game.hero] || {})[key] || [0, 0])[1];
    const lines = [];
    const vs = r.game.enemies.length ? " against these heroes" : "";   // /grade/ can be filled in without enemies
    const out = key => swappedOut(r.compared, said, key);
    const m = misses.find(x => !out(x.key));
    if (m) {
      const u = m.usual;
      lines.push({ kind: "timing", small: m.small,
        head: `${item(m.key)} ${m.off} min past its best time`,   // counted from the best-ΔW minute, not the usual one
        text: `You bought it at ${min(m.minute)}` +
          ` (usual ${u.pos ? `on pos ${u.pos}` : `on ${hero}`}: ${min(u.minute)}, ${n(u.n)} buys).` +
          ` On ${hero}, all roles, it's linked to the most ΔW ${boughtAt(m.top.minute, m.top.edge)}: ${draft.signedTenths(m.top.dw)}` +
          ` (${n(m.top.n)} buys) vs ${draft.signedTenths(m.here.dw)} ${boughtAt(m.here.minute, m.here.edge)} (${n(m.here.n)} buys).` });
    }
    if (r.worst) {
      const w = r.worst;
      lines.push({ kind: "swap", small: w.small || w.swap.small,
        head: `${item(w.swap.key)} over ${item(w.key)}`,
        text: `You bought ${item(w.key)} at ${min(w.minute)}, linked to ${draft.signedTenths(w.score)}${vs}` +
          ` (${n(w.n)} buys on ${hero}). ${item(w.swap.key)} does the same job and was linked to ${draft.signedTenths(w.swap.score)}${vs}` +
          ` (${n(heroBuys(w.swap.key))} buys).` });
    }
    const b = r.best && !out(r.best.key) ? r.best
      : r.best && r.compared.filter(x => x.score > 0 && !out(x.key)).sort((x, y) => y.score - x.score)[0];
    if (b) {
      // Late as the buy timeline on the same card judges it: the number stays, but an ember "+N" buy isn't praised.
      const after = timelineMarks(r.game, [b])[0].pace === "late" ? ", later than usual," : ",";
      lines.push({ kind: "best", small: b.small,
        head: `Strongest buy: ${item(b.key)}`,
        text: `At ${min(b.minute)}${after} linked to ${draft.signedTenths(b.score)}${vs} (${n(b.n)} buys on ${hero}).` });
    }
    const noData = grade ? null : r.buys.length ? "Not enough data: fewer than 2 item buys in this game could be compared."
      : "No core item buys recorded in this game.";
    return { grade, noData, average, compared: r.compared.length, late, misses, vs, drop, lines: lines.slice(0, 3) };
  }

  /* The Season card numbers over the graded games: the average grade by letter points (A 4 … F 0). */
  function season(results, cards) {
    const graded = cards.filter(c => c.grade);
    const buys = results.flatMap(r => r.compared.map(b => b.score));
    const points = graded.map(c => 4 - LETTERS.indexOf(c.grade));
    const avg = points.length ? mean(points) : null;
    return {
      games: results.length, wins: results.filter(r => r.game.won).length, graded: graded.length, buys: buys.length,
      average: buys.length ? mean(buys) : null,
      grade: avg == null ? null : LETTERS[4 - Math.round(avg)],
      points: avg,
      late: cards.reduce((s, c) => s + c.late, 0),
      spread: Object.fromEntries(LETTERS.map(l => [l, graded.filter(c => c.grade === l).length])),
    };
  }

  function heroName(D, id) {
    const h = (D.heroes || []).find(x => x[0] === id);
    return h ? h[1] : "this hero";
  }

  const posText = g => (g.position ? `Pos ${g.position}` : "Any role");
  const date = typeof window === "undefined" ? require("./report.js").date : window.dotawpaDate;
  /* The share card's top line. A missing or junk start time drops out, separator and all; so does the result
     of a game typed in on /grade/. */
  const kicker = g => [g.won == null ? null : g.won ? "Won" : "Lost", posText(g), date(g.start)].filter(Boolean).join(" · ");

  if (typeof module !== "undefined") module.exports = { letter, usual, timingMiss, gradeCard, season, kicker, SUBTITLE };
  if (typeof window === "undefined") return;

  /* ---- drawing ---- */
  function el(tag, cls, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
  }
  const gradeClass = g => (g ? `rc-grade g-${g.toLowerCase()}` : "rc-grade g-none");
  const TAG = { timing: "Timing", swap: "Swap" };   // the strongest-buy line says so in its heading
  const smallTag = () => el("span", "rg-small", "smaller sample");

  function badge(card) {
    const b = el("span", gradeClass(card.grade), card.grade || "–");
    b.title = card.grade
      ? `Grade ${card.grade}: ${card.compared} item buys compared, average ${draft.signedTenths(Math.round(card.average))} ΔW${card.vs}`
        + (card.drop ? `, one letter lower for ${card.late} late buys` : "")
      : card.noData;
    b.setAttribute("aria-label", card.grade ? `Item grade ${card.grade}` : `No item grade. ${card.noData}`);
    return b;
  }

  function linesBox(card) {
    const box = el("div", "rc-box");
    box.append(el("p", "rc-sub faint", card.grade
      ? `${SUBTITLE} Based on ${card.compared} item buys compared.`
      : `${SUBTITLE} ${card.noData}`));
    if (card.drop) box.append(el("p", "rc-drop", card.drop));
    if (card.lines.length) {
      box.append(el("ul", "rc-lines", ...card.lines.map(l => el("li", `rc-line rc-${l.kind}`,
        TAG[l.kind] ? el("span", "rc-tag", TAG[l.kind]) : null, el("b", null, l.head, ". "), el("span", "rc-text", l.text), l.small ? " " : null, l.small ? smallTag() : null))));
    }
    return box;
  }

  /* ---- share image: text and shapes only. No Valve CDN images: cross-origin images taint the canvas. ---- */
  const W = 1200, H = 630;
  const C = { bg: "#000000", panel: "#15140f", line: "#34302a", text: "#f6f4ec", haze: "#bdb8a8", gold: "#e8b54a",
              helps: "#23aebd", hurts: "#ff6a3d", dusk: "#a19c8c" };
  const GRADE_COLOUR = { A: C.helps, B: C.helps, C: C.gold, D: C.hurts, F: C.hurts };
  const DISPLAY = '"Unbounded", system-ui, sans-serif', BODY = '"IBM Plex Sans", system-ui, sans-serif';
  // The brand and live host come from the page (application-name meta, canonical link), both written from
  // site_config.json, so a rename or domain move needs no change here. Node tests have no document.
  const DOC = typeof document === "undefined" ? null : document;
  const BRAND = (DOC && DOC.querySelector('meta[name="application-name"]')?.content) || "BortyDota";
  const SITE_HOST = (() => {
    try { return new URL(DOC.querySelector('link[rel="canonical"]').href).host; } catch (e) { return typeof location === "undefined" ? "" : location.host; }
  })();
  const FILE_SLUG = BRAND.toLowerCase().replace(/[^a-z0-9]+/g, "");

  /* Split text into lines that fit maxWidth; at most maxLines, the last one cut with "…". */
  function wrap(ctx, text, maxWidth, maxLines) {
    const words = text.split(/\s+/), out = [];
    let cur = "";
    for (const w of words) {
      const next = cur ? `${cur} ${w}` : w;
      if (ctx.measureText(next).width <= maxWidth || !cur) cur = next;
      else { out.push(cur); cur = w; }
    }
    if (cur) out.push(cur);
    if (out.length > maxLines) {
      const kept = out.slice(0, maxLines);
      let last = kept[maxLines - 1];
      while (last && ctx.measureText(`${last}…`).width > maxWidth) last = last.slice(0, -1);
      kept[maxLines - 1] = `${last.trimEnd()}…`;
      return kept;
    }
    return out;
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  /* model: { grade, kicker, title, meta, lines: [{kind, head, text}], foot }
     The image is shared without the page around it, so its footer says what ΔW means. */
  function paint(canvas, model) {
    canvas.width = W; canvas.height = H;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = C.gold; ctx.fillRect(0, 0, W, 8);
    ctx.textBaseline = "alphabetic";
    // wordmark
    ctx.fillStyle = C.gold; ctx.font = `700 34px ${DISPLAY}`; ctx.fillText(BRAND, 56, 74);
    ctx.fillStyle = C.haze; ctx.font = `500 24px ${BODY}`; ctx.textAlign = "right"; ctx.fillText(SITE_HOST, W - 56, 72);
    ctx.textAlign = "left";
    // grade tile
    const gx = 56, gy = 112, gs = 196;
    roundRect(ctx, gx, gy, gs, gs, 28);
    ctx.fillStyle = C.panel; ctx.fill();
    ctx.lineWidth = 4; ctx.strokeStyle = model.grade ? GRADE_COLOUR[model.grade] : C.line; ctx.stroke();
    ctx.fillStyle = model.grade ? GRADE_COLOUR[model.grade] : C.dusk;
    ctx.font = `800 ${model.grade ? 132 : 64}px ${DISPLAY}`; ctx.textAlign = "center";
    ctx.fillText(model.grade || "–", gx + gs / 2, gy + gs / 2 + (model.grade ? 48 : 22));
    ctx.fillStyle = C.haze; ctx.font = `600 20px ${BODY}`;
    ctx.fillText(model.grade ? "item grade" : "not enough data", gx + gs / 2, gy + gs + 34);
    ctx.textAlign = "left";
    // title block
    const tx = 290, tw = W - tx - 56;
    ctx.fillStyle = C.dusk; ctx.font = `600 22px ${BODY}`; ctx.fillText(model.kicker, tx, 138);
    ctx.fillStyle = C.text; ctx.font = `700 50px ${DISPLAY}`;
    ctx.fillText(wrap(ctx, model.title, tw, 1)[0], tx, 196);
    ctx.fillStyle = C.haze; ctx.font = `500 24px ${BODY}`;
    const meta = wrap(ctx, model.meta, tw, 2);
    meta.forEach((row, i) => ctx.fillText(row, tx, 236 + i * 30));
    // lines: each is drawn only if it fits whole above the footer
    const bottom = H - 96;
    let y = 296 + (meta.length - 1) * 30;
    for (const l of model.lines.slice(0, 3)) {
      ctx.font = `400 19px ${BODY}`;
      const rows = wrap(ctx, l.text, tw - 24, 2);
      const height = 26 + rows.length * 23;
      if (y + height > bottom) break;
      const colour = l.kind === "best" ? C.helps : l.kind === "swap" ? C.hurts : C.gold;
      ctx.fillStyle = colour; ctx.fillRect(tx, y - 20, 6, height);
      ctx.font = `700 23px ${BODY}`; ctx.fillStyle = C.text;
      ctx.fillText(wrap(ctx, l.small ? `${l.head} · smaller sample` : l.head, tw - 24, 1)[0], tx + 22, y);
      ctx.font = `400 19px ${BODY}`; ctx.fillStyle = C.haze;
      rows.forEach((row, i) => ctx.fillText(row, tx + 22, y + 26 + i * 23));
      y += height + 16;
    }
    // footer
    ctx.fillStyle = C.line; ctx.fillRect(56, H - 84, W - 112, 2);
    ctx.fillStyle = C.dusk; ctx.font = `400 19px ${BODY}`;
    ctx.fillText(wrap(ctx, model.foot, W - 112, 1)[0], 56, H - 50);
    ctx.fillText(wrap(ctx, model.key, W - 112, 1)[0], 56, H - 22);
    return canvas;
  }

  async function share(model, filename, button) {
    const label = button.textContent;
    button.disabled = true;
    try {
      if (document.fonts && document.fonts.load) {
        await Promise.all([document.fonts.load(`700 34px ${DISPLAY}`), document.fonts.load(`400 20px ${BODY}`),
                           document.fonts.load(`700 24px ${BODY}`)]).catch(() => {});
      }
      const canvas = (model.draw || paint)(document.createElement("canvas"), model);
      const blob = await new Promise(res => canvas.toBlob(res, "image/png"));
      if (!blob) throw new Error("png");
      const file = typeof File === "function" ? new File([blob], filename, { type: "image/png" }) : null;
      const phone = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
      if (phone && file && navigator.canShare && navigator.canShare({ files: [file] })) {
        try {
          await navigator.share({ files: [file], title: model.title, text: model.text || `My item grade on ${BRAND}` });
          return;
        } catch (err) {
          if (err && err.name === "AbortError") return;   // closed the share sheet: nothing to do
        }
      }
      const url = URL.createObjectURL(blob);
      const a = el("a");
      a.href = url; a.download = filename;
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch {
      button.textContent = "Couldn't make the image";
      setTimeout(() => { button.textContent = label; }, 3000);
    } finally {
      button.disabled = false;
    }
  }

  function shareButton(label, model, filename) {
    const b = el("button", "btn line rc-share", label);
    b.type = "button";
    b.addEventListener("click", () => share(model, filename, b));
    return b;
  }

  const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

  const dwKey = D => `ΔW = change in win chance after buying an item, in points. From ${n(D.totals ? D.totals.matches : 0)} ranked games, ${D.scope ? D.scope.patch : ""}.`;

  function gameModel(D, r, card) {
    const g = r.game, hero = heroName(D, g.hero);
    const enemies = g.enemies.map(id => heroName(D, id)).join(", ");
    return {
      grade: card.grade,
      kicker: kicker(g),
      title: hero,
      meta: [g.duration && `${Math.round(g.duration / 60)} min`, g.kda && g.kda.join("/"), enemies && `vs ${enemies}`]
        .filter(Boolean).join(" · ") || "Items typed in by hand",
      // A miss left out above (the advice swaps the item) is no reason to say there was none.
      lines: card.lines.length || card.misses.length ? card.lines : [{ kind: "best", head: "No clear misses", text: "No timing miss or same-job swap stood out in this game." }],
      foot: `${SUBTITLE} ${card.compared} buys compared.`,
      key: dwKey(D),
    };
  }

  function seasonBox(D, s) {
    const tile = (big, small) => el("div", "rg-tile", el("b", null, big), el("span", "faint", small));
    const box = el("section", "rc-season");
    box.setAttribute("data-rc-season", "");
    const model = {
      grade: s.grade, kicker: "Season card", title: gamesWord(s.graded).replace(" ", " graded "),
      meta: `${gamesWord(s.games).replace(" ", " ranked ")}, ${s.wins} won · ${s.buys} item buys compared` +
        (s.average != null ? ` · average ${draft.signedTenths(Math.round(s.average))} ΔW against your enemies` : ""),
      lines: [s.late
        ? { kind: "timing", head: `${s.late} late ${s.late === 1 ? "buy" : "buys"} flagged`,
            text: "Later than usual, and 3+ min after the time the item is linked to the most ΔW on that hero." }
        : { kind: "best", head: "No late buys flagged",
            text: "No buy was both later than usual and well past the time it's linked to the most ΔW." }],
      foot: SUBTITLE,
      key: dwKey(D),
    };
    box.append(
      el("div", "rc-season-head", el("span", gradeClass(s.grade), s.grade || "–"),
        el("div", null, el("h3", null, "Season card"),
          el("p", "faint", s.graded ? `Average item grade over ${s.graded} graded ${s.graded === 1 ? "game" : "games"}. ${SUBTITLE}`
            : `None of these games had 2+ item buys to compare yet. ${SUBTITLE}`))),
      el("div", "rg-tiles",
        tile(`${s.graded} of ${s.games}`, `${s.games === 1 ? "game" : "games"} graded (2+ item buys compared)`),
        // no-break spaces keep each letter with its count, so a wrap only falls after a "·"
        tile(LETTERS.map(l => `${l} ${s.spread[l]}`).join(" · "), s.graded === 1 ? "grade in that game" : "grades across those games"),
        tile(String(s.late), "late buys flagged: later than usual and 3+ min after the time linked to the most ΔW")),
      s.graded ? shareButton("Share season card", model, `${FILE_SLUG}-season.png`) : null);
    return box;
  }

  window.dotawpaGrade = { gradeCard, season };   // progress.js grades its weeks the same way
  window.dotawpaShare = { share, wrap, roundRect, C, DISPLAY, BODY, BRAND, SITE_HOST, FILE_SLUG };   // weekshare.js

  window.dotawpaCard = (results, D, R, data) => {
    const root = document.querySelector("[data-report]");
    if (!root) return;
    const articles = root.querySelectorAll("[data-report-games] > .rg");
    const cards = results.map(r => gradeCard(D, R, r));
    const shareCard = (r, card) => shareButton("Share card", gameModel(D, r, card),
      `${FILE_SLUG}-${slug(heroName(D, r.game.hero))}-${r.game.id}.png`);
    // report.js calls this once behind.js has drawn its line in the latest game.
    window.dotawpaCardSaid = said => {
      const old = articles[0]?.querySelector(".rc-box");
      if (!old) return;
      const card = gradeCard(D, R, results[0], said), box = linesBox(card);
      if (card.grade) box.append(shareCard(results[0], card));
      old.replaceWith(box);
    };
    results.forEach((r, i) => {
      const art = articles[i], card = cards[i];
      if (!art) return;
      art.querySelector(".rg-head").prepend(badge(card));
      const box = linesBox(card);
      if (card.grade) box.append(shareCard(r, card));
      const calls = art.querySelector(".rg-calls");
      art.querySelector(".rg-head").after(box);   // grade and result, then the takeaways, then the timeline
      // The card's lines carry the same swap and strongest buy as these callouts: show them once.
      if (card.lines.some(l => l.kind !== "timing")) calls.hidden = true;
    });
    root.querySelector("[data-rc-season]")?.remove();
    if (data.plan === "premium" && results.length) {
      root.querySelector("[data-report-games]").before(seasonBox(D, season(results, cards)));   // season card first, then the games
    }
  };
})();
