"""The /go-premium/ page: the founder features (FEATURES) with example previews (static HTML, no data, no images).

build_site.build_go_premium() wraps this in the site layout and adds the existing founder button and payment panel.
Every number in a preview is made up and labelled "Example". A feature whose script isn't in site/static yet
(its PR isn't merged) shows "Coming soon" instead of a link, so the page never promises something that isn't there.
"""
from __future__ import annotations

from html import escape as e
from pathlib import Path

import brand

PATH = "/go-premium/"
CSS = '<link rel="stylesheet" href="/assets/gopremium.css">'

# Feature id -> the static file its PR adds. Present = live on this build.
FEATURE_FILES = {"card": "reportcard.js", "pool": "heropool.js", "build": "guide.js", "goals": "goals.js",
                 "progress": "progress.js"}


def live_features(static_dir: Path) -> set[str]:
    return {k for k, f in FEATURE_FILES.items() if (static_dir / f).exists()}


# One list for /premium/, /founders/ and this page: id, name, a concrete example, what free gets, what founders get,
# the section on this page. Plan limits in plain words.
FEATURES = [
    ("card", "Match report card", "A grade from A to F for each game and up to 3 takeaways, like “Battle Fury 6 min past its best time”.",
     "Your latest game", "Every game (up to 20) and a season card", "report-card"),
    ("pool", "Hero pool coach", "Which heroes and roles to keep and which builds to fix, like “Lion pos 5: fix the build”.",
     "An example row", "Your own heroes, from up to 200 games", "hero-pool"),
    ("build", "Build to Dota 2", "Any hero's build as an in-game Dota 2 guide, shown in the shop during your match.",
     "The standard build", "The standard build plus the items that gain most against your 5 enemies", "build-to-dota"),
    ("goals", "Timing goals", "An item time to work on, like “Battle Fury by 15 min”, checked against your games.",
     "One suggested goal, checked on your latest game", "Up to 3 goals of your own, week by week", "timing-goals"),
    ("progress", "Week by week progress", "Whether your item grades are getting better or worse from week to week.",
     "Not included", "Grades by week, all heroes or one of your top 3", "week-by-week"),
]


def state(on: bool) -> str:
    """Live or coming soon, as a small label next to a feature's name."""
    return '<span class="st live">Live</span>' if on else '<span class="st soon">Coming soon</span>'


def feature_nav(live: set[str], *, foot: str = "") -> str:
    """The founder features (FEATURES) as one nav, each with Live or Coming soon in words. Desktop: a left rail; under 1180px a
    row of pills. The entries jump to the sections: site.js scrolls there (instant under reduced motion) and marks the
    feature in view with aria-current.
    foot: a closing link under the list (desktop only)."""
    items = "".join(
        f'<li><a href="#{anchor}"><span class="fn-n" aria-hidden="true">{i}</span>'
        f'<span class="fn-t"><b>{e(name)}</b>{state(fid in live)}</span><span class="fn-d">{e(founder)}</span></a></li>'
        for i, (fid, name, _ex, _free, founder, anchor) in enumerate(FEATURES, 1))
    return (f'<nav class="fnav fnav-here" aria-labelledby="fnav-h" data-fnav>'
            f'<p class="fnav-h" id="fnav-h">Founder features</p><ol>{items}</ol>'
            + (f'<p class="fnav-foot">{foot}</p>' if foot else "") + '</nav>')


# One made-up game, shown on /premium/ and /go-premium/. 5 buys compared, and like the real card (reportcard.js)
# only up to 3 of them get a line: timing miss, same-job swap, strongest buy.
CARD_LINES = """<ul class="gp-lines">
<li class="gp-line late"><strong>Battle Fury 6 min past its best time.</strong> You bought it at 21 min. On Juggernaut, all roles, it's linked to the most ΔW around 15 min (+2.1% vs +0.4%). 2,310 buys.</li>
<li class="gp-line swap"><strong>Maelstrom over Mask of Madness.</strong> You bought Mask of Madness at 14 min, linked to −0.3% against these heroes (1,120 buys on Juggernaut). Maelstrom does the same job and was linked to +1.2% against these heroes (1,480 buys).</li>
<li class="gp-line best"><strong>Strongest buy: Black King Bar.</strong> At 28 min, linked to +2.4% against these heroes (3,920 buys on Juggernaut).</li>
</ul>"""


