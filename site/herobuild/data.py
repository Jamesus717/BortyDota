"""Shared helpers for the 7.42a hero page (build card, When to buy, in-depth tables).

Every herobuild module takes contract-shaped dicts (data contract v1.1, see site/contract_check.py) and
returns HTML strings. No module reads files except load() here. ΔW is the headline everywhere: win rate is
secondary context and is always shown smaller, after ΔW.
"""
from __future__ import annotations

import json
import os
from html import escape as e
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The stats folder is named after config/patch_window.json "name" (7.42a -> 742a), as pipeline/patch_day.py exports it.
PATCH = str(json.loads((ROOT / "config" / "patch_window.json").read_text(encoding="utf-8"))["name"])
STATS = ROOT / "web" / "public" / "stats"
REAL = STATS / PATCH.replace(".", "") / "all"
MOCK = ROOT / "site" / "mock" / "out" / PATCH.replace(".", "") / "all"

POS_NAME = {"all": "All roles", "1": "Carry", "2": "Mid", "3": "Offlane", "4": "Soft support", "5": "Hard support"}
POS_SHORT = {"all": "All", "1": "Pos 1", "2": "Pos 2", "3": "Pos 3", "4": "Pos 4", "5": "Pos 5"}
VERDICT_LABEL = {"helps": "Clearly helps", "hurts": "Clearly hurts", "unsure": "Not sure yet", "thin": "Too few games"}
VERDICT_MARK = {"helps": "✓", "hurts": "✗", "unsure": "~", "thin": "·"}  # colour is never the only signal
SOLID = 100   # verdicts need this many buys
HEADLINE_BUYS = 500  # a "best" pick needs this many: the top of a list of small samples is mostly luck
LIST_MIN_RATE = 10.0  # "helps most / least" hero lists: only heroes who buy the item in this % of games
NO_RATE = "No reliable buy rate for this item yet, so heroes who rarely buy it are not filtered out."
SHOWN = 30    # rows under this are hidden; a choice still listed with fewer games shows no win rate
FEW = '<span class="sub toofew">few games</span>'
NEW_SMALL = "New, small sample"  # not a buy rate: a new item's export rate divides by games that never report it
PATH_MIN_SHARE = 5.0   # "Best-supported" path must appear in 5%+ of this position's games (rare builds can't top the card)
ITEM_MIN_RATE = 5.0    # "Then, if…" items in the card need a 5%+ buy rate, same reason
THIN_ROLE = 300  # a role with fewer games is thin: muted tab, "numbers are rough" banner (the export's
#                  POSITION_SOLID_GAMES; its blocks say "sample": "thin" under it). The export makes a role block from
#                  POSITION_MIN_GAMES (100) games; which pos-N pages get their own data follows the blocks it wrote.


# Right after a <details data-wide-open>: wide screens open it while the page is parsed, not after first paint.
OPEN_WIDE = "<script>if(matchMedia('(min-width:601px)').matches)document.currentScript.previousElementSibling.open=true</script>"

def stats_dir() -> Path | None:
    """Real 7.42a export if present, else the mock, else None. DOTAWPA_STATS_742A overrides."""
    env = os.environ.get("DOTAWPA_STATS_742A")
    for p in ([Path(env)] if env else []) + [REAL, MOCK]:
        if (p / "meta.json").exists():
            return p
    if (STATS / "site.json").exists() or any(STATS.glob("*/all/meta.json")):  # stats, but none for this patch
        raise FileNotFoundError(f"No stats for patch {PATCH} (config/patch_window.json): {REAL} is missing. "
                                "Run the export first (docs/PATCH-DAY.md).")
    return None


def level_name(key: str, name: str) -> str:
    """All five Dagon levels share one name; lists need to tell them apart. The first is plain "Dagon"."""
    return f"Dagon {key.partition('_')[2]}" if key.startswith("dagon_") else "Dagon" if key == "dagon" else name


