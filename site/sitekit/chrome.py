"""Site frame: nav, logo, asset version, structured data, intro and small home page parts."""
from __future__ import annotations

import itertools
import json
import re

import brand
from herobuild import data as hb
import proof_page
from .config import BASE, ITEM_TIER_LIST_PATH, NAME, ROOT, SITE, cfg, e


NAV_MAIN = (("home", "/", "Home"), ("heroes", "/heroes/", "Heroes"), ("items", "/items/", "Items"),
            ("draft", "/draft/", "Counter items"), ("counter", "/counter/", "Counter heroes"),
            ("grade", "/grade/", "Grade a game"), ("tiers", "/tiers/", "Hero win rates"))
NAV_MORE = (("tierlist", ITEM_TIER_LIST_PATH, "Item tier list"), ("compare", "/compare/", "Compare heroes"),
            ("daily", "/daily/", "Daily question"), ("quiz", "/quiz/", "Item quiz"),
            ("method", "/how-dw-works/", "How ΔW works"), ("proof", proof_page.PATH, "Can you trust it?"))
SPONSOR = {"enabled": True, "name": "SecretLeague", "url": "https://secretshopdota.co.uk/", "logo": "/assets/secretleague.png",
           **(cfg.get("sponsor") or {})}  # the sidebar badge; the brand itself no longer leans on SecretLeague
