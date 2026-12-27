/* BortyDota public site: hero search and the table filter/sort. Pages work without it. */

"use strict";

/* A signed number; one that prints as zero has no sign. */
const signedNum = (v, d = 1) => { const s = Math.abs(v).toFixed(d); return (+s === 0 ? "" : v > 0 ? "+" : "−") + s; };

/* /assets/ is cached for a year, and these data files keep one name: always ask the server
   whether the copy changed (a 304 when it did not), or visitors keep old numbers. */
const FRESH = { cache: "no-cache" };

/* Accessible search box. options(text) gives the matches, draw(option) the row's
   content, choose(option) acts on a pick. Arrow keys move, Enter picks, Esc closes.
   picked() gives the choices options() leaves out: typing one says it is already pickedAs.
   A list with nothing to pick also says so in one hidden live region, for screen readers. */
function combo(input, list, { options, draw, choose, empty = "No match", picked, pickedAs }) {
  let active = -1, shown = [];
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-expanded", "false");
  input.setAttribute("aria-controls", list.id);
  list.setAttribute("role", "listbox");
  if (!combo.said) {  // one for all boxes, on the page before its first message so screen readers hear it
    combo.said = document.createElement("p");
    combo.said.className = "sr-only";
    combo.said.setAttribute("role", "status");
    document.body.append(combo.said);
  }

  function close() {
    combo.said.textContent = "";
    list.innerHTML = ""; shown = []; active = -1;
    list.setAttribute("role", "listbox");
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function mark(i) {
    active = i;
    [...list.children].forEach((li, n) => li.setAttribute("aria-selected", String(n === i)));
    if (i >= 0) input.setAttribute("aria-activedescendant", list.children[i].id);
    else input.removeAttribute("aria-activedescendant");
    if (i >= 0) list.children[i].scrollIntoView({ block: "nearest" });
  }
  function pick(option) { close(); choose(option); }
  function open() {
    const text = input.value.trim().toLowerCase();
    close();
    if (!text) return;
    const hits = options(text);
    shown = hits.slice(0, hits.max || 7);
    if (!shown.length) {
      const li = document.createElement("li");
      const had = picked && searchMatches(picked(), text)[0];
      li.className = "none"; li.textContent = combo.said.textContent = had ? `${had.name} is already ${pickedAs}` : empty;
      list.removeAttribute("role");  // a message, not a choice: a listbox must hold options
      list.append(li);
      return;
    }
    shown.forEach((option, i) => {
      const li = document.createElement("li");
      li.id = `${list.id}-${i}`;
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      li.append(...draw(option));
      li.addEventListener("mousedown", ev => ev.preventDefault());  // keep focus on the input
      li.addEventListener("click", () => pick(option));
      list.append(li);
    });
    input.setAttribute("aria-expanded", "true");
  }
  input.addEventListener("input", open);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", ev => {
    if (ev.key === "ArrowDown" && !list.children.length) { open(); if (list.children.length) ev.preventDefault(); }
    else if (ev.key === "ArrowDown" && shown.length) { ev.preventDefault(); mark((active + 1) % shown.length); }
    else if (ev.key === "ArrowUp" && shown.length) { ev.preventDefault(); mark((active - 1 + shown.length) % shown.length); }
    else if (ev.key === "Escape") {
      if (list.children.length) ev.preventDefault();  // or a search box clears its text, and nothing can reopen
      close();
    }
    else if (ev.key === "Enter") {
      ev.preventDefault();
      if (shown.length) pick(shown[Math.max(active, 0)]);
    }
  });
}

function heroRow(hero) {
  const img = document.createElement("img");
  img.src = hero.img; img.alt = ""; img.width = 44; img.height = 25;
  return [img, hero.name];
}

