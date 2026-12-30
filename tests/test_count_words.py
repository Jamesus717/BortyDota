"""Item counts from the 7.42a export are player-games once meta.json has count_unit (#314);
site.json's are raw buys. Each number is worded by its own source."""

from types import SimpleNamespace

import pytest

import build_site as bs
import proof_page
from herobuild import data as hb, itempage


def rows(n_words):
    """Made-up item rows: one tagged per word given ("games" from the export, "buys" untagged)."""
    return [{"key": k, "n": 1234, "dw": 2.0, "lo": 1.0, "hi": 3.0, "wr": 50.0, "w0": 50.0,
             **({"word": w} if w == "games" else {})} for k, w in zip(("blink", "black_king_bar"), n_words)]


@pytest.fixture(params=["games", "buys"])
def word(request, monkeypatch):
    monkeypatch.setattr(hb, "_count_words", ("game", "games") if request.param == "games" else ("buy", "buys"))
    return request.param


def other(word):
    return "buys" if word == "games" else "games"


def test_table_header_and_tier_chip_follow_the_rows(word):
    r = rows([word])
    html = bs.item_rows(r, 5, chips=True)
    assert f">{word.title()}</th>" in html and other(word) not in html.lower()


def test_compare_two_items_words_every_count(word):
    fa, fb = ({"key": r["key"], "name": r["key"], "row": r, "v": "helps", "best": None} for r in rows([word, word]))
    html = bs.icompare_answer(fa, fb) + bs.icompare_table(fa, fb)
    data = bs.icompare_data({fa["key"]: fa, fb["key"]: fb}, lambda k: "")
    assert f"1,234 {word}" in html and f">{word.title()}</th>" in html
    assert word.title() in data["rows"] and f"too few {word}" in data["say"]["thin"]
    assert other(word) not in (html + str(data)).lower()


@pytest.mark.parametrize("sources, head, cells", [
    (("games", "games"), "Games", ("9,000", "600")),
    (("buys", "buys"), "Buys", ("9,000", "600")),
    (("games", "buys"), "Sample", ("9,000 games", "600 buys")),
])
def test_method_table_words_each_row_only_when_sources_differ(tmp_path, monkeypatch, sources, head, cells):
    big, small = rows(sources)
    big["n"], small["n"] = 9000, 600
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "method_examples", lambda: (big, small))
    bs.build_method()
    html = next(tmp_path.rglob("index.html")).read_text(encoding="utf-8")
    assert f'class="r">{head}</th>' in html
    assert all(f'<td class="r num">{c}</td>' in html for c in cells)


def test_core_slot_table_heading_is_filled_in(word):
    html = itempage._by_order([{"order": 1, "n": 50, "dw5": 1.2, "lo": 0.5, "hi": 1.9}])
    assert f'<th scope="col">{word.title()}</th>' in html and "{" not in html


def test_proof_cards_label_the_count_like_the_sentence_under_them(word, monkeypatch):
    monkeypatch.setattr(proof_page, "item_img", lambda d, key: "")
    r = {k: {**row, "key": k} for k, row in zip(("octarine_core", "radiance"), rows([word, word]))}
    html = proof_page.winrate_section(SimpleNamespace(any=r, P={}))
    assert html.count(f"<dt>{word.title()}</dt>") == 2 and f"1,234 {word}" in html
    assert f"<dt>{other(word).title()}</dt>" not in html