class Stats:
    """One loaded stats folder: meta, constants, index, and hero/item files on demand."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.meta = self._read("meta.json")
        global _count_words
        _count_words = ("game", "games") if self.meta.get("count_unit") == "games" else ("buy", "buys")
        self.const = self._read("constants.json")
        # site URLs use hyphens (/heroes/monkey-king/); the export's slug is the internal name (monkey_king)
        for h in (self.const.get("heroes") or {}).values():
            if h.get("slug"):
                h["slug"] = h["slug"].replace("_", "-")
        for key, it in (self.const.get("items") or {}).items():
            it["name"] = level_name(key, it.get("name"))
        self.index = self._read("index.json")
        self._new = {r.get("key") for r in self.index.get("items") or [] if r.get("is_new")}
        self._heroes: dict[str, dict] = {}
        self._item_heroes: dict | None = None

    def _read(self, rel: str) -> dict:
        return read_json(self.folder / rel)

    @property
    def mock(self) -> bool:
        return bool(self.meta.get("mock"))

    def hero(self, hero_id: str) -> dict | None:
        if hero_id not in self._heroes:
            p = self.folder / "heroes" / f"{hero_id}.json"
            self._heroes[hero_id] = read_json(p) if p.exists() else None
        return self._heroes[hero_id]

    def item_file(self, key: str) -> dict | None:
        """The item's file, with its best/worst heroes taken from the hero files (SOLID buys and up), so the lists
        agree with the full by-hero table. The file's own lists are kept where no hero file has the item."""
        p = self.folder / "items" / f"{key}.json"
        if not p.exists():
            return None
        item = read_json(p)
        rows, item["heroes_rare"] = common_rows([r for r in self.item_heroes(key)
                                                 if r["n"] >= SOLID and r.get("dw5") is not None])
        if rows:
            rows.sort(key=lambda r: -r["dw5"])
            item["heroes"] = {"best": rows[:5], "worst": rows[5:][::-1][:5]}
        return item

    def item_heroes(self, key: str) -> list[dict]:
        """Every hero's row for one item, all positions: {hero, n, dw5, lo, hi, wr, w0, buy_rate}.
        A new item has no buy_rate: its export rate divides by games that never report it."""
        if self._item_heroes is None:
            self._item_heroes = {}
            for p in sorted((self.folder / "heroes").glob("*.json")):
                block = ((self.hero(p.stem) or {}).get("positions") or {}).get("all") or {}
                for r in block.get("items") or []:
                    row = {k: r.get(k) for k in ("n", "dw5", "lo", "hi", "wr", "w0", "buy_rate")}
                    if self.is_new(r.get("key")):
                        row["buy_rate"] = None
                    row.update(hero=p.stem, n=r.get("n") or 0)
                    self._item_heroes.setdefault(r.get("key"), []).append(row)
        return self._item_heroes.get(key, [])

    # lookups -------------------------------------------------------------
    def is_new(self, key: str) -> bool:
        return key in self._new

    def item(self, key: str) -> dict:
        return self.const["items"].get(key) or {"name": key.replace("_", " ").title(), "img": "", "cost": 0,
                                                 "is_core": False, "is_neutral": False}

    def item_name(self, key: str) -> str:
        return self.item(key)["name"]

    def ability(self, key: str) -> dict:
        if key == "talent":
            return {"name": "Talent", "img": "", "is_talent": True}
        return self.const["abilities"].get(key) or {"name": key, "img": "", "is_talent": False}

    def hero_meta(self, hero_id: str) -> dict:
        return self.const["heroes"].get(hero_id, {})


def read_json(path: Path):
    """A stats or constants file, with hero 76 under the name the game shows. The data still has the old one."""
    return json.loads(path.read_text(encoding="utf-8").replace("Outworld Devourer", "Outworld Destroyer"))


def load() -> Stats | None:
    d = stats_dir()
    return Stats(d) if d else None


