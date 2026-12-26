"""The downloadable Dota hero grid: the same heroes, order and tiers as the position tier pages."""

import json
import re

import build_site as bs
from test_pos_tiers import ids, out  # noqa: F401  (fixtures: fake position stats, temp output)


def test_grid_matches_the_position_pages(out, ids):  # noqa: F811
    assert 'download="hero_grid_config.json"' in bs.dota_grid_block()
    grid = json.loads((out / "data" / "hero_grid_config.json").read_text(encoding="utf-8"))
    (config,) = grid["configs"]
    assert grid["version"] == 3 and config["config_name"] == "BortyDota 7.99"
    bs.build_pos_tiers()
    known = {int(h["id"]) for h in bs.S["heroes"]}
    by_slug = {h["slug"]: int(h["id"]) for h in bs.S["heroes"]}
    for _, slug, label in bs.POS_TIERS:
        boxes = [c for c in config["categories"] if c["category_name"].startswith(label + ":")]
        page = (out / "tiers" / slug / "index.html").read_text(encoding="utf-8").split("<main", 1)[-1]
        # hero links in page order: table rows, then the "not enough games" list
        shown = [by_slug[s] for s in re.findall(r'(?:class="name" href="|<li><a href=")/heroes/([^/"#?]+)', page)]
        assert [i for c in boxes for i in c["hero_ids"]] == shown
        for c in boxes:
            assert set(c["hero_ids"]) <= known and len(set(c["hero_ids"])) == len(c["hero_ids"])
            assert c["x_position"] + c["width"] <= bs.GRID_W
    cats = config["categories"]
    assert cats
    for i, a in enumerate(cats):
        for b in cats[i + 1:]:
            assert (a["x_position"] + a["width"] <= b["x_position"] or b["x_position"] + b["width"] <= a["x_position"]
                    or a["y_position"] + a["height"] <= b["y_position"] or b["y_position"] + b["height"] <= a["y_position"])


def test_no_position_stats_no_grid(out, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bs, "HB", None)
    assert bs.dota_grid_block() == "" and not (out / "data").exists()
