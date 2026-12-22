"""Reader for the columnar tables of the Rust `flatten` binary (export_v2 --tables).

Gives the same rows, order and values as load_matches + Data._flatten, without holding match dicts.
Small ints for the id columns; `key` stays a string (a categorical would reorder value_counts ties).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

TYPES = {"u8": "u1", "u16": "<u2", "u32": "<u4", "i32": "<i4", "i64": "<i8", "f64": "<f8"}


def read(directory: str | Path, ability_name) -> dict:
    """matches: light match dicts; pg, buys: the frames before the model columns;
    neutral_obs: key -> tiers in match order; meta: what the tables were built from."""
    directory = Path(directory)
    if not (directory / "meta.json").is_file():
        raise ValueError(f"{directory} has no meta.json (flatten did not finish): rebuild the tables")
    meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))

    def column(name: str, rows: int) -> np.ndarray:
        dtype = np.dtype(TYPES[name.rsplit(".", 1)[1]])
        path = directory / name
        size = path.stat().st_size if path.exists() else 0
        if size != rows * dtype.itemsize:
            raise ValueError(f"{path} has {size} bytes, expected {rows} values: rebuild the tables")
        return np.fromfile(path, dtype=dtype) if rows else np.empty(0, dtype=dtype)

    n, rows = meta["matches"], meta["player_games"]
    order = column("order.u32", n)
    ids = column("match_id.i64", n)[order]
    won_radiant = column("radiant_win.u8", n)[order].astype(bool)
    start = column("start_time.f64", n)[order]
    source = np.array(meta["sources"], dtype=object)[column("source.u8", n)[order]]
    matches = [{"match_id": i, "radiant_win": w, "start_time": None if t != t else t, "source": s}
               for i, w, t, s in zip(ids.tolist(), won_radiant.tolist(), start.tolist(), source.tolist())]

    old = (order.astype(np.int64)[:, None] * 10 + np.arange(10)).ravel()  # file row of each pg row
    new = np.empty(rows, dtype=np.int64)
    new[old] = np.arange(rows)
    mi = np.repeat(np.arange(n), 10)
    slot = column("slot.u8", rows)[old].astype(np.int16)
    radiant = slot < 128
    won = won_radiant[mi] == radiant
    pos = column("pos.u8", rows)[old]
    pos = np.where(pos == 0, np.nan, pos) if (pos == 0).any() else pos.astype(np.int64)

    def ragged(count: str, total: str) -> tuple[np.ndarray, np.ndarray]:
        """(start, length) in the value file for each pg row."""
        lengths = column(count, rows).astype(np.int64)
        starts = np.cumsum(lengths) - lengths
        if lengths.sum() != meta[total]:
            raise ValueError(f"{count} does not add up to {meta[total]}: rebuild the tables")
        return starts[old], lengths[old]

    def lists(spans, values: np.ndarray, names: dict, shared: bool) -> np.ndarray:
        out, cache = np.empty(rows, dtype=object), {}
        for i, (a, k) in enumerate(zip(spans[0].tolist(), spans[1].tolist())):
            codes = values[a:a + k].tolist()
            if shared:  # the same few item sets repeat: keep one list of each (never changed)
                key = tuple(codes)
                if key not in cache:
                    cache[key] = [names[c] for c in codes]
                out[i] = cache[key]
            else:
                out[i] = [names[c] for c in codes]
        return out

    keys = dict(enumerate(meta["keys"]))
    abil_ids = column("abil.i32", meta["abil"])
    abil_names = {a: ability_name(a) if a else None for a in np.unique(abil_ids).tolist()}
    neutral_spans = ragged("n_neutral.u16", "neutral")
    neutral_keys = column("neutral_key.u16", meta["neutral"])
    pg = pd.DataFrame({
        "pid": np.arange(rows, dtype=np.int32), "mid": ids[mi], "mi": mi.astype(np.int32), "slot": slot, "radiant": radiant,
        "hero": column("hero.i32", rows)[old].astype(np.int16), "pos": pos,
        "facet": column("facet.i32", rows)[old], "won": won,
        "abil": lists(ragged("n_abil.u16", "abil"), abil_ids, abil_names, False),
        "neutrals": lists(neutral_spans, neutral_keys, keys, True),
        "pre": lists(ragged("n_pre.u16", "pre"), column("pre_key.u16", meta["pre"]), keys, True),
        "source": source[mi]})
    del abil_ids

    # neutral observations in match order (the most common tier of a key is picked first-seen on a tie)
    starts, lengths = neutral_spans
    take = np.repeat(starts - (np.cumsum(lengths) - lengths), lengths) + np.arange(meta["neutral"])
    seen, tiers = neutral_keys[take], column("neutral_tier.u8", meta["neutral"])[take]
    neutral_codes = np.unique(seen)
    neutral_obs = {keys[c]: tiers[seen == c].tolist() for c in neutral_codes.tolist()}

    total = meta["buys"]
    code = column("buy_key.u16", total)
    keep = np.flatnonzero(~np.isin(code, neutral_codes))  # trackable: a neutral item is not reported
    pid = new[column("buy_pg.u32", total)[keep]]
    by_pid = np.argsort(pid, kind="stable")
    keep, pid = keep[by_pid], pid[by_pid]
    buys = pd.DataFrame({
        "pid": pid.astype(np.int32), "mid": ids[mi[pid]], "mi": mi[pid].astype(np.int32), "slot": slot[pid],
        "idx": column("buy_idx.u32", total)[keep].astype(np.int32),
        "key": np.array(meta["keys"], dtype=object)[code[keep]],
        "t": column("buy_t.f64", total)[keep], "radiant": radiant[pid], "won": won[pid],
        "lead": column("buy_lead.f64", total)[keep]})
    return {"matches": matches, "pg": pg, "buys": buys, "neutral_obs": neutral_obs, "meta": meta}