def common_rows(rows: list[dict]) -> tuple[list[dict], bool]:
    """(rows from heroes who buy the item in LIST_MIN_RATE% of games, False). A niche item no such hero has SOLID
    buys of keeps all its rows: (rows, True). Without any buy rate there is nothing to filter on."""
    if all(r.get("buy_rate") is None for r in rows):
        return rows, False
    common = [r for r in rows if (r.get("buy_rate") or 0) >= LIST_MIN_RATE and (r.get("n") or 0) >= SOLID
              and r.get("dw5") is not None]
    return (common, False) if common else (rows, True)


# --- verdicts and formatting -------------------------------------------------
def split_clear(rows: list[dict], k: int, clear) -> tuple[list[dict], list[dict], list[dict]]:
    """rows: best first. Returns the best k and worst k (worst first) of the clear rows, never a row twice,
    then the rows that are among the best or worst k of all rows but are not clear."""
    def ends(part: list[dict]) -> tuple[list[dict], list[dict]]:
        return part[:k], part[k:][::-1][:k]
    top, bottom = ends([r for r in rows if clear(r)])
    old_top, old_bottom = ends(rows)
    return top, bottom, [r for r in old_top + old_bottom if not clear(r)]


def close_group(count: int, why: str, table: str) -> str:
    """The closed "Too close to call (N)" group under best / worst tables. Empty when there is nothing in it."""
    if not count:
        return ""
    return f'<details class="xp"><summary>Too close to call ({count})</summary><p class="faint">{why}</p>{table}</details>'


def verdict(row: dict, val: str = "dw5", lo: str = "lo", hi: str = "hi") -> str:
    """helps / hurts / unsure / thin, from the likely range. Under SOLID buys there is no verdict."""
    n = row.get("n", 0) or 0
    if n < SOLID or row.get(lo) is None or row.get(hi) is None:
        return "thin"
    if row[lo] > 0:
        return "helps"
    if row[hi] < 0:
        return "hurts"
    return "unsure"


def signed(v: float | None, d: int = 1) -> str:
    """+1.4 / −2.5 (true minus sign). None -> an en dash."""
    if v is None:
        return "–"
    s = f"{abs(v):.{d}f}"
    if float(s) == 0:
        return f"{0:.{d}f}"
    return ("+" if v > 0 else "−") + s


_count_words = ("buy", "buys")


def count_word(n: int | None = None) -> str:
    """The word for an item row's n from the 7.42a export: "games" once meta.json has count_unit (n counts
    player-games), else "buys" (older data). Without n: the plural. Set by the last Stats loaded."""
    return _count_words[0 if n == 1 else 1]


def word_tag() -> dict:
    """{"word": "games"} for a row from the 7.42a export once its n counts player-games; {} for raw buys."""
    return {"word": count_word()} if count_word() != "buys" else {}


def plural(n: int, word: str) -> str:
    """"1 game", "1,200 games"."""
    return f"{n:,} {word[:-1] if n == 1 else word}"


def pct(v: float | None, d: int = 0) -> str:
    return "–" if v is None else f"{v:.{d}f}%"


def minute(v: float | None) -> str:
    return "–" if v is None else f"{round(v):d}m"


def edge(v: float) -> str:
    """A range end. One that would print as 0.0 gets a second decimal, so "+0.04 to +4.2" never reads like a range
    that touches zero."""
    return signed(v, 2 if v and round(v, 1) == 0 else 1)


def dwp(v: float | None, d: int = 1) -> str:
    """ΔW as shown on the site: "+1.8%" (percentage points of win chance). None -> an en dash."""
    return signed(v, d) if v is None else signed(v, d) + "%"


def dw_shown(v: float, d: int = 1) -> float:
    """The value a chip shows, as a number (rounded exactly as dwp rounds), so text built from it matches the chip."""
    return float(f"{v:.{d}f}")


def dw_edge(v: float) -> str:
    return edge(v) + "%"


