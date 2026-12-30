"""T9 parity: the Python snapshot builder, the golden file and (when built) the
Rust builder agree byte for byte on a SYNTHETIC fixture (tests/golden/fixture;
regenerate with tests/golden/make_synthetic.py, no real match data involved).

The Rust half runs when RUST_SNAPSHOTS_BIN points at the binary, or
rust/target/release/snapshots exists; otherwise it is skipped.
"""
import csv
import io
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"
FIXTURE = GOLDEN / "fixture"
RUST_BIN = Path(os.environ.get("RUST_SNAPSHOTS_BIN") or ROOT / "rust" / "target" / "release" / "snapshots")


def run_python(out: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "pipeline" / "build_snapshots_stream.py"),
                    "--matches-dir", str(FIXTURE / "matches"), "--constants-dir", str(FIXTURE / "constants"),
                    "--output", str(out / "snapshots.csv"), "--manifest", str(out / "manifest.jsonl")],
                   check=True, capture_output=True, cwd=ROOT)


def test_python_matches_golden(tmp_path):
    run_python(tmp_path)
    assert (tmp_path / "snapshots.csv").read_bytes() == (GOLDEN / "snapshots.csv").read_bytes()


@pytest.mark.skipif(not RUST_BIN.exists(), reason="Rust snapshot builder not built")
def test_rust_matches_python_bytes(tmp_path):
    py, rs = tmp_path / "py", tmp_path / "rs"
    py.mkdir()
    rs.mkdir()
    run_python(py)
    subprocess.run([str(RUST_BIN), "--matches-dir", str(FIXTURE / "matches"),
                    "--constants-dir", str(FIXTURE / "constants"), "--config", str(ROOT / "config" / "phase1.json"),
                    "--output", str(rs / "snapshots.csv"), "--manifest", str(rs / "manifest.jsonl")],
                   check=True, capture_output=True, cwd=ROOT)
    assert (rs / "snapshots.csv").read_bytes() == (py / "snapshots.csv").read_bytes()
    assert (rs / "manifest.jsonl").read_bytes() == (py / "manifest.jsonl").read_bytes()
    if Path("/dev/fd").is_dir():  # full_run.sh pipes the rows into snap2mat through /dev/fd/3
        piped = subprocess.run([str(RUST_BIN), "--matches-dir", str(FIXTURE / "matches"),
                                "--constants-dir", str(FIXTURE / "constants"),
                                "--config", str(ROOT / "config" / "phase1.json"),
                                "--output", "/dev/fd/2", "--manifest", str(rs / "piped.jsonl")],
                               check=True, capture_output=True, cwd=ROOT).stderr
        assert (py / "snapshots.csv").read_bytes() in piped


def build_state_rows(requests: Path, out: Path, *source: str) -> None:
    subprocess.run([str(RUST_BIN), "--requests", str(requests), *source,
                    "--constants-dir", str(FIXTURE / "constants"), "--config", str(ROOT / "config" / "phase1.json"),
                    "--output", str(out)], check=True, capture_output=True, cwd=ROOT)