/* search ranking: one order for the header, home, hero and /search/ boxes (tests/search.test.mjs runs this block) */
const searchNorm = text => text.toLowerCase().replace(/[\s\-'’]/g, "");
// 0 exact name, 1 exact alias, 2 name starts with, 3 initials, 4 substring, -1 no match.
function searchRank(name, aliases, q) {
  const n = searchNorm(name);
  if (n === q) return 0;
  if (aliases.some(a => searchNorm(a) === q)) return 1;
  if (n.startsWith(q)) return 2;
  const words = name.split(/[\s-]+/);
  const main = words.filter(w => !/^(the|of|and|&)$/i.test(w));
  if ([words, main].some(list => list.length > 1 && list.map(w => searchNorm(w)[0]).join("") === q)) return 3;
  return n.includes(q) ? 4 : -1;
}
/* "bkb vs nullifier": each side is a hero or item by any of its names. Their pair page, else both; null when a
   side matches nothing, so the text is searched as usual. */
function searchPair(options, sides) {
  const single = options.filter(o => o.kind !== "Page" && !o.name.includes(" vs "));
  const [a, b] = sides.map(searchNorm).map(q => {
    const ranked = single.map(o => [q ? searchRank(o.name, o.aliases || [], q) : -1, o]).filter(([r]) => r >= 0)
      .sort((x, y) => x[0] - y[0]);
    // a two-meaning short name ("ss") keeps both; otherwise the best one
    return ranked.filter(([r], i) => !i || (r <= 1 && r === ranked[0][0])).map(([, o]) => o);
  });
  if (!a.length || !b.length) return null;
  const names = a.flatMap(x => b.flatMap(y => [`${x.name} vs ${y.name}`, `${y.name} vs ${x.name}`]));
  const pages = options.filter(o => names.includes(o.name));
  return pages.length ? pages : [...new Set([...a, ...b])];
}
function searchMatches(options, text) {
  const q = searchNorm(text);
  if (!q) return [];
  const sides = text.trim().split(/\s+vs\.?\s+/i);
  const pair = sides.length === 2 && searchPair(options, sides);
  if (pair) return pair;
  const rank = o => searchRank(o.name, o.aliases || [], q);
  // A page's short name ("as", "int") never outranks a hero or item: it goes after them, as an extra row on top of the 7.
  const short = options.filter(o => o.kind === "Page" && rank(o) === 1);
  const found = options.filter(o => !short.includes(o)).map(o => [rank(o), o]).filter(([r]) => r >= 0)
    .sort((a, b) => a[0] - b[0]).map(([, o]) => o);
  let at = found.length;
  while (at && found[at - 1].kind === "Page") at--;
  found.splice(Math.min(at, 7), 0, ...short);
  found.max = 7 + short.length;  // rows the box shows
  return found;
}
/* /search/: one list's matches go first, best first, so the page's order is the ranking. An empty search puts all back. */
function searchList(ul, rows, text, all = rows) {  // all: every list's rows, so "X vs Y" finds a pair page
  const hits = searchNorm(text) ? searchMatches(all, text).filter(r => rows.includes(r)) : rows;
  rows.forEach(r => { r.li.hidden = !hits.includes(r); });
  ul.prepend(...hits.map(r => r.li));
  return hits.length;
}
// The search text stays with this history entry: Back and reload bring it back, a new visit starts empty.
function keepText(input) {
  input.addEventListener("input", () => history.replaceState({ ...history.state, q: input.value }, ""));
  input.value = history.state?.q || "";
}
/* end search ranking */

/* nothing found: the line and clear button for a search with no match (tests/search.test.mjs runs this block) */
function nothingFound(box, text, input) {
  const button = document.createElement("button");
  button.type = "button"; button.className = "btn line"; button.textContent = "Clear search";
  button.addEventListener("click", () => {
    input.value = "";
    input.dispatchEvent(new Event("input"));
    input.focus();
  });
  box.style.overflowWrap = "anywhere";   // one long word must not widen the page
  box.textContent = `Nothing found for “${text}”. `;
  box.append(button);
}
/* end nothing found */

/* list address: the items list keeps its filter, search and sort in the address, so Back and shared links
   show the same list. A default is left out. (tests/search.test.mjs runs this block) */
function listAddress(href, view) {
  const url = new URL(href);
  for (const [key, value] of Object.entries(view)) {
    if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
  }
  return url.href;
}
// The search text an address may bring in: 50 characters, longer than any item name.
const listQuery = params => [...(params.get("q") || "")].slice(0, 50).join("");   // by code point: no half emoji
/* end list address */

/* A row's data-v can list several values ("1 2", a hero played in two positions): it shows under each. */
const rowHas = (row, v) => row.dataset.v.split(" ").includes(v);

/* Filter chips, name search and sort for a table the build marked data-tools. */
function tableTools(tools) {
  const body = document.getElementById(tools.dataset.tools).querySelector("tbody");
  const rows = [...body.rows];
  const count = tools.querySelector("[data-count]");
  const text = tools.querySelector("input");
  const sort = tools.querySelector("select");
  const chips = [...tools.querySelectorAll("[data-v]")];
  let verdict = "all";
  const keep = tools.dataset.tools.startsWith("items-table");   // /items/ only
  const want = new URLSearchParams(location.search);            // read before anything here rewrites it
  const head = body.parentElement.tHead;
  const none = document.createElement("p");
  none.setAttribute("aria-live", "polite");
  if (text) tools.after(none);

  // Phones keep the game state and the sort in a closed fold, which says how many of them are on.
  const fold = tools.querySelector("details");
  if (fold) {
    const narrow = matchMedia("(max-width: 640px)");
    const fit = () => { fold.open = !narrow.matches; };
    narrow.addEventListener("change", fit);
    fit();
  }
  function tally() {
    if (!fold) return;
    const on = (sort.selectedIndex !== 0) + !!body.dataset.state;
    fold.querySelector("[data-on]").textContent = on ? `(${on} on)` : "";
  }

  function apply() {
    tally();
    const term = text ? searchNorm(text.value) : "";
    let seen = 0;
    rows.forEach(row => {
      const show = (verdict === "all" || rowHas(row, verdict)) && (!term || searchRank(row.dataset.name, (row.dataset.alias || "").split(" "), term) >= 0);
      row.hidden = !show;
      seen += show;
    });
    count.textContent = `${seen} of ${rows.length}`;
    tools.toggleAttribute("data-filtered", !!term || verdict !== "all");  // a filtered list is never cut short
    if (term && !seen) nothingFound(none, text.value.trim(), text);
    else none.textContent = "";
  }
  function order() {
    const [key, sign] = sort.value.split(":");
    const value = row => Number(row.dataset[key]);
    // Thin rows stay under the rest on the ΔW and win rate sorts, like the built page, and on every sort within one game state.
    const thin = key === "dw" || key === "wr" || body.dataset.state ? row => row.dataset.v === "thin" : () => false;
    body.append(...[...rows].sort((a, b) => thin(a) - thin(b) || (value(b) - value(a)) * Number(sign)));
  }
  // A filter that would leave the table empty is not offered.
  function offer() {
    chips.forEach(c => { c.hidden = c.dataset.v !== "all" && !rows.some(r => rowHas(r, c.dataset.v)); });
    const on = chips.find(c => c.dataset.v === verdict);
    if (on && on.hidden) chips[0].click();
  }
  function save() {
    if (!keep) return;
    const ths = [...head.rows[0].cells];
    // The menu shows nothing while a column header sorts (sort.js blanks it), and wins as soon as it shows a choice.
    const col = sort.selectedIndex < 0 ? ths.findIndex(th => th.hasAttribute("aria-sort")) : -1;
    const next = listAddress(location.href, {
      show: verdict === "all" ? "" : verdict,
      q: text.value.trim(),
      sort: col >= 0 ? `col${col}:${ths[col].getAttribute("aria-sort")}` : sort.selectedIndex > 0 ? sort.value : "",
    });
    if (next !== location.href) history.replaceState(history.state, "", next);
  }
  // Puts the controls back the way the address says.
  function restore() {
    text.value = listQuery(want);
    const chip = chips.find(c => c.dataset.v === want.get("show") && !c.hidden);
    if (chip) chip.click();
    const asked = want.get("sort") || "";
    if ([...sort.options].some(o => o.value === asked && !o.disabled)) {
      sort.value = asked;
      sort.dispatchEvent(new Event("change"));
    }
    const [, col, dir] = asked.match(/^col(\d+):(ascending|descending)$/) || [];
    const th = col && head.rows[0].cells[col], button = th && th.querySelector("button");
    if (button) {
      button.click();
      if (th.getAttribute("aria-sort") !== dir) button.click();
    }
    apply();
    save();
  }
  const more = tools.parentElement.querySelector(".thub-more");
  if (more) more.addEventListener("click", () => {
    tools.setAttribute("data-all", "");
    history.replaceState({ ...history.state, all: true }, "");
    body.rows[30].querySelector("a").focus({ preventScroll: true });  // the button is gone: go on at the first new row
  });
  offer();
  chips.forEach(chip => chip.addEventListener("click", () => {
    verdict = chip.dataset.v;
    chips.forEach(c => c.setAttribute("aria-pressed", String(c === chip)));
    apply();
    save();
  }));
  if (text) text.addEventListener("input", () => { apply(); save(); });
  sort.addEventListener("change", () => { order(); tally(); save(); });
  // /timings/: search, filter, sort and "Show all" stay with this history entry (/items/ keeps its own in the address).
  if (tools.dataset.tools === "timing-hub") {
    keepText(text);
    const { show, sort: by, all } = history.state || {};
    chips.find(c => c.dataset.v === show && !c.hidden)?.click();
    if (by) { sort.value = by; sort.dispatchEvent(new Event("change")); }
    if (all) tools.setAttribute("data-all", "");
    chips.forEach(c => c.addEventListener("click", () => history.replaceState({ ...history.state, show: c.dataset.v === "all" ? "" : c.dataset.v }, "")));
    sort.addEventListener("change", () => history.replaceState({ ...history.state, sort: sort.selectedIndex > 0 ? sort.value : "" }, ""));
  }
  tools.hidden = false;
  apply();
  const states = document.querySelector(`[data-states][data-for="${tools.dataset.tools}"]`);
  // A game state in the address redraws the rows once its numbers load: restore again after that.
  let again = keep && !!want.get("state");
  if (states) stateSwitch(states, rows, body, sort, () => {
    offer(); order(); apply();
    if (again) { again = false; restore(); }
  });
  if (keep) {
    // DOMContentLoaded: sort.js has made the column headers clickable by then.
    document.addEventListener("DOMContentLoaded", restore);
    head.addEventListener("click", save);   // column header sorts (sort.js), after its own handler
    // Back within the page changes only the game state; the filters stay as they are on screen.
    window.addEventListener("popstate", save);
  }
}

/* "All games / Behind / Even / Ahead" over a table: swaps each row's numbers for that game state and re-ranks.
   The numbers load on first use. ?state= in the address keeps the pick shareable, and Back returns to the pick before. */
function stateSwitch(box, rows, body, sort, redraw) {
  const buttons = [...box.querySelectorAll("[data-state]")];
  const note = box.querySelector("[role=status]");
  const table = body.parentElement;
  const cells = row => [row.querySelector(".col-bar"), row.querySelector(".col-dw"), row.querySelector(".col-n"), row.querySelector(".v")];
  const all = rows.map(row => ({ dw: row.dataset.dw, n: row.dataset.n, v: row.dataset.v, html: cells(row).map(c => c.outerHTML) }));
  let data, wanted = "";

  function draw(state) {
    rows.forEach((row, i) => {
      const s = state && data[state][row.dataset.name];
      const [bar, dw, n, tag] = cells(row);
      if (s) {
        bar.innerHTML = s.bar;
        dw.innerHTML = s.cell;
        n.textContent = s.n.toLocaleString("en-US");
        tag.outerHTML = s.tag;
      } else [bar, dw, n, tag].forEach((c, k) => { c.outerHTML = all[i].html[k]; });
      const now = s || all[i];
      Object.assign(row.dataset, { dw: now.dw, n: now.n, v: now.v });
      row.className = now.v;
    });
    body.dataset.state = state;
    // There is no win rate per game state, so the column and its sort go.
    table.querySelectorAll(".col-wr").forEach(c => { c.hidden = !!state; });
    const wr = sort.querySelector('[value^="wr"]');
    wr.hidden = wr.disabled = !!state;
    if (sort.selectedIndex < 0 || sort.selectedOptions[0].disabled) sort.selectedIndex = 0;
    sort.dispatchEvent(new Event("change"));   // clears the column header arrows
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.state === state)));
    redraw();
  }

  // The state named in the address; anything unknown means all games.
  function asked() {
    const value = new URLSearchParams(location.search).get("state");
    return buttons.some(b => b.dataset.state === value) ? value : "";
  }

  async function show(state, push) {
    wanted = state;
    note.textContent = "";
    if (state && !data) {
      try {
        const res = await fetch(box.dataset.states);
        if (!res.ok) throw new Error(res.status);
        data = await res.json();
      } catch {
        note.textContent = "Couldn't load these numbers. Try again.";
        return;
      }
    }
    if (wanted !== state) return;
    draw(state);
    const url = new URL(location.href);
    if (state) url.searchParams.set("state", state); else url.searchParams.delete("state");
    history[push && state !== asked() ? "pushState" : "replaceState"](history.state, "", url);
  }

  buttons.forEach(b => b.addEventListener("click", () => show(b.dataset.state, true)));
  // popstate also fires for in-page links, so redraw only when the state differs.
  window.addEventListener("popstate", () => { if (asked() !== wanted) show(asked()); });
  box.hidden = false;
  if (asked()) show(asked());
}