def dw_range(lo: float, hi: float) -> str:
    """"+0.9% to +2.5%". Ends that would print the same at one decimal get two, so it never looks zero-width."""
    a, b = dw_edge(lo), dw_edge(hi)
    return f"{signed(lo, 2)}% to {signed(hi, 2)}%" if a == b else f"{a} to {b}"


def buy_minute(build: dict, row: dict) -> tuple[float | None, bool]:
    """(minute, is_average) to show for a row that counts some or all of an item's buys. The same buys as the item's
    own row: its middle (median) buy, the minute the When to buy charts show. Fewer or other buys: their average,
    which the page must say."""
    item = item_row(build, row["key"])
    if item and item.get("n") == row.get("n") and item.get("median_min") is not None:
        return item["median_min"], False
    return row.get("avg_min"), True


def buy_minute_text(build: dict, row: dict) -> str:
    m, avg = buy_minute(build, row)
    return minute(m) + (" avg" if avg and m is not None else "")


AVG_NOTE = ("“avg” is the average buy minute of only the buys counted there. A minute without it is the middle buy "
            "of all of them, as in When to buy.")
PATH_NOTE = ("“avg” is the average buy minute in games with that exact core order. When to buy shows the middle buy "
             "of all buys, so the two can differ.")


def minute_range(lo: int, hi: int | None) -> str:
    """A curve point's bin, from site.json build.curves.edges."""
    return f"{lo}+ min" if hi is None else f"{lo}-{hi} min"


def good_window(item: dict) -> dict:
    """The longest run of buy minutes whose whole ΔW range is above 0, counting only bins with SOLID buys.
    The export's own good_window also counts thinner bins, so it is only used when there are no bins."""
    timing = item.get("timing")
    if not any("n" in b for b in timing or []):
        return item.get("good_window") or {}
    best: list[dict] = []
    run: list[dict] = []
    for b in timing:
        if verdict(b) == "helps":
            run.append(b)
            if len(run) > len(best):
                best = list(run)
        else:
            run = []
    return {"from": best[0]["from"], "to": best[-1]["to"]} if best else {}


def dw_chip(row: dict, val: str = "dw5", lo: str = "lo", hi: str = "hi", big: bool = False) -> str:
    """The ΔW chip used everywhere: mark + signed value, class carries the verdict colour."""
    v = verdict(row, val, lo, hi)
    cls = "dwchip" + (" big" if big else "")
    title = VERDICT_LABEL[v]  # short: hundreds of chips per page; the key under the tabs explains ΔW once
    if v != "thin" and row.get(lo) is not None and row.get(hi) is not None:
        title += f", likely {dw_range(row[lo], row[hi])}"
    return (f'<span class="{cls} v-{v}" title="{e(title)}"><span class="vm vm-{v}" aria-hidden="true">{VERDICT_MARK[v]}</span>'
            f'<b class="num">{dwp(row.get(val))}</b><span class="sr">{e(VERDICT_LABEL[v])}</span></span>')


def item_icon(stats: Stats, key: str, size: int = 44, label: str | None = None) -> str:
    """label: the alt text when the name is written beside the icon ("" inside a link). Default: the name."""
    it = stats.item(key)
    alt = e(it["name"])
    if it.get("img"):
        return (f'<img class="iicon" src="{e(it["img"])}" alt="{alt if label is None else e(label)}" title="{alt}" width="{size}" '
                f'height="{round(size * 0.73)}" loading="lazy">')
    return f'<span class="iicon none" title="{alt}">{alt[:2]}</span>'


def ability_icon(stats: Stats, key: str, size: int = 32) -> str:
    ab = stats.ability(key)
    alt = e(ab["name"])
    if key == "talent":
        return f'<span class="aicon talent" title="Talent" style="width:{size}px;height:{size}px">T</span>'
    if ab.get("img"):
        return f'<img class="aicon" src="{e(ab["img"])}" alt="{alt}" title="{alt}" width="{size}" height="{size}" loading="lazy">'
    return f'<span class="aicon none" title="{alt}" style="width:{size}px;height:{size}px">{alt[:1]}</span>'


