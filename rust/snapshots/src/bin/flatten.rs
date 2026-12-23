//! Streams match JSON into the columnar tables `export_v2.py --tables` reads
//! (src/flat_tables.py): what `load_matches` + `Data._flatten` keep, with the
//! same filters and position rule. One little-endian file per column + meta.json.
//! Purchases of items `trackable` rejects are dropped here; neutral items are
//! only known after the last match, so the reader drops those.

use rayon::prelude::*;
use serde_json::{json, Value};
use snapshots::games::{chunk_dir, fail, finish_reading, read_games, remove_outputs, Game};
use snapshots::truthy;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::fs::File;
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};
use std::sync::mpsc::sync_channel;

const NEUTRAL_TIER_MINUTES: [f64; 4] = [15.0, 25.0, 35.0, 60.0];
const EXTRA_ITEMS: [&str; 2] = ["aghanims_shard", "bottle"];

struct Filters {
    wp_ids: HashSet<i64>,
    low: Option<f64>,
    high: Option<f64>,
    items: HashSet<String>,
    tracked: BTreeSet<String>,
}

struct Player {
    slot: u8,
    hero: i32,
    pos: u8, // 0 = none
    facet: i32,
    abil: Vec<i32>, // ability ids, 0 = none
    neutrals: Vec<(String, u8)>,
    pre: Vec<String>,
    buys: Vec<(u32, String, f64, f64)>, // purchase_log index, key, time, team net-worth lead
}

struct Match {
    name: String,
    match_id: i64,
    start: f64, // NaN = none
    radiant_win: bool,
    source: String,
    agree: (u64, u64),
    players: Vec<Player>,
}

fn int(v: &Value) -> i64 {
    v.as_i64().or_else(|| v.as_f64().map(|f| f as i64)).unwrap_or(0)
}

fn list(v: &Value) -> &[Value] {
    v.as_array().map_or(&[], |a| a.as_slice())
}

/// The source position when it is one of 1-5.
fn position(p: &Value) -> Option<u8> {
    let f = p["position"].as_f64()?;
    [1u8, 2, 3, 4, 5].into_iter().find(|&n| f == f64::from(n))
}

/// `fallback_positions`: (player_slot, position) for one team.
fn fallback_positions(team: &[&Value]) -> Vec<(i64, u8)> {
    let mut ranked = team.to_vec();
    let worth = |p: &Value| p["net_worth"].as_f64().unwrap_or(0.0);
    ranked.sort_by(|a, b| worth(b).total_cmp(&worth(a))); // stable, as Python's sorted
    let cores = &ranked[..ranked.len().min(3)];
    let mut roles: Vec<i64> = cores.iter().map(|p| int(&p["lane_role"])).collect();
    roles.sort();
    let by_role = roles == [1, 2, 3];
    let mut out: Vec<(i64, u8)> = cores
        .iter()
        .enumerate()
        .map(|(i, p)| (int(&p["player_slot"]), if by_role { int(&p["lane_role"]) as u8 } else { i as u8 + 1 }))
        .collect();
    out.extend(ranked.iter().skip(3).take(2).enumerate().map(|(i, p)| (int(&p["player_slot"]), 4 + i as u8)));
    out
}

/// None: not JSON, or not a minute_wp match. Some((id, None)): read, but a filter drops it.
fn flatten(name: &str, data: &[u8], f: &Filters) -> Option<(i64, Option<Match>)> {
    let m: Value = serde_json::from_slice(data).ok()?;
    let match_id = m["match_id"].as_i64().filter(|id| f.wp_ids.contains(id))?;
    Some((match_id, keep(name, &m, match_id, f)))
}