document.querySelectorAll("[data-hero-search]").forEach(box => {
  const heroes = JSON.parse(document.getElementById("hero-index").textContent)
    .map(([name, slug, img, aliases]) => ({ name, slug, img, aliases }));
  combo(box.querySelector("input"), box.querySelector("ul"), {
    options: text => searchMatches(heroes, text),
    draw: heroRow,
    choose: hero => { location.href = `/heroes/${hero.slug}/`; },
    empty: "No hero by that name",
  });
});
/* Header search over heroes and items. The index (names and URLs only) loads on first use.
   Without JS the form submits to /search/, a plain list of every page. */
document.querySelectorAll("[data-site-search]").forEach(form => {
  const input = form.querySelector("input"), list = form.querySelector("ul");
  let index = [], loading = null;
  function load() {
    loading = loading || fetch("/assets/search-index.json", FRESH).then(r => r.json())
      .then(rows => {
        index = rows.map(([name, url, kind, aliases]) => ({ name, url, kind, aliases }));
        // Typed before the index arrived: redraw the list, unless Esc or leaving the box has closed it since.
        if (list.children.length) input.dispatchEvent(new Event("input"));
      })
      .catch(() => { loading = null; });
    return loading;
  }
  input.addEventListener("focus", load);
  combo(input, list, {
    options: text => searchMatches(index, text),
    draw: o => { const k = document.createElement("small"); k.textContent = o.kind; return [o.name, " ", k]; },
    choose: o => { location.href = o.url; },
    empty: "No hero or item by that name",
  });
  input.addEventListener("input", load);
  // Enter picks a suggestion in combo(); the Search button falls through to /search/?q=.
  const q = new URLSearchParams(location.search).get("q");
  const page = document.querySelector("[data-search-page]");
  if (page && form.closest("section")?.contains(page)) {  // /search/'s own box also filters the list under it
    const note = document.getElementById("search-note");
    const lists = [...page.querySelectorAll("ul")].map(ul =>
      ({ ul, rows: [...ul.children].map(li => ({ li, name: li.textContent, aliases: li.dataset.alias.split(" "),
        kind: ul.previousElementSibling.textContent === "Pages" ? "Page" : "" })) }));
    const every = lists.flatMap(l => l.rows);
    const filter = () => {
      const text = input.value.trim(), all = !searchNorm(text);
      let n = 0;
      lists.forEach(({ ul, rows }) => {
        const found = searchList(ul, rows, text, every);
        ul.previousElementSibling.hidden = !found;  // its heading
        n += found;
      });
      if (all) note.textContent = "";
      else if (!n) { list.replaceChildren(); nothingFound(note, text, input); }  // the dropdown would cover the button
      else note.textContent = `${n} match${n === 1 ? "" : "es"} for "${text}"`;
    };
    input.addEventListener("input", filter);
    if (q) {
      input.value = q;
      document.getElementById("search-pre")?.remove();  // the plain filter used until this script ran
      filter();
    }
  } else if (q && page) input.value = q;
});
document.querySelectorAll("[data-tools]").forEach(tableTools);

/* Long item and tier lists show their top rows and a "Show all" button. Every row stays in the page: CSS hides the
   tail, and shows it again during a search or filter. An opened list stays open on Back. */
document.querySelectorAll("main .items-list table, main .tiers-list table").forEach((table, i) => {
  const wrap = table.parentElement, heroes = wrap.classList.contains("tiers-list");
  const cap = heroes ? 15 : 30, total = table.tBodies[0].rows.length;   // the same numbers as in fix.css
  if (total <= cap + 5 || history.state?.all?.includes(i)) return;
  const more = document.createElement("button");
  more.type = "button";
  more.className = "btn line show-all";
  more.textContent = `Show all ${total} ${heroes ? "heroes" : "items"}`;
  more.addEventListener("click", () => {
    wrap.classList.remove("capped");
    more.remove();
    history.replaceState({ ...history.state, all: [...(history.state?.all || []), i] }, "");
    table.tBodies[0].rows[cap].querySelector("a").focus({ preventScroll: true });
  });
  wrap.classList.add("capped");
  wrap.after(more);
});

/* tier search: find a hero on the tier list by name or nickname. Sections with no match, and their jump links,
   are hidden; the counts follow the matches.
   (tests/search.test.mjs runs this block) */
function tierSearch(box) {
  const input = box.querySelector("input"), count = box.querySelector("[data-count]");
  const rows = [...document.querySelectorAll("main [data-name]")];
  const groups = [...document.querySelectorAll("#above, #avg, #below, #thin")].map(h => h.closest("section"));
  // Each section's count, on its heading and its jump link, with the number to put back when the filter clears.
  const tallies = groups.map(g => {
    const id = g.querySelector(".head").id, link = document.querySelector(`.jump a[href="#${id}"]`);
    const spots = [link, g.querySelector("h2 span")].map(el => ({ el, all: el.textContent }));
    return { g, link, spots };
  });
  const none = document.createElement("p");
  none.setAttribute("aria-live", "polite");
  box.after(none);
  function apply() {
    const term = searchNorm(input.value);
    let seen = 0;
    rows.forEach(row => {
      const show = !term || searchRank(row.dataset.name, (row.dataset.alias || "").split(" "), term) >= 0;
      row.hidden = !show;
      seen += show;
    });
    tallies.forEach(({ g, link, spots }) => {
      const n = rows.filter(r => !r.hidden && g.contains(r)).length;
      g.hidden = link.hidden = !!term && !n;
      spots.forEach(({ el, all }) => { el.textContent = term ? all.replace(/\(\d+\)/, `(${n})`) : all; });
    });
    tallies[0].link.parentElement.hidden = !!term && !seen;
    count.textContent = `${seen} of ${rows.length}`;
    if (term && !seen) nothingFound(none, input.value.trim(), input);
    else none.textContent = "";
  }
  input.addEventListener("input", apply);
  keepText(input);
  box.hidden = false;
  apply();
}
/* end tier search */
document.querySelectorAll("[data-tier-search]").forEach(tierSearch);

/* jump state: a jump link makes a new, empty history entry: it takes over what the last one held (filter, sort,
   "Show all"). (tests/search.test.mjs runs this block) */
let carried = null;
document.addEventListener("click", () => { carried = history.state; }, true);
addEventListener("hashchange", () => { if (!history.state && carried) history.replaceState(carried, ""); });
/* end jump state */

/* Item pages opened from a hero's quick guide (?from=<hero>[/all|/pos-n]) get one link back to that build,
   named for the hero. Only a hero in the search index counts; anything else shows nothing. */
document.querySelectorAll("[data-from]").forEach(box => {
  const from = new URLSearchParams(location.search).get("from") || "";
  const m = /^([a-z0-9-]+)(\/(all|pos-[1-5]))?$/.exec(from);
  if (!m) return;
  fetch("/assets/search-index.json", FRESH).then(r => r.json()).then(rows => {
    const hero = rows.find(row => row[1] === `/heroes/${m[1]}/`);
    if (!hero) return;
    const a = document.createElement("a");
    a.href = `/heroes/${from}/`;
    a.textContent = `← Back to ${hero[0]}`;
    box.append(a);
    box.hidden = false;
  }).catch(() => {});
});

/* Core items / first item bought toggle. The pick is remembered across pages
   (per browser only). Without JS both views show, one under the other. */
