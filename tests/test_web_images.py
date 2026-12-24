import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import web_images  # noqa: E402

Image = pytest.importorskip("PIL.Image")


def test_webp_is_made_and_pages_point_only_at_files_that_exist(tmp_path, monkeypatch):
    png = io.BytesIO()
    Image.new("RGBA", (256, 144), "red").save(png, "PNG")

    def fetch(url, timeout):
        if "missing" in url:
            raise OSError("404")
        return io.BytesIO(png.getvalue())

    monkeypatch.setattr(web_images.urllib.request, "urlopen", fetch)
    out, cdn = tmp_path / "out", web_images.CDN
    out.mkdir()
    og = '<meta property="og:image" content="https://example.test/share-card.png">'
    (out / "a.html").write_text(f'{og}<img src="{cdn}heroes/axe.png"><img src="{cdn}heroes/missing.png">', encoding="utf-8")
    (out / "b.json").write_text(f'["{cdn}items/blink.png"]', encoding="utf-8")

    web_images.use_webp(out, tmp_path / "static", tmp_path / "cache")

    html = (out / "a.html").read_text(encoding="utf-8")
    assert og in html and 'src="/assets/dota_react/heroes/axe.webp"' in html
    assert f"{cdn}heroes/missing.png" in html  # same URL as before
    assert "/assets/dota_react/items/blink.webp" in (out / "b.json").read_text(encoding="utf-8")
    with Image.open(out / "assets/dota_react/heroes/axe.webp") as img:
        assert (img.format, img.size) == ("WEBP", (256, 144))
    with Image.open(out / "assets/dota_react/items/blink.webp") as img:
        assert img.width == 176
