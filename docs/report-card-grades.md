# Report card grades

Every item page has a report card with a letter grade. This note is for the maintainers: what the grade means and how to tune it.

## What gets graded

- The item as **any core item** (1st, 2nd, 3rd…, under the 2,000+ gold rule), all heroes together.
- The number is **ΔW over the 5 minutes after the buy**, with its likely range (the 95% range from `src/export_build.py`).

## The rules

| Grade | Rule | Today's cut-off |
|---|---|---|
| **A** | Whole range above 0, and ΔW at least `a_min_dw` | +1.5 |
| **B** | Whole range above 0, smaller ΔW | |
| **C** | Range crosses 0: can't tell yet | |
| **D** | Whole range below 0, ΔW above `f_max_dw` | |
| **F** | Whole range below 0, and ΔW at most `f_max_dw` | −1.5 |
| **?** | Fewer than `min_buys` buys | site floor (`totals.min_support`) |

The range decides **helps / unsure / hurts**. The cut-offs only split helps into A/B and hurts into D/F. So an item can't get an A on a big but noisy number.

## How to change them

Edit `grades` in `config/core_items.json`:

```json
"grades": { "a_min_dw": 1.5, "f_max_dw": -1.5, "min_buys": null }
```

Then rebuild the site (no data export needed):

```bash
python site/build_site.py
```

The How it works page (`/how-it-works/#grades`) prints the live cut-offs, so it never goes out of date.

## What ±1.5 gives on today's data

72 graded items (patch 7.41, Ancient 2+): **13 A, 44 B, 14 C, 1 D, 0 F**.

- Items run from −1.0 to +3.9 ΔW. Almost every core item adds win chance on average, so **F can't happen yet** and D is rare.
- **Open questions for you two:**
  - Is an A too easy at 13 items? +2.0 would leave 5.
  - Should grades be relative to the average core item (about +1.0) instead of to 0? Then "D" would mean "worse than a typical core buy", which is closer to what players mean. That's a one-line change in `grade()` if you want it.

## Share image

Each graded item also gets `report-card.png` (1200×630) next to its page. Link previews on Discord, X and WhatsApp show it (`og:image`). It needs Pillow (in `requirements.txt`); without it, or with `DOTAWPA_SHARE_IMAGES=0`, the site builds as before with no images.