const VIEW_KEY = "dotawpa.view";
function savedView() { try { return localStorage.getItem(VIEW_KEY); } catch { return null; } }
function viewToggle(toggle) {
  const buttons = [...toggle.querySelectorAll("[data-show]")];
  const views = [...toggle.parentElement.querySelectorAll(":scope > [data-view]")];
  function show(name, save) {
    if (!views.some(v => v.dataset.view === name)) name = views[0].dataset.view;
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.show === name)));
    views.forEach(v => { v.hidden = v.dataset.view !== name; });
    if (save) { try { localStorage.setItem(VIEW_KEY, name); } catch { /* private mode */ } }
  }
  buttons.forEach(b => b.addEventListener("click", () => show(b.dataset.show, true)));
  toggle.hidden = false;
  show(savedView() || "core", false);
}
document.querySelectorAll("[data-view-toggle]").forEach(viewToggle);
/* compare address: a compare result is kept in the address as ?a=slug&b=slug (tests/compare_link.test.mjs runs this block) */
// Ids of the two rows the address names (row[1] is the slug). Unknown, same or only one: null, so the plain form shows.
function pairFromSearch(search, rows) {
  const q = new URLSearchParams(search);
  const [a, b] = ["a", "b"].map(key => Object.keys(rows).find(id => rows[id][1] === q.get(key)));
  return a && b && a !== b ? [a, b] : null;
}
/* end compare address */

function keepPair(rows, a, b) {
  const same = a === b;
  history.replaceState(history.state, "", listAddress(location.href, { a: same ? "" : rows[a][1], b: same ? "" : rows[b][1] }));
}

// The Counter build page's share row; copyLink comes from draft.js, which the compare and pair pages load.
function copyRow() {
  const row = document.createElement("p"), btn = document.createElement("button"), say = document.createElement("span"), field = document.createElement("input");
  row.className = "go-row";
  btn.type = "button"; btn.className = "btn line"; btn.textContent = "Copy link";
  say.className = "faint"; say.setAttribute("role", "status");
  field.type = "text"; field.readOnly = true; field.hidden = true; field.style.width = "100%"; field.setAttribute("aria-label", "Link to this comparison");
  btn.addEventListener("click", () => copyLink(location.href, navigator.clipboard, field, text => { say.textContent = text; }));
  row.append(btn, say, field);
  return row;
}
document.querySelectorAll("[data-pair-copy]").forEach(box => box.append(copyRow()));

/* Both pair pickers: bar() as in sitekit/markup.py; the two bars of a pair share one scale. */
const bar = ([dw, lo, hi], scale, v) => {
  const x = n => 50 + Math.max(-scale, Math.min(scale, n)) / scale * 50, left = x(Math.min(dw, 0));
  return `<div class="bar" aria-hidden="true"><span class="z"></span><span class="f ${v}" style="left:${left.toFixed(1)}%;width:${(x(Math.max(dw, 0)) - left).toFixed(1)}%"></span>` +
    `<span class="ci" style="left:${x(lo).toFixed(1)}%;width:${(x(hi) - x(lo)).toFixed(1)}%"></span></div>`;
};

/* A picker whose data did not load stays hidden: say so in its result box. */
const pickerFailed = (form, out) => { if (form.hidden) out.textContent = "The picker could not load. Reload the page to try again."; };

/* versus faces: each side of the hero picker shows the portrait and name its <select> holds */
const showFaces = sides => sides.forEach(side => {
  const o = side.querySelector("select").selectedOptions[0];
  side.querySelector("img").src = o.dataset.img;
  side.querySelector(".vs-name").textContent = o.textContent;
});
/* end versus faces */

/* Hero compare: the form is hidden until JS runs. Any two heroes, drawn from /assets/compare-data.json (head to head)
   and compare-pick-data.json (aggregates only). Without JS the page links to pre-built popular pairs. */
document.querySelectorAll("[data-compare]").forEach(form => {
  const out = document.querySelector("[data-compare-result]");
  let data = null, pick = null;
  const el = (tag, text, cls) => { const x = document.createElement(tag); if (text != null) x.textContent = text; if (cls) x.className = cls; return x; };
  /* The pair page (compare_answer and compare_table in build_site.py), from the HTML and wording the build wrote. */
  function draw(a, b) {
    const A = data.heroes[a], B = data.heroes[b], say = pick.say;
    out.replaceChildren();
    keepPair(data.heroes, a, b);
    if (a === b) { out.append(el("p", "Pick two different heroes.")); return; }
    const [X, Y] = [pick.heroes[a], pick.heroes[b]], R = X[1], S = Y[1];
    const scale = Math.max(0, ...[R, S].filter(Boolean).flat().map(Math.abs)) * 1.05 || 1;
    /* Same verdict rule as compare_verdict() in sitekit/compare.py: a real difference only when the ranges don't overlap. */
    const fill = (x, y) => say.above.replace("{a}", () => x).replace("{b}", () => y);
    const verdict = !R || !S ? say.thin : R[1] > S[2] ? fill(A[0], B[0]) : S[1] > R[2] ? fill(B[0], A[0]) : say.overlap;
    const sides = [X, Y].map(([side, r]) => `<li>${side}${r ? bar(r, scale, r[1] > 0 ? "helps" : r[2] < 0 ? "hurts" : "unsure") : ""}</li>`).join("");
    const h = data.h2h[`${a}|${b}`], v = !h ? "" : h[2] > 50 ? "helps" : h[3] < 50 ? "hurts" : "unsure";
    const head = el("span");
    if (h) head.append(`${A[0]} wins `, el("strong", `${h[1].toFixed(1)}%`), ` of games with ${B[0]} on the other team (likely range ${h[2].toFixed(1)}% to ${h[3].toFixed(1)}%, ${h[0].toLocaleString("en-US")} games).`);
    else head.append(`Fewer than ${data.min} games with these two on opposite teams, so we show no matchup.`);
    const vs = head.cloneNode(true);
    vs.prepend("Head to head: ");
    if (v) vs.append(" ", el("span", v === "unsure" ? "Not sure yet" : `${(v === "helps" ? A : B)[0]} clearly ahead`, `v ${v}`));
    const rows = pick.rows.map((label, n) => `<tr><th scope="row">${label}</th>${[[A, X], [B, Y]].map(([H, P]) => `<td data-l="${H[0]}"${label === "Games" ? ' class="num"' : ""}>${P[2][n + 1]}</td>`).join("")}</tr>`).join("");
    const box = el("div"), table = el("div", null, "table-wrap pair"), go = el("p", null, "qa-go"), note = el("p");
    box.innerHTML = `<div class="qa qa-pair qa-heroes" role="region" aria-labelledby="qa-pick"><h2 class="qa-h" id="qa-pick">Who wins more: ${A[0]} or ${B[0]}?</h2>` +
      `<p class="qa-vs">${vs.innerHTML}</p><p class="qa-verdict"><strong>${verdict}</strong></p><ol class="qa-list">${sides}</ol>` +
      `${R || S ? `<p class="qa-note">${say.key}</p>` : ""}<p class="qa-go"><a class="btn line" href="/draft/?hero=${A[1]}&amp;vs=${B[1]}">Counter build against ${B[0]}</a></p></div>`;
    table.innerHTML = `<table><thead><tr><th scope="col">Measure</th><th scope="col">${X[2][0]}</th><th scope="col">${Y[2][0]}</th></tr></thead>` +
      `<tbody>${rows}<tr><th scope="row">Head to head</th><td colspan="2">${head.innerHTML}</td></tr></tbody></table>`;
    const grade = el("a", "Grade your game", "btn primary");
    grade.href = pick.grade; go.append(grade);
    note.innerHTML = pick.note;
    out.append(box.firstChild, copyRow(), table, go, note);
  }
  /* The picker shows at once. A linked pair is drawn when the data arrives, above the rest of the page: what sits
     below the result is held unseen till then, 1.5 s at most. If the data is later than that, the result holds 49vh
     (set while the page below is still unseen), so late data moves nothing in view and no hole is over half a screen. */
  const below = [];
  for (let x = out.nextElementSibling; x; x = x.nextElementSibling) below.push(x);
  const unseen = on => below.forEach(x => { x.style.visibility = on ? "hidden" : ""; });
  const wait = () => { out.textContent = "Loading the comparison…"; };
  const linking = /[?&]a=/.test(location.search);
  const hold = () => { if (linking) out.style.minHeight = "49vh"; unseen(false); };
  if (linking) { wait(); unseen(true); setTimeout(hold, 1500); }
  form.hidden = false;
  const sels = form.querySelectorAll("select");
  let touched = false, asked = false;   // what the visitor did before the data came still counts
  const faces = () => showFaces(form.querySelectorAll(".vs-side"));
  const redraw = () => { touched = true; faces(); if (data && out.firstChild) draw(sels[0].value, sels[1].value); };   // once shown, follow the picks
  form.addEventListener("change", redraw);
  addEventListener("pageshow", faces);   // the browser may put old picks back after Back or reload
  form.querySelector("[data-swap]").addEventListener("click", () => { [sels[0].value, sels[1].value] = [sels[1].value, sels[0].value]; redraw(); });
  form.addEventListener("submit", ev => { ev.preventDefault(); if (data) return draw(sels[0].value, sels[1].value); asked = true; out.style.minHeight = "49vh"; if (pick !== false) wait(); });
  /* No data after 8 s, or the request failed: say so and offer another go. Data that still arrives replaces the message. */
  const slow = () => {
    const p = el("p", "The hero data has not loaded. "), again = el("button", "Try again", "btn line");
    again.type = "button";
    again.addEventListener("click", () => { pick = null; wait(); load(); });
    p.append(again); out.replaceChildren(p);
    pick = false;   // the page below is shown by the 1.5 s timer, also when the request fails at once
  };
  let timer;
  const load = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { if (!data) slow(); }, 8000);
    Promise.all(["compare-data", "compare-pick-data"].map(f => fetch(`/assets/${f}.json`, FRESH).then(r => r.json()))).then(([d, p]) => {
      if (data) return;   // an earlier try got there first
      clearTimeout(timer);
      if (pick === false) out.style.minHeight ||= `${out.offsetHeight}px`;   // no pair to draw: the message's space stays
      data = d; pick = p;
      const linked = pairFromSearch(location.search, data.heroes);
      if (linked && !touched) [sels[0].value, sels[1].value] = linked;
      out.textContent = "";
      if (linked || asked) draw(sels[0].value, sels[1].value);
      faces();
      unseen(false);
    }).catch(() => { clearTimeout(timer); if (!data) slow(); });
  };
  load();
});