def profile_sample() -> str:
    """/premium/: the top of today's /me/ for a free account (latest game, repeat habit, timing goal) as a made-up
    sample, in the hero page's answer card. Sentences follow reportcard.js, report.js habitBox and goals.js."""
    return """<div class="ans hud pl-sample" role="group" aria-labelledby="pl-sample-cap">
<div><p class="ans-k"><span id="pl-sample-cap" class="gp-ex">Sample with a made-up game and made-up numbers</span></p>
<p class="ans-k"><b>Latest game</b></p>
<div class="gp-card-head"><span class="gp-g up" role="img" aria-label="Item grade B"><b>B</b></span>
<p class="gp-mock-title">Juggernaut, pos 1<br><span class="faint">Won, 34 min</span></p></div>
<p class="gp-sub faint">Grades your item choices against the data, not how you played or who won. Based on 5 item buys compared.</p>
""" + CARD_LINES + """</div>
<div class="ans-side"><div><p class="ans-k"><b>Your repeat habit</b></p>
<p><strong>Battle Fury</strong>: later than usual in 6 of 9 games, about 5 min later on average in those.</p></div>
<div><p class="ans-k"><b>Timing goal</b></p>
<p><strong>Battle Fury on Juggernaut by 15 min</strong></p>
<p>Battle Fury at 21 min. Goal 15 min: 6 min late.</p></div></div>
</div>"""


# The hero strip: one made-up season of 8 games. grade, hero, won.
SEASON = [("A", "Juggernaut", True), ("B", "Lion", True), ("D", "Pudge", False), ("B", "Juggernaut", True),
          ("C", "Invoker", False), ("F", "Lion", False), ("A", "Juggernaut", True), ("B", "Anti-Mage", True)]


def grade_cls(g: str) -> str:
    return {"A": "up", "B": "up", "C": "mid"}.get(g, "down")


def season_strip() -> str:
    tiles = "".join(
        f'<li class="gp-g {grade_cls(g)}"><b>{g}</b><span>{e(hero)}</span><span class="faint">{"Won" if won else "Lost"}</span></li>'
        for g, hero, won in SEASON)
    return f"""<figure class="gp-season" aria-labelledby="gp-season-cap">
<div class="gp-season-head"><span class="gp-g big up"><b>B</b></span>
<div><p class="gp-season-title">Your season so far</p><p class="faint">8 games graded on item choices</p></div></div>
<ol class="gp-strip">{tiles}</ol>
<figcaption id="gp-season-cap" class="gp-ex">Example with made-up games</figcaption>
</figure>"""


def card_preview() -> str:
    return """<figure class="gp-mock" aria-labelledby="gp-card-cap">
<div class="gp-card-head"><span class="gp-g up"><b>B</b></span>
<div><p class="gp-mock-title">Juggernaut, pos 1</p><p class="faint">Won, 34 min, vs Lion, Pudge, Sniper, Axe, Storm Spirit</p></div></div>
<p class="gp-sub faint">Grades your item choices against the data, not how you played or who won. Based on 5 item buys compared.</p>
""" + CARD_LINES + """
<p class="gp-share">Each card has a share image for Discord</p>
<figcaption id="gp-card-cap" class="gp-ex">Example with made-up numbers</figcaption>
</figure>"""


POOL = [("Juggernaut", "pos 1", "keep", "Keep", "Your builds are linked to +1.4% ΔW on average.", "Based on 8 of your games"),
        ("Lion", "pos 5", "fix", "Fix the build", "Blink Dagger 7 min late in 4 of 6 games.", "Based on 6 of your games"),
        ("Pudge", "pos 4", "role", "Try pos 5", "Pudge wins 47% at pos 4 in our data, 51% at pos 5.", "Based on 4 of your games; 12,400 games in our data"),
        ("Invoker", "pos 2", "few", "Too few games", "Play a few more and we'll rank it.", "Based on 2 of your games")]


def pool_preview() -> str:
    rows = "".join(
        f'<li class="gp-pool-row"><div><p class="gp-mock-title">{e(hero)}, {pos}</p><p class="gp-why">{e(why)}</p>'
        f'<p class="faint">{e(n)}</p></div><span class="gp-verdict {cls}">{e(verdict)}</span></li>'
        for hero, pos, cls, verdict, why, n in POOL)
    return f"""<figure class="gp-mock" aria-labelledby="gp-pool-cap">
<p class="gp-mock-title">Your hero pool</p>
<ul class="gp-pool">{rows}</ul>
<figcaption id="gp-pool-cap" class="gp-ex">Example with made-up numbers</figcaption>
</figure>"""


# Same order as the real file (functions/_lib/guide.ts): the whole standard guide, then the founder's block against the enemies.
GUIDE = [("Starting items", ["Tango", "Quelling Blade", "Healing Salve", "Slippers of Agility"], ""),
         ("Early game", ["Power Treads", "Wraith Band", "Magic Wand"], ""),
         ("Core", ["Battle Fury", "Manta Style", "Black King Bar", "Butterfly"], ""),
         ("Situational", ["Abyssal Blade", "Satanic", "Swift Blink"], ""),
         ("Against Lion, Pudge, Sniper, Axe, Storm Spirit", ["Blade Mail", "Monkey King Bar", "Linken's Sphere"], "vs")]