fn keep(name: &str, m: &Value, match_id: i64, f: &Filters) -> Option<Match> {
    let players = m["players"].as_array().filter(|p| p.len() == 10)?;
    let start = m["start_time"].as_f64();
    if start.is_some_and(|t| f.low.is_some_and(|l| t < l) || f.high.is_some_and(|h| t >= h)) || m["radiant_win"].is_null() {
        return None;
    }
    let mut guess = HashMap::new();
    let mut agree = (0, 0);
    for radiant in [true, false] {
        let team: Vec<&Value> = players.iter().filter(|p| (int(&p["player_slot"]) < 128) == radiant).collect();
        let rule = fallback_positions(&team);
        if team.iter().any(|p| position(p).is_none()) {
            guess.extend(rule);
        } else {
            for p in &team {
                let slot = int(&p["player_slot"]);
                agree.1 += 1;
                agree.0 += u64::from(rule.iter().any(|&(s, n)| s == slot && Some(n) == position(p)));
            }
        }
    }
    let adv = list(&m["radiant_gold_adv"]);
    let players = players
        .iter()
        .map(|p| {
            let slot = int(&p["player_slot"]);
            let neutrals = list(&p["neutral_item_history"])
                .iter()
                .filter_map(|h| {
                    let key = h["item_neutral"].as_str().filter(|k| !k.is_empty())?;
                    let t = h["time"].as_f64().unwrap_or(0.0);
                    let tier = 1 + NEUTRAL_TIER_MINUTES.iter().filter(|&&min| t >= min * 60.0).count();
                    Some((key.to_string(), tier as u8))
                })
                .collect();
            let (mut pre, mut buys) = (Vec::new(), Vec::new());
            for (idx, e) in list(&p["purchase_log"]).iter().enumerate() {
                let key = e["key"].as_str().expect("purchase key");
                let t = e["time"].as_f64().expect("purchase time");
                if t < 0.0 && f.items.contains(key) && !key.starts_with("recipe_") {
                    pre.push(key.to_string());
                }
                if !f.tracked.contains(key) {
                    continue;
                }
                let minute = if t < 0.0 { 0 } else { (t / 60.0).floor() as usize };
                let lead = adv.get(minute.min(adv.len().saturating_sub(1))).and_then(Value::as_f64);
                let lead = lead.map_or(f64::NAN, |a| if slot < 128 { a } else { 0.0 - a });
                buys.push((idx as u32, key.to_string(), t, lead));
            }
            pre.sort();
            Player {
                slot: slot as u8,
                hero: int(&p["hero_id"]) as i32,
                pos: position(p).or_else(|| guess.get(&slot).copied()).unwrap_or(0),
                facet: int(&p["hero_variant"]) as i32,
                abil: list(&p["ability_upgrades_arr"]).iter().map(|a| int(a) as i32).collect(),
                neutrals,
                pre,
                buys,
            }
        })
        .collect();
    Some(Match {
        name: name.to_string(),
        match_id,
        start: start.unwrap_or(f64::NAN),
        radiant_win: truthy(m.get("radiant_win")),
        source: m["source"].as_str().filter(|s| !s.is_empty()).unwrap_or("opendota").to_string(),
        agree,
        players,
    })
}

/// Every column file. A build with no value for a column writes no file for it.
const COLUMNS: [&str; 21] = [
    "abil.i32", "buy_idx.u32", "buy_key.u16", "buy_lead.f64", "buy_pg.u32", "buy_t.f64",
    "facet.i32", "hero.i32", "match_id.i64", "n_abil.u16", "n_neutral.u16", "n_pre.u16",
    "neutral_key.u16", "neutral_tier.u8", "order.u32", "pos.u8", "pre_key.u16", "radiant_win.u8",
    "slot.u8", "source.u8", "start_time.f64",
];

struct Columns {
    dir: PathBuf,
    files: HashMap<&'static str, BufWriter<File>>,
}

impl Columns {
    fn put<const N: usize>(&mut self, name: &'static str, le_bytes: [u8; N]) {
        debug_assert!(COLUMNS.contains(&name), "{name} is not in COLUMNS");
        let dir = &self.dir;
        let file = self
            .files
            .entry(name)
            .or_insert_with(|| BufWriter::new(File::create(dir.join(name)).expect("create column")));
        file.write_all(&le_bytes).expect("write column");
    }
}

/// Code of `s` in `list` (added when new).
fn code(list: &mut Vec<String>, seen: &mut HashMap<String, u16>, s: String) -> u16 {
    *seen.entry(s).or_insert_with_key(|s| {
        list.push(s.clone());
        u16::try_from(list.len() - 1).expect("too many distinct keys")
    })
}