@pytest.mark.skipif(not RUST_BIN.exists(), reason="Rust snapshot builder not built")
def test_rust_state_rows_match_python_at_custom_times(tmp_path):
    from build_snapshots import build_match_rows, fieldnames
    from state_rows import StateRows

    names = [n for n in fieldnames() if not n.startswith("ability_")]
    expected, lines = {}, []
    for path in sorted((FIXTURE / "matches").glob("*.json")):
        match = json.loads(path.read_text(encoding="utf-8"))
        end = match["duration"]
        # 0, last second, past the last minute-grid point, off-grid, duplicates, outside the game; unsorted
        asked = [end - 1, 0, 0, 61, 61, 59, 60, end // 60 * 60, min(end // 60 * 60 + 1, end - 1),
                 299, 137, end, end + 300, -5]
        rows = build_match_rows(match, current_patch=61, ranked_lobby=7, ranked_game_mode=22, timestamps=asked)
        expected[match["match_id"]] = rows
        lines.append(f"{match['match_id']} " + " ".join(map(str, asked)))
    requests = tmp_path / "requests.txt"
    requests.write_text("\n".join(lines + ["123 0 60"]) + "\n")  # 123: no such match
    build_state_rows(requests, tmp_path / "rows", "--matches-dir", str(FIXTURE / "matches"))

    state = StateRows(tmp_path / "rows")
    assert sorted(state._index) == sorted(expected)
    for match_id, rows in expected.items():
        want = io.StringIO(newline="")
        writer = csv.DictWriter(want, fieldnames=names, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        times, chunk = state.read(match_id)
        assert state._header + chunk == want.getvalue().encode()
        assert times == [r["snapshot_time"] for r in rows]
        frame = state.frame([chunk], times)
        pd.testing.assert_frame_equal(frame, pd.DataFrame(rows)[names].astype(float),
                                      check_dtype=False, check_exact=True)

    # the same rows when read from a .tar.zst chunk
    subprocess.run(["tar", "--zstd", "-cf", str(tmp_path / "c.tar.zst"), "-C", str(FIXTURE), "matches"], check=True)
    build_state_rows(requests, tmp_path / "tar", "--chunk", str(tmp_path / "c.tar.zst"))
    packed = StateRows(tmp_path / "tar")
    assert all(packed.read(m) == state.read(m) for m in expected)

    # one zstd frame per match reads back the same, also several matches at once
    build_state_rows(requests, tmp_path / "zst", "--matches-dir", str(FIXTURE / "matches"), "--compress")
    small = StateRows(tmp_path / "zst")
    both = [(state.read(m), small.read(m)) for m in expected]
    times = [t for (_, _), (ts, _) in both for t in ts]
    pd.testing.assert_frame_equal(small.frame([c for _, (_, c) in both], times),
                                  state.frame([c for (_, c), _ in both], times), check_exact=True)
    assert (tmp_path / "zst/rows.csv").stat().st_size < (tmp_path / "rows/rows.csv").stat().st_size


@pytest.mark.skipif(not RUST_BIN.exists(), reason="Rust snapshot builder not built")
def test_scoring_from_state_rows_and_clear_errors(tmp_path, monkeypatch):
    import score_wpa
    from state_rows import StateRows, write_requests

    matches, actions = {}, []
    for path in sorted((FIXTURE / "matches").glob("*.json")):
        match = json.loads(path.read_text(encoding="utf-8"))
        match_id, duration = match["match_id"], match["duration"]
        matches[match_id] = match
        actions.append({"action_id": f"{match_id}-a", "match_id": match_id, "team": "dire",
                        "purchase_time": 30, "start_state_time": 17, "end_state_time": duration - 1,
                        "match_duration": duration})
    actions = pd.DataFrame(actions)
    write_requests(actions, tmp_path / "requests.txt")
    build_state_rows(tmp_path / "requests.txt", tmp_path / "rows", "--matches-dir", str(FIXTURE / "matches"))
    state = StateRows(tmp_path / "rows")
    state.check(actions)

    monkeypatch.setattr(score_wpa, "calibrated_probabilities",  # any row-wise stand-in for the model
                        lambda f, a: ((f["gold_total_diff"] + f["xp_r0"] + f["snapshot_time"]) % 997 / 997).to_numpy())
    kwargs = dict(current_patch=61, ranked_lobby=7, ranked_game_mode=22, artifact={},
                  model_artifact="m", batch_rows=6)
    groups = [(m, actions[actions["match_id"] == m]) for m in matches]
    python = score_wpa.score_matches_batched(((matches[m], a) for m, a in groups), **kwargs)
    assert score_wpa.score_matches_batched(groups, state_rows=state, **kwargs) == python

    with pytest.raises(ValueError, match="other times"):
        state.check(actions.assign(start_state_time=18))
    with pytest.raises(ValueError, match="missing for match 123"):
        state.check(actions.assign(match_id=123))


FLATTEN = RUST_BIN.with_name("flatten")


def export_dataset(tmp_path: Path) -> tuple[Path, Path]:
    """The golden fixture's matches, copied 40 times and filled with what the exporter reads
    (abilities, neutrals, missing positions, item buys, matches the filters drop). Synthetic only."""
    from test_export_v2 import write_dataset

    rnd = random.Random(7)
    base = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((FIXTURE / "matches").glob("*.json"))]
    shop = ["magic_wand", "black_king_bar", "sange", "sange_and_yasha", "blink", "tango", "recipe_sange",
            "ocean_heart", "starforge", "not_an_item"]
    matches = []
    for copy in range(40):
        for i, original in enumerate(base):
            m = json.loads(json.dumps(original))
            m["match_id"] = 1000 + copy * 4 + i
            m["start_time"] = 1_800_000_000 + copy * 4 + i
            if copy % 3 == 0:
                del m["source"]  # an OpenDota parse
            for p in m["players"]:
                p["hero_id"] = (p["hero_id"] - 1) % 10 + 1
                p["hero_variant"] = rnd.randrange(2)
                p["ability_upgrades_arr"] = [rnd.choice([0, 100, 100, 101, 102, 103, 500, 999]) for _ in range(12)]
                p["neutral_item_history"] = [{"time": rnd.randrange(2400), "item_neutral": rnd.choice(
                    ["ocean_heart", "keen_optic"])} for _ in range(rnd.randrange(3))]
                p["purchase_log"] += [{"time": rnd.randrange(-60, 1200), "key": rnd.choice(shop)} for _ in range(6)]
                p["purchase_log"] += [{"time": -20, "key": "magic_wand"}, {"time": 800, "key": "sange"},
                                      {"time": 830, "key": "sange_and_yasha"}]
                if copy % 5 == 0 and p["player_slot"] < 128:
                    p["position"] = None  # fallback rule
            matches.append(m)
    matches[5]["radiant_win"] = None
    matches[6]["players"] = matches[6]["players"][:9]
    data, config = write_dataset(tmp_path, matches)
    items = json.loads((data / "constants" / "items.json").read_text(encoding="utf-8"))
    for n, key in enumerate(["sange", "sange_and_yasha", "blink", "starforge", "keen_optic", "recipe_sange"]):
        items[key] = {"id": 200 + n, "dname": key, "cost": 2100, "img": "/i.png",
                      "created": key not in ("blink", "keen_optic"),
                      "components": ["sange"] if key == "sange_and_yasha" else None}
    (data / "constants" / "items.json").write_text(json.dumps(items), encoding="utf-8")
    (config / "phase1.json").write_text(json.dumps({"core_items": {"include": ["blink"]}}), encoding="utf-8")
    window = json.loads((config / "patch_window.json").read_text(encoding="utf-8"))
    window |= {"new_items": ["starforge"], "max_start_time": 1_800_000_000 + 150}  # the last matches drop out
    (config / "patch_window.json").write_text(json.dumps(window), encoding="utf-8")
    wp = pd.read_csv(data / "wpa" / "minute_wp.csv")
    wp["p_radiant"] = (wp["p_radiant"] + wp["match_id"] % 13 / 100).round(4)
    wp[wp["match_id"] != 1007].to_csv(data / "wpa" / "minute_wp.csv", index=False)  # one match unscored
    return data, config


