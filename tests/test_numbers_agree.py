"""The same number, the same everywhere: hero games and win rate, Dagon names, tier verdicts from real wins."""

import json
import re
import shutil

import pytest

import build_site as bs
from herobuild import data as hb


def read(folder, path):
    return (folder / path.strip("/") / "index.html").read_text(encoding="utf-8")


def test_hero_games_and_win_rate_agree(tmp_path, monkeypatch):
    if not bs.HB or not bs.hb_has_positions():
        pytest.skip("no 7.42a data")
    monkeypatch.setattr(bs, "OUT", tmp_path)
    index = {str(x["id"]): x for x in bs.HB.index["heroes"]}
    heroes = [h for h in bs.S["heroes"] if h["id"] in index and bs.HB.hero(h["id"])]
    by_slug = {h["slug"]: h["id"] for h in heroes}
    bs.build_home(heroes)
    bs.build_heroes_index(heroes)
    bs.build_heroes_pos(bs.hb_mod("indexpage"))

    home = re.findall(r'href="/heroes/([^/"]+)/"><img[^>]*><span class="pk-t"><b>[^<]*</b><em class="num">([\d,]+) games', read(tmp_path, ""))
    assert home
    for slug, games in home:
        assert int(games.replace(",", "")) == index[by_slug[slug]]["games"], slug

    tile = re.compile(r'class="hbtile" href="/heroes/([^/"]+)/.*?<span class="sub">([\d,]+) games(?: · ([\d.]+)% win rate)?</span></span></a>')
    for pos in ("all", "1", "2", "3", "4", "5"):
        tiles = tile.findall(read(tmp_path, "heroes" if pos == "all" else f"heroes/pos-{pos}"))
        for slug, games, wr in tiles:
            if slug not in by_slug:
                continue
            row = index[by_slug[slug]]
            block = bs.HB.hero(by_slug[slug])["positions"].get(pos)
            assert int(games.replace(",", "")) == (row["games"] if pos == "all" else row["positions"][pos]), (pos, slug)
            want = row["wr"] if pos == "all" else block and block["wr"]
            assert wr == ("" if want is None else f"{want:.1f}"), (pos, slug)

    h = heroes[0]
    assert bs.hero_record(h["id"])[:2] == (index[h["id"]]["games"], index[h["id"]]["wr"])
    bs.build_hero_v2(h, heroes[1:5], bs.hb_modules())
    shown = re.search(r'class="hbmeta".*?([\d,]+) games', read(tmp_path, f"heroes/{h['slug']}/all")
                      if (tmp_path / "heroes" / h["slug"] / "all").exists() else read(tmp_path, f"heroes/{h['slug']}"), re.S)
    assert int(shown[1].replace(",", "")) == index[h["id"]]["games"]


def test_dagon_levels_have_their_own_names(tmp_path):
    if not bs.HB:
        pytest.skip("no 7.42a data")
    for name in ("meta.json", "index.json", "constants.json"):
        shutil.copy(bs.HB.folder / name, tmp_path / name)
    const = json.loads((tmp_path / "constants.json").read_text(encoding="utf-8"))
    keys = ["dagon", "dagon_2", "dagon_3", "dagon_4", "dagon_5"]
    for k in keys:  # the export gives all five one name
        const["items"][k] = {**const["items"].get(k, {}), "name": "Dagon"}
    (tmp_path / "constants.json").write_text(json.dumps(const), encoding="utf-8")
    stats = hb.Stats(tmp_path)
    assert [stats.item_name(k) for k in keys] == ["Dagon"] + [f"Dagon {n}" for n in range(2, 6)]
    # typing the old name still finds it
    assert "dagon1" in bs.search_aliases()["Dagon"]


def test_tier_verdict_comes_from_real_wins(monkeypatch):
    if not bs.HB:
        pytest.skip("no 7.42a data")
    hid = next(h["id"] for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"]))
    # 1058 of 2211 is 45.8% to 49.9%; wins rebuilt from the rounded 47.9% would reach 50.0%
    row = {"id": hid, "games": 2211, "wins": 1058, "wr": 47.9}
    monkeypatch.setitem(bs.HB.index, "heroes", [row])
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {hid: {"all": [2211, 47.9], "vs": {}}}})
    got = next(r for r in bs.tier_rows() if r["hero"]["id"] == hid)
    assert (got["hi"], got["tier"]) == (49.9, "below")


def test_range_ends_that_print_alike_get_two_decimals():
    assert hb.dw_range(1.75, 1.84) == "+1.75% to +1.84%"
    thin = hb.dw_chip({"n": 1, "dw5": -2.0, "lo": -2.0, "hi": -2.0})
    assert "likely" not in thin
