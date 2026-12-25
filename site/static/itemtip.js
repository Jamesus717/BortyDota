/* Item tooltips: the in-game item text on hover (mouse), focus (keyboard) or tap (touch).
   Any <img> whose src ends in /items/<name>.png or .webp gets one. Data (/assets/item-tips.json) loads on first use.
   An item with a page ("u" in the data) gets a link to it: the popup is then a non-modal dialog, not a tooltip. */
(() => {
  "use strict";
  const RX = /\/items\/([a-z0-9_]+)\.(?:png|webp)/i;
  const SKIP = "[data-no-tip]";
  let data = null, loading = null, tip = null, cur = null, showT = 0, hideT = 0, lastTouch = 0, quiet = false;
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

  const ownerOf = (img) => img.closest("a,button,[tabindex]") || img;
  // The link to the item's page: not on that page, not when the icon is already inside a link to it.
  function pageLink(t, img) {
    if (!t.u) return "";
    const url = `/items/${t.u}/`, a = img.closest("a[href]");
    if (location.pathname === url || (a && new URL(a.href, location.href).pathname === url)) return "";
    return `<a class="it-go" href="${url}">${esc(t.n)}: best heroes and minutes</a>`;
  }
  const goLink = () => (tip && !tip.hidden ? tip.querySelector(".it-go") : null);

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
      tip.id = "itemtip"; tip.className = "itemtip"; tip.hidden = true;
      document.body.append(tip);
      // A press on the link must not move focus off the icon: that would close the popup before the click lands.
      tip.addEventListener("mousedown", (e) => { if (e.target.closest(".it-go")) e.preventDefault(); });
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
      const link = pageLink(t, img);
      tip.innerHTML = html(t) + link;
      tip.setAttribute("role", link ? "dialog" : "tooltip");
      if (link) tip.setAttribute("aria-label", t.n); else tip.removeAttribute("aria-label");
      tip.hidden = false;
      tip.scrollTop = 0;
      place(img);
      ownerOf(img).setAttribute("aria-describedby", "itemtip");
    };
    if (data) fill(); else load().then(fill);
  }

  function hide() {
    clearTimeout(showT); clearTimeout(hideT);
    if (cur) ownerOf(cur).removeAttribute("aria-describedby");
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
    if (quiet || Date.now() - lastTouch < 800 || (tip && tip.contains(e.target))) return;
    // keyboard focus only (a mouse click or tap also focuses; hover/tap handle those), never in the maker's tap-to-place
    let kb = true;
    try { kb = e.target.matches(":focus-visible"); } catch (_) { /* old browsers: treat as keyboard */ }
    if (!kb) return;
    const img = imgIn(e.target);
    if (img) show(img); else if (cur) hide();
  });
  document.addEventListener("focusout", (e) => {
    if (!cur || (tip && tip.contains(e.relatedTarget))) return;
    if (imgIn(e.target) === cur || (tip && tip.contains(e.target) && e.relatedTarget !== ownerOf(cur))) hide();
  });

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

  // Keyboard: the popup sits at the end of <body>, so Tab is steered from the icon into its link and back.
  const refocus = () => { quiet = true; ownerOf(cur).focus(); quiet = false; };
  document.addEventListener("keydown", (e) => {
    if (!cur) return;
    const link = goLink(), inTip = tip && tip.contains(document.activeElement);
    if (e.key === "Escape") { if (inTip) refocus(); hide(); return; }
    if (e.key !== "Tab" || !link) return;
    if (!e.shiftKey && document.activeElement === ownerOf(cur)) { e.preventDefault(); link.focus(); }
    else if (inTip && e.shiftKey) { e.preventDefault(); refocus(); }
    else if (inTip) { refocus(); hide(); }   // not prevented: the browser moves on from the icon
  });
  window.addEventListener("pagehide", hide);   // Back must not restore an open popup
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
