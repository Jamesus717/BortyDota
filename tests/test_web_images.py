import http.client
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

    monkeypatch.setattr(web_images, "urlopen", fetch)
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


class _CutShort(io.BytesIO):
    def read1(self, *args):
        raise http.client.IncompleteRead(b"partial", 100)


def _time_out(url, timeout):
    raise TimeoutError("timed out")


@pytest.mark.parametrize("fetch", [
    lambda url, timeout: _CutShort(),
    lambda url, timeout: io.BytesIO(b"<!doctype html><title>Error</title>"),
    _time_out,
], ids=["cut short", "html page", "timeout"])
def test_failed_download_keeps_png_and_leaves_no_file(tmp_path, monkeypatch, capsys, fetch):
    monkeypatch.setattr(web_images, "urlopen", fetch)
    out = tmp_path / "out"
    out.mkdir()
    page = f'<img src="{web_images.CDN}heroes/axe.png">'
    (out / "a.html").write_text(page, encoding="utf-8")

    web_images.use_webp(out, tmp_path / "static", tmp_path / "cache")

    assert (out / "a.html").read_text(encoding="utf-8") == page
    assert not [f for f in (tmp_path / "cache").rglob("*") if f.is_file()]
    assert "0 pictures as WebP, 1 fell back to PNG" in capsys.readouterr().out


def test_small_hero_picture_is_128_wide_and_the_big_one_is_unchanged(tmp_path, monkeypatch):
    png = io.BytesIO()
    Image.new("RGBA", (256, 144), "red").save(png, "PNG")
    monkeypatch.setattr(web_images, "urlopen", lambda url, timeout: io.BytesIO(png.getvalue()))
    out, url = tmp_path / "out", f"{web_images.CDN}heroes/axe.png"
    out.mkdir()
    (out / "a.html").write_text(f'<img src="{url}"><img src="{web_images.small(url)}">', encoding="utf-8")

    web_images.use_webp(out, tmp_path / "static", tmp_path / "cache")

    assert (out / "a.html").read_text(encoding="utf-8") == (
        '<img src="/assets/dota_react/heroes/axe.webp"><img src="/assets/dota_react/heroes/axe-sm.webp">')
    for file, size in (("axe.webp", (256, 144)), ("axe-sm.webp", (128, 72))):
        with Image.open(out / "assets/dota_react/heroes" / file) as img:
            assert img.size == size
    assert web_images.small("/assets/own.png") == "/assets/own.png"
