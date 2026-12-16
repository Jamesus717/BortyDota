/* First-visit intro: the boot. build_site.py inlines this in the home page <head> (comment stripped), so the intro
   starts with the first paint instead of after it, and Skip works from the first frame. It is not an /assets/ file.
   - Plays once: first visit, storage that works, no #anchor, not signed in (wpa_hint cookie). The "seen" mark is set
     when it starts, so a reload mid-intro does not replay it. Storage blocked = no intro (no way to keep it to once).
   - Reduced motion: no animation, html.intro-calm instead (intro.js shows the still welcome card).
   - Any click, key, wheel or touch scroll ends it at once; it ends by itself at 2.5 s. Then it fires
     "dotawpa:intro-end" with why: done | skip | esc | input (intro.js offers the tour after done or skip).
   - window.dotawpaIntro(mode) replays it ("guide": the Site tour button, the tour follows).
   - ?intro=1 plays it again, ?guide=1 plays it then the tour, ?intro=frame-N freezes it on frame N (screenshots),
     ?tour=N skips it (intro.js opens the tour).
   ES5 on purpose: it runs before anything else. Tested in tests/intro.test.mjs. */
(function (d, w) {
  var EV = ["click", "keydown", "wheel", "touchmove"], timer, on;
  function end(why) {
    if (!d.classList.contains("intro-on")) return;
    d.classList.remove("intro-on");
    d.setAttribute("data-intro-end", why);
    EV.forEach(function (t) { w.removeEventListener(t, on, true); });
    w.clearTimeout(timer);
    w.dispatchEvent(new w.CustomEvent("dotawpa:intro-end", { detail: why }));
  }
  function play(mode, frame) {
    d.setAttribute("data-intro", mode);
    d.removeAttribute("data-intro-end");
    if (!frame && w.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      d.classList.add("intro-calm");
      return "calm";
    }
    if (d.classList.contains("intro-on")) { d.classList.remove("intro-on"); void d.offsetWidth; }
    d.classList.add("intro-on");
    if (frame) { d.setAttribute("data-intro-frame", frame); return "frame"; }
    on = function (e) {
      var t = e.target, skip = t && t.closest && t.closest("[data-intro-skip]");
      end(skip ? "skip" : e.key === "Escape" ? "esc" : "input");
    };
    EV.forEach(function (t) { w.addEventListener(t, on, { capture: true, passive: true }); });
    timer = w.setTimeout(function () { end("done"); }, 2500);
    return "play";
  }
  w.dotawpaIntro = play;
  w.dotawpaIntroEnd = end;
  try {
    var q = w.location.search, frame = /[?&]intro=frame-(\d)/.exec(q), guide = /[?&]guide=1/.test(q);
    if (guide || frame || /[?&]intro=1/.test(q)) { play(guide ? "guide" : "first", frame && frame[1]); return; }
    if (/[?&]tour=/.test(q) || w.location.hash || w.localStorage.getItem("dotawpa.intro")) return;
    w.localStorage.setItem("dotawpa.intro", "seen");
    if (/(?:^|;\s*)wpa_hint=1/.test(w.document.cookie)) return;
    play("first");
  } catch (e) { /* storage blocked: no intro */ }
})(document.documentElement, window);