# --- build choices -------------------------------------------------------------
def positions(hero: dict) -> list[tuple[str, dict]]:
    """('all', build) first, then positions by games, most played first."""
    pos = hero.get("positions", {})
    rest = sorted(((k, v) for k, v in pos.items() if k != "all"), key=lambda kv: -kv[1].get("games", 0))
    return ([("all", pos["all"])] if "all" in pos else []) + rest


def role_games(stats: Stats, hero_id: str) -> dict[str, int]:
    """Games per role ('1'..'5') from index.json, including roles too thin for the export to have a block for."""
    for h in (getattr(stats, "index", None) or {}).get("heroes") or []:
        if str(h.get("id")) == str(hero_id):
            return {str(k): int(v or 0) for k, v in (h.get("positions") or {}).items()}
    return {}


def is_thin_role(pos: str, games) -> bool:
    return pos != "all" and (games or 0) < THIN_ROLE


def vs_entries(row: dict, side: str = "best", solid_only: bool = False) -> list[dict]:
    """An item row's vs.best / vs.worst (export_v2 vs_lists). Entries carry tier "thin" under SOLID buys
    against that enemy: low-sample, so show them muted or leave them out (solid_only)."""
    out = [v for v in ((row.get("vs") or {}).get(side) or []) if isinstance(v, dict) and v.get("hero") is not None]
    return [v for v in out if v.get("tier", "solid") == "solid"] if solid_only else out


def missing_roles(stats: Stats, hero_id: str, hero: dict) -> list[tuple[str, int]]:
    """Roles with games that the export has no block for (under its position_min_games), most played first. They get a
    page built from the all-roles data, clearly labelled; roles with 0 games get nothing."""
    have = (hero or {}).get("positions") or {}
    rows = [(p, g) for p, g in role_games(stats, hero_id).items() if g > 0 and p not in have and p in POS_NAME]
    return sorted(rows, key=lambda pg: -pg[1])


def default_position(hero: dict) -> str:
    """The most played position if it holds 60%+ of games, else 'all'."""
    ps = positions(hero)
    if len(ps) > 1 and ps[1][1].get("share", 0) >= 60:
        return ps[1][0]
    return "all"


def path_steps(p: dict) -> list[dict]:
    """Each step of a core order with this exact order's own numbers (the order's game count is every step's n)."""
    def at(name: str, i: int):
        seq = p.get(name) or []
        return seq[i] if i < len(seq) else None
    return [{"n": p.get("n", 0), "dw5": at("dw5", i), "lo": at("dw5_lo", i), "hi": at("dw5_hi", i)}
            for i in range(len(p.get("path") or []))]


def path_support(p: dict) -> tuple:
    """How well each step stands on its own evidence, never a sum of ΔWs: (steps that clearly help, the weakest
    step's lower bound, games). Bigger is better, compared in that order."""
    steps = path_steps(p)
    helps = sum(verdict(s) == "helps" for s in steps)
    weakest = min((s["lo"] for s in steps if s["lo"] is not None), default=float("-inf"))
    return helps, weakest, p.get("n", 0)


def path_share(build: dict, p: dict) -> float:
    """% of this position's games that took this path (export's share, else n / games)."""
    if p.get("share") is not None:
        return float(p["share"])
    g = build.get("games") or 0
    return 100.0 * p.get("n", 0) / g if g else 0.0


def eligible_path(build: dict, p: dict) -> bool:
    """Guard for "Best-supported": 100+ games AND 5%+ of the position's games."""
    return p.get("n", 0) >= SOLID and path_share(build, p) >= PATH_MIN_SHARE