@pytest.mark.skipif(not FLATTEN.exists(), reason="Rust flatten not built")
def test_export_from_rust_tables_equals_default(tmp_path):
    import export_v2 as ev

    data, config = export_dataset(tmp_path)
    # chunks hold the files in any order: pack them in reverse name order
    names = sorted((p.name for p in (data / "matches").glob("*.json")), reverse=True)
    (tmp_path / "chunks").mkdir()
    subprocess.run(["tar", "--zstd", "-cf", str(tmp_path / "chunks" / "c.tar.zst"), "-C", str(data / "matches"),
                    *names], check=True)
    (tmp_path / "chunks" / "list.txt").write_text("\n".join(names), encoding="utf-8")
    default = ev.Data(data, config)
    assert len(default.matches) == 147 and default.collapsed and default.neutral_keys
    ev.export(data, tmp_path / "out", config)
    for n, source in enumerate((("--matches-dir", data / "matches"), ("--chunks-dir", tmp_path / "chunks"))):
        tables = tmp_path / f"tables{n}"
        subprocess.run([str(FLATTEN), *map(str, source), "--constants-dir", str(data / "constants"),
                        "--config", str(config), "--wp", str(data / "wpa" / "minute_wp.csv"),
                        "--out", str(tables)], check=True, capture_output=True)
        flat = ev.Data(data, config, tables)
        for name in ("pg", "buys"):  # same values; the tables path uses smaller ints
            pd.testing.assert_frame_equal(getattr(flat, name), getattr(default, name), check_dtype=False,
                                          check_index_type=False, check_exact=True)
        for attr in ("neutral_tier", "neutral_keys", "position_agree", "collapsed"):
            assert getattr(flat, attr) == getattr(default, attr), attr
        out = tmp_path / f"out{n}"
        ev.export(data, out, config, tables=tables)
        files = sorted(p.relative_to(out) for p in out.rglob("*.json"))
        assert files == sorted(p.relative_to(tmp_path / "out") for p in (tmp_path / "out").rglob("*.json"))
        for rel in files:
            got, want = ((root / rel).read_text(encoding="utf-8") for root in (out, tmp_path / "out"))
            if rel.name == "meta.json":
                got, want = ({**json.loads(t), "generated": None} for t in (got, want))
            assert got == want, rel
    (config / "patch_window.json").write_text(json.dumps({"min_start_time": 0}), encoding="utf-8")
    with pytest.raises(SystemExit, match="run flatten again"):
        ev.Data(data, config, tmp_path / "tables0")


