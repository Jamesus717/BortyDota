/* BortyDota "Build to Dota 2" on the counter build page: download the hero's build as an in-game guide (.build).
   draft.js calls window.dotawpaGuide({ hero, enemies, pos, premium, out }) after drawing its results.
   The standard build is free. The "vs these enemies" variant is for founders: /api/build checks the plan
   on the server and answers 403 {error:"premium"} otherwise; this file only draws the matching button.
   The hero pages need no JS: their button is a plain link (site/guide_data.py). Pure helpers are tested in
   tests/guide.test.mjs. */
"use strict";

const POS_LABEL_LONG = p => `Pos ${p}`;
const GUIDE_POS = ["all", "1", "2", "3", "4", "5"];
const GUIDE_POS_LABEL = { all: "All roles", 1: "Pos 1", 2: "Pos 2", 3: "Pos 3", 4: "Pos 4", 5: "Pos 5" };

/** /api/build URL. enemyIds: [] for the standard (free) build. */
function guideUrl(heroId, pos, enemyIds) {
  const p = new URLSearchParams({ hero: String(heroId), pos });
  if (enemyIds && enemyIds.length) p.set("vs", enemyIds.join(","));
  return `/api/build?${p}`;
}

/** The file name from a content-disposition header, or a safe fallback. */
function guideFileName(disposition, fallback) {
  const m = /filename="([A-Za-z0-9_.-]+\.build)"/.exec(disposition || "");
  return m ? m[1] : fallback;
}

/** Why a /api/build response can't be saved as a .build file, or null if it can. The server answers errors as
    JSON (and a dev server may answer HTML), so a bad status or a JSON/HTML body must never be saved. */
function guideFailMessage(status, contentType) {
  if (status === 403) return "This one is for founders. Sign in again if you just joined.";
  const type = String(contentType || "").toLowerCase();
  if (status < 200 || status >= 300 || type.includes("json") || type.includes("html"))
    return "That didn't work. Try again in a moment.";
  return null;
}

/** Roles with a build in /data/builds/<id>.json, most played first ("all" always first), with games. */
function guideRoles(file) {
  const pos = (file && file.positions) || {};
  return GUIDE_POS.filter(p => pos[p])
    .map(p => ({ pos: p, games: pos[p].games || 0 }))
    .sort((a, b) => (a.pos === "all" ? -1 : b.pos === "all" ? 1 : b.games - a.games));
}

/** The line from a preview=1 answer, or null if the answer isn't one. */
function guidePreviewText(d, enemyCount, itemName) {
  if (!d || !Number.isInteger(d.count) || d.count < 0) return null;
  const one = enemyCount === 1;
  if (d.count === 0) return one ? "This enemy doesn't change this build." : `These ${enemyCount} don't change this build.`;
  if (!d.item || (d.dir !== "up" && d.dir !== "down")) return null;
  const items = d.count === 1 ? "1 item" : `${d.count} items`;
  return `Against ${one ? "this hero" : "these heroes"}, the guide flags ${items}. Biggest ${d.dir === "up" ? "gain" : "loss"}: ${itemName(d.item)}.`;
}

const previewCache = new Map();   // url -> answer, so the same lineup is asked once per page
let howOpen = false;   // the fold stays as the player left it when a new build redraws the box

if (typeof module !== "undefined") module.exports = { guideUrl, guideFileName, guideFailMessage, guideRoles, guidePreviewText };