# The sidebar's Site tour button (every page): the home replays the intro and then the tour (site/static/intro.js).
# Called "Site tour", not "Guide": a guide on this site is the in-game Dota 2 build guide download.
TOUR_PATH = "/?guide=1"
# Black tile, yellow delta, a rising line through it: the win chance going up after a buy.
LOGO_SVG = ('<svg class="logo" viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">'
            '<rect width="40" height="40" rx="9" fill="var(--logo-tile)"/>'
            '<path d="M20 7 L34 32 H6 Z" fill="var(--gold)"/>'
            '<path d="M4 30 L15 22 L21 25 L36 10" fill="none" stroke="var(--logo-tile)" stroke-width="3.2" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def wordmark(name: str) -> str:
    """The header wordmark: 'Borty' light, 'Dota' heavy in yellow, no space (brand.split)."""
    head, tail = brand.split(name)
    return (f'<span class="wm" translate="no"><span class="wm-a">{e(head)}</span>'
            + (f'<span class="wm-b">{e(tail)}</span>' if tail else "") + "</span>")


# A tier or item list with a saved filter, sort or "Show all" (Back, Forward, reload), or /items/ with its
# search, filter or sort in the address, stays unseen until the deferred scripts have put it back, so it does not paint
# in full and then jump. They have run, or failed, by DOMContentLoaded;
# Back and reload on /items/ and /tiers/ are held with nothing saved too: the scripts open a fold, which moves the list.
# 3 seconds is the limit for one that hangs (fix.css has .hold; tests/search.test.mjs runs this).
HOLD_BOOT = "var s=history.state;if(s&&(s.q||s.all||s.sort||s.show)||location.pathname=='/items/'&&/[?&](q|show|sort)=/.test(location.search)||['/items/','/tiers/'].includes(location.pathname)&&/^[br]/.test(performance.getEntriesByType('navigation')[0]?.type)){var c=document.documentElement.classList,show=function(){c.remove('hold')};c.add('hold');addEventListener('DOMContentLoaded',show);setTimeout(show,3000)}"
# Runs before paint: a saved choice wins, else the system setting, else dark.
THEME_BOOT = ("document.documentElement.classList.add('js');" + HOLD_BOOT + ";"
              "try{var t=localStorage.getItem('dotawpa-theme');"
              "if(t==='light'||t==='dark')document.documentElement.dataset.theme=t}catch(e){}")


OPEN_WIDE = hb.OPEN_WIDE
# /search/?q=: the filter and the note line are in place before the list is drawn (site.js then counts the matches).
SEARCH_BOOT = ("<script>var q=(new URLSearchParams(location.search).get('q')||'').trim();if(q){var s=document.createElement('style');s.id='search-pre';"
               "s.textContent='[data-search-page] li:not([data-name*=\"'+CSS.escape(q.toLowerCase())+'\"]){display:none}';"
               "document.head.append(s);document.getElementById('search-note').textContent='Matches for \"'+q+'\"'}</script>")


# /assets/ is served "immutable" for a year, so script and style links carry ?v=<hash of site/static>.
# Without it, returning visitors keep running old JS after a deploy (2026-12-02: /me/ showed a stale plan badge).
ASSET_REF = re.compile(r'(?<=")/assets/[\w.-]+\.(?:js|css)(?=")')


def asset_version() -> str:
    global _ASSET_V
    if _ASSET_V is None:
        import hashlib
        h = hashlib.sha256()
        for f in sorted((ROOT / "site" / "static").rglob("*")):
            if f.is_file():
                h.update(f.name.encode() + f.read_bytes())
        _ASSET_V = h.hexdigest()[:10]
    return _ASSET_V


_ASSET_V: str | None = None
# Nav items with a founder perk: shown in yellow with a star.
PREMIUM_NAV = {"draft"}
FREE_DRAFTS = int(cfg["premium"].get("free_draft_uses_per_day", 3))  # Counter items uses a day without paying
WORDMARK = wordmark(NAME)


def sponsor_badge() -> str:
    """The sidebar sponsor badge, from site_config.json "sponsor" (enabled=false: none)."""
    if not SPONSOR.get("enabled"):
        return ""
    return (f'<a class="sponsor" href="{e(SPONSOR["url"])}" rel="noopener sponsored"><img src="{e(SPONSOR["logo"])}" alt="" '
            f'width="40" height="40" loading="lazy"><span>Sponsored by <b translate="no">{e(SPONSOR["name"])}</b></span></a>')


def website_ld() -> str:
    """The home page's WebSite JSON-LD: the name search engines show for the site. alternateName keeps the spaced
    form and the old name, so searches for SecretStats still find us after the rename."""
    alt = [n for n in (brand.BRAND_SPACED, cfg.get("former_name")) if n and n != NAME]
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": NAME, "url": f"{BASE}/", **({"alternateName": alt} if alt else {})}
    data = json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c")  # outside the f-string: Python < 3.12
    return f'<script type="application/ld+json">{data}</script>'


def web_manifest() -> str:
    """/site.webmanifest: the name, icons and shortcut a phone uses when the site is added to the home screen."""
    def icon(file: str, size: int, **more: str) -> dict:
        return {"src": f"/assets/{file}", "sizes": f"{size}x{size}", "type": "image/png", **more}
    return json.dumps({"name": f"{brand.BRAND_SPACED}: {cfg['tagline']}", "short_name": brand.SHORT_NAME,
                       "description": cfg["tagline"], "start_url": "/", "scope": "/", "display": "standalone",
                       "background_color": "#121417", "theme_color": "#121417",
                       "icons": [{"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml"},
                                 icon("icon-192.png", 192), icon("icon-512.png", 512),
                                 icon("icon-maskable-512.png", 512, purpose="maskable")],
                       "shortcuts": [{"name": "Counter items", "url": "/draft/", "icons": [icon("icon-192.png", 192)]}]},
                      ensure_ascii=False)


def crumbs_ld(*trail: tuple[str, str]) -> str:
    """BreadcrumbList structured data from (name, path) pairs."""
    items = [{"@type": "ListItem", "position": i, "name": n, "item": f"{BASE}{p}"} for i, (n, p) in enumerate(trail, 1)]
    data = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items})
    return f'<script type="application/ld+json">{data}</script>'


def fit(first: str, *more: str) -> str:
    """A meta description: add each further sentence only while the whole stays within 160 characters."""
    for part in more:
        if part and len(first) + len(part) < 160:
            first += " " + part
    return first


def path_words(names: list[str]) -> str:
    """A build path in words; an item bought several times in a row (Alchemist's gift Scepters) is named once."""
    runs = [(n, len(list(g))) for n, g in itertools.groupby(names)]
    return ", ".join(n if c == 1 else f"{n} ×{c}" for n, c in runs)


# The new hero: a home band and a search entry. Until the stats give it a normal hero page it has a holding page here,
# whose games count comes from web/public/stats/new_hero.json ({"hero_id": 150, "games": n}).
NEW_HERO = {"id": "150", "name": "Bex & Bogg", "slug": "bex-and-bogg", "released": "9 December 2026",
            "img": "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/bex.png"}
