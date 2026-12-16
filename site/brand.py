"""The brand in one place: name, short name, spaced name, slogan, live domain and legacy domain.

Everything reads site/site_config.json, so a rename (SecretStats -> BortyDota, 2026-12-16)
or a domain move is a config change, not a code hunt. functions/_lib/brand.ts reads the same keys for the Functions.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

CONFIG = json.loads((Path(__file__).resolve().parent / "site_config.json").read_text(encoding="utf-8"))

NAME: str = CONFIG["name"]                                   # "BortyDota": titles, og:site_name, wordmark, guide titles
SHORT_NAME: str = CONFIG.get("short_name") or NAME            # the web manifest's home-screen label
BRAND_SPACED: str = CONFIG.get("brand_spaced") or NAME        # "Borty Dota": where the space reads better (intro, prose)
SLOGAN: str = CONFIG.get("slogan") or ""
DOMAIN: str = urlparse(CONFIG["base_url"]).netloc             # the live host shown on share cards and guide files
LEGACY_DOMAIN: str = CONFIG.get("legacy_domain") or ""        # the old brand's domain: 301s here once the move is live

_TAIL = re.compile(r"^(.+?)([A-Z][a-z]+)$")


def split(name: str = NAME) -> tuple[str, str]:
    """The wordmark's two halves: a light head and a heavy yellow tail.
    'BortyDota' -> ('Borty', 'Dota'); 'Borty Dota' -> ('Borty', 'Dota'); 'SecretStats' -> ('Secret', 'Stats').
    One word with no second capital stays whole: ('Borty', '')."""
    if " " in name.strip():
        head, _sp, tail = name.strip().rpartition(" ")
        return head, tail
    m = _TAIL.match(name)
    return (m.group(1), m.group(2)) if m else (name, "")