if (typeof window !== "undefined") window.dotawpaGuide = async ({ hero, enemies, pos, premium, out, items }) => {
  const root = document.getElementById("draft");
  const founders = (root && root.dataset.founders) || "/premium/";
  const el = (tag, cls, text) => {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    if (text != null) x.textContent = text;
    return x;
  };
  const box = el("div", "dg");
  box.append(el("h3", null, "Get this build in Dota 2"));
  out.append(box);

  let file = null;
  try {
    const r = await fetch(`/data/builds/${hero.id}.json`);
    if (r.ok) file = await r.json();
  } catch { /* shown below */ }
  const roles = guideRoles(file);
  if (!roles.length) { box.append(el("p", "muted", `No guide file for ${hero.name} yet.`)); return; }

  const row = el("div", "dg-row");
  const label = el("label", "faint", "Role");
  const select = el("select");
  select.id = "dg-pos";
  label.htmlFor = "dg-pos";
  for (const r of roles) {
    const o = el("option", null, `${GUIDE_POS_LABEL[r.pos]} · ${r.games.toLocaleString("en-GB")} ${r.games === 1 ? "game" : "games"}`);
    o.value = r.pos;
    select.append(o);
  }
  if (pos && roles.some(r => r.pos === pos)) select.value = pos;   // the role picked on the page
  row.append(label, select);

  const buttons = el("div", "dg-row dg-btns");
  const note = el("p", "faint dg-note");
  note.setAttribute("role", "status");
  // The all-roles warning holds only while "all" is the chosen role; `rest` is what the note says after it.
  const missing = pos && !roles.some(r => r.pos === pos);
  let rest = "";
  const say = () => {
    note.textContent = (missing && select.value === "all"
      ? `No guide file for ${POS_LABEL_LONG(pos)} yet, so the download is the all-roles build. ` : "") + rest;
  };
  select.addEventListener("change", say);
  const standard = el("a", "btn line", enemies.length ? "Standard build" : "Download this build");
  standard.rel = "nofollow";
  standard.setAttribute("download", "");
  const sync = () => { standard.href = guideUrl(hero.id, select.value, []); };
  select.addEventListener("change", sync);
  sync();

  /** Fetch a .build and save it; on an error say so in the note instead of saving the error text. */
  const download = async (url) => {
    note.textContent = "Making your guide…";
    try {
      const r = await fetch(url, { credentials: "same-origin" });
      const fail = guideFailMessage(r.status, r.headers.get("content-type"));
      if (fail) { note.textContent = fail; return false; }
      const blob = await r.blob();
      const a = el("a");
      a.href = URL.createObjectURL(blob);
      a.download = guideFileName(r.headers.get("content-disposition"), `${hero.slug}.build`);
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      return true;
    } catch {
      note.textContent = "That didn't work. Check your connection and try again.";
      return false;
    }
  };
  // The free link keeps its href (works without JS), but a click goes through download() so a server error
  // shows a message instead of saving the JSON error as a .build file.
  let busy = false;
  standard.addEventListener("click", async (e) => {
    e.preventDefault();
    if (busy) return;
    busy = true;
    const before = note.textContent;
    try {
      if (await download(standard.href)) note.textContent = before;
    } finally {
      busy = false;
    }
  });

  if (enemies.length) {
    const n = enemies.length;
    const what = `Download this build vs ${n === 1 ? "this enemy" : `these ${n}`}`;
    const pitch = `The standard build is free. Founders also get the items that gain most against ${n === 1 ? "this enemy" : "these enemies"}.`;
    let vsButton;
    if (premium) {
      const vs = el("button", "btn primary", what);
      vs.type = "button";
      vs.addEventListener("click", async () => {
        vs.disabled = true;
        try {
          if (await download(guideUrl(hero.id, select.value, enemies.map(h => h.id))))
            note.textContent = `Downloaded: the standard build plus any items that gain or lose against ${enemies.map(h => h.name).join(", ")}.`;
        } finally {
          vs.disabled = false;
        }
      });
      vsButton = vs;
      buttons.append(vs, standard);
    } else {
      const lock = el("a", "btn line dg-lock");
      const star = el("span", "vm vm-star");   // drawn: ★ is missing from the fonts (an empty box)
      star.setAttribute("aria-hidden", "true");
      lock.append(star, ` ${what}`);
      lock.href = founders;
      lock.title = "For founders";
      vsButton = lock;
      buttons.append(lock, standard);
      rest = pitch;
    }
    say();
    // Preview for everyone: one line above the buttons. The CSS holds its room; on any failure it stays empty.
    const line = el("p", "dg-preview");
    line.setAttribute("role", "status");
    box.append(line);
    const itemName = (key) => (items && items[key] && items[key][0]) || key.replace(/_/g, " ");
    let timer, wanted;
    const show = (d) => {
      const text = guidePreviewText(d, n, itemName);
      line.textContent = text || "";
      line.hidden = !!d && !text;   // d null: still asking, so hold the room
      const fits = !!text && d.count === 0;   // no change: hide the lineup button but keep its room
      if (fits === (vsButton.style.visibility === "hidden")) return;   // leave the note (and any download message) alone
      note.style.minHeight = `${note.offsetHeight}px`;   // a shorter note mustn't shrink the box
      vsButton.style.visibility = fits ? "hidden" : "";
      vsButton.style.order = fits ? "1" : "";
      if (!premium) { rest = fits ? "The standard build is free." : pitch; say(); }
    };
    const preview = () => {
      clearTimeout(timer);
      const url = `${guideUrl(hero.id, select.value, enemies.map(h => h.id).sort((a, b) => a - b))}&preview=1`;
      wanted = url;
      if (previewCache.has(url)) { show(previewCache.get(url)); return; }
      show(null);
      const none = () => { if (wanted === url) line.hidden = true; };   // no preview: no blank gap
      timer = setTimeout(async () => {
        try {
          const r = await fetch(url);
          if (!r.ok) return none();
          const d = await r.json();
          previewCache.set(url, d);
          if (wanted === url) show(d);   // a later role pick wins
        } catch { none(); }
      }, 250);
    };
    select.addEventListener("change", preview);
    preview();
  } else {
    buttons.append(standard);
    rest = "Add enemies to see which items gain most against them (founders).";
    say();
  }
  box.append(buttons, note);
  const how = el("p", "faint");
  how.append("An in-game guide file for the shop's guide panel. ");
  const link = el("a", null, "How to install");
  link.href = "/how-it-works/#dota-guide";
  how.append(link, ". Enemy effects are each item's ΔW against those heroes, compared with items in general, across all heroes in our data (per-hero enemy data isn't ready yet).");
  const more = el("details");   // folded, so the box stays short between the item lists
  more.append(el("summary", null, "Role and how to install"), row, how);
  more.open = howOpen;
  more.addEventListener("toggle", () => { howOpen = more.open; });
  box.append(more);
};
