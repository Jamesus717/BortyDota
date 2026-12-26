/* /me/: sign-in state, profile and friends, from the Pages Functions /api/me and /api/friends. */
"use strict";
(() => {
  const $ = s => document.querySelector(s);
  const show = state => document.querySelectorAll("[data-me-state]").forEach(el => { el.hidden = el.dataset.meState !== state; });
  const safeImg = url => (typeof url === "string" && url.startsWith("https://") ? url : "");
  const err = $("[data-me-error]");
  function note(text) { err.textContent = text; err.hidden = false; }
  const limit = () => AbortSignal.timeout(10000);   // no call may leave the page waiting for good
  const focusOn = el => { el.tabIndex = -1; el.focus(); };

  /* "Try again" runs one check again without a reload. It stays put (and keeps focus) until that check works. */
  function retryButton(run) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn primary me-retry";
    b.textContent = "Try again";
    let busy = false;
    b.addEventListener("click", async () => {
      if (busy) return;   // a second press must not start a second check
      busy = true;
      b.setAttribute("aria-disabled", "true");
      await run();
      busy = false;
      b.removeAttribute("aria-disabled");
    });
    return b;
  }

  if (new URLSearchParams(location.search).get("error") === "steam") {
    note("Steam sign-in didn't go through. Try again.");
    history.replaceState(null, "", location.pathname);
  }
  // ?founder=signin: a founder link was clicked while signed out. ?founder=1: back from Stripe after paying.
  const founderParam = new URLSearchParams(location.search).get("founder");
  let founderRetries = founderParam === "1" ? 5 : 0;

  function friendRow(f) {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = `https://steamcommunity.com/profiles/${encodeURIComponent(f.steam_id)}`;
    a.rel = "noopener";
    const img = document.createElement("img");
    img.src = safeImg(f.avatar_url) || "data:,"; img.alt = ""; img.width = 40; img.height = 40; img.loading = "lazy";
    const name = document.createElement("span");
    name.textContent = f.display_name || "Steam player";
    a.append(img, name);
    li.append(a);
    return li;
  }

  let friendsAgain = null;
  async function loadFriends() {
    const list = $("[data-me-friends]"), empty = $("[data-me-friends-empty]");
    list.replaceChildren();
    empty.textContent = "Loading your Steam friends…";   // Steam can take a second
    empty.hidden = false;
    let data = null, status = null;
    try {
      const r = await fetch("/api/friends", { credentials: "same-origin", signal: limit() });
      data = await r.json();
      if (!r.ok) { status = data && data.status; data = null; }
    } catch { /* data stays null */ }
    if (!data) {
      empty.textContent = "Couldn't load your Steam friends right now. Try again in a minute." +
        (status ? ` (Steam error ${status})` : "");
      empty.hidden = false;
      if (!friendsAgain) empty.after(friendsAgain = retryButton(loadFriends));
      return;
    }
    if (friendsAgain) {
      if (document.activeElement === friendsAgain) focusOn($("[data-me-friends-title]"));
      friendsAgain.remove();
      friendsAgain = null;
    }
    const friends = data.friends || [];
    if (friends.length) { empty.hidden = true; list.append(...friends.map(friendRow)); return; }
    empty.textContent = data.private
      ? "Your Steam friends list is private. Make your Steam friends list public to see friends who use the site."
      : "None of your Steam friends have signed in yet. If they have, make your Steam friends list public so we can see them.";
    empty.hidden = false;
  }

  /* Founder membership: next payment, cancel and undo (/api/subscription). If that has nothing to show
     (no Stripe key, a hand-made founder, Stripe down) the portal link stays "Manage or cancel your plan". */
  const day = secs => (secs ? new Date(secs * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "");
  const subBox = $("[data-me-sub]");
  let membership = null;

  function drawMembership(m) {
    membership = m;
    $("[data-me-confirm]").hidden = true;
    $("[data-me-sub-text]").textContent = m.cancelling
      ? `Cancelled: no more payments. Active until ${day(m.until) || "the end of the paid month"}.`
      : `Membership active.${m.renews ? ` Next payment on ${day(m.renews)}.` : ""}`;
    $("[data-me-cancel]").hidden = m.cancelling;
    $("[data-me-resume]").hidden = !m.cancelling;
    subBox.hidden = false;
    const portal = $("[data-me-manage]");
    if (portal) portal.textContent = "Update card (Stripe)";
  }

  let subAgain = null;
  function dropSubAgain(focusTarget) {
    if (!subAgain) return;
    if (document.activeElement === subAgain) focusOn(focusTarget);
    subAgain.remove();
    subAgain = null;
  }

  async function loadMembership(member) {
    if (!subBox) return;
    const first = subBox.hidden;   // the reload after a failed change keeps what's on screen
    if (first && member) {   // hold room only for a paid membership: a hand-made founder has nothing to show
      subBox.hidden = false;
      $("[data-me-sub-text]").textContent = "Loading your membership…";
    }
    try {
      const r = await fetch("/api/subscription", { credentials: "same-origin", signal: limit() });
      const m = await r.json();
      if (!r.ok) throw new Error();
      if (m.member) drawMembership(m);
      else if (first || subAgain) subBox.hidden = true;
      dropSubAgain($(m.member ? "[data-me-sub-text]" : "[data-me-name]"));
    } catch {
      // Say so: without this a founder sees no way to cancel. Buttons stay hidden; the portal link stays.
      $("[data-me-sub-text]").textContent = "Couldn't load your membership just now. Try again to see it or cancel.";
      $("[data-me-cancel]").hidden = $("[data-me-resume]").hidden = true;
      subBox.hidden = false;
      if (!subAgain) subBox.append(subAgain = retryButton(() => loadMembership()));
    }
  }

  async function changeMembership(action) {
    const buttons = [...subBox.querySelectorAll("button")];
    buttons.forEach(b => { b.disabled = true; });
    try {
      const r = await fetch("/api/subscription", { method: "POST", credentials: "same-origin",
        headers: { "content-type": "application/json" }, body: JSON.stringify({ action }), signal: AbortSignal.timeout(30000) });
      const m = await r.json();
      if (!r.ok || !m.member) throw new Error();
      err.hidden = true;
      buttons.forEach(b => { b.disabled = false; });
      drawMembership(m);
      $(m.cancelling ? "[data-me-resume]" : "[data-me-cancel]").focus();
    } catch {
      buttons.forEach(b => { b.disabled = false; });
      $("[data-me-confirm]").hidden = true;
      $("[data-me-cancel]").hidden = !membership || membership.cancelling;
      note("That didn't go through. Check what your membership says below, then try again in a minute.");
      await loadMembership();   // show what Stripe really has now
      const back = $(membership && membership.cancelling ? "[data-me-resume]" : "[data-me-cancel]");
      if (back.hidden) { err.tabIndex = -1; err.focus(); } else back.focus();   // the reload failed too: no button left
    }
  }

  if (subBox) {
    const confirmBox = $("[data-me-confirm]"), cancel = $("[data-me-cancel]");
    cancel.addEventListener("click", () => {
      $("[data-me-confirm-text]").textContent = `You keep founder features until ${day(membership && membership.renews) || "the end of the paid month"}, then your account goes back to free. If you cancel, you may not get a founder spot again later.`;
      confirmBox.hidden = false;
      cancel.hidden = true;
      $("[data-me-confirm-no]").focus();
    });
    $("[data-me-confirm-no]").addEventListener("click", () => { confirmBox.hidden = true; cancel.hidden = false; cancel.focus(); });
    $("[data-me-confirm-yes]").addEventListener("click", () => changeMembership("cancel"));
    $("[data-me-resume]").addEventListener("click", () => changeMembership("resume"));
  }

  /* Back from a payment method that left the page: did the payment go through? */
  async function paymentFailed() {
    const id = new URLSearchParams(location.search).get("session_id");
    if (!id) return false;
    try {
      const r = await fetch(`/api/checkout?session_id=${encodeURIComponent(id)}`, { credentials: "same-origin", signal: limit() });
      return r.ok && (await r.json()).status !== "complete";
    } catch { return false; }
  }

  let meAgain = null;
  /* Only a signed-in visitor needs the report scripts, so they load then, in the order build_site.py lists them. */
  let late;
  const reportScripts = () => late ||= Promise.all([...document.querySelectorAll("script[data-me-late]")].map(tag => new Promise(done => {
    const s = document.createElement("script");
    s.src = tag.getAttribute("src");
    s.async = false;
    s.onload = s.onerror = done;
    document.head.append(s);
  })));

  async function load() {
    const intro = $("[data-me-intro]");
    let data;
    try {
      const r = await fetch("/api/me", { credentials: "same-origin", signal: limit() });
      data = await r.json();
      if (!r.ok) throw new Error(data && data.error);
    } catch {
      show("out");
      if (intro) intro.hidden = true;   // it holds its room unseen until we know: don't leave that as a gap
      note("Sign-in isn't working right now. Try again later.");
      $(".me-signin").hidden = true;   // signing in would fail too: retrying is the one thing to do
      if (!meAgain) err.after(meAgain = retryButton(() => { note("Checking if you're signed in…"); return load(); }));
      return;
    }
    let refocus = false;   // the retry button is about to go: don't drop keyboard focus with it
    if (meAgain) {
      refocus = document.activeElement === meAgain;
      meAgain.remove();
      meAgain = null;
      err.hidden = true;
      $(".me-signin").hidden = false;
    }
    try { sessionStorage.removeItem("dotawpa-me"); } catch { /* storage off */ }
    if (!data.signedIn) {
      show("out");
      if (intro) { intro.hidden = false; intro.removeAttribute("style"); }   // unseen until we know they are signed out
      if (founderParam) note("Sign in with Steam first, so your payment is linked to your account. The payment form opens straight after.");
      // A middle click or "open in new tab" never ran site.js's click handler: remember it here.
      if (founderParam === "signin") try { sessionStorage.setItem("dotawpa-founder-intent", String(Date.now())); } catch { /* storage off */ }
      if (refocus) $(".me-steam").focus();
      return;
    }
    // Someone who has just paid must not read "ended" while the payment is still being confirmed, in this visit or a
    // refresh of it, so the tab remembers that they came back from paying.
    const stillPaying = () => { try { return !!sessionStorage.getItem("dotawpa-paying"); } catch { return false; } };
    if (founderParam === "1") try { sessionStorage.setItem("dotawpa-paying", "1"); } catch { /* storage off */ }
    // A new tab has no such memory, so the browser also keeps who came back from paying and when, good for an hour.
    if (founderParam === "1") try { localStorage.setItem("dotawpa-paid", JSON.stringify({ t: Date.now(), id: data.user.steam_id })); } catch { /* storage off */ }
    const paidLately = () => {
      try {
        const paid = JSON.parse(localStorage.getItem("dotawpa-paid")), age = Date.now() - paid.t;
        return paid.id === data.user.steam_id && age >= 0 && age < 60 * 60 * 1000;
      } catch { return false; }   // storage off, nothing stored, or not what we wrote
    };
    const waiting = "Payment received, but founder status hasn't shown up yet. Refresh in a minute; if it's still missing, message us.";
    let failed = false;
    if (founderParam === "1" && data.user.plan !== "premium" && await paymentFailed()) {
      failed = true;
      try { sessionStorage.removeItem("dotawpa-paying"); } catch { /* storage off */ }
      try { localStorage.removeItem("dotawpa-paid"); } catch { /* storage off */ }
      founderRetries = 0;
      note("That payment didn't go through. You can try again below.");
      history.replaceState(null, "", location.pathname);
    } else if (founderParam === "1" && data.user.plan !== "premium" && founderRetries > 0) {
      // Stripe's webhook can land a few seconds after the redirect: check again before giving up.
      founderRetries--;
      note("Payment received. Turning on your founder status…");
      if (refocus) focusOn(err);
      setTimeout(load, 3000);
      return;
    }
    if (founderParam === "1" && !failed) {
      note(data.user.plan === "premium" ? "You're a founder. Thank you!" : waiting);
      history.replaceState(null, "", location.pathname);
    } else if (!failed && data.user.plan !== "premium" && paidLately()) note(waiting);
    const u = data.user;
    try { sessionStorage.setItem("dotawpa-me", JSON.stringify({ t: Date.now(), user: u })); } catch { /* storage off */ }
    $("[data-me-name]").textContent = u.display_name || "Steam player";
    if (data.steam_error !== undefined) {
      note("Signed in, but Steam didn't send your name and avatar" + (data.steam_error ? ` (Steam error ${data.steam_error})` : "") + ". We'll try again next visit.");
    }
    const isPremium = u.plan === "premium";
    if (isPremium) try { sessionStorage.removeItem("dotawpa-paying"); } catch { /* storage off */ }
    if (isPremium) try { localStorage.removeItem("dotawpa-paid"); } catch { /* storage off */ }
    const ended = $("[data-me-ended]"); if (ended) ended.hidden = !data.ended || isPremium || founderParam === "1" && !failed || stillPaying() || paidLately();
    const planEl = $("[data-me-plan]");
    planEl.textContent = isPremium ? "Founder ✓" : "Free plan";
    planEl.classList.toggle("is-founder", isPremium);
    if (isPremium) {
      const m = $("[data-me-manage]"); if (m) m.hidden = false;   // only rendered when founders.manage_url is set
      loadMembership(data.member);
    }
    // Tag the payment link with the Steam ID so a founder payment can be matched to this account.
    document.querySelectorAll("a[data-founder-link]").forEach(a => {
      try { const url = new URL(a.dataset.founderUrl); url.searchParams.set("client_reference_id", u.steam_id); a.href = url.toString(); } catch { /* leave it */ }
    });
    $("[data-me-steam]").href = `https://steamcommunity.com/profiles/${encodeURIComponent(u.steam_id)}`;
    const av = $("[data-me-avatar]");
    const src = safeImg(u.avatar_url);
    if (src) av.src = src; else av.hidden = true;
    await reportScripts();   // before the profile shows, so the report draws with it and nothing jumps
    show("in");
    if (refocus) focusOn($("[data-me-name]"));
    if (intro) intro.hidden = true;   // "Sign in with Steam to see…" is for signed-out visitors
    if (window.dotawpaReport) window.dotawpaReport(u);   // report.js: the "your games" report
    loadFriends();
    resumeFounderClick(isPremium, u.steam_id);
  }

  /* They pressed the founder button while signed out: carry on to the payment form now they're in. */
  function resumeFounderClick(isPremium, steamId) {
    let at = 0;
    try { at = Number(sessionStorage.getItem("dotawpa-founder-intent")); sessionStorage.removeItem("dotawpa-founder-intent"); } catch { /* storage off */ }
    // Already signed in on ?founder=signin (the link was opened before it was tagged): carry on too, once.
    const asked = founderParam === "signin";
    if (asked) history.replaceState(null, "", location.pathname);
    if (isPremium || founderParam === "1" || (!asked && (!at || Date.now() - at > 15 * 60 * 1000))) return;
    const click = () => {
      const a = document.querySelector("a[data-founder-link]");
      if (!a) return;
      // Tag the link here: site.js bounces an untagged link back to /me/?founder=signin, and its own tagging waits on /api/me.
      if (steamId) { try { const url = new URL(a.dataset.founderUrl); url.searchParams.set("client_reference_id", steamId); a.href = url.toString(); } catch { /* leave it */ } }
      a.click();
    };
    // founders.js is a later deferred script: it must be listening before the click.
    if (document.readyState === "complete") click(); else window.addEventListener("load", click, { once: true });
  }
  load();
})();
