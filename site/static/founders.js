/* The founder checkout panel: Stripe's embedded form inside our own page (/founders/ and /me/).
   POST /api/checkout makes the session; the card fields are Stripe's iframe, so card details never touch us.
   If the panel can't be used, the payment link on the button still works.
   Not a modal <dialog>: Stripe adds its own overlays (card checks) to <body>, which a dialog would cover. */
"use strict";
(() => {
  const panel = document.querySelector("[data-pay]");
  if (!panel) return;
  const STRIPE_JS = "https://js.stripe.com/endive/stripe.js";
  const FRESH_MS = 25 * 60 * 1000;   // the session lasts 31 minutes
  const $ = s => panel.querySelector(s);
  const box = $("[data-pay-form]"), statusEl = $("[data-pay-status]"), fallback = $("[data-pay-fallback]");
  const done = $("[data-pay-done]"), closeBtn = $("[data-pay-close]");
  let form = null, mountedAt = 0, busy = false, paid = false, opener = null, scripting = null;

  document.body.append(panel);   // outside .page, so the page behind can be switched off while it's open
  /* Keeps Tab and clicks inside the panel. Only our own page regions: Stripe's overlays must stay usable. */
  const behind = on => document.querySelectorAll("body > .skip, body > header, body > .page").forEach(el => { el.inert = on; });

  /* Tab guards: reaching either end of the panel wraps to the other, also out of Stripe's iframe. */
  const guard = () => Object.assign(document.createElement("span"), { tabIndex: 0 });
  const head = guard(), tail = guard();
  panel.prepend(head);
  panel.append(tail);
  head.addEventListener("focus", () => [...panel.querySelectorAll("button, a[href], iframe, input, select, textarea")]
    .filter(el => el.tabIndex >= 0 && !el.disabled && el.getClientRects().length).pop().focus());
  tail.addEventListener("focus", () => closeBtn.focus());

  const say = text => { statusEl.textContent = text; statusEl.hidden = !text; };

  function loadStripe() {
    if (window.Stripe) return Promise.resolve();
    scripting = scripting || new Promise((resolve, reject) => {
      const s = document.createElement("script");
      const fail = () => { s.remove(); scripting = null; reject(new Error("Stripe.js")); };
      s.src = STRIPE_JS;
      s.onload = () => (window.Stripe ? resolve() : fail());
      s.onerror = fail;
      document.head.append(s);
    });
    return scripting;
  }

  /* Stripe's theme, in our colours: "night" on the dark site, "stripe" if the visitor picked light. */
  function appearance() {
    const root = document.documentElement;
    const css = getComputedStyle(root);
    const v = name => css.getPropertyValue(name).trim();
    const light = (root.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark")) === "light";
    return {
      theme: light ? "stripe" : "night",
      variables: { colorPrimary: v("--gold"), colorBackground: v("--slate"), colorText: v("--bone"), borderRadius: "10px",
        fontFamily: '"IBM Plex Sans", system-ui, sans-serif' },
    };
  }

  function show() {
    panel.hidden = false;
    behind(true);
    document.documentElement.classList.add("pay-open");
    closeBtn.focus();
  }
  function close() {
    panel.hidden = true;
    behind(false);
    document.documentElement.classList.remove("pay-open");
    if (paid) { location.href = "/me/"; return; }
    if (opener) opener.focus();
  }

  /* The panel can't take the payment: offer the payment link, and only on the visitor's click. */
  function offerLink() {
    say("The payment form didn't load here.");
    fallback.href = opener.href;
    fallback.hidden = false;
  }

  function reset() {
    if (form && form.destroy) form.destroy();
    form = null;
    box.replaceChildren();
    fallback.hidden = true;
    done.hidden = true;
  }

  async function start() {
    reset();
    say("Loading the payment form…");
    let r = null, data = null;
    try {
      r = await fetch("/api/checkout", { method: "POST", credentials: "same-origin", signal: AbortSignal.timeout(20000) });
      data = await r.json();
    } catch { /* handled below */ }
    if (r && r.status === 503) { const url = opener.href; close(); location.href = url; return; }   // no key yet: the payment link, as before
    if (r && r.status === 401) { location.href = "/me/?founder=signin"; return; }
    if (r && r.status === 409 && data) {
      if (data.error === "full") say("All founder spots are taken. Thanks for the interest!");
      else { say("You're already a founder."); done.hidden = false; }
      return;
    }
    if (!r || !r.ok || !data || !data.client_secret) { offerLink(); return; }
    try {
      await loadStripe();
      const checkout = window.Stripe(panel.dataset.pk).initCheckoutFormSdk({ clientSecret: data.client_secret, appearance: appearance() });
      form = checkout.createForm();
      form.mount(box);
      const loaded = await checkout.loadActions();
      if (loaded.type !== "success") throw new Error("actions");
      form.on("confirm", ev => confirmPayment(loaded.actions, ev));
      mountedAt = Date.now();
      say("");
    } catch {
      reset();
      offerLink();
    }
  }

  async function confirmPayment(actions, ev) {
    say("");
    let result = null;
    try {
      result = await actions.confirm({ formConfirmEvent: ev, redirect: "if_required" });
    } catch { /* handled below */ }
    if (!result || result.type === "error") {
      say((result && result.error && result.error.message) || "That didn't go through. Check the form and try again.");
      return;
    }
    succeeded();
  }

  /* Paid. The webhook turns the account premium a few seconds later: wait for it. */
  async function succeeded() {
    paid = true;
    box.hidden = true;
    closeBtn.focus();   // the form that had focus is gone
    say("Payment received. Turning on your founder status…");
    try { sessionStorage.removeItem("dotawpa-me"); } catch { /* storage off */ }
    for (let i = 0; i < 10; i++) {
      await new Promise(res => setTimeout(res, 2000));
      try {
        const d = await (await fetch("/api/me", { credentials: "same-origin", signal: AbortSignal.timeout(5000) })).json();
        if (d.user && d.user.plan === "premium") { say("You're a founder ✓ Thank you!"); done.hidden = false; done.focus(); return; }
      } catch { /* try again */ }
    }
    say("Payment received, but founder status hasn't shown up yet. Check your profile in a minute; if it's still missing, message us.");
    done.hidden = false;
  }

  async function open(link) {
    opener = link;
    show();
    if (busy || paid || (form && Date.now() - mountedAt < FRESH_MS)) return;
    busy = true;
    try { await start(); } finally { busy = false; }
  }

  // A link without the Steam ID means signed out: site.js sends that click to sign in first.
  document.addEventListener("click", e => {
    const a = e.target.closest && e.target.closest("a[data-founder-link]");
    if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;
    try { if (!new URL(a.href).searchParams.get("client_reference_id")) return; } catch { return; }
    e.preventDefault();
    open(a);
  });
  closeBtn.addEventListener("click", close);
  done.addEventListener("click", e => { e.preventDefault(); location.href = "/me/"; });
  $("[data-pay-shade]").addEventListener("click", close);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !panel.hidden) close(); });
})();
