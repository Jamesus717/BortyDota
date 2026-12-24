"""Home-screen install: the manifest, its PNG icons at the sizes it claims, and the apple-touch-icon."""
import json
import struct
from pathlib import Path

import build_site as bs

STATIC = Path(__file__).resolve().parents[1] / "site" / "static"


def png_size(name: str) -> tuple[int, int]:
    head = (STATIC / name).read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", head[16:24])


def test_manifest_installs_standalone_with_shortcut():
    m = json.loads(bs.web_manifest())
    assert (m["display"], m["start_url"], m["scope"]) == ("standalone", "/", "/")
    assert m["background_color"] == m["theme_color"] == "#121417"
    assert [(s["name"], s["url"]) for s in m["shortcuts"]] == [("Counter build", "/draft/")]
    pngs = [i for i in m["icons"] if i["type"] == "image/png"]
    assert {(i["sizes"], i.get("purpose", "any")) for i in pngs} == {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")}
    for i in pngs:
        name = i["src"].removeprefix("/assets/")
        assert name in bs.STATIC_ASSETS and "%dx%d" % png_size(name) == i["sizes"]


def test_apple_touch_icon():
    assert "apple-touch-icon.png" in bs.STATIC_ASSETS and png_size("apple-touch-icon.png") == (180, 180)
