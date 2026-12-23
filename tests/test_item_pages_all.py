"""Every item the export has enough data for gets a page, a search entry and a sitemap entry, and links to items work."""

import json
import re

import build_site as bs


def test_every_export_item_has_a_page_search_entry_and_sitemap_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    bs.main()
    keys = [r["key"] for r in bs.HB.index["items"] if (r.get("buys") or 0) >= bs.MIN and r.get("dw5") is not None
            and r.get("wr") is not None and bs.HB.item_file(r["key"])]
    found = {u for _, u, *_ in json.loads((tmp_path / "assets" / "search-index.json").read_text(encoding="utf-8"))}
    sitemap = (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    listed = (tmp_path / "items" / "index.html").read_text(encoding="utf-8")
    for url in map(bs.item_url, keys):
        assert (tmp_path / url.strip("/") / "index.html").exists(), url
        assert url in found and f"{url}</loc>" in sitemap and f'href="{url}"' in listed, url
    for page in tmp_path.rglob("*.html"):
        for url in re.findall(r'href="(/items/[a-z0-9-]+/)[?#"]', page.read_text(encoding="utf-8")):
            assert (tmp_path / url.strip("/") / "index.html").exists(), f"{page}: {url}"