NEW_HERO_PATH = f"/heroes/{NEW_HERO['slug']}/"


def new_hero_img(cls: str, attrs: str = "") -> str:
    return f'<img class="{cls}" src="{NEW_HERO["img"]}" alt="" width="256" height="144"{attrs}>'


def new_hero_band(full: dict | None = None, games: int = 0) -> str:
    """Links the holding page, or the hero's full page once the build has one (full: its row, games: its count)."""
    name, path = (full["name"], f"/heroes/{full['slug']}/") if full else (NEW_HERO["name"], NEW_HERO_PATH)
    say = "We&#8217;re collecting games now. See what&#8217;s coming"
    if full:
        say = f"Builds from {games:,} games. See what to buy" if games else "See what to buy"
    return (f'<section class="nh-band"><div class="wrap"><a href="{path}">{new_hero_img("nh-thumb", ' loading="lazy"')}'
            f'<span><b>New hero: {e(name)}</b><span>{say} &#8594;</span></span></a></div></section>')


def home_search(prefix: str = "home", label: str = "Find a hero or item", button: str = "btn primary") -> str:
    """Heroes and items, the same index as the header box. Without JS it submits to /search/.
    Also on /search/ and the 404 page (prefix keeps the ids unique next to the header box). The home passes an outline
    button: yellow there is for the hero build."""
    return f"""<form class="search home-search" role="search" aria-label="{label}" action="/search/" method="get" data-site-search>
<label for="{prefix}-q">{label}</label>
<div class="hs-row"><input id="{prefix}-q" name="q" type="search" placeholder="Try Bogg or Rapier" autocomplete="off">
<button class="{button}" type="submit">Search</button></div>
<ul id="{prefix}-qres" aria-label="Search results"></ul>
</form>"""


HOME_PICKS = 12  # hero tiles on the home picker, most played first (phones show the first 6)


def home_paths() -> str:
    paths = (("/heroes/", "Heroes", "What to buy on your hero, by role and timing"),
             ("/draft/", "Counter items", f"<span data-free-limit>{FREE_DRAFTS} free a day. </span>Your hero against their five: the items for that game"),
             ("/items/", "Items", "Every item ranked by the win chance it adds"),
             ("/grade/", "Grade a game", "Type in the items from a game you played"))
    links = "".join(
        f'<li><a href="{href}"><b>{title}</b><span>{text}</span></a></li>'
        for href, title, text in paths)
    return f'<nav class="paths start" aria-label="Start here"><ul>{links}</ul></nav>'


# ---- First-visit intro and site tour (D2, 2026-12-15; docs/design/intro-concepts.md, concept A "HUD drop") ----
# The intro is a see-through layer over the finished home page: it plays once, at most 2.5 s, Skip from the first
# frame, any click/key/scroll ends it. The boot (site/static/intro-boot.js) is inlined in <head> so it starts with the
# first paint; intro.css and intro.js are linked on the home only. Words come from site_config.json.
BRAND_SPACED = brand.BRAND_SPACED
INTRO_CFG = {"enabled": True, "signature": "", **(cfg.get("intro") or {})}
INTRO_BOOT_FILE = SITE / "static" / "intro-boot.js"


def intro_boot() -> str:
    """intro-boot.js for a <script> in <head>: comments and indents dropped (it is a few hundred bytes)."""
    src = re.sub(r"/\*.*?\*/", "", INTRO_BOOT_FILE.read_text(encoding="utf-8"), flags=re.S)
    return "".join(line.strip() for line in src.splitlines())


def brand_lockup(name: str) -> str:
    """'Borty Dota' in the wordmark's two weights: the last word heavy and yellow, the rest light."""
    head, _sp, tail = name.rpartition(" ")
    return (f'<span class="wm-a">{e(head)}</span> ' if head else "") + f'<span class="wm-b">{e(tail)}</span>'


def intro_head() -> str:
    """The home's <head> additions: intro.css, the inline boot (only when the intro is on) and intro.js."""
    boot = f"<script>{intro_boot()}</script>" if INTRO_CFG["enabled"] else ""
    return f'<link rel="stylesheet" href="/assets/intro.css">{boot}<script src="/assets/intro.js" defer></script>'