/* clear first */
// Clear rows (helps or hurts, the site's rule) apart from unsure ones, each kept in the given order.
const clearFirst = rows => [rows.filter(r => r.v !== "unsure"), rows.filter(r => r.v === "unsure")];
/* end clear first */

/* My heroes: the heroes a visitor says they play, kept in this browser only (never in a link). */
const POOL_KEY = "dotawpa-my-heroes", POOL_MAX = 20;
// Blocked storage, broken JSON or a hero no longer listed: whatever is still good, else an empty list.
function loadPool(known) {
  try {
    const saved = JSON.parse(localStorage.getItem(POOL_KEY));
    return Array.isArray(saved) ? [...new Set(saved)].filter(id => known.has(id)).slice(0, POOL_MAX) : [];
  } catch { return []; }
}
function savePool(pool) {
  try { localStorage.setItem(POOL_KEY, JSON.stringify(pool)); return true; } catch { return false; }
}

/* Counter picks: up to 5 enemy heroes, best combined matchups from /assets/compare-data.json (aggregates only).
   Same rule as counter_scores() in build_site.py: average the per-enemy edges, need data on at least half the picks. */
document.querySelectorAll("[data-counter]").forEach(form => {
  const out = document.querySelector("[data-counter-result]");
  const ROWS = 10;
  let data = null;
  const el = (tag, text, cls) => { const x = document.createElement(tag); if (text != null) x.textContent = text; if (cls) x.className = cls; return x; };
  const sg = signedNum;
  function scores(enemies) {
    const need = Math.floor((enemies.length + 1) / 2), res = [];
    for (const hid in data.heroes) {
      const H = data.heroes[hid];
      if (enemies.includes(hid) || H[3] == null) continue;
      const rows = enemies.map(e => data.h2h[`${hid}|${e}`]).filter(Boolean);
      if (!rows.length || rows.length < need) continue;
      const avg = i => rows.reduce((t, r) => t + r[i], 0) / rows.length - H[3];
      const edge = Math.round(avg(1) * 10) / 10, lo = avg(2), hi = avg(3);
      res.push({ id: hid, name: H[0], slug: H[1], edge, lo: Math.round(lo * 10) / 10, hi: Math.round(hi * 10) / 10, k: rows.length, n: rows.reduce((t, r) => t + r[0], 0), v: lo > 0 ? "helps" : hi < 0 ? "hurts" : "unsure" });
    }
    return res.sort((a, b) => b.edge - a.edge || (a.id < b.id ? -1 : 1));
  }
  const box = document.querySelector("[data-pool]"), only = box.querySelector("[data-pool-only]");
  let pool = [], shown = null;   // shown: the enemies of the result on screen
  let heroes = new Map();        // portraits and nicknames, from the page's own hero list
  const picks = [];              // the enemy heroes picked in the form
  const icon = id => heroes.has(id) ? [heroRow(heroes.get(id))[0]] : [];
  const draftHref = () => "/draft/" + (picks.length ? `?vs=${picks.map(id => data.heroes[id][1]).join(",")}` : "");
  const linkDraft = () => document.querySelectorAll('.hp-go a[href^="/draft/"]').forEach(a => a.setAttribute("href", draftHref()));   // /draft/ gets the picks
  /* The choices live in this history entry: reload, Back and Forward bring them back, a menu link starts fresh. */
  const tab = typeof history === "undefined" ? null : history;
  const keep = () => {
    try { tab?.replaceState({ ...tab.state, counter: { vs: [...picks], shown, only: only.checked, open: !!fold?.open } }, ""); }
    catch { /* the browser refused (Safari, too many calls): the page works, this choice is not kept */ }
  };
  const fold = box.querySelector("details");   // My heroes, open or shut: its height decides where everything below sits
  /* Kept choices are drawn after the data arrives: hold the section unseen till then, and the scroll where it was. */
  const unseen = on => { if (form.parentNode) form.parentNode.style.visibility = on ? "hidden" : ""; };
  if (tab?.state?.counter) { unseen(true); if (document.body) document.body.style.overflowAnchor = "none"; }
  function restore() {
    const kept = tab?.state?.counter || {};
    const ids = list => Array.isArray(list) ? [...new Set(list)].filter(id => heroes.has(id)).slice(0, 5) : [];
    only.checked = kept.only === true;
    if (fold) { fold.open = kept.open === true; fold.addEventListener("toggle", keep); }
    picks.push(...ids(kept.vs));
    if (ids(kept.shown).length) draw(ids(kept.shown));
  }
  function draw(enemies) {
    shown = enemies;
    out.replaceChildren();
    if (!enemies.length) { out.append(el("p", "Pick at least one enemy hero.")); return; }
    if (only.checked && !pool.length) { out.append(el("p", "Your hero list is empty. Add heroes under My heroes, or switch off Only my heroes.")); return; }
    const names = enemies.map(e => data.heroes[e][0]).join(", ");
    const all = scores(enemies), res = only.checked ? all.filter(r => pool.includes(r.id)) : all.slice(0, ROWS);
    out.append(el("h2", only.checked ? `Your heroes against ${names}` : `Best against ${names}`));
    if (res.length) drawRanked(res, enemies);
    else if (!only.checked) out.append(el("p", `Not sure yet. We need ${data.min}+ games against at least half of these enemies for any hero, and no hero has that.`));
    else out.append(el("p", "None of your heroes can be ranked against these enemies."));
    if (only.checked) drawLeftOut(res, enemies);
  }
  function drawLeftOut(res, enemies) {
    const named = ids => ids.map(id => data.heroes[id][0]).join(", ");
    const taken = pool.filter(id => enemies.includes(id));
    const thin = pool.filter(id => !enemies.includes(id) && !res.some(r => r.id === id));
    if (taken.length) out.append(el("p", `On the enemy team, so left out: ${named(taken)}.`));
    if (thin.length) out.append(el("h3", "Not enough games"), el("p", `${named(thin)}. We need ${data.min}+ games overall and against at least half of these enemies.`));
  }
  function drawRanked(res, enemies) {
    /* Answer first: the top 3 clear counters with edge, range and games. Only "Clearly good" heroes are called counters. */
    const good = res.filter(r => r.v === "helps").slice(0, 3), box = el("div", null, "qa"), list = el("ol", null, "qa-list");
    box.append(el("h3", good.length ? "Best picks" : "No clear counter yet", "qa-h"));
    for (const r of good.length ? good : res.slice(0, 3)) {
      const li = el("li"), a = el("a", r.name, "name");
      a.href = `/heroes/${r.slug}/matchups/`;
      li.append(...icon(r.id), a, el("b", sg(r.edge), "num"), el("span", `range ${sg(r.lo)} to ${sg(r.hi)}`, "range"), el("span", `${r.n.toLocaleString()} games`, "qa-n num"),
        el("span", r.v === "helps" ? "Clearly good" : "Not sure yet", `v ${r.v === "helps" ? "helps" : "unsure"}`));
      list.append(li);
    }
    box.append(list, el("p", good.length ? "Edge = points more often the hero wins against these enemies than usual. Win rate, not ΔW." : "These are the closest, but every range still includes 0.", "qa-note"));
    const go = el("p", null, "hp-go"), draft = el("a", "Pick your hero and their 5: get your items", "btn primary");
    draft.setAttribute("href", draftHref());
    go.append(draft);
    out.append(box, go);
    const [clear, unsure] = clearFirst(res);
    if (clear.length) out.append(resultTable(clear, enemies.length));
    if (unsure.length) out.append(el("h3", "Too close to call"), resultTable(unsure, enemies.length));
  }
  function resultTable(rows, picked) {
    const table = el("table"), head = el("tr"), body = el("tbody");
    ["Hero", "Combined edge (likely range)", "Enemies counted", "Verdict"].forEach(t => { const th = el("th", t); th.scope = "col"; head.append(th); });
    const thead = el("thead"); thead.append(head);
    for (const r of rows) {
      const tr = el("tr", null, r.v), a = el("a", r.name, "name"), td = el("td"), verdict = el("td"), tag = el("span", { helps: "Clearly good", hurts: "Clearly bad", unsure: "Not sure yet" }[r.v], `v ${r.v}`);
      a.href = `/heroes/${r.slug}/matchups/`;
      a.prepend?.(...icon(r.id));
      td.append(a);
      verdict.append(tag);
      tr.append(td, el("td", `${sg(r.edge)} (${sg(r.lo)} to ${sg(r.hi)})`, "r"), el("td", `${r.k} of ${picked}`, "r"), verdict);
      ["Hero", "Combined edge (likely range)", "Enemies counted", "Verdict"].forEach((l, i) => { tr.children[i].dataset.l = l; });
      body.append(tr);
    }
    table.append(thead, body);
    const wrap = el("div", null, "table-wrap pair"); wrap.append(table);
    return wrap;
  }
  /* Enemy picks: one search box; each pick is a chip with its portrait. */
  function setUpPicker() {
    const input = form.querySelector("input"), chips = form.querySelector("[data-enemy-chips]"), MAX = 5;
    function show() {
      chips.replaceChildren(...picks.map(id => {
        const hero = heroes.get(id), chip = el("span", null, "chip"), x = el("button", "×", "x");
        x.type = "button";
        x.setAttribute("aria-label", `Remove ${hero.name}`);
        x.addEventListener("click", () => { picks.splice(picks.indexOf(id), 1); combo.said.textContent = ""; show(); keep(); input.focus(); });
        chip.append(...heroRow(hero), x);
        return chip;
      }));
      form.querySelector("[data-enemy-count]").textContent = `${picks.length} of ${MAX}` + (picks.length >= MAX ? ". Remove one to change." : "");
      input.disabled = picks.length >= MAX;
      linkDraft();
    }
    combo(input, form.querySelector("ul"), {
      options: text => searchMatches([...heroes.values()].filter(h => !picks.includes(h.id)), text),
      draw: heroRow,
      empty: "No hero by that name",
      picked: () => picks.map(id => heroes.get(id)), pickedAs: "picked",
      choose: hero => {
        input.value = "";
        picks.push(hero.id);
        show();
        keep();
        if (!input.disabled) return;
        form.querySelector("button[type=submit]").focus();
        combo.said.textContent = `${MAX} of ${MAX} picked. Remove one to change it.`;   // after focus(): the input's blur empties it
      },
    });
    restore();
    show();
  }
  /* The My heroes box. Portraits and nicknames come from the page's own hero list. */
  function setUpPool() {
    const heroes = new Map();
    for (const a of document.querySelectorAll("[data-hero-list] a")) {
      const id = a.dataset.id;
      if (data.heroes[id]) heroes.set(id, { id, name: data.heroes[id][0], img: a.querySelector("img").getAttribute("src"), aliases: a.dataset.alias ? a.dataset.alias.split("|") : [] });
    }
    const input = box.querySelector("input[type=search]"), chips = box.querySelector("[data-pool-chips]");
    const clear = box.querySelector("[data-pool-clear]"), note = box.querySelector("[data-pool-note]");
    pool = loadPool(heroes);
    function show() {
      chips.replaceChildren(...pool.map(id => {
        const hero = heroes.get(id), chip = el("span", null, "chip"), x = el("button", "×", "x");
        x.type = "button";
        x.setAttribute("aria-label", `Remove ${hero.name}`);
        x.addEventListener("click", () => { pool = pool.filter(p => p !== id); changed(); input.focus(); });
        chip.append(...heroRow(hero), x);
        return chip;
      }));
      box.querySelector("[data-pool-count]").textContent = `(${pool.length})`;
      clear.hidden = !pool.length;
      box.dispatchEvent?.(new Event("pool"));   // newhero.js
    }
    function changed(full) {
      note.textContent = !savePool(pool) ? "Your browser is not saving this list, so it lasts until you leave the page."
        : full ? `That is ${POOL_MAX} heroes, the most. Remove one to add another.` : "";
      show();
      if (only.checked && shown) draw(shown);
    }
    combo(input, box.querySelector("ul"), {
      options: text => searchMatches([...heroes.values()].filter(h => !pool.includes(h.id)), text),
      draw: heroRow,
      empty: "No hero by that name",
      picked: () => pool.map(id => heroes.get(id)), pickedAs: "in your pool",
      choose: hero => {
        input.value = "";
        const full = pool.length >= POOL_MAX;
        if (!full) pool.push(hero.id);
        changed(full);
      },
    });
    clear.addEventListener("click", () => { pool = []; changed(); input.focus(); });
    only.addEventListener("change", () => { keep(); if (shown) draw(shown); });
    show();
    box.hidden = false;
    return heroes;
  }
  fetch("/assets/compare-data.json", FRESH).then(r => r.json()).then(d => {
    data = d;
    form.hidden = false;
    heroes = setUpPool();
    setUpPicker();
    form.addEventListener("submit", ev => {
      ev.preventDefault();
      draw([...picks]);
      keep();
      const head = out.querySelector?.("h2");   // bring the answer to the top of the screen
      if (head) { head.tabIndex = -1; head.focus({ preventScroll: true }); }
      (head || out).scrollIntoView?.({ block: head ? "start" : "nearest" });
    });
    // newhero.js draws its pick late too: wait for it, but never for long.
    if (box.drawn) Promise.race([box.drawn, new Promise(done => setTimeout(done, 3000))]).finally(() => unseen(false));
    else unseen(false);
  }).catch(() => { unseen(false); pickerFailed(form, out); });
});

