"""Shared hero page helpers: verdicts, formatting, path choice."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

from herobuild import data  # noqa: E402


def test_verdict_needs_solid_sample():
    assert data.verdict({"n": 99, "lo": 1, "hi": 2}) == "thin"
    assert data.verdict({"n": 100, "lo": 0.1, "hi": 2}) == "helps"
    assert data.verdict({"n": 500, "lo": -2, "hi": -0.1}) == "hurts"
    assert data.verdict({"n": 500, "lo": -1, "hi": 1}) == "unsure"


def test_signed_uses_true_minus():
    assert data.signed(1.44) == "+1.4"
    assert data.signed(-2.5) == "−2.5"
    assert data.signed(0.01) == "0.0"
    assert data.signed(None) == "–"


def _p(path, n, dw5, lo, hi, share=None):
    return {"path": path, "n": n, "dw5": dw5, "dw5_lo": lo, "dw5_hi": hi, **({"share": share} if share else {})}


def test_best_path_prefers_supported_steps_over_games():
    build = {"games": 2000, "core_builds": [
        _p(["a", "b", "c"], 900, [0.1, 0.1, 0.1], [-0.2, -0.2, -0.2], [0.4, 0.4, 0.4]),
        _p(["a", "d", "c"], 150, [1.0, 1.0, 0.5], [0.2, 0.3, 0.1], [1.8, 1.7, 0.9]),
        _p(["x", "y", "z"], 40, [9, 9, 9], [8, 8, 8], [10, 10, 10]),
    ]}
    assert data.best_path(build)["path"] == ["a", "d", "c"]
    assert data.most_played_path(build)["path"] == ["a", "b", "c"]


def test_best_path_never_sums_step_dws():
    """A big sum from one huge step loses to a path whose every step clearly helps; then the weakest lower bound
    decides; then games. A path with a step that has no range (too few games) is never "best-supported"."""
    big_sum = _p(["a", "b", "c"], 500, [9.0, 0.1, 0.1], [7.0, -0.5, -0.5], [11.0, 0.7, 0.7])  # sum 9.2, 1 helps
    all_help = _p(["d", "e", "f"], 300, [0.6, 0.5, 0.4], [0.1, 0.1, 0.1], [1.1, 0.9, 0.7])   # sum 1.5, 3 help
    sturdier = _p(["g", "h", "i"], 200, [0.6, 0.5, 0.4], [0.3, 0.2, 0.2], [0.9, 0.8, 0.6])   # 3 help, weakest 0.2
    no_range = _p(["j", "k", "l"], 900, [5.0, 5.0, 5.0], [4.0, None, 4.0], [6.0, None, 6.0])
    build = {"games": 2000, "core_builds": [big_sum, all_help, no_range]}
    assert data.best_path(build)["path"] == ["d", "e", "f"]
    build["core_builds"].append(sturdier)
    assert data.best_path(build)["path"] == ["g", "h", "i"]
    tie = dict(sturdier, path=["m", "n", "o"], n=250)
    build["core_builds"].append(tie)
    assert data.best_path(build)["path"] == ["m", "n", "o"]  # same support: more games wins
    assert data.path_support(big_sum) == (1, -0.5, 500)


def test_default_position():
    hero = {"positions": {"all": {"games": 1000}, "1": {"games": 850, "share": 85.0}, "2": {"games": 150, "share": 15.0}}}
    assert data.default_position(hero) == "1"
    hero["positions"]["1"]["share"] = 50.0
    assert data.default_position(hero) == "all"


def test_best_path_ignores_rare_high_dw_build():
    """A rare build (under 5% of games) can't be "Best-supported", however good its ΔW (e.g. BKB first on CM)."""
    build = {"games": 5000, "core_builds": [
        _p(["glimmer_cape", "force_staff", "blink"], 2000, [0.5, 0.3, 0.2], [0.1, 0.1, 0.1], [0.9, 0.5, 0.3], 40.0),
        _p(["black_king_bar", "blink", "aether_lens"], 150, [6.0, 4.0, 3.0], [5, 3, 2], [7, 5, 4], 3.0),
    ]}
    assert data.best_path(build)["path"][0] == "glimmer_cape"


