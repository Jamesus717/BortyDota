"""Founder, premium and privacy blocks, item tier rule and CSS minifying."""
from __future__ import annotations

import os
import re

import go_premium
from herobuild import data as hb
from .config import NAME, ROOT, SITE, cfg, e
from .markup import FOUNDER_BADGE


def premium() -> str:
    p = cfg["premium"]
    if not p["enabled"]:
        return ""
    if founders_cfg()["enabled"]:
        head, cta = f"{FOUNDER_BADGE} Get more", f'<a class="btn" href="{FOUNDERS_PATH}">{e(founder_label())}</a>'
    else:
        head, cta = "Premium is coming", '<a class="btn" href="/premium/">See what\'s in it</a>'
    return f"""<section><div class="wrap"><div class="premium">
<div><h2>{head}</h2><p>{e(p['pitch'])} {e(price_line())}. <a href="/premium/">Free vs Founder</a></p></div>
{cta}
</div></div></section>"""


def cancel_how() -> str:
    """What the /me/ button really does: functions/api/subscription.ts sets cancel_at_period_end."""
    return (f'To cancel, press Cancel membership on <a href="{ME_PATH}">your profile</a>: no more payments are taken, '
            "and you keep founder features until the end of the month you've paid for.")


FOUNDERS_PATH = "/founders/"


def founders_cfg() -> dict:
    f = cfg.get("founders") or {}
    return {"enabled": bool(f.get("enabled")), "price": f.get("price", "£2/mo"), "limit": int(f.get("limit", 50)),
            "url": (f.get("payment_url") or "").strip(), "manage": (f.get("manage_url") or "").strip(),
            "pk": publishable_key(f)}


def publishable_key(f: dict) -> str:
    """Stripe's publishable key (pk_...) for the on-site payment form; empty = the payment link only.
    DOTAWPA_STRIPE_PK overrides it (test mode locally). Anything else is refused: it would be printed on the page."""
    key = (os.environ.get("DOTAWPA_STRIPE_PK") or f.get("publishable_key") or "").strip()
    if key and not key.startswith("pk_"):
        raise ValueError("founders.publishable_key must be a Stripe publishable key (pk_...), never a secret key")
    return key


PAY_SCRIPT = '<script src="/assets/founders.js" defer></script>'


def pay_panel() -> str:
    """The checkout panel static/founders.js opens from a founder button. Nothing without a publishable key."""
    f = founders_cfg()
    if not (f["enabled"] and f["url"] and f["pk"]):
        return ""
    return f"""<div class="pay" data-pay data-pk="{e(f['pk'])}" hidden>
<div class="pay-shade" data-pay-shade></div>
<div class="pay-sheet" role="dialog" aria-modal="true" aria-labelledby="pay-title">
<div class="pay-head"><div><h2 id="pay-title">{e(NAME)} Founder</h2><p>{e(f['price'])}, monthly. Cancel any time on your profile.</p></div>
<button class="btn line" type="button" data-pay-close>Close</button></div>
<p class="pay-status" role="status" data-pay-status></p>
<div data-pay-form></div>
<p><a class="btn line" data-pay-fallback href="{e(f['url'])}" rel="noopener" hidden>Pay on Stripe's page instead</a></p>
<p><a class="btn primary" data-pay-done href="{ME_PATH}" hidden>See your profile</a></p>
<p class="faint">Card details go straight to Stripe. We never see them.</p>
</div>
</div>"""


def founder_label() -> str:
    f = founders_cfg()
    return f"Founder: {f['price']}, first {f['limit']}"


def founder_cta(where: str) -> str:
    """The pay button. With no payment_url yet it's a disabled 'opens soon' button, never a dead link.
    data-founder-link lets site.js / me.js add the signed-in Steam ID (client_reference_id) so payments match accounts.
    Until then href is the sign-in step, so a middle click or a page without JS never pays without an account."""
    f = founders_cfg()
    if f["url"]:
        return (f'<a class="btn primary" href="{ME_PATH}?founder=signin" data-founder-url="{e(f["url"])}" rel="noopener" data-founder-link data-where="{where}">'
                f'Become a founder: {e(f["price"])}</a>')
    return '<button class="btn primary" type="button" disabled>Payment opens in a few days</button>'


def _founders_foot() -> str:
    return f' · <a href="{FOUNDERS_PATH}">Founders</a>' if founders_cfg()["enabled"] else ""


ME_PATH = "/me/"
GRADE_PATH = "/grade/"
STEAM_SVG = ('<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M12 2a10 10 0 0 0-9.96 '
             '9.04l5.35 2.21a2.8 2.8 0 0 1 1.6-.5l2.39-3.46v-.05a3.78 3.78 0 1 1 3.78 3.78h-.09l-3.4 2.43a2.83 2.83 0 0 1-5.62.48L2.3 '
             '14.4A10 10 0 1 0 12 2Zm-4.23 15.18-1.23-.5a2.12 2.12 0 1 0 1.16-2.9l1.27.52a1.56 1.56 0 1 1-1.2 2.88Zm9.5-7.4a2.52 2.52 0 '
             '1 0-2.52 2.52 2.52 2.52 0 0 0 2.52-2.52Zm-4.4 0a1.89 1.89 0 1 1 1.88 1.89 1.89 1.89 0 0 1-1.88-1.89Z"/></svg>')


def founder_box() -> str:
    if not founders_cfg()["enabled"]:
        return ""
    live = go_premium.live_features(SITE / "static")
    gets = "".join(f"<li>{e(name)} {go_premium.state(fid in live)}</li>" for fid, name, *_ in go_premium.FEATURES)
    return (f'<div class="premium gap"><div><h2>{e(founder_label())}</h2><ul>{gets}</ul><p>Also unlimited counter builds, no ads, and the price '
            f'locked. {e(price_line())}. <a href="{FOUNDERS_PATH}">What founders get</a></p></div>{founder_cta("me")}</div>')


