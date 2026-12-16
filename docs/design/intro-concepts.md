# First-visit intro and guided tour: concepts

Job D2, 2026-12-15. Borty's asks, combined:

- (3) A short first-visit intro that shows what the site helps with (what to build next, when to buy it, how a match report explains a game), plus an optional guided tour. Skip always visible, never a wait, replay from a Help/Guide control, no audio, respects reduced motion, static fallback, light.
- (5) An Iron Man / Dota intro: the logo drops down and explodes into the home page, each part slides into frame: "Welcome to Borty Dota", "The right item. The right moment.", "Borty Gaming".

How they fit: **the logo drop is the intro**. It plays over a page that is already drawn and already works. It runs once (first visit), lasts at most 2.5 s, and Skip is on screen from the first frame. Any click, key or scroll ends it at once. The tour is offered at the end, never forced.

## Rules every concept follows

- **The page comes first.** The intro is a see-through layer on top of the finished home page. Nothing is hidden behind a splash, no script blocks the first paint, and the headline is never faded out (it is the page's LCP).
- **Skip from frame one.** A real `<button>`, top right, 44 px tall. Any pointer press, key or scroll also ends the intro at once.
- **Once.** `localStorage["dotawpa.intro"]` is set the moment the intro starts, so a reload mid-intro does not replay it. If storage is blocked (some private modes), the intro never plays: no storage means no "once", so no intro.
- **Never on a deep link.** A URL with `#anchor` skips it. So does anything but the home page.
- **Reduced motion** (`prefers-reduced-motion: reduce`): no animation at all. A static welcome card sits at the bottom of the screen (no layout shift) with the same tour offer.
- **JS off:** nothing. The page is the page.
- **No audio, ever.** No video, no images, no fonts beyond the two the site already loads.
- **Budget:** under 15 KB gzipped for CSS + JS + markup. Repeat visits: no extra request (the files are cached for a year and only the home links them).
- **Brand from config.** The words read `brand_spaced` and `slogan` from `site/site_config.json`, so the BortyDota rename (job D3) flips them in one place.

## Concept A: "HUD drop" (logo drop, arc burst, panels slide in)

The brand mark falls onto the page like a hero landing, an arc-reactor / Aegis shockwave rings out, the welcome lines slide in, then the overlay breaks apart and the home page's own panels settle into place.

| Frame | Time | What happens |
|---|---|---|
| 0 | 0 ms | The page is painted and usable. Skip is on screen. A dark see-through scrim fades in (180 ms), darkest at the centre, light at the edges, so the page still shows. |
| 1 | 0–420 ms | The logo tile (yellow delta on black, 112 px; 84 px on phones) drops from above the screen, speeding up like it is falling. |
| 2 | 420–560 ms | Impact: the tile squashes (1.12 × 0.86) and settles. A yellow flash blooms behind it. |
| 3 | 440–1000 ms | Burst: a cyan shock ring (the arc reactor, or an Aegis pop) and a thin yellow ring grow and fade. Six small yellow deltas, shards of the logo, fly out and spin away. |
| 4 | 600–1250 ms | Words slide into frame, one line each: "Welcome to **Borty Dota**" from the left, "The right item. The right moment." from the right, "Borty Gaming" up from below. |
| 5 | 1250–1800 ms | Hold, long enough to read nine words. |
| 6 | 1800–2300 ms | "Explodes into the home page": the logo and words lift and fade, the scrim clears, and the first screen's three blocks (headline, hero picker, build card) slide the last 24 px into place. |
| 7 | 2300–2500 ms | The layer is gone. A small card rises at the bottom right: "New here? Take the 30-second tour / No thanks". |

- **Motion rules:** transform and opacity only (no layout work). One orchestrated moment, then nothing moves on its own. The page blocks move 24 px at most and never fade below 100%, so nothing on the page is ever hidden. Ease-in for the fall, a short overshoot for the landing, ease-out for everything else.
- **Reduced motion:** no drop, no burst, no slide. A static welcome card at the bottom: "Welcome to Borty Dota. The right item. The right moment." with the tour offer.
- **Cost:** CSS + SVG + about 60 lines of JS for the intro. No images, no requests beyond two small cached files on the home only.
- **Strength:** it is Borty's idea, it reads as a brand moment, and it works the same at 1440 and 375.
- **Weakness:** it says the brand, not the product. The tour (offered at frame 7) does the explaining.

## Concept B: "Item ticker" (a build path assembles itself)

The build card on the home page fills itself in like a shop purchase: each core item drops into its slot with its minute stamp, then its ΔW chip ticks up.

| Frame | Time | What happens |
|---|---|---|
| 0 | 0 ms | Page painted. Skip on screen. The build card's rows start empty (outlines only). |
| 1 | 0–400 ms | Start items pop into the first row. |
| 2 | 400–900 ms | Core 1 slides in from the shop side, "~14 min" stamps beside it, the chip counts up to its real ΔW. |
| 3 | 900–1400 ms | Core 2 does the same. |
| 4 | 1400–1900 ms | Late picks fan out. A caption: "What to build next, and when." |
| 5 | 1900–2400 ms | The card's yellow corner brackets snap shut. "Welcome to Borty Dota" fades in over the picker. |

- **Motion rules:** the card already holds the real numbers (the HTML is final), the animation only reveals them. Counting numbers stop at their true value.
- **Reduced motion:** the card as it is, filled in.
- **Cost:** tiny on desktop (the card and its icons are already on the page). On phones the build card is not on the home, so it needs extra item images or an emptier version.
- **Strength:** it shows the product: what to build next and when, with real data.
- **Weakness:** the build card starts empty for a moment, which goes against "never hide the page"; it does nothing for the brand; phones get a weaker version.

## Concept C: "Report reveal" (a game card grades itself)

A sample match report card slides in, a timeline of one game runs left to right, three buys get pins ("Battle Fury 6 min late"), and the grade letter stamps down.

| Frame | Time | What happens |
|---|---|---|
| 0 | 0 ms | Page painted. Skip on screen. A report card slides up over the page. |
| 1 | 0–700 ms | A game timeline draws from minute 0 to 40. |
| 2 | 700–1600 ms | Three pins drop on it: one good buy, one late, one wasted. |
| 3 | 1600–2200 ms | The grade stamps down: "B". |
| 4 | 2200–3000 ms | "Sign in with Steam to grade your games." The card slides away. |

- **Motion rules:** a made-up example must say so on the card ("Example game"), like the season strip on /go-premium/.
- **Reduced motion:** the finished card, still.
- **Cost:** the most markup of the three, and it needs about 3 s to make sense, over the 2.5 s budget.
- **Strength:** it explains the match report better than anything else.
- **Weakness:** too long, too much to read in a first-visit moment, and it shows a made-up game on the home page. It belongs on /go-premium/ as an explainer, not as the intro.

## Recommendation

**Build A, borrow B's idea for the tour.** A is Borty's logo drop, it is the only one that fits 2.5 s at every width without hiding any of the page, and it costs no images. The product story (build next, timing, match report) is told better by the tour, which spotlights the real build card, its minute stamps and the Steam report button, at the visitor's own pace. C goes to the backlog as a /go-premium/ explainer.

### The tour (prototyped with A)

Offered at the end of the intro ("Take the 30-second tour" / "No thanks") and from the **Guide** button in the sidebar (the drawer on phones) on every page. Six steps, each with a spotlight (yellow HUD corners on the real element) and a two-line prompt:

1. **Find your hero**: the search box.
2. **What to build next**: the build card (phones: the hero grid, which opens the full build).
3. **When to buy it**: the minute stamps on the build card (phones: the timing row in the "win rate can't show this" card).
4. **Your games, graded**: the Steam sign-in button (match report card: a grade and up to 3 takeaways).
5. **Free, or founder**: the founder offer (what stays free, what founders get).
6. **Replay any time**: the Guide button itself.

Next, Back and Skip on every step. Esc closes. Focus is kept inside the prompt while it is open and goes back where it was after. On phones the prompt docks to the bottom and the page scrolls the spotlit part above it.

## Slogans

Rule: say what ΔW really shows (the change in win chance in the 5 minutes after a buy, in ranked games we collected). No "guaranteed", no "always win", no "the build that wins".

Borty's: **"The right item. The right moment."**

Ten more:

1. Know what to buy next, and when.
2. Not win rate. Win chance added.
3. Every buy, weighed.
4. Buy what helps, when it helps.
5. Build for the minute you're in.
6. Read the game. Time the buy.
7. The swing behind every buy.
8. Your next item, with the receipts. ("receipts" = the games count and confidence shown beside every number)
9. Win rate lies. Timing tells.
10. From Tango to Rapier, timed.

Left out because they overclaim: "Buy to win", "The build that wins games", "Never lose to a bad build".

**Top 3:**

1. **The right item. The right moment.** Borty's, and the best: short, about timing, makes no promise. The intro's line.
2. **Know what to buy next, and when.** The plainest. Good for the meta description and the share card.
3. **Not win rate. Win chance added.** Explains ΔW in five words and answers the home headline ("Win rate lies.").

## Where it lives

- `site/build_site.py`: `intro_layer()` (the logo-drop markup), `tour_steps()` / `tour_data()` (the tour as JSON in the page), `intro_boot()` (inlines `site/static/intro-boot.js`, the first-paint check, in the home `<head>`), `intro_head()` / `intro_overlay()`, and the **Site tour** button in the sidebar foot of every page (`TOUR_PATH = "/?guide=1"`). It is called "Site tour", not "Guide", because "guide" on this site already means the in-game Dota 2 build guide download.
- `site/static/intro-boot.js` (inlined, ES5, ~0.8 KB gz), `site/static/intro.css`, `site/static/intro.js` (home page only).
- `site/site_config.json`: `brand_spaced` ("Borty Dota", the intro's name; D3 renames the rest), `slogan`, `intro.enabled`, `intro.signature` ("Borty Gaming"). `intro.enabled: false` drops the animation and keeps the tour.
- localStorage `dotawpa.intro = "seen"`: set when the intro starts. Signed-in visitors (`wpa_hint` cookie) and deep links (`#anchor`, `?tour=`) never get it.
- Debug: `/?intro=1` plays it again, `/?intro=frame-N` freezes it on frame N (1–6; 7 = ended, offer card), `/?guide=1` replays the intro and then the tour, `/?tour=N` opens the tour on step N.
- Measured (gzip -9): intro.js 4.6 KB, intro.css 3.4 KB, inline boot 0.8 KB, layer markup + tour JSON 1.4 KB: **about 10 KB**, under the 15 KB budget. Repeat visits: intro.js and intro.css come from the year-long cache. A test (`tests/test_intro.py`) holds the budget.
- Tests: `tests/intro.test.mjs` (the boot in a vm: once-only, skips, reduced motion, end reasons, the 2.5 s cap, replay; the tour helpers) and `tests/test_intro.py` (the markup, the tour JSON, the config words, the budget).

## What was built (2026-12-15, D2)

Concept A as storyboarded, with these changes after looking at the frames:

- The logo falls from 62vh above its mark (not from off-screen), so frame 1 shows it on the way down.
- The scrim is darker (95% at the centre) and the words have a shadow: over the hero tiles the slogan was hard to read.
- Rings, flash and shards start at opacity 0 and keep their last frame (`forwards`), so nothing shows before its moment.
- The tour prompt has no gold corner brackets: those mean "the answer" on this site. The spotlight is a gold outline with the rest of the page dimmed.
- Tour step 4 ("Your games, graded") uses "Black King Bar 5 min late" as its example: Battle Fury stays off the home page.
- The offer card ("New here?") sits bottom right on desktop and docks full width on phones. Under reduced motion the same card says "Welcome to Borty Dota" and the slogan, with no movement.