def test_best_path_falls_back_to_most_played_when_nothing_qualifies():
    build = {"games": 5000, "core_builds": [
        {"path": ["a", "b", "c"], "n": 90, "share": 1.8, "dw5": [5, 5, 5]},
        {"path": ["d", "e", "f"], "n": 95, "share": 1.9, "dw5": [0, 0, 0]},
    ]}
    assert data.best_path(build)["path"] == ["d", "e", "f"]


def test_most_played_is_strictly_by_count():
    """Most played = the most games, never the best ΔW (e.g. Juggernaut: Battle Fury, not Midas)."""
    build = {"games": 4000, "core_builds": [
        {"path": ["hand_of_midas", "butterfly", "satanic"], "n": 300, "share": 7.5, "dw5": [4, 4, 4]},
        {"path": ["bfury", "yasha", "manta"], "n": 2200, "share": 55.0, "dw5": [0.5, 0.5, 0.5]},
        {"path": ["bfury", "yasha"], "n": 2900, "share": 72.5, "dw5": [0.5, 0.5]},
    ]}
    assert data.most_played_path(build)["path"] == ["bfury", "yasha", "manta"]


def test_path_share_falls_back_to_games():
    assert data.path_share({"games": 1000}, {"n": 50}) == 5.0
    assert data.path_share({"games": 0}, {"n": 50}) == 0.0


def test_most_played_prefers_bigger_two_item_path_when_three_is_thin():
    build = {"games": 200, "core_builds": [
        {"path": ["glimmer_cape", "aether_lens", "force_staff"], "n": 4, "dw5": [9, 9, 9]},
        {"path": ["glimmer_cape", "aether_lens"], "n": 40, "dw5": [1, 1]},
    ]}
    assert data.most_played_path(build)["path"] == ["glimmer_cape", "aether_lens"]


def test_modal_levels_from_by_level():
    build = {"skill_builds": {"by_level": [
        {"level": 1, "picks": [{"ability": "q", "share": 70}, {"ability": "w", "share": 30}]},
        {"level": 2, "picks": [{"ability": "w", "share": 60}, {"ability": "q", "share": 40}]},
        {"level": 4, "picks": [{"ability": "e", "share": 90}]},
    ]}}
    assert data.modal_levels(build) == ["q", "w"]  # stops at the first gap


def test_hero_slugs_use_hyphens_like_site_urls(tmp_path):
    import json
    for name, body in {"meta.json": {"patch": "7.42a"}, "index.json": {"heroes": [], "items": []},
                       "constants.json": {"heroes": {"114": {"slug": "monkey_king", "name": "Monkey King"}},
                                          "items": {}, "abilities": {}}}.items():
        (tmp_path / name).write_text(json.dumps(body), encoding="utf-8")
    assert data.Stats(tmp_path).hero_meta("114")["slug"] == "monkey-king"


def test_repeat_note_only_when_a_path_buys_scepter_twice():
    from herobuild import data

    assert "Alchemist" in data.repeat_note([{"path": ["ultimate_scepter", "ultimate_scepter"]}, None])
    assert data.repeat_note([{"path": ["blink", "ultimate_scepter"]}, None]) == ""


def test_item_icon_keeps_the_source_ratio():
    """Item art is 81x64: the emitted width/height must match, or the browser squashes it (32x23 was 1.39)."""
    class Stats:
        def item(self, key):
            return {"name": "Skadi", "img": "https://x/skadi.png"}
    for size in (32, 40, 44, 72):
        html = data.item_icon(Stats(), "skadi", size)
        h = int(html.split('height="')[1].split('"')[0])
        assert f'width="{size}"' in html
        assert abs(size / h - 81 / 64) < 0.06, (size, h)
