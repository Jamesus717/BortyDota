/* Core path toggle: "Best-supported path" / "Most played". Without JS the best path simply shows. */
(function () {
  document.querySelectorAll("[data-hbtog]").forEach(function (box) {
    var btns = box.querySelectorAll("button[data-show]");
    btns.forEach(function (b) {
      b.addEventListener("click", function () {
        btns.forEach(function (o) {
          var on = o === b;
          o.setAttribute("aria-pressed", on ? "true" : "false");
          var panel = document.getElementById(o.getAttribute("data-show"));
          if (panel) panel.hidden = !on;
        });
      });
    });
  });
})();

/* A link to something inside a closed section (side nav, #first etc.) opens that section. */
(function () {
  function openTarget() {
    var el = location.hash && document.getElementById(location.hash.slice(1));
    var box = el && el.closest("details.hbfold");
    if (box && !box.open) { box.open = true; el.scrollIntoView(); }
  }
  window.addEventListener("hashchange", openTarget);
  openTarget();
})();