def _manage_link() -> str:
    """Founders' 'Manage or cancel' link on /me/ (Stripe customer portal). me.js unhides it for premium users."""
    m = founders_cfg()["manage"]
    return f' <a class="faint" data-me-manage href="{e(m)}" rel="noopener" hidden>Manage or cancel your plan</a>' if m else ""


def ended_note() -> str:
    """The line for a lapsed founder on /me/, above the report. me.js unhides it."""
    if not founders_cfg()["enabled"]:
        return ""
    return f"""<p class="explain" data-me-ended hidden>Your founder membership ended. Your free account still works. Your kept games from this patch are still saved: they come back if you rejoin, and are deleted after 30 days without a visit. Just rejoined? It can take a few minutes to show here. <a href="{FOUNDERS_PATH}">See founder membership</a></p>"""


def membership_block() -> str:
    """Founders' next payment date, cancel and undo on /me/. me.js fills it from /api/subscription and leaves it
    hidden when there's nothing to show (no Stripe key yet: the portal link above still cancels)."""
    if not founders_cfg()["enabled"]:
        return ""
    return """<div class="me-sub" data-me-sub hidden>
<p data-me-sub-text role="status"></p>
<button class="btn line" type="button" data-me-cancel hidden>Cancel membership</button>
<button class="btn primary" type="button" data-me-resume hidden>Keep my membership</button>
<div class="me-confirm" data-me-confirm role="group" aria-labelledby="me-confirm-title" hidden>
<h3 id="me-confirm-title">Cancel your membership?</h3>
<p data-me-confirm-text></p>
<div><button class="btn primary" type="button" data-me-confirm-no>Keep it</button>
<button class="btn line" type="button" data-me-confirm-yes>Yes, cancel</button></div>
</div>
</div>"""


def price_line() -> str:
    """The one price wording used everywhere: 'Founders £2/mo now (first 50), Premium later £3–5'."""
    later = f"Premium later {cfg['premium']['price']}"
    f = founders_cfg()
    return f"Founders {f['price']} now (first {f['limit']}), {later}" if f["enabled"] else later


PATCH_WINDOW = ROOT / "config" / "patch_window.json"
ITEM_ROLES = ROOT / "config" / "item_roles.json"


GUIDES: dict[str, set[str]] = {}  # hero id -> positions with a /data/builds/ file (build_guides): the hero page button


def payments_privacy() -> str:
    f = founders_cfg()
    if not f["enabled"]:
        return ""
    onsite = (" The payment form on our pages is Stripe's: when you open it we load Stripe's script, and Stripe may set "
              "cookies to take the payment and prevent fraud." if f["pk"] else "")
    return f"""<h2>Founder payments</h2>
<p>Payments are handled by Stripe and Link, who are the seller and send your receipts. Your card details go straight to them; we never
see or store them. We pass Stripe your Steam ID so the payment is linked to your account, and keep the payment customer reference
so your plan can be matched, shown and cancelled.{onsite}</p>
"""
TIER_MAKER_PATH = "/tier-list/make/"
ITEM_TIER_S = 2.0   # S: clearly helps and adds 2+ points of win chance
ITEM_TIER_A = 1.2   # A: clearly helps and adds 1.2+
ITEM_TIERS = (
    ("S", "Clearly helps, adds 2%+ win chance"),
    ("A", f"Clearly helps, adds {ITEM_TIER_A:g}% to 2%"),
    ("B", f"Clearly helps, under {ITEM_TIER_A:g}%"),
    ("C", "Not sure yet: could help or hurt"),
    ("D", "Clearly hurts"),
)


def item_tier(r: dict) -> str:
    """S/A/B/C/D from the 7.42a 5-minute ΔW and its likely range; "?" under the sample floor."""
    v = hb.verdict(dict(r, n=r.get("buys") or r.get("n") or 0))
    if v == "thin" or r.get("dw5") is None:
        return "?"
    if v == "hurts":
        return "D"
    if v == "unsure":
        return "C"
    return "S" if r["dw5"] >= ITEM_TIER_S else "A" if r["dw5"] >= ITEM_TIER_A else "B"


# site/static files copied into /assets/. A script a page asks for must be listed, or it 404s.
STATIC_ASSETS = ["site.css", "site.js", "compare.js", "counter.js", "draft.js", "daily.js", "daily.css", "question.js", "quiz.js", "usual.js", "report.js", "reportcard.js", "weekshare.js", "behind.js", "reportcard.css", "heropool.js", "heropool.css", "newhero.js", "goals.js", "goals.css", "progress.js", "progress.css",
                 "me.js", "founders.js", "tiermaker.js", "itemtip.js", "intro.js", "intro.css",
                 "item-tips.json", "secretleague.png", "bortydota-wordmark.svg", "bortydota-wordmark-light.svg", "fix.css", "jarvis.css", "sort.js", "sort.css", "guide.js", "guide.css", "gopremium.css", "grade.js", "grade.css", "herogrid.js",
                 "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"]



# A comment or a quoted string. Strings are matched so a "/*" inside one is left alone.
CSS_COMMENT = re.compile(r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|/\*.*?\*/""", re.S)


def minify_css(css: str) -> str:
    """Comments, indents and blank lines out; nothing inside a line is touched."""
    css = CSS_COMMENT.sub(lambda m: m.group(1) or " ", css)
    return "".join(f"{line.strip()}\n" for line in css.splitlines() if line.strip())
