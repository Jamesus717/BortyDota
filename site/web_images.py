"""Hero and item pictures as our own WebP files, made from Steam's PNGs when the site is built."""

from __future__ import annotations

import contextlib
import io
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

CDN = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/"
URL_RX = re.compile(re.escape(CDN) + r"(heroes|items)/([a-z0-9_]+)\.png(\?sm)?")
# Twice the largest width a page shows (heroes 256, items 88). Smaller sources are never scaled up.
MAX_WIDTH = {"heroes": 512, "items": 176}
# "<hero url>?sm" asks for this width: enough for the 48px rows of tier and matchup lists on a 2x screen.
SMALL_WIDTH = 128
# Total time for all downloads in one build, so a slow Steam can't hang it.
DOWNLOAD_SECONDS = 120


def _download(url: str, deadline: float) -> bytes:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("out of download time")
    with urlopen(url, timeout=min(10, left)) as reply:
        read = getattr(reply, "read1", reply.read)  # read1 returns what has arrived, so a trickle is seen
        chunks = []
        while chunk := read(65536):
            if time.monotonic() > deadline:
                raise TimeoutError("out of download time")
            chunks.append(chunk)
    return b"".join(chunks)


def small(url: str) -> str:
    """Mark a hero picture as shown small. Steam ignores the query, so a fallback still loads."""
    return f"{url}?sm" if URL_RX.fullmatch(url) else url


def _make(kind: str, name: str, sm: str, local: Path, cache: Path, deadline: float) -> bool:
    """Put cache/<kind>/<name>[-sm].webp in place. False if the picture can't be had: the page keeps its old URL."""
    target = cache / kind / f"{name}{'-sm' if sm else ''}.webp"
    part = target.with_suffix(".part")
    override = local / kind / f"{name}.png"
    if target.exists() and not (override.exists() and override.stat().st_mtime > target.stat().st_mtime):
        return True
    try:
        from PIL import Image

        raw = override.read_bytes() if override.exists() else _download(f"{CDN}{kind}/{name}.png", deadline)
        img = Image.open(io.BytesIO(raw)).convert("RGBA")
        img.thumbnail((SMALL_WIDTH if sm else MAX_WIDTH[kind], img.height))
        target.parent.mkdir(parents=True, exist_ok=True)
        img.save(part, "WEBP", quality=85, method=6)
        part.replace(target)
    except Exception:  # whatever went wrong with one picture, it stays PNG and the build goes on
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
        return False
    return True


def use_webp(out: Path, static: Path, cache: Path) -> None:
    """Point every built page and data file at a WebP copy of each hero and item picture.
    static/dota_react/ holds hand-made small PNGs that are used instead of Steam's."""
    local = static / "dota_react"
    dest = out / "assets" / "dota_react"
    pages = {f: f.read_text(encoding="utf-8") for f in out.rglob("*") if f.suffix in (".html", ".json")}
    wanted = sorted({m for text in pages.values() for m in URL_RX.findall(text)})
    deadline = time.monotonic() + DOWNLOAD_SECONDS
    with ThreadPoolExecutor(16) as pool:
        made = dict(zip(wanted, pool.map(lambda m: _make(*m, local, cache, deadline), wanted)))

    urls = {}
    for kind, name, sm in wanted:
        file = f"{name}{'-sm' if sm else ''}.webp"
        override = local / kind / f"{name}.png"
        if made[kind, name, sm]:
            try:
                (dest / kind).mkdir(parents=True, exist_ok=True)
                shutil.copy(cache / kind / file, dest / kind)
                urls[kind, name, sm] = f"/assets/dota_react/{kind}/{file}"
                continue
            except OSError:
                made[kind, name, sm] = False
        if override.exists():
            urls[kind, name, sm] = f"/assets/dota_react/{kind}/{name}.png"

    webp = sum(made.values())
    print(f"{webp} pictures as WebP, {len(made) - webp} fell back to PNG")

    # The hand-made PNGs stay published: their URLs have been shared.
    for png in local.rglob("*.png"):
        (dest / png.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy(png, dest / png.parent.name)

    for f, text in pages.items():
        new = URL_RX.sub(lambda m: urls.get((m[1], m[2], m[3] or ""), m[0]), text)
        if new != text:
            f.write_text(new, encoding="utf-8")