fn wp_ids(path: &Path) -> HashSet<i64> {
    let text = std::fs::read_to_string(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    let mut lines = text.lines();
    let col = lines.next().and_then(|h| h.split(',').position(|c| c == "match_id")).expect("match_id column");
    lines.map(|l| l.split(',').nth(col).and_then(|v| v.parse().ok()).expect("match_id")).collect()
}

fn read_json(path: &Path) -> Option<Value> {
    let data = std::fs::read(path).ok()?;
    Some(serde_json::from_slice(&data).unwrap_or_else(|e| panic!("{}: {e}", path.display())))
}

/// `trackable` minus the neutral check, plus the config it needs.
fn filters(constants: &Path, config: &Path, wp: &Path) -> Filters {
    let items = read_json(&constants.join("items.json")).expect("items.json");
    let core = read_json(&config.join("core_items.json")).expect("core_items.json");
    let phase1 = read_json(&config.join("phase1.json")).unwrap_or_default();
    let window = read_json(&config.join("patch_window.json")).unwrap_or_default();
    let extra: HashSet<&str> = EXTRA_ITEMS
        .into_iter()
        .chain(list(&core["include"]).iter().filter_map(Value::as_str))
        .chain(list(&phase1["core_items"]["include"]).iter().filter_map(Value::as_str))
        .collect();
    let items = items.as_object().expect("items object");
    let tracked = items
        .iter()
        .filter(|(key, it)| {
            !key.starts_with("recipe_")
                && !it["qual"].as_str().unwrap_or("").starts_with("consumable")
                && (truthy(it.get("created")) || extra.contains(key.as_str()))
        })
        .map(|(key, _)| key.clone())
        .collect();
    Filters {
        wp_ids: wp_ids(wp),
        low: window["min_start_time"].as_f64(),
        high: window["max_start_time"].as_f64(),
        items: items.keys().cloned().collect(),
        tracked,
    }
}

fn usage() -> ! {
    eprintln!(
        "usage: flatten (--matches-dir DIR | --chunks-dir DIR) --constants-dir DIR \
         --wp minute_wp.csv --out DIR [--config config] [--threads 2]"
    );
    std::process::exit(2)
}

fn main() {
    let (mut matches_dir, mut chunks_dir) = (None::<PathBuf>, None::<PathBuf>);
    let (mut constants, mut wp, mut out) = (None::<PathBuf>, None::<PathBuf>, None::<PathBuf>);
    let (mut config, mut threads) = (PathBuf::from("config"), 2usize);
    let mut it = std::env::args().skip(1);
    while let Some(k) = it.next() {
        let v = it.next().unwrap_or_else(|| usage());
        match k.as_str() {
            "--matches-dir" => matches_dir = Some(v.into()),
            "--chunks-dir" => chunks_dir = Some(v.into()),
            "--constants-dir" => constants = Some(v.into()),
            "--wp" => wp = Some(v.into()),
            "--out" => out = Some(v.into()),
            "--config" => config = v.into(),
            "--threads" => threads = v.parse().unwrap_or_else(|_| usage()),
            _ => usage(),
        }
    }
    let (Some(constants), Some(wp), Some(out)) = (constants, wp, out) else { usage() };
    if matches_dir.is_none() && chunks_dir.is_none() {
        usage();
    }
    std::fs::create_dir_all(&out).expect("create output dir");
    // meta.json marks a finished build; no file of an earlier build may survive this run
    let outputs: Vec<PathBuf> = COLUMNS.iter().chain(&["meta.json"]).map(|n| out.join(n)).collect();
    remove_outputs(&outputs);
    let (chunks, expected) = chunks_dir.as_deref().map(|d| chunk_dir(d).unwrap_or_else(|e| fail(&e))).unwrap_or_default();
    let f = filters(&constants, &config, &wp);
    let wp_matches = f.wp_ids.len();
    rayon::ThreadPoolBuilder::new().num_threads(threads.max(1)).build_global().expect("pool");
    let mut col = Columns { dir: out.clone(), files: HashMap::new() };
    let (tx, rx) = sync_channel::<Vec<Game>>(2);
    let reader = std::thread::spawn(move || {
        read_games(matches_dir.as_deref(), &chunks, expected, usize::MAX, |_| true, tx)
    });

    let (mut keys, mut key_codes) = (Vec::new(), HashMap::new());
    let (mut sources, mut source_codes) = (Vec::new(), HashMap::new());
    let mut names: Vec<String> = Vec::new();
    let mut read = HashSet::new();
    let (mut agree, mut total, mut rows, mut n_abil, mut n_neutral, mut n_pre, mut n_buys) = (0, 0, 0u32, 0, 0, 0, 0);
    for batch in rx {
        let found: Vec<(i64, Option<Match>)> = batch
            .par_iter()
            .filter_map(|(path, data)| {
                let name = Path::new(path).file_name().expect("file name").to_string_lossy();
                flatten(&name, data, &f)
            })
            .collect();
        for (id, m) in found {
            read.insert(id);
            let Some(m) = m else { continue };
            names.push(m.name);
            col.put("match_id.i64", m.match_id.to_le_bytes());
            col.put("start_time.f64", m.start.to_le_bytes());
            col.put("radiant_win.u8", [u8::from(m.radiant_win)]);
            col.put("source.u8", [code(&mut sources, &mut source_codes, m.source) as u8]);
            agree += m.agree.0;
            total += m.agree.1;
            for p in m.players {
                col.put("slot.u8", [p.slot]);
                col.put("hero.i32", p.hero.to_le_bytes());
                col.put("pos.u8", [p.pos]);
                col.put("facet.i32", p.facet.to_le_bytes());
                col.put("n_abil.u16", (p.abil.len() as u16).to_le_bytes());
                col.put("n_neutral.u16", (p.neutrals.len() as u16).to_le_bytes());
                col.put("n_pre.u16", (p.pre.len() as u16).to_le_bytes());
                n_abil += p.abil.len();
                n_neutral += p.neutrals.len();
                n_pre += p.pre.len();
                n_buys += p.buys.len();
                for a in p.abil {
                    col.put("abil.i32", a.to_le_bytes());
                }
                for (key, tier) in p.neutrals {
                    col.put("neutral_key.u16", code(&mut keys, &mut key_codes, key).to_le_bytes());
                    col.put("neutral_tier.u8", [tier]);
                }
                for key in p.pre {
                    col.put("pre_key.u16", code(&mut keys, &mut key_codes, key).to_le_bytes());
                }
                for (idx, key, t, lead) in p.buys {
                    col.put("buy_pg.u32", rows.to_le_bytes());
                    col.put("buy_idx.u32", idx.to_le_bytes());
                    col.put("buy_key.u16", code(&mut keys, &mut key_codes, key).to_le_bytes());
                    col.put("buy_t.f64", t.to_le_bytes());
                    col.put("buy_lead.f64", lead.to_le_bytes());
                }
                rows += 1;
            }
        }
    }
    finish_reading(reader, &outputs);
    let mut missing: Vec<i64> = f.wp_ids.difference(&read).copied().collect();
    if !missing.is_empty() {
        missing.sort();
        eprintln!(
            "error: {} of {wp_matches} minute_wp.csv matches have no readable match file, e.g. {:?}",
            missing.len(),
            &missing[..missing.len().min(5)]
        );
        remove_outputs(&outputs);
        std::process::exit(1);
    }
    // load_matches reads files in name order; chunks come in any order
    let mut order: Vec<u32> = (0..names.len() as u32).collect();
    order.sort_by(|&a, &b| names[a as usize].cmp(&names[b as usize]));
    assert!(order.windows(2).all(|w| names[w[0] as usize] != names[w[1] as usize]), "a match file name appears twice");
    for i in order {
        col.put("order.u32", i.to_le_bytes());
    }
    for file in col.files.values_mut() {
        file.flush().expect("flush column");
    }
    let meta = json!({
        "matches": names.len(), "player_games": rows, "abil": n_abil, "neutral": n_neutral, "pre": n_pre,
        "buys": n_buys, "keys": keys, "sources": sources, "position_agree": [agree, total],
        "window": [f.low, f.high], "tracked": f.tracked, "wp_matches": wp_matches,
    });
    std::fs::write(out.join("meta.json"), meta.to_string()).expect("write meta");
    println!("Wrote {} matches, {n_buys} buys to {}", names.len(), out.display());
}
