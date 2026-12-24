"""Paths, loaded settings and constants shared by build_site and the sitekit modules."""
from __future__ import annotations

from datetime import date
import html
import json
import os
from pathlib import Path

import brand
from herobuild import data as hb
import share_card


ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
SITE = ROOT / "site"
STATS = Path(os.environ.get("DOTAWPA_SITE_STATS", ROOT / "web" / "public" / "stats" / "site.json"))
HERO_CONSTANTS = DATA_DIR / "constants" / "heroes.json"
DRAFT = Path(os.environ.get("DOTAWPA_DRAFT", ROOT / "web" / "public" / "stats" / "draft.json"))
MATCHUPS_PATH = Path(os.environ.get("DOTAWPA_MATCHUPS", ROOT / "web" / "public" / "stats" / "matchups.json"))
BLURBS_PATH = SITE / "blurbs.json"
ROLES_PATH = ROOT / "config" / "hero_roles.json"  # committed OpenDota role tags, so CI and fresh clones need no data/
FONTS = ROOT / "web" / "node_modules"
FONT_FILES = [
    "@fontsource-variable/unbounded/files/unbounded-latin-wght-normal.woff2",
    "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-400-normal.woff2",
    "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-500-normal.woff2",
    "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-600-normal.woff2",
]
ATTR = {"str": "strength", "agi": "agility", "int": "intelligence", "all": "universal"}
PHASES = [("0-10m", "0 to 10 min"), ("10-20m", "10 to 20 min"), ("20-30m", "20 to 30 min"), ("30m+", "30 min +")]
STATES = [("losing", "When behind"), ("even", "When even"), ("favored", "When ahead")]
LABEL = {"helps": "Clearly helps", "hurts": "Clearly hurts", "unsure": "Not sure yet", "thin": "Too few games"}

e = html.escape
cfg = json.loads((SITE / "site_config.json").read_text(encoding="utf-8"))
S = json.loads(STATS.read_text(encoding="utf-8"))
MIN = S["totals"]["min_support"]
BASE = (os.environ.get("DOTAWPA_BASE_URL") or cfg["base_url"]).rstrip("/")  # the one place the site address lives
NAME = brand.NAME  # BortyDota (site/brand.py reads site_config.json: name, short_name, brand_spaced, domains)
TODAY = date.today().isoformat()
FRESHNESS_CONFIG = ROOT / "config" / "freshness.json"
DEFAULT_STALE_DAYS = 14
BLURBS = json.loads(BLURBS_PATH.read_text(encoding="utf-8")) if BLURBS_PATH.exists() else {}
HERO_ROLES = json.loads(ROLES_PATH.read_text(encoding="utf-8")) if ROLES_PATH.exists() else {"roles": [], "heroes": {}}
ITEM_BLURBS_PATH = SITE / "item_blurbs.json"
ITEM_BLURBS = json.loads(ITEM_BLURBS_PATH.read_text(encoding="utf-8")) if ITEM_BLURBS_PATH.exists() else {}
CURRENT = ' aria-current="page"'  # kept out of f-strings for Python < 3.12
MYTH_GAP = 1.0    # win rate points from average before an item counts as over/underrated
HOME_SKIP = frozenset({"soul_booster", "bfury"})  # Borty: too familiar for the home page; /items/ keeps them
MYTH_BUYS = 300   # solid samples only (wpa_breakdown.SOLID_BUYS): a wide range isn't "no gain", just noise
HOME_MIN_BUYS = hb.HEADLINE_BUYS  # home page lists (top board, at a glance, win rate lies): only well-sampled items can rank there
MATCHUP_ROWS = 5  # best and worst this many each
MATCHUP_LABEL = {"helps": "Clearly good", "hurts": "Clearly bad", "unsure": "Not sure yet"}
ORDINAL = {"1": "1st", "2": "2nd", "3": "3rd"}
DW5 = "ΔW 5 min"
CARD_W, CARD_H = share_card.W, share_card.H


GLOSSARY_PATH = "/glossary/"
PRIVACY_PATH = "/privacy/"
CF_TOKEN = (cfg.get("cf_analytics_token") or "").strip()
COUNTER_PATH = "/counter/"
COUNTER_MAX = 5    # enemy heroes you can pick
COUNTER_ROWS = 10  # heroes shown in the answer


ITEM_TIER_LIST_PATH = "/tier-list/"