@pytest.mark.skipif(not FLATTEN.exists(), reason="Rust flatten not built")
def test_flatten_fails_when_a_wp_match_has_no_file(tmp_path):
    import export_v2 as ev

    data, config = export_dataset(tmp_path)  # holds matches the window and other filters drop
    tables = tmp_path / "tables"
    command = [str(FLATTEN), "--matches-dir", str(data / "matches"), "--constants-dir", str(data / "constants"),
               "--config", str(config), "--wp", str(data / "wpa" / "minute_wp.csv"), "--out", str(tables)]
    subprocess.run(command, check=True, capture_output=True)  # dropped by a filter is not missing
    assert json.loads((tables / "meta.json").read_text(encoding="utf-8"))["matches"] == 147

    (data / "matches" / "1000.json").unlink()
    (data / "matches" / "1001.json").write_text("{half a file", encoding="utf-8")
    failed = subprocess.run(command, capture_output=True, text=True)
    assert failed.returncode != 0 and "2 of 159" in failed.stderr and "[1000, 1001]" in failed.stderr
    assert not (tables / "meta.json").exists()
    with pytest.raises(ValueError, match="rebuild the tables"):
        ev.Data(data, config, tables)


SNAP2MAT = RUST_BIN.with_name("snap2mat")


@pytest.mark.skipif(not SNAP2MAT.exists(), reason="Rust snap2mat not built")
def test_holdout_check_matrix_matches_normal_mode(tmp_path, monkeypatch):
    from functools import partial

    import numpy as np
    import crossfit_wpa
    import holdout_check as h
    import matrix_store

    # Known difference (docs/rust-port.md): LightGBM pre-filters rare features for an array but not for a
    # streamed Sequence. It only shows on data this small, so both modes switch it off here.
    for module in (crossfit_wpa, matrix_store):
        monkeypatch.setattr(module, "LGBMClassifier", partial(module.LGBMClassifier, feature_pre_filter=False))

    sys.path.insert(0, str(GOLDEN))
    from make_synthetic import match

    (tmp_path / "matches").mkdir()
    for seed in range(100, 180):  # distinct games: repeated ones put every value on a tree split
        m = match(seed, 5 + seed % 30)
        (tmp_path / "matches" / f"{m['match_id']}.json").write_text(json.dumps(m), encoding="utf-8")
    ids = [9000000000 + seed for seed in range(100, 180)]
    csv_path, matrix = tmp_path / "snapshots.csv", tmp_path / "matrix"
    subprocess.run([str(RUST_BIN), "--matches-dir", str(tmp_path / "matches"),
                    "--constants-dir", str(FIXTURE / "constants"), "--output", str(csv_path),
                    "--manifest", str(tmp_path / "manifest.jsonl")], check=True, capture_output=True, cwd=ROOT)
    subprocess.run([str(SNAP2MAT), "--snapshots", str(csv_path), "--out", str(matrix)], check=True,
                   capture_output=True)
    (tmp_path / "live.csv").write_text("match_id\n" + "".join(f"{i}\n" for i in ids[::2]))

    saved, summarise = [], h.summarise
    monkeypatch.setattr(h, "summarise", lambda frame, y, p: (saved.append(p), summarise(frame, y, p))[1])
    results = []
    for source in (["--snapshots", str(csv_path)], ["--matrix", str(matrix)]):
        out = tmp_path / f"{source[0][2:]}.json"
        monkeypatch.setattr(sys, "argv", ["holdout_check", *source, "--production-minutes", str(tmp_path / "live.csv"),
                                          "--out", str(out), "--trees", "10", "--jobs", "2", "--bootstrap", "20"])
        assert h.main() == 0
        results.append(json.loads(out.read_text(encoding="utf-8")))
    normal, streamed = results
    assert streamed["games"] == normal["games"] and normal["games"]["held_out"] == 8
    # limits and why: docs/rust-port.md, "Holdout check with --matrix"
    for name, model in normal["models"].items():
        for kind in ("row_weighted", "match_balanced"):
            assert streamed["models"][name][kind] == pytest.approx(model[kind], abs=0.002), (name, kind)
    for want, got in zip(saved[:2], saved[2:]):
        assert np.mean(np.abs(got - want) > 0.005) <= 0.01