/* A long list starts short; the button under it opens the rest. Without JS the whole list shows. */
document.querySelectorAll("[data-show-all]").forEach(btn => {
  btn.hidden = false;
  btn.addEventListener("click", () => {
    const next = btn.previousElementSibling.querySelectorAll("li a")[12];
    btn.hidden = true;
    next?.focus({ preventScroll: true });
  });
});

/* Item compare: any two items, drawn from /assets/compare-items-data.json (aggregates only).
   Without JS the page links to pre-built pairs of the most-bought items. */
document.querySelectorAll("[data-icompare]").forEach(form => {
  const out = document.querySelector("[data-icompare-result]");
  let data = null;
  const el = (tag, text, cls) => { const x = document.createElement(tag); if (text != null) x.textContent = text; if (cls) x.className = cls; return x; };
  /* The pair page's answer box and table (sitekit/compare.py), from the HTML and wording it wrote into the data. */
  function draw(a, b) {
    const A = data.items[a], B = data.items[b], say = data.say;
    out.replaceChildren();
    keepPair(data.items, a, b);
    if (a === b) { out.append(el("p", "Pick two different items.")); return; }
    const fill = (text, x, y) => text.replace("{a}", () => x[0]).replace("{b}", () => y[0]);
    const R = A[2], S = B[2], ranged = [R, S].filter(Boolean);
    const scale = Math.max(0, ...ranged.flat().map(Math.abs)) * 1.05 || 1;
    const verdict = !R || !S ? say.thin : R[1] > S[2] ? fill(say.above, A, B) : S[1] > R[2] ? fill(say.above, B, A) : say.overlap;
    const sides = [A, B].map(X => `<li>${X[4]}${X[2] ? bar(X[2], scale, X[3]) : ""}</li>`).join("");
    const rows = data.rows.map((label, n) => `<tr><th scope="row">${label}</th>${[A, B].map(X => `<td data-l="${X[0]}"${label === "Buys" ? ' class="num"' : ""}>${X[5][n + 1]}</td>`).join("")}</tr>`).join("");
    const box = el("div"), table = el("div", null, "table-wrap pair"), go = el("p", null, "qa-go"), grade = el("a", "Grade your game", "btn primary");
    box.innerHTML = `<div class="qa qa-pair" role="region" aria-labelledby="qa-pick"><h2 class="qa-h" id="qa-pick">${fill(say.q, A, B)}</h2>` +
      `<p class="qa-verdict"><strong>${verdict}</strong></p><ol class="qa-list">${sides}</ol><p class="qa-note">${ranged.length ? say.key : ""}${data.note}</p></div>`;
    table.innerHTML = `<table><thead><tr><th scope="col">Measure</th><th scope="col">${A[5][0]}</th><th scope="col">${B[5][0]}</th></tr></thead><tbody>${rows}</tbody></table>`;
    grade.href = "/grade/"; go.append(grade);
    out.append(box.firstChild, copyRow(), table, go);
  }
  fetch("/assets/compare-items-data.json", FRESH).then(r => r.json()).then(d => {
    data = d;
    form.hidden = false;
    const sels = form.querySelectorAll("select");
    if (sels[1].options.length > 1) sels[1].selectedIndex = 1;
    form.addEventListener("submit", ev => { ev.preventDefault(); draw(sels[0].value, sels[1].value); });
    const linked = pairFromSearch(location.search, data.items);
    if (linked) { [sels[0].value, sels[1].value] = linked; draw(...linked); }
  }).catch(() => pickerFailed(form, out));
});