def build_preview() -> str:
    tag = ' <span class="founder-tag"><span class="vm vm-star" aria-hidden="true">★</span> Founder</span>'
    cats = "".join(
        f'<div class="gp-cat {cls}"><p>{e(name)}{tag if cls else ""}</p>'
        f'<ul>{"".join(f"<li>{e(i)}</li>" for i in items)}</ul></div>'
        for name, items, cls in GUIDE)
    return f"""<figure class="gp-mock gp-shop" aria-labelledby="gp-build-cap">
<div class="gp-file"><span class="gp-file-name">juggernaut_1765700000.build</span><span class="faint">Saved to your Dota 2 guides folder</span></div>
<p class="gp-mock-title">{e(brand.NAME)} Juggernaut pos 1</p>
<p class="faint">In the shop's guide panel, in your match</p>
{cats}
<figcaption id="gp-build-cap" class="gp-ex">Example build</figcaption>
</figure>"""


# made-up weeks that follow goals.js: hit = made in more than half the games; the streak counts back from the newest week
GOAL_WEEKS = [("This week", "Hit 3 of 4 games · late in 1", True), ("Week before", "Hit 2 of 3 games · late in 1", True),
              ("1 Dec to 8 Dec", "Hit 1 of 4 games · late in 2 · not bought in 1", False)]


def goals_preview() -> str:
    rows = "".join(
        f'<li class="gp-pool-row"><div><p class="gp-mock-title">{week}</p><p class="gp-why">{counts}</p></div>'
        f'<span class="gp-verdict {"role" if hit else "fix"}">{"Hit" if hit else "Missed"}</span></li>'
        for week, counts, hit in GOAL_WEEKS)
    return f"""<figure class="gp-mock" aria-labelledby="gp-goals-cap">
<p class="gp-mock-title">Battle Fury on Juggernaut by 15 min</p>
<p class="faint">Streak: 2 weeks hit in a row</p>
<ul class="gp-pool">{rows}</ul>
<figcaption id="gp-goals-cap" class="gp-ex">Example with made-up numbers</figcaption>
</figure>"""


# week, games, grade, change ("" = no earlier week to compare with), late items
WEEKS = [("This week", 6, "B", "better", "22%"), ("Week before", 5, "C", "same", "35%"), ("1 Dec to 8 Dec", 4, "C", "", "38%")]
ARROW = {"better": "▲", "same": "=", "worse": "▼"}


def progress_preview() -> str:
    rows = "".join(
        f'<tr><th scope="row">{week}</th><td>{games}</td><td><b>{grade}</b>'
        + (f' <span class="gp-change {change}"><span aria-hidden="true">{ARROW[change]}</span> {change}</span>' if change else "")
        + f'</td><td>{late}</td></tr>'
        for week, games, grade, change, late in WEEKS)
    return f"""<figure class="gp-mock" aria-labelledby="gp-progress-cap">
<p class="gp-mock-title">Your item grades this week were better than in the week before this one.</p>
<table class="gp-weeks"><thead><tr><th scope="col">Week</th><th scope="col">Games</th><th scope="col">Grade</th><th scope="col">Late items</th></tr></thead>
<tbody>{rows}</tbody></table>
<figcaption id="gp-progress-cap" class="gp-ex">Example with made-up numbers</figcaption>
</figure>"""


def status(live: bool, href: str, label: str) -> str:
    """The way in when the feature is live. Not live: nothing here, the "Coming soon" label sits by the heading."""
    return f'<a class="btn line" href="{href}">{e(label)}</a>' if live else ""


def plans(free: str, founder: str) -> str:
    return (f'<dl class="gp-plans"><div><dt>Free</dt><dd>{free}</dd></div>'
            f'<div class="f"><dt>Founders</dt><dd>{founder}</dd></div></dl>')


