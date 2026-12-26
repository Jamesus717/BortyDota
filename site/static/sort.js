/* Click a column header to sort a data table; click again to reverse. Pages work without it (server order).
   Tables opt in by the SELECTOR below or a data-sortable attribute. Rows with too few games stay under the rest
   when sorting by ΔW, edge or win rate, in both directions. */

const SELECTOR = [
  "table[data-sortable]",
  "table.hbt.all",                                   // hero page: All items
  ".ihero table",                                    // item page: best and worst heroes
  ".table-wrap:not(.pair):not(.plans-wrap) > table", // tiers, role items, matchups, core slots, item hero lists
].join(",");
const NOTE = "Items with too few games sort last.";

/* "+4.5", "−2.8" (unicode minus), "0.5%", "41m", "1,353", "✓+1.8%Clearly helps" -> number. "–" or no digits -> null. */
function parseNum(text) {
  if (text == null) return null;
  const s = String(text).replace(/[−‒–—](?=\s*\d)/g, "-").replace(/(\d),(?=\d{3}\b)/g, "$1");
  const m = s.match(/[-+]?\d*\.?\d+/);
  return m ? parseFloat(m[0]) : null;
}

/* Leading "12. " rank (tiers) dropped, spaces squashed. */
function cleanName(text) {
  return String(text || "").replace(/\s+/g, " ").trim().replace(/^\d+\.\s+/, "");
}

/* Sort key of one cell: data-sort wins, then the headline number, then the whole text. */
function cellValue(cell, numeric) {
  if (!cell) return null;
  const own = cell.getAttribute && cell.getAttribute("data-sort");
  if (own != null) return numeric ? parseNum(own) : own;
  if (!numeric) {
    const name = cell.querySelector && cell.querySelector(".name");
    return cleanName((name || cell).textContent);
  }
  const lead = cell.querySelector && cell.querySelector(".dw, .dwchip b, b.num, .num");
  return parseNum((lead || cell).textContent);
}

function isThin(row) {
  if (!row) return false;
  if (row.classList && row.classList.contains("thin")) return true;
  if (row.getAttribute && row.getAttribute("data-v") === "thin") return true;
  return !!(row.querySelector && row.querySelector(".dwchip.v-thin, .v.thin"));
}

/* Rows are {value, thin, index}. dir 1 = ascending, -1 = descending. Missing values and (when thinLast)
   thin rows go last in both directions; ties keep the server order. */
function compareRows(a, b, dir, numeric, thinLast) {
  if (thinLast && a.thin !== b.thin) return a.thin ? 1 : -1;
  const am = a.value == null || a.value === "", bm = b.value == null || b.value === "";
  if (am !== bm) return am ? 1 : -1;
  if (!am) {
    const d = numeric ? a.value - b.value : String(a.value).localeCompare(String(b.value), undefined, { sensitivity: "base", numeric: true });
    if (d) return d * dir;
  }
  return a.index - b.index;
}

/* ΔW, ΔW to end, edge and win rate columns keep thin rows last. Buys, minutes and shares don't. */
function thinLastFor(th) {
  const cls = th.className || "";
  if (/\bcol-(dw|dwend|wr)\b/.test(cls)) return true;
  return /ΔW|win|edge/i.test(th.textContent || "");
}

/* Reads this table's styles and layout, changes nothing, and returns the function that does the changes.
   All tables are read before any is changed, so the browser computes styles once, not once per column. */
function setupTable(table) {
  const head = table.tHead && table.tHead.rows[0];
  const body = table.tBodies[0];
  if (!head || !body || table.dataset.sortReady) return;
  const ths = [...head.cells];
  const rows = [...body.rows];
  const aligns = ths.map(th => getComputedStyle(th).textAlign);
  const shown = table.getClientRects().length;
  const hasThin = rows.some(isThin);
  let note = null;

  function addNote() {
    if (note || !hasThin) return;
    note = document.createElement("p");
    note.className = "sort-note faint";
    note.textContent = NOTE;
    const wrap = table.parentElement && /\b(hbt-wrap|table-wrap)\b/.test(table.parentElement.className) ? table.parentElement : table;
    wrap.after(note);
  }
  const buttons = [];
  function clear() {
    ths.forEach(th => th.removeAttribute("aria-sort"));
    buttons.forEach(b => { b.dataset.dir = ""; });
  }

  const addButton = (th, col) => {
    if (th.classList.contains("col-bar") || th.hasAttribute("data-nosort") || !th.textContent.trim()) return;
    const numeric = col > 0 || th.hasAttribute("data-numeric");
    const thinLast = numeric && thinLastFor(th);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sort-btn";
    while (th.firstChild) btn.append(th.firstChild);
    const mark = document.createElement("span");
    mark.className = "sort-mark";
    mark.setAttribute("aria-hidden", "true");
    // Right-aligned columns get the arrow on the left, in the padding next to the column before,
    // so it never pokes out past the table's right edge.
    const align = aligns[col];
    if (align === "right" || align === "end") { mark.classList.add("before"); btn.prepend(mark); } else btn.append(mark);
    th.append(btn);
    th.classList.add("sortable");
    buttons.push(btn);
    btn.addEventListener("click", () => {
      // First click: biggest numbers first, names A to Z.
      const dir = btn.dataset.dir === "desc" ? 1 : btn.dataset.dir === "asc" ? -1 : numeric ? -1 : 1;
      clear();
      btn.dataset.dir = dir === 1 ? "asc" : "desc";
      th.setAttribute("aria-sort", dir === 1 ? "ascending" : "descending");
      const keyed = [...body.rows].map(r => ({ r, value: cellValue(r.cells[col], numeric), thin: isThin(r), index: Number(r.dataset.sortIndex) }));
      keyed.sort((a, b) => compareRows(a, b, dir, numeric, thinLast));
      body.append(...keyed.map(k => k.r));
      if (thinLast) addNote();
    });
  };

  return () => {
    table.dataset.sortReady = "1";
    rows.forEach((r, i) => { r.dataset.sortIndex = i; });
    // In a closed <details> (All items) the note costs no layout shift, so it can go in now.
    if (hasThin && !shown) addNote();
    ths.forEach(addButton);
    // Tier lists: a header sort stays with this history entry, like the filter text (site.js).
    if (table.closest(".tiers-list")) {
      const i = [...document.querySelectorAll("main .tiers-list table")].indexOf(table);
      const [col, dir] = history.state?.sort?.[i] || [];
      if (dir) {
        buttons[col].click();
        if (buttons[col].dataset.dir !== dir) buttons[col].click();
      }
      buttons.forEach((btn, n) => btn.addEventListener("click", () =>
        history.replaceState({ ...history.state, sort: { ...history.state?.sort, [i]: [n, btn.dataset.dir] } }, "")));
    }

    // The older tables' own Sort menu (site.js) reorders too: it wins and our arrows clear.
    // A header sort blanks that menu, so it never claims an order the table no longer has.
    const wrap = table.closest("[id]");
    const tools = wrap && document.querySelector(`[data-tools="${wrap.id}"] select`);
    if (tools) {
      table.classList.add("has-tools");   // the menu already says "Sort": no second label on the phone chip row
      tools.addEventListener("change", clear);
      buttons.forEach(b => b.addEventListener("click", () => { tools.selectedIndex = -1; }));
    }
  };
}

if (typeof module !== "undefined") module.exports = { parseNum, cleanName, cellValue, isThin, compareRows, thinLastFor, SELECTOR };

if (typeof document !== "undefined") [...document.querySelectorAll(SELECTOR)].map(setupTable).forEach(write => write && write());
