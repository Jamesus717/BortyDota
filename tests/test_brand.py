"""The BortyDota rename (2026-12-16): the brand lives in site_config.json only."""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import brand
import build_site as bs
import go_premium as gp
import guide_data
import share_card

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "site" / "site_config.json").read_text(encoding="utf-8"))


def test_config_holds_the_brand():
    assert CFG["name"] == "BortyDota" and CFG["brand_spaced"] == "Borty Dota" and CFG["short_name"]
    assert CFG["legacy_domain"] == "secretstats.co.uk"
    assert brand.NAME == bs.NAME == CFG["name"] and brand.BRAND_SPACED == bs.BRAND_SPACED


def test_live_address_does_not_move_before_borty_says_go():
    # Canonicals, sitemap and OG tags follow base_url. Pointing them at a domain nobody owns yet would hurt search,
    # so the planned address sits in next_base_url until go-live (the private ops notes).
    assert CFG["base_url"] == "https://secretstats.co.uk"
    assert CFG["next_base_url"].startswith("https://") and CFG["next_base_url"] != CFG["base_url"]
    assert brand.DOMAIN == "secretstats.co.uk"


def test_split_handles_old_and_new_names():
    assert brand.split("BortyDota") == ("Borty", "Dota")
    assert brand.split("Borty Dota") == ("Borty", "Dota")
    assert brand.split("SecretStats") == ("Secret", "Stats")
    assert brand.split("Borty") == ("Borty", "")


def test_header_wordmark_is_light_borty_heavy_dota():
    assert bs.WORDMARK == '<span class="wm" translate="no"><span class="wm-a">Borty</span><span class="wm-b">Dota</span></span>'


def test_no_old_brand_in_generated_copy():
    html = guide_data.button_html("8", "Juggernaut", "juggernaut", "1") + guide_data.how_section()
    html += gp.body(live=set(gp.FEATURE_FILES), cta="", price_line="£2/mo", me_path="/me/", draft_path="/draft/",
                    founders_path="/founders/", free_drafts=3, manage="")
    assert "SecretStats" not in html and "BortyDota Juggernaut pos 1" in html


def test_share_card_hash_follows_the_brand():
    # The card cache keys on the site name, so a rename redraws every card.
    assert share_card.card_hash("site", {}, "s", "BortyDota") != share_card.card_hash("site", {}, "s", "SecretStats")


def test_manifest_and_sponsor_from_config():
    m = json.loads(bs.web_manifest())
    assert m["short_name"] == brand.SHORT_NAME and len(m["short_name"]) <= 12 and m["start_url"] == "/"
    assert ("SecretLeague" in bs.sponsor_badge()) == bool(bs.SPONSOR.get("enabled"))
    old = dict(bs.SPONSOR)
    try:
        bs.SPONSOR["enabled"] = False
        assert bs.sponsor_badge() == ""
    finally:
        bs.SPONSOR.clear()
        bs.SPONSOR.update(old)


def test_wordmark_svgs_are_plain_and_on_brand():
    for name, gold in (("bortydota-wordmark.svg", "#e8b54a"), ("bortydota-wordmark-light.svg", "#6e4d00")):
        svg = (ROOT / "site" / "static" / name).read_text(encoding="utf-8")
        ET.fromstring(svg)   # browsers show an error page for an SVG that isn't well-formed XML (e.g. "--" in a comment)
        assert "<script" not in svg and "<text" not in svg and "<title id=\"t\">BortyDota</title>" in svg
        assert f'fill="{gold}"' in svg and len(svg) < 8000   # outlined text, no font needed, still small
        assert name in bs.STATIC_ASSETS


def test_home_website_ld_names_old_and_new():
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*)</script>', bs.website_ld()).group(1))
    assert ld["@type"] == "WebSite" and ld["name"] == "BortyDota" and ld["url"] == f"{bs.BASE}/"
    assert ld["alternateName"] == ["Borty Dota", "SecretStats"]
