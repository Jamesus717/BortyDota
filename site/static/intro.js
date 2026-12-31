/* Site tour and what follows the intro (home page only; docs/design/intro-concepts.md).
   The boot inlined in <head> (site/static/intro-boot.js) plays the logo-drop intro. This file:
   - after the first-visit intro ends by itself or by Skip: a small card offers the tour, never forced.
     Under reduced motion the same card is the still welcome (html.intro-calm).
   - "Site tour" in the sidebar ([data-tour-open], on every page; elsewhere it links to /?guide=1): replays the intro,
     then the tour.
   - the tour: steps from #tour-data (build_site.py tour_steps()). Each spotlights a real element on the page and
     shows a short prompt with Back, Next and Skip tour. Esc closes. Focus stays in the prompt and goes back where it
     was. Phones dock the prompt to the bottom.
   Pure helpers are tested in tests/intro.test.mjs. */
"use strict";

/** The step after moving by dir (+1 or -1): never before the first, -1 after the last (the tour is done). */
function stepAfter(i, dir, n) {
  const j = i + dir;
  return j < 0 ? 0 : j >= n ? -1 : j;
}

/** The first [selector, alt text] whose element is on screen: {el, alt}, or null. find(sel) gives a visible element. */
function pickTarget(at, find) {
  for (const [sel, alt] of at || []) {
    const el = find(sel);
    if (el) return { el, alt: alt || "" };
  }
  return null;
}

/** Where the prompt goes next to a spotlight rect r ({top, left, bottom, right}): below if it fits, else above, else
    beside, else docked. Narrow screens always dock. box: {w, h}. Returns {dock} or {dock: false, top, left}. */
function placePrompt(r, box, vw, vh, gap = 14, dockUnder = 640) {
  const m = 12;
  if (vw < dockUnder) return { dock: true };
  const left = Math.min(Math.max(m, r.left), vw - box.w - m);
  const top = Math.min(Math.max(m, r.top), vh - box.h - m);
  if (r.bottom + gap + box.h <= vh - m) return { dock: false, top: r.bottom + gap, left };
  if (r.top - gap - box.h >= m) return { dock: false, top: r.top - gap - box.h, left };
  if (r.right + gap + box.w <= vw - m) return { dock: false, top, left: r.right + gap };
  if (r.left - gap - box.w >= m) return { dock: false, top, left: r.left - gap - box.w };
  return { dock: true };
}

/** Tab inside the prompt: the button to move to when focus would leave it (wraps at both ends), or null to let the
    browser move to the next button itself. */
function trapNext(list, current, back) {
  if (!list.length) return null;
  const i = list.indexOf(current);
  if (i < 0) return back ? list[list.length - 1] : list[0];
  if (!back && i === list.length - 1) return list[0];
  if (back && i === 0) return list[list.length - 1];
  return null;
}

/** ?intro=frame-N: the intro's time in ms on frame N (the storyboard in docs/design/intro-concepts.md). 7 = ended. */
const INTRO_FRAMES = [0, 380, 470, 720, 1100, 1500, 2050];
function frameTime(n) {
  return INTRO_FRAMES[Math.max(0, Math.min(INTRO_FRAMES.length - 1, n | 0))];
}

/** What follows the intro: "tour", "offer" or "none". mode: "first" (a first visit) or "guide" (Site tour button).
    why: done | skip | esc | input. A first visit gets the offer only when the intro ran out or Skip was pressed:
    someone who already clicked into the page is busy. Esc always means "leave me alone". */
function afterIntro(mode, why) {
  if (why === "esc") return "none";
  if (mode === "guide") return "tour";
  return why === "done" || why === "skip" ? "offer" : "none";
}

if (typeof module !== "undefined") module.exports = { stepAfter, pickTarget, placePrompt, trapNext, frameTime, afterIntro };

