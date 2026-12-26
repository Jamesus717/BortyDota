# Item tiers and report card grades

For the maintainers: what the letters on items mean and where to tune them.

## Item tiers (what the site shows)

Item pages, their report card and the item tier list show one **tier** per item: every buy, all heroes, ΔW over the 5 minutes after the buy. The rule is `item_tier()` in `site/sitekit/members.py`.

| Tier | Rule |
|---|---|
| **S** | Whole likely range above 0, and ΔW at least `ITEM_TIER_S` (2.0) |
| **A** | Whole range above 0, and ΔW at least `ITEM_TIER_A` (1.2) |
| **B** | Whole range above 0, smaller ΔW |
| **C** | Range crosses 0: can't tell yet |
| **D** | Whole range below 0 |
| **?** | Too few buys to rank |

## Item grades (data files only)

The data export (`grade()` in `src/export_v2.py`) also writes an A to F `grade` into the item data. No item page shows it. Its cut-offs are `a_min_dw`, `f_max_dw` and `min_buys` (null means 100) under `grades` in `config/core_items.json`; rerun the data export after changing them.

Your own games get their own A to F grades on `/grade/` and `/me/`; these settings don't change them.

## Share image

Item pages with a report card also get `report-card.png` (1200×630). Link previews on Discord, X and WhatsApp show it (`og:image`). It needs Pillow (in `requirements.txt`); without it, or with `DOTAWPA_SHARE_IMAGES=0`, the site builds as before with no images.
