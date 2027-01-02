"""Once the new hero has a normal hero page, it replaces the holding page: band, search and a redirect."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import build_site  # noqa: E402

FULL = {"id": "150", "name": "Bex", "slug": "bex", "img": "bex.png"}
OLD, NEW = "/heroes/bex-and-bogg/", "/heroes/bex/"


def test_full_page_only_with_data(monkeypatch):
    monkeypatch.setattr(build_site, "HB", None)
    monkeypatch.setattr(build_site, "S", {"by_hero": {}, "heroes": []})
    assert build_site.new_hero_full() is None
    monkeypatch.setattr(build_site, "S", {"by_hero": {"150": [1]}, "heroes": [FULL]})
    assert build_site.new_hero_full() == FULL


@pytest.mark.parametrize("full", [None, FULL])
def test_band_search_and_redirect(tmp_path, monkeypatch, full):
    monkeypatch.setattr(build_site, "new_hero_full", lambda: full)
    monkeypatch.setattr(build_site, "OUT", tmp_path)
    band = build_site.new_hero_band(full, 61291 if full else 0)
    rows = [r for r in build_site.search_index([FULL] if full else []) if r[2] == "Hero"]
    build_site.build_extras(["/"])
    skip = json.loads((tmp_path / "_routes.json").read_text(encoding="utf-8"))["exclude"]
    if full:
        assert f'href="{NEW}"' in band and "Builds from 61,291 games. See what to buy" in band and OLD not in band
        assert rows == [["Bex", NEW, "Hero", ["bogg", "bex&bogg"]]]
        assert f"{OLD}* {NEW} 301" in (tmp_path / "_redirects").read_text(encoding="utf-8")
        assert OLD.rstrip("/") in skip
    else:
        assert f'href="{OLD}"' in band and "collecting games now" in band
        assert rows == [["Bex & Bogg", OLD, "Hero"]]
        assert not (tmp_path / "_redirects").exists() and len(skip) == 4