if (typeof document !== "undefined") (() => {
  const blob = document.getElementById("tour-data");
  const root = document.documentElement;
  const tourLinks = document.querySelectorAll("[data-tour-open]");
  if (!blob) return; // not the home page: the Site tour button stays a plain link to /?guide=1
  const data = JSON.parse(blob.textContent);
  const steps = data.steps || [];
  const calmMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const make = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  };
  const shown = el => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const find = sel => [...document.querySelectorAll(sel)].find(shown) || null;
  const focusSafely = el => {
    if (el && el.isConnected && shown(el)) { el.focus({ preventScroll: true }); return; }
    const h = document.querySelector("main h1");
    if (h) { h.setAttribute("tabindex", "-1"); h.focus({ preventScroll: true }); }
  };
  const closeDrawer = () => {
    const side = document.querySelector(".side.open");
    const btn = side && side.querySelector("[data-menu]");
    if (btn) btn.click();
    return btn;
  };
  const ask = /[?&]tour=(\d)/.exec(location.search);
  // ?guide=1 and ?tour=N are one-off: a reload shouldn't replay them
  if (/[?&](guide|tour)=/.test(location.search)) history.replaceState(history.state, "", location.pathname + location.hash);

  /* ---- the offer card (and the still welcome under reduced motion) ---- */
  let card = null;
  function closeOffer() {
    if (card) { card.remove(); card = null; }
  }
  function offer(calm) {
    if (card || !steps.length) return;
    const o = data.offer;
    card = make("section", "tour-offer" + (calm ? " calm" : ""));
    card.setAttribute("aria-labelledby", "to-h");
    const h = make("h2", "to-h", calm ? o.calm_h : o.h);
    h.id = "to-h";
    card.append(h);
    if (calm && o.calm_t) card.append(make("p", "to-s", o.calm_t));
    card.append(make("p", "to-t", o.t));
    const row = make("div", "to-b");
    const go = make("button", "btn primary", o.go);
    const no = make("button", "btn line", o.no);
    go.type = no.type = "button";
    go.addEventListener("click", () => openTour(0, go));
    no.addEventListener("click", () => { const back = card && card.contains(document.activeElement); closeOffer(); if (back) focusSafely(null); });
    card.addEventListener("keydown", e => { if (e.key === "Escape") { closeOffer(); focusSafely(null); } });
    row.append(go, no);
    card.append(row);
    // early in the tab order (right after "Skip to content"), not after every link on the page; focus is not moved
    const skip = document.querySelector("a.skip");
    if (skip) skip.after(card); else document.body.prepend(card);
  }

  /* ---- the tour ---- */
  let T = null, layer, spot, box, count, head, text, back, next;
  function build() {
    layer = make("div", "tour");
    layer.hidden = true;
    const shade = make("div", "tour-shade");
    spot = make("div", "tour-spot");
    box = make("div", "tour-box");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-labelledby", "tour-h");
    box.setAttribute("aria-describedby", "tour-t");
    box.tabIndex = -1;
    const say = make("div", "tour-say");
    say.setAttribute("aria-live", "polite");
    count = make("p", "tour-n");
    head = make("h2", "tour-h");
    head.id = "tour-h";
    text = make("p", "tour-t");
    text.id = "tour-t";
    say.append(count, head, text);
    const row = make("div", "tour-b");
    const skip = make("button", "tour-skip", "Skip tour");
    back = make("button", "btn line", "Back");
    next = make("button", "btn primary", "Next");
    skip.type = back.type = next.type = "button";
    skip.addEventListener("click", closeTour);
    back.addEventListener("click", () => show(stepAfter(T.i, -1, steps.length)));
    next.addEventListener("click", () => { const j = stepAfter(T.i, 1, steps.length); if (j < 0) closeTour(); else show(j); });
    row.append(skip, back, next);
    box.append(say, row);
    layer.append(shade, spot, box);
    document.body.append(layer);
  }
  function onKey(e) {
    if (!T) return;
    if (e.key === "Escape") { e.preventDefault(); closeTour(); return; }
    if (e.key !== "Tab") return;
    const list = [...box.querySelectorAll("button:not([disabled])")];
    const to = trapNext(list, document.activeElement, e.shiftKey);
    if (to) { e.preventDefault(); to.focus(); }
  }
  function place() {
    if (!T) return;
    const dock = innerWidth < 640;
    box.classList.toggle("dock", dock);
    const el = T.el;
    if (!el || !shown(el)) {
      spot.hidden = true;
      if (!dock) { box.style.top = `${Math.max(12, (innerHeight - box.offsetHeight) / 2)}px`; box.style.left = `${Math.max(12, (innerWidth - box.offsetWidth) / 2)}px`; }
      return;
    }
    const r = el.getBoundingClientRect(), pad = 6;
    const s = { top: r.top - pad, left: r.left - pad, bottom: r.bottom + pad, right: r.right + pad };
    spot.hidden = false;
    spot.style.top = `${s.top}px`;
    spot.style.left = `${s.left}px`;
    spot.style.width = `${s.right - s.left}px`;
    spot.style.height = `${s.bottom - s.top}px`;
    if (dock) { box.style.top = box.style.left = ""; return; }
    const p = placePrompt(s, { w: box.offsetWidth, h: box.offsetHeight }, innerWidth, innerHeight);
    box.classList.toggle("dock", p.dock);
    box.style.top = p.dock ? "" : `${p.top}px`;
    box.style.left = p.dock ? "" : `${p.left}px`;
  }
  let raf = 0;
  const placeSoon = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; place(); }); };
  function bring(el) {
    // centre the spotlit part on wide screens; on phones put it under the sticky header, above the docked prompt.
    // The sidebar (fixed) and the phone top bar (sticky) are always on screen: no page scroll for those.
    // With "More" open the sidebar can be taller than the window, so scroll inside it.
    if (el.closest(".side")) {
      const panel = el.closest(".side-panel");
      if (!panel) return;
      const s = panel.getBoundingClientRect(), e = el.getBoundingClientRect();
      if (e.bottom > s.bottom - 12) panel.scrollTop += e.bottom - s.bottom + 12;
      else if (e.top < s.top + 12) panel.scrollTop -= s.top + 12 - e.top;
      return;
    }
    const r = el.getBoundingClientRect();
    let y;
    if (innerWidth < 640) {
      const bar = document.querySelector(".side");
      const top = bar && getComputedStyle(bar).position === "sticky" ? bar.getBoundingClientRect().height : 0;
      y = scrollY + r.top - top - 12;
    } else {
      y = scrollY + r.top - Math.max(16, (innerHeight - r.height) / 2);
    }
    y = Math.max(0, Math.round(y));
    if (Math.abs(y - scrollY) > 4) scrollTo({ top: y, behavior: calmMotion() ? "auto" : "smooth" });
  }
  function show(i) {
    T.i = i;
    const step = steps[i];
    const hit = pickTarget(step.at, find);
    T.el = hit ? hit.el : null;
    count.textContent = `Step ${i + 1} of ${steps.length}`;
    head.textContent = step.h;
    text.textContent = (hit && hit.alt) || step.t;
    back.disabled = i === 0;
    next.textContent = i === steps.length - 1 ? "Done" : "Next";
    layer.classList.toggle("no-spot", !T.el);
    if (T.el) bring(T.el);
    place();
    if (document.activeElement === back && back.disabled) next.focus();
  }
  function openTour(i, from) {
    closeOffer();
    if (!steps.length) return;
    if (!layer) build();
    if (!T) {
      const drawerBtn = closeDrawer();
      T = { i: 0, el: null, back: drawerBtn || from || document.activeElement };
      if (T.back === document.body) T.back = null;
      layer.hidden = false;
      root.classList.add("tour-on");
      document.addEventListener("keydown", onKey, true);
      addEventListener("scroll", placeSoon, { passive: true });
      addEventListener("resize", placeSoon);
    }
    show(Math.max(0, Math.min(steps.length - 1, i | 0)));
    box.focus({ preventScroll: true });
  }
  function closeTour() {
    if (!T) return;
    const to = T.back;
    T = null;
    layer.hidden = true;
    root.classList.remove("tour-on");
    document.removeEventListener("keydown", onKey, true);
    removeEventListener("scroll", placeSoon);
    removeEventListener("resize", placeSoon);
    focusSafely(to);
  }

  /* ---- after the intro, and the replay ---- */
  function after(why) {
    const what = afterIntro(root.dataset.intro, why);
    if (what === "tour") openTour(0);
    else if (what === "offer") offer(false);
  }
  addEventListener("dotawpa:intro-end", e => after(e.detail));
  function replay(e) {
    e.preventDefault();
    closeOffer();
    if (T) closeTour();
    const from = closeDrawer() || e.currentTarget;
    scrollTo({ top: 0, behavior: "auto" });
    const play = window.dotawpaIntro;
    if (!data.intro || !play) { openTour(0, from); return; }
    root.classList.remove("intro-calm");
    if (play("guide") === "calm") { root.classList.remove("intro-calm"); openTour(0, from); }
  }
  tourLinks.forEach(a => a.addEventListener("click", replay));

  const frame = root.dataset.introFrame;
  if (frame) {
    // ?intro=frame-N: hold the intro still on one frame (for screenshots); 7 = the end, with the offer
    if (+frame >= 7) { root.classList.remove("intro-on"); offer(false); }
    else { const t = frameTime(+frame); document.getAnimations().forEach(a => { a.pause(); a.currentTime = t; }); }
  } else if (root.classList.contains("intro-calm")) {
    if (root.dataset.intro === "guide") { root.classList.remove("intro-calm"); openTour(0); } else offer(true);
  } else if (root.dataset.introEnd) {
    after(root.dataset.introEnd); // it ended before this file ran
  }
  if (ask) openTour(+ask[1] - 1);
})();