@pytest.mark.skipif(not SNAP2MAT.exists(), reason="Rust snap2mat not built")
def test_compressed_matrix_reads_back_exactly(tmp_path):
    import numpy as np
    import pandas as pd
    from matrix_store import MatrixStore
    from state_rows import EXACT_FLOATS

    sys.path.insert(0, str(GOLDEN))
    from make_synthetic import match

    (tmp_path / "matches").mkdir()
    for seed in range(100, 300):
        m = match(seed, 20 + seed % 30)
        (tmp_path / "matches" / f"{m['match_id']}.json").write_text(json.dumps(m), encoding="utf-8")
    csv_path, matrix = tmp_path / "snapshots.csv", tmp_path / "matrix"
    subprocess.run([str(RUST_BIN), "--matches-dir", str(tmp_path / "matches"),
                    "--constants-dir", str(FIXTURE / "constants"), "--output", str(csv_path),
                    "--manifest", str(tmp_path / "manifest.jsonl")], check=True, capture_output=True, cwd=ROOT)
    subprocess.run([str(SNAP2MAT), "--snapshots", str(csv_path), "--out", str(matrix)], check=True,
                   capture_output=True)

    store = MatrixStore(matrix)
    csv = pd.read_csv(csv_path, low_memory=False, **EXACT_FLOATS)
    assert store.n_rows == len(csv) > store.block_rows  # more than one block
    # the float32 values of the old uncompressed X.f32: the CSV number as float64, then narrowed
    want = np.stack([csv[c].to_numpy(dtype=np.float64).astype(np.float32) for c in store.feature_columns], axis=1)
    plain = subprocess.run(["zstd", "-dcq", str(matrix / "X.f32.zst")], stdout=subprocess.PIPE, check=True).stdout
    np.testing.assert_array_equal(np.frombuffer(plain, dtype="<f4"), want.ravel())
    # what cross-fit asks for: any rows, any order
    rows = np.random.default_rng(0).permutation(len(csv))[:len(csv) // 2]
    for picked in (np.arange(len(csv)), np.sort(rows), rows, rows[:1], np.array([len(csv) - 1])):
        got = store.frame(picked)
        np.testing.assert_array_equal(got[store.feature_columns].to_numpy(dtype=np.float32), want[picked])
        for column in set(store.meta_columns) - set(store.feature_columns):
            np.testing.assert_array_equal(got[column].to_numpy(), csv[column].to_numpy(dtype=np.int64)[picked])


ACTIONS = RUST_BIN.with_name("actions")


def actions_dataset(tmp_path: Path) -> Path:
    """The golden matches with items.json, a split plan and one purchase case per player. Synthetic only."""
    data = tmp_path / "data"
    (data / "matches").mkdir(parents=True)
    (data / "constants").mkdir()
    for path in (FIXTURE / "constants").glob("*.json"):
        (data / "constants" / path.name).write_bytes(path.read_bytes())

    def item(item_id, dname, **extra):
        return {"id": item_id, "dname": dname, "cost": 2100, "created": True, **extra}

    items = {"blink": item(1, "Blink Dagger", created=False), "sange": item(29, "Sange"),
             "yasha": item(42, 'Yasha, "the" blade \u00e9'), "flask": item(50, "Salve", qual="consumable"),
             "sange_and_yasha": item(36, "", components=["sange", "yasha"]),
             "big_blade": item(37, "Two steps up", components=["sange_and_yasha"]),
             "ultimate_scepter_2": item(38, "Used up at once")}
    (data / "constants" / "items.json").write_text(json.dumps(items), encoding="utf-8")

    base = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((FIXTURE / "matches").glob("*.json"))]
    first, second = base[0], base[1]
    cases = [  # (purchases, inventory snapshots as (time, inventory, backpack))
        ([(100, "sange"), (230, "sange_and_yasha")], [(60, [], []), (120, [29], []), (240, [36], [])]),  # upgraded
        ([(50, "blink"), (50, "sange")], [(60, [1, 29], [])]),                  # tied
        ([(130, "blink")], [(60, [1], []), (180, [1], [])]),                    # already held
        ([(100, "blink")], [(120, [29], [])]),                                  # never seen
        ([(60, "yasha")], [(200, [], [42]), (260, [], [42]), (320, [], [])]),   # late, then unknown exit
        (None, [(60, [1], [])]),                                                # no purchase log
        ([(-10, "blink"), (10, "flask"), (9999, "sange")], [(60, [1], [])]),    # nothing qualifies
        ([(first["duration"] - 5, "blink")], [(first["duration"], [1], [])]),   # seen after the end
        ([(100, "blink")], [(120, [1], []), (180, [1], [])]),                   # kept to the end
        ([(100, "blink")], []),                                                 # no snapshots
    ]
    teams = first["metadata"]["data"]["metadata"]["teams"]
    for player, meta, (buys, snaps) in zip(first["players"], teams[0]["players"] + teams[1]["players"], cases):
        player["purchase_log"] = None if buys is None else [{"time": t, "key": k} for t, k in buys]
        meta["inventory_snapshot"] = [{"game_time": t, "item_id": i, "backpack_item_id": b} for t, i, b in snaps]
    base[2]["lobby_type"] = 0  # skipped: not ranked
    del base[3]["metadata"]["data"]["metadata"]["teams"][0]["players"][0]["inventory_snapshot"]  # invalid
    later = json.loads(json.dumps(second)) | {"match_id": 9000000005, "start_time": second["start_time"] + 9000}
    for match in [*base, later]:
        (data / "matches" / f"{match['match_id']}.json").write_text(json.dumps(match), encoding="utf-8")
    plan = {"calibration_cutoff": [second["start_time"], 0], "test_cutoff": [later["start_time"], 0]}
    (data / "split_plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return data


def run_actions(data: Path, out: Path, command: list, *source: str, cwd: Path = ROOT):
    return subprocess.run([*map(str, command), *map(str, source), "--constants-dir", str(data / "constants"),
                           "--split-plan", str(data / "split_plan.json"), "--output", str(out / "actions.csv"),
                           "--diagnostics", str(out / "diagnostics.json")], capture_output=True, text=True, cwd=cwd)


def outputs(out: Path) -> tuple[bytes, bytes]:
    """Both files; only the clock is masked."""
    diagnostics = re.sub(rb'"generated_at": "\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{6})?\+00:00"', b"NOW",
                         (out / "diagnostics.json").read_bytes(), count=1)
    assert b"NOW" in diagnostics
    return (out / "actions.csv").read_bytes(), diagnostics


@pytest.mark.skipif(not ACTIONS.exists(), reason="Rust actions not built")
def test_rust_actions_match_python_bytes(tmp_path):
    data = actions_dataset(tmp_path)
    matches, chunks = data / "matches", tmp_path / "chunks"
    python = [sys.executable, ROOT / "src" / "extract_item_actions.py"]
    names = sorted((p.name for p in matches.glob("*.json")), reverse=True)  # chunks hold any order
    chunks.mkdir()
    for n, part in enumerate((names[:2], names[2:])):
        subprocess.run(["tar", "--zstd", "-cf", str(chunks / f"chunk-{n}.tar.zst"), "-C", str(matches), *part],
                       check=True)
    (chunks / "list.txt").write_text("\n".join(names) + "\n", encoding="utf-8")

    # from a directory, and from chunks (where source_path is the name inside the chunk, as for `--matches-dir .`)
    for label, python_dir, cwd, source in (("dir", matches, ROOT, ("--matches-dir", matches)),
                                           ("tar", ".", matches, ("--chunks-dir", chunks))):
        py, rs = tmp_path / f"py_{label}", tmp_path / f"rs_{label}"
        for out, command, args, where in ((py, python, ("--matches-dir", python_dir), cwd),
                                          (rs, [ACTIONS], source, ROOT)):
            done = run_actions(data, out, command, *args, cwd=where)
            assert done.returncode == 0, done.stderr
        assert outputs(rs) == outputs(py)
    result = json.loads((tmp_path / "py_dir" / "diagnostics.json").read_text(encoding="utf-8"))
    assert len(result["action_reasons"]) == 8 and result["accepted_end_reasons"]["upgraded"] >= 1
    assert len(result["match_rejections"]) == 2 and len(result["accepted_splits"]) == 3

    # an unreadable file is counted like Python does; only the reason text is the parser's own
    (matches / "1.json").write_text("{half a file", encoding="utf-8")
    for out, command in ((tmp_path / "py_bad", python), (tmp_path / "rs_bad", [ACTIONS])):
        assert run_actions(data, out, command, "--matches-dir", matches).returncode == 0
    py, rs = (json.loads((tmp_path / n / "diagnostics.json").read_text(encoding="utf-8")) for n in ("py_bad", "rs_bad"))
    assert rs["matches_scanned"] == py["matches_scanned"] == 6
    assert sum(rs["match_rejections"].values()) == sum(py["match_rejections"].values()) == 3
    assert (tmp_path / "rs_bad" / "actions.csv").read_bytes() == (tmp_path / "py_bad" / "actions.csv").read_bytes()


@pytest.mark.parametrize("stage", ["snapshots", "state_rows", "actions", "flatten"])
def test_chunks_dir_refuses_incomplete_data_and_leaves_no_output(tmp_path, stage):
    binary = RUST_BIN if stage in ("snapshots", "state_rows") else RUST_BIN.with_name(stage)
    if not binary.exists():
        pytest.skip(f"Rust {stage} not built")
    data = actions_dataset(tmp_path)
    chunks, out = tmp_path / "chunks", tmp_path / "out"
    chunks.mkdir()
    names = sorted(p.name for p in (data / "matches").glob("*.json"))
    packed = chunks / "c.tar.zst"
    subprocess.run(["tar", "--zstd", "-cf", str(packed), "-C", str(data / "matches"), *names], check=True)
    ids = [name.removesuffix(".json") for name in names]
    (tmp_path / "requests.txt").write_text("".join(f"{i} 60\n" for i in ids[:2]))  # the check covers all games
    (tmp_path / "wp.csv").write_text("match_id\n" + "".join(f"{i}\n" for i in ids[:2]))
    args, written = {
        "snapshots": (["--output", out / "snapshots.csv", "--manifest", out / "manifest.jsonl"],
                      ["snapshots.csv", "manifest.jsonl"]),
        "state_rows": (["--requests", tmp_path / "requests.txt", "--output", out], ["rows.csv", "index.csv"]),
        "actions": (["--output", out / "actions.csv", "--diagnostics", out / "diagnostics.json"],
                    ["actions.csv", "diagnostics.json"]),
        "flatten": (["--wp", tmp_path / "wp.csv", "--out", out], ["meta.json"]),
    }[stage]
    # this data gives flatten no rows, so a good run writes no column files
    old = [*written, "order.u32", "match_id.i64"] if stage == "flatten" else written

    def run():
        out.mkdir(exist_ok=True)
        return subprocess.run([str(binary), "--chunks-dir", str(chunks), "--constants-dir", str(data / "constants"),
                               *map(str, args)], capture_output=True, text=True, cwd=ROOT)

    def fails_with(message: str) -> None:
        out.mkdir(exist_ok=True)
        for name in old:
            (out / name).write_text("from an earlier run", encoding="utf-8")
        done = run()
        assert done.returncode == 1 and message in done.stderr, done.stderr
        assert not list(out.iterdir())

    fails_with("error: " + str(chunks / "list.txt"))  # nothing to check the chunks against
    (chunks / "list.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
    done = run()
    assert done.returncode == 0, done.stderr
    assert all((out / name).stat().st_size for name in written)
    for name in written:
        (out / name).unlink()
    for leftover in out.iterdir():
        leftover.unlink()
    (chunks / "list.txt").write_text("\n".join([*names, "123.json"]) + "\n", encoding="utf-8")
    fails_with("1 matches in list.txt are in no chunk, e.g. 123.json")
    packed.write_bytes(packed.read_bytes()[: packed.stat().st_size // 2])
    fails_with("reading the matches failed")


@pytest.mark.skipif(not ACTIONS.exists(), reason="Rust actions not built")
def test_rust_all_purchases_match_python(tmp_path):
    data = actions_dataset(tmp_path)
    # every player of one game: a second and third core item, an excluded buy between two accepted ones
    path = data / "matches" / "9000000002.json"
    match = json.loads(path.read_text(encoding="utf-8"))
    for player in match["players"]:
        player["purchase_log"] = [{"time": t, "key": k} for t, k in
                                  [(100, "sange"), (100, "yasha"), (130, "blink"), (200, "sange_and_yasha")]]
    for team in match["metadata"]["data"]["metadata"]["teams"]:
        for meta in team["players"]:
            meta["inventory_snapshot"] = [{"game_time": t, "item_id": i, "backpack_item_id": []}
                                          for t, i in [(60, []), (120, [29, 42]), (240, [36])]]
    # never seen themselves: built into something bigger (one step, two steps), bought again, used up at once
    metas = [meta for team in match["metadata"]["data"]["metadata"]["teams"] for meta in team["players"]]
    for n, (buys, snaps) in enumerate([
            ([(100, "sange"), (110, "sange_and_yasha")], [(60, []), (120, []), (240, [36])]),
            ([(100, "yasha"), (300, "ultimate_scepter_2")], [(60, []), (120, []), (240, [37]), (360, [37]), (420, [37])]),
            ([(100, "blink"), (200, "blink"), (200, "sange")], [(60, []), (120, []), (240, [1, 36])])]):
        match["players"][n]["purchase_log"] = [{"time": t, "key": k} for t, k in buys]
        metas[n]["inventory_snapshot"] = [{"game_time": t, "item_id": i, "backpack_item_id": []} for t, i in snaps]
    path.write_text(json.dumps(match), encoding="utf-8")
    matches, chunks = data / "matches", tmp_path / "chunks"
    names = sorted((p.name for p in matches.glob("*.json")), reverse=True)
    chunks.mkdir()
    subprocess.run(["tar", "--zstd", "-cf", str(chunks / "c.tar.zst"), "-C", str(matches), *names], check=True)
    (chunks / "list.txt").write_text("\n".join(names) + "\n", encoding="utf-8")

    py, rs, tar = tmp_path / "py", tmp_path / "rs", tmp_path / "tar"
    python = [sys.executable, ROOT / "src" / "extract_all_purchases.py"]
    for out, command, source, cwd in ((py, python, ("--matches-dir", matches), ROOT),
                                      (rs, [ACTIONS, "--all"], ("--matches-dir", matches), ROOT),
                                      (tar, [ACTIONS, "--all"], ("--chunks-dir", chunks), ROOT)):
        done = run_actions(data, out, command, *source, cwd=cwd)
        assert done.returncode == 0, done.stderr

    assert (rs / "actions.csv").read_bytes() == (py / "actions.csv").read_bytes()
    rows = pd.read_csv(rs / "actions.csv")
    assert rows["core_order"].max() == 3 and (rows["candidate_status"] == "excluded").any()
    notes = rows["action_quality"].fillna("")
    assert notes.str.contains("seen_as_upgrade").sum() == 3 and notes.str.contains("consumed_on_purchase").sum() == 1
    # from chunks: the same rows in the chunk's order, source_path being the name inside the chunk
    packed = pd.read_csv(tar / "actions.csv")
    for frame in (rows, packed):
        frame["source_path"] = frame["source_path"].map(lambda p: Path(p).name)
    pd.testing.assert_frame_equal(*(f.sort_values("action_id", ignore_index=True) for f in (packed, rows)))

    want = json.loads((py / "diagnostics.json").read_text(encoding="utf-8"))
    for out in (rs, tar):
        got = json.loads((out / "diagnostics.json").read_text(encoding="utf-8"))
        assert got["scope"] == "all_core_item_purchases"
        for key in set(got) & set(want) - {"generated_at"}:
            assert got[key] == want[key], key