def best_path(build: dict) -> dict | None:
    """Best-supported 3-item path among eligible paths (100+ games, 5%+ pick share, every step with a range): most
    steps that clearly help, then the highest weakest-step lower bound, then games. Then 2-item paths; if nothing
    qualifies, the most played path (so a rare high-ΔW build never tops the card). Step ΔWs are never summed."""
    paths = build.get("core_builds", [])
    for length in (3, 2):
        ok = [p for p in paths if len(p["path"]) == length and eligible_path(build, p)
              and all(verdict(s) != "thin" for s in path_steps(p))]
        if ok:
            return max(ok, key=path_support)
    return most_played_path(build)


def page_path(build: dict, pos: str) -> dict | None:
    """The core order a build page shows: best_path, or None for a thin role or an order with under SHOWN games."""
    path = best_path(build)
    most = most_played_path(build)
    if not path or not path.get("path") or (most or path)["n"] < SHOWN or is_thin_role(pos, build.get("games")):
        return None
    return path


def most_played_path(build: dict) -> dict | None:
    """Strictly the path with the most games. 3-item paths first, but if the top 3-item path has under SHOWN games
    and a 2-item path has more, use the 2-item path (thin early data: 2 items with 40 games beat 3 with 4)."""
    paths = build.get("core_builds", [])
    if not paths:
        return None
    key = lambda p: p["n"]  # noqa: E731
    threes = [p for p in paths if len(p["path"]) == 3]
    twos = [p for p in paths if len(p["path"]) == 2]
    top3 = max(threes, key=key) if threes else None
    top2 = max(twos, key=key) if twos else None
    if top3 and (top3["n"] >= SHOWN or not top2 or top2["n"] <= top3["n"]):
        return top3
    return top2 or top3 or max(paths, key=key)  # odd lengths (e.g. a 1-item path) still count


def modal_levels(build: dict, upto: int = 16) -> list[str]:
    """Most common pick at each level 1..upto from by_level (used when no exact skill order has enough games).
    Stops at the first level with no data."""
    out = []
    by = {lv.get("level"): lv for lv in (build.get("skill_builds") or {}).get("by_level") or []}
    for lvl in range(1, upto + 1):
        picks = (by.get(lvl) or {}).get("picks") or []
        if not picks:
            break
        out.append(max(picks, key=lambda p: p.get("share", 0))["ability"])
    return out


def item_row(build: dict, key: str) -> dict | None:
    return next((r for r in build.get("items", []) if r["key"] == key), None)


def situational(build: dict, stats: Stats, exclude: set[str], limit: int = 15) -> list[dict]:
    """Core-eligible items not in the main path, n >= SHOWN, sorted by ΔW (verdicted first)."""
    rows = [r for r in build.get("items", []) if r["key"] not in exclude and stats.item(r["key"]).get("is_core")
            and r["n"] >= SHOWN]
    rank = {"helps": 0, "unsure": 1, "hurts": 2, "thin": 3}
    rows.sort(key=lambda r: (rank[verdict(r)], -(r.get("dw5") or 0)))
    return rows[:limit]


def repeat_note(paths: list[dict | None]) -> str:
    """Why a build lists Aghanim's Scepter more than once, when one does; else ""."""
    if any(p and p["path"].count("ultimate_scepter") > 1 for p in paths):
        return "Alchemist can give an Aghanim's Scepter to a teammate, so the repeat buys here are real."
    return ""


def parts_note(meta: dict | None) -> str:
    """Plain-text line on how parts built straight into a bigger item are counted (meta.collapse_parts), else ""."""
    cp = (meta or {}).get("collapse_parts") or {}
    secs = cp.get("within_s")
    if not secs:
        return ""
    mins = secs / 60
    span = f"within {mins:g} minute{'s' if mins != 1 else ''}" if secs % 60 == 0 else f"within {secs} seconds"
    return (f"Parts built straight into a bigger item (nothing else bought in between, {span}) count as the bigger "
            "item, e.g. Sange right before Sange and Yasha. Parts held while buying other items stay their own step.")