/* Embed card: add a copy button. Without JS the code is still in the <pre>. */
document.addEventListener("DOMContentLoaded", () => {
  const pre = document.querySelector("pre.embed-code");
  if (!pre || !navigator.clipboard) return;
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "btn line"; btn.textContent = "Copy code";
  btn.addEventListener("click", () => {
    navigator.clipboard.writeText(pre.textContent).then(() => { btn.textContent = "Copied"; }, () => { btn.textContent = "Press Ctrl+C to copy"; });
    setTimeout(() => { btn.textContent = "Copy code"; }, 2000);
  });
  pre.after(btn);
});


/* Insight pages: a button that copies this page's address. */
document.addEventListener("DOMContentLoaded", () => {
  const box = document.querySelector("[data-copy-link]");
  if (!box || !navigator.clipboard) return;
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "btn line"; btn.textContent = "Copy link";
  btn.setAttribute("aria-live", "polite");
  btn.addEventListener("click", () => {
    navigator.clipboard.writeText(location.href).then(() => { btn.textContent = "Link copied"; }, () => { btn.textContent = "Copy it from the address bar"; });
    setTimeout(() => { btn.textContent = "Copy link"; }, 2000);
  });
  box.append(btn);
});


/* Shell: the drawer menu below 1024px. Esc closes it and puts focus back on the button that opened it. */
document.querySelectorAll("[data-search-open]").forEach(link => {
  link.addEventListener("click", ev => {
    const side = link.closest(".side"), menu = side.querySelector("[data-menu]");
    ev.preventDefault();
    if (!side.classList.contains("open")) { menu.click(); side.opener = link; }
    side.querySelector("[data-site-search] input").focus({ preventScroll: true });
  });
});

document.querySelectorAll("[data-menu]").forEach(btn => {
  const side = btn.closest(".side");
  let y = 0;
  function set(open) {
    const was = side.classList.contains("open");
    if (open) y = window.scrollY;
    side.classList.toggle("open", open);
    side.opener = null;
    btn.setAttribute("aria-expanded", String(open));
    btn.textContent = open ? "Close" : "Menu";
    // The open menu is part of the page, so the browser may move the scroll when it goes: put the reader back.
    if (was && !open && window.matchMedia("(max-width: 1023px)").matches) window.scrollTo({ top: y, behavior: "instant" });
  }
  btn.addEventListener("click", () => set(!side.classList.contains("open")));
  // A link in the menu leaves the page: Back must not bring it back open, with the page still locked.
  window.addEventListener("pagehide", () => set(false));
  document.addEventListener("keydown", ev => {
    // An Esc a search box used to close its list is already prevented: the menu waits for the next one.
    if (ev.key !== "Escape" || ev.defaultPrevented || !side.classList.contains("open")) return;
    const back = side.opener || btn;
    set(false);
    back.focus({ preventScroll: true });  // or scroll-padding moves the page to "show" a button in the sticky bar
  });
});

/* Theme: light or dark, saved in localStorage. With nothing saved the system setting decides. */
const THEME_KEY = "dotawpa-theme";
function currentTheme() {
  const set = document.documentElement.dataset.theme;
  if (set) return set;
  return matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}
document.querySelectorAll("[data-theme-toggle]").forEach(btn => {
  function label() {
    const light = currentTheme() === "light";
    btn.textContent = light ? "Dark theme" : "Light theme";
    btn.setAttribute("aria-pressed", String(light));
  }
  btn.addEventListener("click", () => {
    const next = currentTheme() === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(THEME_KEY, next); } catch { /* private mode: the choice lasts this page only */ }
    label();
  });
  label();
});

/* Nav: "Sign in", or your avatar once signed in. The wpa_hint cookie (no id or secret in it) says a session
   exists, so signed-out visitors never call /api/me. The answer is kept for 5 minutes in sessionStorage. */
/* Founder links: the webhook matches a payment to an account by client_reference_id (the Steam ID).
   Until a link carries it, clicking sends you to /me/ to sign in first, so no payment arrives unmatched. */
document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("a[data-founder-link]");
  if (!a) return;
  try { if (new URL(a.href).searchParams.get("client_reference_id")) return; } catch { return; }
  e.preventDefault();
  // Steam sign-in drops the query string, so remember the click: me.js opens the payment form afterwards.
  try { sessionStorage.setItem("dotawpa-founder-intent", String(Date.now())); } catch { /* storage off */ }
  location.href = "/me/?founder=signin";
});
function tagFounderLinks(user) {
  if (!user || !user.steam_id) return;
  document.querySelectorAll("a[data-founder-link]").forEach(a => {
    try { const url = new URL(a.dataset.founderUrl); url.searchParams.set("client_reference_id", user.steam_id); a.href = url.toString(); } catch { /* leave it */ }
  });
}

(async () => {
  const link = document.querySelector("[data-signin]");
  if (!/(?:^|;\s*)wpa_hint=1/.test(document.cookie)) return;
  let user = null;
  const fdSignin = document.querySelector("[data-fd-signin]");
  try {
    // /founders/ asks afresh: a remembered answer could be another account's, and a payment is tagged with it.
    const c = fdSignin ? null : JSON.parse(sessionStorage.getItem("dotawpa-me") || "null");
    if (c && Date.now() - c.t < 5 * 60 * 1000) user = c.user;
  } catch { /* storage off */ }
  if (!user) {
    try {
      const r = await fetch("/api/me", { credentials: "same-origin", signal: AbortSignal.timeout(10000) });
      const d = await r.json();
      if (!d.signedIn) return;
      user = d.user;
      try { sessionStorage.setItem("dotawpa-me", JSON.stringify({ t: Date.now(), user })); } catch { /* storage off */ }
    } catch { return; }
  }
  tagFounderLinks(user);
  if (fdSignin) {   // /founders/: signed in, so the pay button takes the sign-in button's place
    fdSignin.hidden = true;
    document.querySelector("[data-fd-pay]").hidden = false;
  }
  // Home: signed-in visitors go straight to their games, not back through Steam.
  document.querySelectorAll("a[data-games-cta]").forEach(a => {
    a.href = "/me/";
    const label = a.querySelector("span");
    if (label) label.textContent = "See your games";
  });
  if (user.plan === "premium") {
    // Founders don't need the "Founder: £2/mo" button: the profile button below shows their Founder tag.
    const prem = document.querySelector("[data-nav-prem]");
    if (prem) prem.hidden = true;
    // Nothing left to sell them: the other founder buttons become a way to their profile.
    document.querySelectorAll("a[data-founder-link], main a.btn[href='/founders/']").forEach(a => {
      a.removeAttribute("data-founder-link");
      a.href = "/me/";
      a.textContent = "Founder ✓ Your profile";
    });
  }
  if (!link) return;
  const span = document.createElement("span");
  span.textContent = user.display_name || "Your profile";
  link.replaceChildren();
  if (typeof user.avatar_url === "string" && user.avatar_url.startsWith("https://")) {
    const img = document.createElement("img");
    img.src = user.avatar_url; img.alt = ""; img.width = 26; img.height = 26;
    link.append(img);
  }
  link.append(span);
  if (user.plan === "premium") {
    const tag = document.createElement("small");
    tag.className = "founder-tag"; tag.textContent = "Founder";
    link.append(" ", tag);   // the space keeps the visible text inside the aria-label (axe)
  }
  link.classList.add("signed-in");
  const label = user.display_name ? `Your profile: ${span.textContent}` : span.textContent;
  link.setAttribute("aria-label", `${label}${user.plan === "premium" ? " Founder" : ""}`);
})();