def features(live: set[str], me_path: str, draft_path: str) -> str:
    """The feature sections, in FEATURES order. tabindex -1: a nav jump moves keyboard focus to the section."""
    card = f"""<section class="gp-feat" id="report-card" tabindex="-1" aria-labelledby="gp-h-card"><div class="gp-row">
<div class="gp-text"><h2 id="gp-h-card">Match report card {state("card" in live)}</h2>
<p>Each of your latest 20 games gets a grade from A to F and up to 3 plain lines: the item you bought past its best time, the swap the data prefers against
those enemies, and your strongest buy. Each line shows how many buys it rests on.</p>
<p>Tap <strong>Share card</strong> for an image of the grade to post in Discord or with friends.</p>
{plans("Your latest game, graded, and its share card.", "Your latest 20 games graded, plus a season card with your average grade.")}
{status("card" in live, me_path, "See your games")}</div>
{card_preview()}</div></section>"""
    pool = f"""<section class="gp-feat" id="hero-pool" tabindex="-1" aria-labelledby="gp-h-pool"><div class="gp-row">
<div class="gp-text"><h2 id="gp-h-pool">Hero pool coach {state("pool" in live)}</h2>
<p>Ranks the heroes and roles you play: which to keep, which builds to fix, and when the same hero does better in another role in our data.</p>
<p>It grows as you play. We keep the games we fetch for you this patch, up to 200, so the advice gets surer over time.</p>
{plans("An example row.", "Your own heroes and roles, ranked from your games this patch.")}
{status("pool" in live, me_path, "See your hero pool")}</div>
{pool_preview()}</div></section>"""
    build = f"""<section class="gp-feat" id="build-to-dota" tabindex="-1" aria-labelledby="gp-h-build"><div class="gp-row">
<div class="gp-text"><h2 id="gp-h-build">Build to Dota 2 {state("build" in live)}</h2>
<p>Download a {e(brand.NAME)} build as a Dota 2 guide file. Put it in your guides folder and it shows in the shop during your match.</p>
<p>Founders can pick 5 enemies: the guide adds the items that gain most against them (enemy effect from all heroes).</p>
{plans("The standard build for any hero and role.", "The standard build plus the items that gain most against your 5 enemies.")}
{status("build" in live, draft_path, "Open Counter build")}</div>
{build_preview()}</div></section>"""
    goals = f"""<section class="gp-feat" id="timing-goals" tabindex="-1" aria-labelledby="gp-h-goals"><div class="gp-row">
<div class="gp-text"><h2 id="gp-h-goals">Timing goals {state("goals" in live)}</h2>
<p>Pick an item time to work on and see each week whether you made it. A week is Hit when you made the time in more than half of your games
on that hero, and a week with under 3 games gets no verdict.</p>
<p>Goals are saved in your browser only, so they don't follow you to another device. They check item timing, not how well you played.</p>
{plans("One suggested goal, checked on your latest game. No weekly record.", "Up to 3 goals of your own, week by week with a streak.")}
{status("goals" in live, me_path, "See your goals")}</div>
{goals_preview()}</div></section>"""
    progress = f"""<section class="gp-feat" id="week-by-week" tabindex="-1" aria-labelledby="gp-h-progress"><div class="gp-row">
<div class="gp-text"><h2 id="gp-h-progress">Week by week progress {state("progress" in live)}</h2>
<p>Shows your games, grade and late items for each week, and whether your item grades got better or worse. Late items are core items
bought 3 or more minutes after the usual time.</p>
<p>A week needs 3 graded games for a grade. It covers games from the current patch that we've kept for you, so some older ones may be missing.
The grade is about your items, not how well you played.</p>
{plans("Not included.", "All heroes, or one of your 3 most played.")}
{status("progress" in live, me_path, "See your weeks")}</div>
{progress_preview()}</div></section>"""
    return card + pool + build + goals + progress


def body(*, live: set[str], cta: str, price_line: str, me_path: str, draft_path: str, founders_path: str,
         free_drafts: int, manage: str) -> str:
    """The whole page body. cta is the existing founder button (build_site.founder_cta)."""
    soon = "" if live >= set(FEATURE_FILES) else " Features marked “Coming soon” aren't live yet."
    return f"""<section class="gp-hero"><div class="wrap gp-row">
<div class="gp-text"><h1 class="page-title">Go premium: your own games, graded</h1>
<p class="lede">Founders are our first premium members. They get a grade for each of their latest 20 games,
a coach for their hero pool, {e(brand.NAME)} builds inside Dota 2, timing goals and their progress week by week.{soon}</p>
<div class="gp-cta">{cta}<p class="faint">{e(price_line)}. Monthly, cancel any time.</p></div></div>
{season_strip()}</div></section>
<div class="wrap gp-body">
{feature_nav(live, foot='<a href="/premium/">Compare free and founder</a>')}
<div class="gp-feats">{features(live, me_path, draft_path)}</div></div>
<section class="gp-also" id="also"><div class="wrap">
<div class="head"><h2>Also for founders</h2></div>
<ul class="gp-also-list">
<li><strong>Unlimited counter builds.</strong> Free accounts get {free_drafts} a day.</li>
<li><strong>No ads</strong>, on any page.</li>
<li><strong>Your price locked</strong> for as long as you stay, even when Premium costs more.</li>
</ul>
<p class="faint gp-how">Grades and advice compare your item buys with what the data links them to in other players' ranked games. ΔW is linked to
winning, not proof it causes it.</p>
<div class="premium gap"><div><h2>Become a founder</h2><p>{e(price_line)}. Sign in with Steam first so your plan is linked to your account.</p></div>{cta}</div>
<p class="faint">Compare <a href="/premium/">free and founder</a> or read <a href="{founders_path}">what founders get</a>.{manage}</p>
</div></section>"""
