"""Hero and item pages on a phone: tap sizes, table width, long lists folded."""
import build_site as bs


def css(name):
    return (bs.SITE / "static" / name).read_text(encoding="utf-8")


def test_answer_icon_link_is_44px_wide():
    assert ".ans-next > a { min-width: 44px;" in css("fix.css")


def test_item_page_crumb_and_hero_name_taps():
    assert "main:has(.itop) .crumbs a { padding: 13px 4px; margin-inline: -4px; }" in css("fix.css")
    assert "main:has(.itop) .mn > a.name { padding-block: 9px; margin-block: -7px; }" in css("fix.css")


def test_item_hero_tables_fit_a_375px_phone():
    assert ".hbitem .iheroes th:last-child .sort-mark { position: static; }" in css("hb-item.css")


def test_hero_page_long_lists_are_open_without_js_and_shut_on_phones(full_site):
    pages = [p.read_text(encoding="utf-8") for p in sorted(full_site.glob("heroes/*/index.html"))]
    situational = [p for p in pages if 'class="hbsit"' in p]
    assert situational
    fold = '<details class="cfold" open data-wide-open data-shut-narrow>'
    for page in situational:
        assert fold + "<summary><h2>Situational</h2></summary>" in page
        assert '<details class="hbblock hbfold" id="about"><summary><h2>More about ' in page
        assert 'id="heroes"><h2>More heroes</h2>' in page