/* Home: numbers count up once on load. The real number is in the HTML, so no JS or reduced motion shows it as is. */
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
document.querySelectorAll("[data-count]").forEach(el => {
  const end = Number(el.dataset.count), suffix = el.dataset.suffix || "";
  // an empty data-count is the table filter's row count (filled by sort.js), not a number to count up: Number("") is 0
  if (calm || el.dataset.count === "" || !Number.isFinite(end)) return;
  const fmt = n => Math.round(n).toLocaleString("en-GB") + suffix, t0 = performance.now(), ms = 900;
  function step(t) {
    const k = Math.min(1, (t - t0) / ms);
    el.textContent = fmt(end * (1 - Math.pow(1 - k, 3)));
    if (k < 1) requestAnimationFrame(step);
  }
  el.textContent = fmt(0);
  requestAnimationFrame(step);
});

/* Folds marked data-wide-open start closed on phones only; wider screens open them. A number as the value is the
   width in px from which that fold opens. data-shut-narrow: open in the page (so it shows without JavaScript),
   shut here below that width. */
document.querySelectorAll("details[data-wide-open]").forEach(fold => {
  const wide = matchMedia(`(min-width: ${fold.dataset.wideOpen || 601}px)`);
  const open = () => { if (wide.matches) fold.open = true; };
  wide.addEventListener("change", open);
  if (fold.hasAttribute("data-shut-narrow") && !wide.matches && !fold.contains(document.getElementById(location.hash.slice(1)))) fold.open = false;
  open();
});

/* Founder feature nav (/go-premium/): a jump scrolls to the feature (instantly under reduced motion) and moves focus
   there; while reading, the feature in view is marked with aria-current. Without JS the links are plain anchors. */
(() => {
  const nav = document.querySelector("[data-fnav]");
  if (!nav) return;
  const links = [...nav.querySelectorAll('a[href^="#"]')];
  const secs = links.map(a => document.getElementById(decodeURIComponent(a.hash.slice(1))));
  if (!links.length || secs.some(s => !s)) return;
  const row = nav.querySelector("ol");
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  let current = -1, hold = 0, raf = 0;

  function mark(i) {
    if (i === current) return;
    current = i;
    links.forEach((a, n) => { if (n === i) a.setAttribute("aria-current", "location"); else a.removeAttribute("aria-current"); });
    // phones: the marked pill stays visible in its scrolling row
    if (row.scrollWidth > row.clientWidth + 1) {
      const r = links[i].getBoundingClientRect(), box = row.getBoundingClientRect();
      if (r.left < box.left + 8 || r.right > box.right - 28)
        row.scrollBy({ left: r.left - box.left - 16, behavior: still() ? "auto" : "smooth" });
    }
  }
  function spy() {
    raf = 0;
    if (Date.now() < hold) return;
    // a feature counts as current once its top passes a line under the sticky pill bar (or 30% down on desktop,
    // where the nav is a rail beside the features, so its bottom says nothing about what is being read)
    const r = nav.getBoundingClientRect();
    const beside = r.right <= secs[0].getBoundingClientRect().left;
    const bar = !beside && getComputedStyle(nav).position === "sticky" ? r.bottom : 0;
    const line = Math.max(bar, 0) + Math.min(innerHeight * 0.3, 280);
    let i = 0;
    secs.forEach((s, n) => { if (s.getBoundingClientRect().top <= line) i = n; });
    mark(i);
  }
  const later = () => { if (!raf) raf = requestAnimationFrame(spy); };

  nav.addEventListener("click", ev => {
    const a = ev.target.closest('a[href^="#"]');
    const i = links.indexOf(a);
    if (i < 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();
    mark(i);
    hold = Date.now() + 1200; // a smooth scroll passes the other features: keep the clicked one marked until it lands
    secs[i].scrollIntoView({ behavior: still() ? "auto" : "smooth", block: "start" });
    history.replaceState(history.state, "", a.hash);
    secs[i].focus({ preventScroll: true });
  });
  // the row's fade-out edge says "more to the right": drop it once the row is scrolled to its end
  const edge = () => row.toggleAttribute("data-end", row.scrollLeft + row.clientWidth >= row.scrollWidth - 2);
  row.addEventListener("scroll", edge, { passive: true });
  addEventListener("resize", edge);
  edge();
  addEventListener("scrollend", () => { hold = 0; later(); });
  addEventListener("scroll", later, { passive: true });
  addEventListener("resize", later);
  spy();
})();

// Home: what to build next. Pointing at a hero tile (a short pause, so sweeping across the grid doesn't flicker) or
// tabbing to it shows that hero's build in the panel beside the grid. The tiles stay plain links to the hero page.
(() => {
  const box = document.querySelector("[data-hp-box]");
  if (!box) return;
  const tiles = [...document.querySelectorAll("a[data-hp]")];
  let shown = box.querySelector(".hp-pane:not([hidden])"), timer = 0;
  function show(slug) {
    const pane = document.getElementById("hp-" + slug);
    if (!pane || pane === shown) return;
    if (shown) shown.hidden = true;
    pane.hidden = false;
    shown = pane;
    box.setAttribute("data-swapped", "");
    tiles.forEach(t => t.classList.toggle("on", t.dataset.hp === slug));
  }
  tiles.forEach(t => {
    t.addEventListener("pointerenter", ev => {
      if (ev.pointerType !== "mouse") return; // touch: a tap opens the hero page
      clearTimeout(timer);
      timer = setTimeout(() => show(t.dataset.hp), 90);
    });
    t.addEventListener("pointerleave", () => clearTimeout(timer));
    t.addEventListener("focus", () => show(t.dataset.hp));
  });
})();

// Tier lists on phones: the filter rows swipe, so start each one with the current filter in view (only the row scrolls).
document.querySelectorAll('.tiers-head .jump[aria-label^="Filter"] [aria-current]').forEach(a => {
  a.parentNode.scrollLeft = a.offsetLeft - a.parentNode.offsetLeft - (a.parentNode.clientWidth - a.offsetWidth) / 2;
});
// Browsers leave a half-hidden link where it is when you Tab to it: bring it fully into the row.
document.querySelectorAll('.tiers-head .jump').forEach(row => {
  row.addEventListener("focusin", ev => {
    if (ev.target.matches(":focus-visible")) ev.target.scrollIntoView({ block: "nearest", inline: "nearest" });
  });
});

/* A link to something inside a closed item-page or /proof/ fold opens it (for browsers that don't do it themselves). */
(() => {
  const reveal = () => {
    const t = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    const fold = t && t.closest("details.ifold, details.pfold");
    if (fold && !fold.open) { fold.open = true; t.scrollIntoView(); }
  };
  addEventListener("hashchange", reveal);
  reveal();
})();

/* "Search all N heroes": open the table's fold, go there and put the cursor in its filter box. */
document.querySelectorAll("a[data-find]").forEach(a => {
  a.addEventListener("click", ev => {
    const box = document.querySelector(`[data-tools="${a.dataset.find}"] input`);
    const t = document.getElementById(a.hash.slice(1));
    if (!box || !t || ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();  // a normal fragment jump would take the focus away again
    const fold = t.closest("details");
    if (fold) fold.open = true;
    history.pushState(null, "", a.hash);
    t.scrollIntoView();
    box.focus({ preventScroll: true });
  });
});

// Phone rows that scroll sideways: a link reached by keyboard is moved clear of the faded right edge
document.addEventListener("focusin", ev => {
  const a = ev.target;
  if (a.matches(".hbnav-list a, .hbpos a, .hbonpage a") && a.matches(":focus-visible"))
    a.scrollIntoView({ block: "nearest", inline: "center" });
});
