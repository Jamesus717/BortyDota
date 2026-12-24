"""Hero 76 is shown under the game's name. The stats files (and the made-up ones) still carry the old one."""
import json

import build_site as bs

OLD, NEW, SLUG = "Outworld Devourer", "Outworld Destroyer", "obsidian-destroyer"


def test_the_stats_have_the_old_name_and_the_site_reads_the_new_one():
    assert OLD in bs.STATS.read_text(encoding="utf-8")
    hero = next(h for h in bs.S["heroes"] if h["id"] == "76")
    assert (hero["name"], hero["slug"]) == (NEW, SLUG)


def test_hero_page_search_and_draft_data_use_the_new_name(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    bs.main()
    page = (tmp_path / "heroes" / SLUG / "index.html").read_text(encoding="utf-8")
    assert NEW in page and OLD not in page
    index = json.loads((tmp_path / "assets" / "search-index.json").read_text(encoding="utf-8"))
    assert [NEW, f"/heroes/{SLUG}/"] in [row[:2] for row in index]
    draft = json.loads((tmp_path / "data" / "draft.json").read_text(encoding="utf-8"))
    assert [h[1:3] for h in draft["heroes"] if h[0] == 76] == [[NEW, SLUG]]
