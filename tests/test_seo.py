"""The search rules of site/seo_audit.py, held on a full build (needs web/public/stats, like test_build_site)."""
import re

import pytest

import build_site as bs
import seo_audit


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    out = tmp_path_factory.mktemp("seo")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(bs, "OUT", out)
        mp.setattr(bs, "SHARE_IMAGES", False)
        bs.main()
    return out


def test_no_page_breaks_a_search_rule(dist):
    assert not {rule: hit[:5] for rule, hit in seo_audit.problems(dist).items() if hit}


def test_sitemap_is_dated_by_the_data_not_the_build(dist):
    found = set(re.findall(r"<lastmod>([^<]*)</lastmod>", (dist / "sitemap.xml").read_text(encoding="utf-8")))
    assert found == {bs.S["generated"][:10]}


def test_item_page_answers_first_and_folds_the_rest_without_hiding_anchor_targets(dist):
    page = (dist / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    folds = re.findall(r'<details class="ifold"><summary[^>]*>(.*?)</summary>(.*?)</details>(?=\s*(?:<[sd/]|<div))', page, re.S)
    assert page.index("<h1>") < page.index('class="itop"') < page.index('class="ifold"')
    assert len(folds) == 3 and not any("id=" in summary for summary, _ in folds)
    for anchor in ("when", "report-card", "by-hero"):
        assert f'href="#{anchor}"' in page and page.index(f'id="{anchor}"') > page.index('class="ifold"')
    assert page.count("<details") == page.count("</details>")


def test_an_item_description_gives_the_same_numbers_as_its_headline(dist):
    wrong, checked = [], 0
    for f in (dist / "items").glob("*/index.html"):
        page = f.read_text(encoding="utf-8")
        said = re.search(r'name="description" content="[^"]*?(\S+%) win chance added from ([\d,]+) buys', page)
        shown = re.search(r'class="iv [^>]*><b class="num">([^<]*)</b>.*?class="iv-sub num">[^<]*?([\d,]+) buys', page, re.S)
        if said and shown:
            checked += 1
            wrong += [f.parent.name] * (said.groups() != shown.groups())
    assert not wrong
    assert checked or not bs.HB


def test_the_home_previews_css_does_not_hide_page_headers():
    css = (bs.SITE / "static" / "site.css").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*\.hp\s*\{[^}]*display:\s*none", css)


def test_description_only_takes_whole_sentences_that_fit():
    assert bs.fit("a" * 100, "b" * 60, "c" * 59) == "a" * 100 + " " + "c" * 59
    assert len(bs.fit("a" * 100, "c" * 59)) == 160


def test_an_item_bought_three_times_in_a_row_is_named_once():
    assert bs.path_words(["Scepter", "Scepter", "Scepter"]) == "Scepter ×3"
    assert bs.path_words(["Blink", "Scepter", "Blink"]) == "Blink, Scepter, Blink"


def test_a_heros_full_item_table_links_back_to_the_item_pages(dist):
    pages = seo_audit.read_pages(dist)
    listed = [d for p, d in pages.items() if seo_audit.kind(p) == "hero sub" and p.endswith("/items/")]
    if not listed:
        pytest.skip("no 7.42a hero files")
    assert any("/items/black-king-bar/" in d["links"] for d in listed)


def test_hero_matchup_and_item_titles_say_dota_2_once_and_fit(dist):
    pages = [f for kind in ("heroes", "items") for f in (dist / kind).rglob("index.html")]
    titles = [re.search(r"<title>([^<]*)</title>", f.read_text(encoding="utf-8")).group(1) for f in pages]
    assert titles
    assert not [t for t in titles if t.count("Dota 2") != 1 or len(t.replace("&#x27;", "'")) > 60]
