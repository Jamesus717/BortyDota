/* Item tooltips: the in-game item text on hover (mouse), focus (keyboard) or tap (touch).
   Any <img> whose src ends in /items/<name>.png or .webp gets one. Data (/assets/item-tips.json) loads on first use. */
(() => {
  "use strict";
  const RX = /\/items\/([a-z0-9_]+)\.(?:png|webp)/i;
  const SKIP = "[data-no-tip]";
  let data = null, loading = null, tip = null, cur = null, showT = 0, hideT = 0, lastTouch = 0;
  const BRIDGE = 150;   // ms to move the mouse from the icon onto the tip before it closes

  const keyOf = (img) => {
    if (!img || img.tagName !== "IMG" || img.closest(SKIP)) return null;
    const m = RX.exec(img.getAttribute("src") || "");
    return m ? m[1] : null;
  };
  const load = () => loading || (loading = fetch("/assets/item-tips.json", { cache: "no-cache" })
    .then((r) => (r.ok ? r.json() : {})).catch(() => ({})).then((d) => (data = d)));

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const para = (s) => esc(s).split(/\n\s*\n/).map((p) => `<p>${p.replace(/\s*\n\s*/g, "<br>")}</p>`).join("");

  function html(t) {
    const cost = t.c ? `<span class="it-cost"><i aria-hidden="true"></i>${t.c.toLocaleString("en-GB")}</span>` : "";
    let out = `<div class="it-head"><b class="it-name">${esc(t.n)}</b>${cost}</div>`;
    if (t.s) out += `<ul class="it-stats">${t.s.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>`;
    let first = true;
    for (const [type, title, desc] of t.a || []) {
      const active = /active|toggle|use/i.test(type);
      let meta = "";
      if (active && first) {
        if (t.cd) meta += `<span class="it-cd" title="Cooldown">${esc(t.cd)}s</span>`;
        if (t.mc) meta += `<span class="it-mc" title="Mana cost">${esc(t.mc)}</span>`;
        if (t.hc) meta += `<span class="it-hc" title="Health cost">${esc(t.hc)}</span>`;
        first = false;
      }
      const label = type ? type.charAt(0).toUpperCase() + type.slice(1) : "";
      out += `<div class="it-ab ${active ? "act" : "pas"}"><div class="it-abh"><span>${esc(label)}${label ? ": " : ""}<b>${esc(title)}</b></span>`
        + `${meta ? `<span class="it-meta">${meta}</span>` : ""}</div>${para(desc)}</div>`;
    }
    if (t.no) out += `<div class="it-notes">${t.no.map((n) => `<p>${esc(n)}</p>`).join("")}</div>`;
    return out;
  }

  function place(anchor) {
    const r = anchor.getBoundingClientRect(), m = 8, vw = document.documentElement.clientWidth, vh = window.innerHeight;
    tip.style.left = "0px"; tip.style.top = "0px";
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = r.left + r.width / 2 - w / 2;
    x = Math.max(m, Math.min(x, vw - w - m));
    let y = r.bottom + m;
    if (y + h > vh - m && r.top - m - h >= m) y = r.top - m - h;      // flip above when it fits there
    y = Math.max(m, Math.min(y, vh - h - m));
    tip.style.left = `${Math.round(x)}px`; tip.style.top = `${Math.round(y)}px`;
  }

  function show(img) {
    const key = keyOf(img);
    if (!key) return;
    if (!tip) {
      tip = document.createElement("div");
      tip.id = "itemtip"; tip.className = "itemtip"; tip.setAttribute("role", "tooltip"); tip.hidden = true;
      document.body.append(tip);
      // Mouse over the tip keeps it open (so long text can be scrolled); leaving it closes after the bridge delay.
      tip.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") clearTimeout(hideT); });
      tip.addEventListener("pointerleave", (e) => {
        if (e.pointerType === "mouse") { clearTimeout(hideT); hideT = setTimeout(hide, BRIDGE); }
      });
    }
    cur = img;
    const fill = () => {
      if (cur !== img) return;
      const t = data && data[key];
      if (!t) { hide(); return; }
      tip.innerHTML = html(t);
      tip.hidden = false;
      place(img);
      (img.closest("a,button,[tabindex]") || img).setAttribute("aria-describedby", "itemtip");
    };
    if (data) fill(); else load().then(fill);
  }

  function hide() {
    clearTimeout(showT); clearTimeout(hideT);
    if (cur) (cur.closest("a,button,[tabindex]") || cur).removeAttribute("aria-describedby");
    cur = null;
    if (tip) tip.hidden = true;
  }

  const imgIn = (el) => (keyOf(el) ? el : el && el.querySelector ? [...el.querySelectorAll("img")].find(keyOf) : null);

  // Mouse: hover with a short delay so sweeping across a grid doesn't flash tips.
  document.addEventListener("pointerover", (e) => {
    if (e.pointerType !== "mouse") return;
    const img = keyOf(e.target) ? e.target : null;
    if (img === cur) { clearTimeout(hideT); return; }
    if (!img) return;
    clearTimeout(showT); clearTimeout(hideT);
    load();
    showT = setTimeout(() => show(img), 120);
  });
  document.addEventListener("pointerout", (e) => {
    if (e.pointerType !== "mouse" || !keyOf(e.target)) return;
    clearTimeout(showT);
    if (tip && e.relatedTarget && tip.contains(e.relatedTarget)) return;   // moved straight onto the tip
    clearTimeout(hideT); hideT = setTimeout(hide, BRIDGE);
  });

  // Keyboard: focus on the icon (or the link/button holding it).
  document.addEventListener("focusin", (e) => {
    if (Date.now() - lastTouch < 800) return;
    // keyboard focus only (a mouse click or tap also focuses; hover/tap handle those), never in the maker's tap-to-place
    let kb = true;
    try { kb = e.target.matches(":focus-visible"); } catch (_) { /* old browsers: treat as keyboard */ }
    if (!kb) return;
    const img = imgIn(e.target);
    if (img) show(img); else if (cur) hide();
  });
  document.addEventListener("focusout", (e) => { if (cur && imgIn(e.target) === cur) hide(); });

  // Touch: first tap on an icon shows its tip (and holds back a link); a second tap follows it; tap elsewhere closes.
  document.addEventListener("pointerdown", (e) => { if (e.pointerType !== "mouse") lastTouch = Date.now(); }, true);
  document.addEventListener("click", (e) => {
    if (Date.now() - lastTouch > 800) return;
    const img = keyOf(e.target) ? e.target : null;
    if (img && !img.closest(".tm")) {
      if (cur !== img) { e.preventDefault(); e.stopPropagation(); show(img); }
      else hide();
      return;
    }
    if (cur && !(tip && tip.contains(e.target))) hide();
  }, true);

  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && cur) hide(); });
  window.addEventListener("scroll", () => { if (cur && tip && !tip.hidden) place(cur); }, { passive: true });
  window.addEventListener("resize", () => { if (cur) hide(); });

  // Icons not inside a link or button get a tab stop so keyboard users can reach their tip. Only when the alt text is
  // non-empty: an alt="" image is presentational, and a focusable one is an ARIA presentation-role conflict.
  const tabbable = (root) => {
    for (const img of root.querySelectorAll ? root.querySelectorAll("img") : []) {
      if (keyOf(img) && img.getAttribute("alt") && !img.closest("a,button,[tabindex],.tm") && !img.hasAttribute("tabindex")) img.tabIndex = 0;
    }
  };
  const start = () => {
    tabbable(document);
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => n.nodeType === 1 && tabbable(n))))
      .observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
