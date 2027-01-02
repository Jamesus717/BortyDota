"""The holding page for a hero with no numbers yet: no number unless the collector's file has one."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import build_site  # noqa: E402


def test_new_hero_games(tmp_path, monkeypatch):
    f = tmp_path / "new_hero.json"
    monkeypatch.setattr(build_site, "NEW_HERO_COUNT", f)
    assert build_site.new_hero_games() == 0
    for bad in ("not json", "[]", '{"hero_id": 150}', '{"hero_id": 128, "games": 9}', '{"hero_id": 150, "games": null}'):
        f.write_text(bad, encoding="utf-8")
        assert build_site.new_hero_games() == 0
    f.write_text(json.dumps({"hero_id": 150, "games": 42}), encoding="utf-8")
    assert build_site.new_hero_games() == 42


def test_new_hero_is_searchable(monkeypatch):
    monkeypatch.setattr(build_site, "new_hero_full", lambda: None)  # while there is no full hero page
    assert ["Bex & Bogg", "/heroes/bex-and-bogg/", "Hero"] in build_site.search_index([])
