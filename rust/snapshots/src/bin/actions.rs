//! Port of `src/extract_item_actions.py`: the first core item each player
//! completes, as the same actions.csv and diagnostics.json, streamed from a
//! directory or straight from `.tar.zst` chunks. With `--all`, every core item
//! purchase instead (`src/extract_all_purchases.py`), written as games arrive.

use rayon::prelude::*;
use serde_json::Value;
use snapshots::games::{chunk_dir, fail, finish_reading, read_games, remove_outputs, Game};
use snapshots::*;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::io::Write;
use std::path::{Component, Path, PathBuf};
use std::sync::mpsc::sync_channel;

const FIELDS: &str = "action_id,source_path,match_id,match_start_time,patch,match_duration,radiant_win,player_slot,\
team,hero_id,item_key,item_id,item_name,purchase_log_index,purchase_time,inventory_first_seen_time,\
inventory_last_seen_time,start_state_time,end_state_time,end_reason,action_quality,candidate_status,\
exclusion_reason,split";

struct Item {
    id: i64,
    name: Cell,
    qualifies: bool,
}

/// `CONSUMED_ON_PURCHASE`: no snapshot ever holds it, and its effect lasts to the end of the game.
const CONSUMED_ON_PURCHASE: [&str; 1] = ["ultimate_scepter_2"];

/// (start time, match id)
type Cutoff = (i64, i64);

struct Rules {
    params: Params,
    items: HashMap<String, Item>,
    /// item id -> every item that goes into it, through all steps (`all_parts`)
    parts: HashMap<i64, HashSet<String>>,
    split: Option<(Cutoff, Cutoff)>, // calibration, test
    all: bool,
}

/// (item key, end reason, split) of an accepted action.
type Accepted = (String, &'static str, &'static str);

#[derive(Default)]
struct Found {
    source: String,
    match_id: i64,
    csv: Vec<u8>,
    candidates: usize,
    accepted: Vec<Accepted>,
    reasons: Vec<&'static str>,
    rejected: Option<String>,
}

fn list(v: Option<&Value>) -> &[Value] {
    v.and_then(Value::as_array).map_or(&[], |a| a.as_slice())
}

/// `is_core_item`
fn qualifies(key: &str, item: &Value, rule: &Value) -> bool {
    let listed = |name: &str| list(rule.get(name)).iter().any(|k| k == key);
    if listed("exclude") {
        return false;
    }
    if listed("include") {
        return true;
    }
    let min_cost = rule["min_cost"].as_f64().expect("core_items.min_cost");
    truthy(item.get("created"))
        && !key.starts_with("recipe_")
        && !item["qual"].as_str().unwrap_or("").to_lowercase().starts_with("consumable")
        && item.get("cost").and_then(num).is_some_and(|c| c.f() >= min_cost)
}

fn load_rules(constants: &Path, config: &Path, split_plan: &Path, params: Params, all: bool) -> Rules {
    let core = &read_json(config)["core_items"];
    let values = read_json(&constants.join("items.json"));
    let (mut items, mut components) = (HashMap::new(), HashMap::new());
    for (key, value) in values.as_object().expect("item constants are not an object") {
        let Some(id) = value.get("id").and_then(num) else { continue };
        let Num::I(id) = id else { continue };
        let parts: Vec<String> = list(value.get("components")).iter().filter_map(Value::as_str).map(Into::into).collect();
        // Python keeps the last one in file order, which is not kept here
        if let Some(other) = components.insert(id, parts.clone()) {
            assert!(other == parts, "item id {id} appears twice with different components");
        }
        let name = if truthy(value.get("dname")) { cell_of(value.get("dname")) } else { Cell::S(key.clone()) };
        items.insert(key.clone(), Item { id, name, qualifies: qualifies(key, value, core) });
    }
    let all_parts = |id: &i64| {
        let (mut found, mut todo) = (HashSet::new(), vec![*id]);
        while let Some(id) = todo.pop() {
            for part in components.get(&id).into_iter().flatten() {
                if found.insert(part.clone()) {
                    todo.extend(items.get(part).map(|i: &Item| i.id));
                }
            }
        }
        found
    };
    let parts = components.keys().map(|id| (*id, all_parts(id))).collect();
    let split = split_plan.exists().then(|| {
        let plan = read_json(split_plan);
        let cutoff = |n: &str| -> Cutoff {
            (plan[n][0].as_i64().expect("split plan cutoff"), plan[n][1].as_i64().expect("split plan cutoff"))
        };
        (cutoff("calibration_cutoff"), cutoff("test_cutoff"))
    });
    Rules { params, items, parts, split, all }
}

fn split_name(rules: &Rules, m: &Value) -> &'static str {
    let get = |n: &str| m.get(n).and_then(num).map(Num::int);
    match (rules.split, get("start_time"), get("match_id")) {
        (Some((calibration, test)), Some(start), Some(id)) => {
            if (start, id) < calibration {
                "train"
            } else if (start, id) < test {
                "calibration"
            } else {
                "test"
            }
        }
        _ => "",
    }
}

/// `item_ids`
fn item_ids(v: Option<&Value>, out: &mut Vec<i64>) {
    let values = match v {
        Some(Value::Array(a)) => a.as_slice(),
        Some(x) => std::slice::from_ref(x),
        None => &[],
    };
    out.extend(values.iter().filter_map(num).map(Num::int).filter(|&id| id > 0));
}

/// (game time, inventory + backpack item ids), by time.
fn inventory(metadata_player: &Value) -> Vec<(i64, Vec<i64>)> {
    let mut out: Vec<(i64, Vec<i64>)> = list(metadata_player.get("inventory_snapshot"))
        .iter()
        .filter_map(|s| {
            let time = s.get("game_time").and_then(num)?.int();
            let mut ids = Vec::new();
            item_ids(s.get("item_id"), &mut ids);
            item_ids(s.get("backpack_item_id"), &mut ids);
            Some((time, ids))
        })
        .collect();
    out.sort_by_key(|s| s.0);
    out
}

struct Interval {
    first_seen: i64,
    last_seen: i64,
    end_reason: &'static str,
    quality: String,
}

/// `accepted_interval`
fn accepted(purchase_time: i64, first_seen: i64, last_seen: i64, end_reason: &'static str, note: &str) -> Interval {
    let mut quality = String::from("validated");
    if first_seen - purchase_time > 60 {
        quality.push_str(";inventory_lag_gt_60");
    }
    if !note.is_empty() {
        quality.push(';');
        quality.push_str(note);
    }
    Interval { first_seen, last_seen, end_reason, quality }
}

/// `is_upgrade_transition`: something built from `key` is new in `after`.
fn upgrade(rules: &Rules, key: &str, before: &[i64], after: &[i64]) -> bool {
    let count = |ids: &[i64], x: i64| ids.iter().filter(|&&i| i == x).count();
    after.iter().any(|&added| {
        count(after, added) > count(before, added) && rules.parts.get(&added).is_some_and(|parts| parts.contains(key))
    })
}

/// `find_inventory_interval`
fn interval(
    rules: &Rules,
    snaps: &[(i64, Vec<i64>)],
    key: &str,
    id: i64,
    purchase_time: i64,
    duration: i64,
    next_purchase: Option<i64>,
) -> Result<Interval, &'static str> {
    let holds = |s: &(i64, Vec<i64>)| s.1.contains(&id);
    if snaps.is_empty() {
        return Err("missing_inventory_snapshots");
    }
    let before = snaps.iter().take_while(|s| s.0 < purchase_time).last();
    if before.is_some_and(holds) {
        return Err("item_already_held_before_purchase");
    }
    if CONSUMED_ON_PURCHASE.contains(&key) {
        let mut seen = snaps.iter().map(|s| s.0).filter(|&t| purchase_time <= t && t < duration);
        let first = seen.next().ok_or("item_not_seen_after_purchase")?;
        let last = seen.last().unwrap_or(first);
        return Ok(accepted(purchase_time, first, last, "terminal_censored", "consumed_on_purchase"));
    }
    let in_time = |s: &(i64, Vec<i64>)| s.0 >= purchase_time && next_purchase.is_none_or(|next| s.0 < next);
    let Some(first) = snaps.iter().position(|s| in_time(s) && holds(s)) else {
        let held = before.map_or(&[][..], |s| &s.1);
        let built = snaps.iter().find(|s| in_time(s) && s.0 < duration && upgrade(rules, key, held, &s.1));
        let seen = built.ok_or("item_not_seen_after_purchase")?.0;
        return Ok(accepted(purchase_time, seen, seen, "upgraded", "seen_as_upgrade"));
    };
    let first_seen = snaps[first].0;
    if first_seen >= duration {
        return Err("item_first_seen_at_or_after_match_end");
    }
    let exit = (first + 1..snaps.len()).find(|&i| !holds(&snaps[i]));
    // never empty: the first sighting is before the match end
    let last = (first..exit.unwrap_or(snaps.len())).rev().find(|&i| snaps[i].0 < duration && holds(&snaps[i]));
    let end_reason = match exit {
        None => "terminal_censored",
        Some(exit) if upgrade(rules, key, &snaps[exit - 1].1, &snaps[exit].1) => "upgraded",
        Some(_) => "inventory_exit_unknown",
    };
    let note = if end_reason == "inventory_exit_unknown" { "unknown_exit" } else { "" };
    Ok(accepted(purchase_time, first_seen, snaps[last.expect("end state")].0, end_reason, note))
}

/// `validate_match` + `extract_match_actions`
fn extract(rules: &Rules, m: &Value, out: &mut Found) -> Result<(), String> {
    check_result(m, &rules.params)?;
    let duration = m.get("duration").and_then(num).filter(|d| d.f() > 0.0);
    let duration = duration.ok_or("match has no valid duration")?.int();
    let (players, metadata, slots) = check_players(m, &rules.params)?;
    let players: HashMap<i64, &Value> = players.into_iter().collect();
    for slot in slots {
        let player = players[&slot];
        let Some(log) = player.get("purchase_log").and_then(Value::as_array) else {
            out.reasons.push("missing_purchase_log");
            continue;
        };
        // (log index, time, key, item), in log order
        let candidates: Vec<(usize, i64, &str, &Item)> = log
            .iter()
            .enumerate()
            .filter_map(|(index, purchase)| {
                let time = purchase.get("time").and_then(num)?.int();
                let key = purchase.get("key")?.as_str()?;
                let item = rules.items.get(key).filter(|i| i.qualifies && 0 < time && time < duration)?;
                Some((index, time, key, item))
            })
            .collect();
        if candidates.is_empty() {
            out.reasons.push("no_qualifying_item_purchase");
            continue;
        }
        out.match_id = m.get("match_id").and_then(num).ok_or("'match_id'")?.int();
        let split = split_name(rules, m);
        let snaps = inventory(metadata[&slot]);
        let mut order = 0;
        let taken = if rules.all { candidates.len() } else { 1 };
        for (at, &(index, time, key, item)) in candidates[..taken].iter().enumerate() {
            // `next_same_purchase`
            let next = candidates[at + 1..].iter().find(|c| c.2 == key).map(|c| c.1);
            // only the first-buy mode drops a tie
            let found = if !rules.all && candidates.iter().filter(|c| c.1 == time).count() > 1 {
                Err("tied_first_qualifying_purchase")
            } else {
                interval(rules, &snaps, key, item.id, time, duration, next)
            };
            let text = |s: &str| Cell::S(s.to_string());
            let seen = |f: fn(&Interval) -> i64| found.as_ref().map_or(Cell::Nil, |i| Cell::I(f(i)));
            let (end_reason, quality, status, excluded) = match &found {
                Ok(i) => (i.end_reason, i.quality.as_str(), "accepted", ""),
                Err(reason) => ("", "", "excluded", *reason),
            };
            write_row(
                &mut out.csv,
                &[
                    text(&format!("{}:{slot}:{index}", out.match_id)),
                    text(&out.source),
                    Cell::I(out.match_id),
                    cell_of(m.get("start_time")),
                    cell_of(m.get("patch")),
                    cell_of(m.get("duration")),
                    Cell::I(truthy(m.get("radiant_win")) as i64),
                    Cell::I(slot),
                    text(if is_radiant(slot) { "radiant" } else { "dire" }),
                    cell_of(player.get("hero_id")),
                    text(key),
                    Cell::I(item.id),
                    item.name.clone(),
                    Cell::I(index as i64),
                    Cell::I(time),
                    seen(|i| i.first_seen),
                    seen(|i| i.last_seen),
                    Cell::I((time - 1).max(0)),
                    seen(|i| i.last_seen),
                    text(end_reason),
                    text(quality),
                    text(status),
                    text(excluded),
                    text(split),
                ],
            );
            if rules.all {
                // `core_order`: 1 = the player's first accepted core item
                order += i64::from(found.is_ok());
                out.csv.truncate(out.csv.len() - 2); // the line end
                out.csv.push(b',');
                write_row(&mut out.csv, &[if found.is_ok() { Cell::I(order) } else { Cell::Nil }]);
            }
            out.candidates += 1;
            match found {
                Ok(i) => {
                    out.accepted.push((key.to_string(), i.end_reason, split));
                    out.reasons.push("accepted");
                }
                Err(reason) => out.reasons.push(reason),
            }
        }
    }
    Ok(())
}

/// `str(Path(name))`: no "." parts or doubled separators.
fn py_path(name: &str) -> String {
    let parts: PathBuf = Path::new(name).components().filter(|c| *c != Component::CurDir).collect();
    parts.to_string_lossy().into_owned()
}

fn process((name, data): &Game, rules: &Rules) -> Found {
    let mut out = Found { source: py_path(name), ..Found::default() };
    let result = serde_json::from_slice(data)
        .map_err(|e| {
            eprintln!("{name}: not readable JSON: {e}");
            e.to_string()
        })
        .and_then(|m| extract(rules, &m, &mut out));
    match result {
        Ok(()) => out,
        // as in Python, a rejected match leaves no records and no action reasons
        Err(e) => Found { source: out.source, rejected: Some(e), ..Found::default() },
    }
}

/// Counts in first-seen order (a Python Counter turned into a dict).
#[derive(Default)]
struct Counts {
    out: Vec<(String, usize)>,
    at: HashMap<String, usize>,
}

impl Counts {
    fn add(&mut self, key: &str) {
        match self.at.get(key) {
            Some(&i) => self.out[i].1 += 1,
            None => {
                self.at.insert(key.to_string(), self.out.len());
                self.out.push((key.to_string(), 1));
            }
        }
    }

    fn pairs(&self) -> impl Iterator<Item = (&str, usize)> {
        self.out.iter().map(|(k, v)| (k.as_str(), *v))
    }
}

/// diagnostics.json, added up game by game.
#[derive(Default)]
struct Tally {
    sources: HashSet<String>,
    repeated: bool,
    reasons: BTreeMap<&'static str, usize>,
    rejections: BTreeMap<String, usize>,
    matches: HashSet<i64>,
    candidates: usize,
    accepted: usize,
    items: Counts,
    end_reasons: Counts,
    splits: Counts,
}

impl Tally {
    fn add(&mut self, f: Found) {
        self.repeated |= !self.sources.insert(f.source);
        f.reasons.iter().for_each(|r| *self.reasons.entry(r).or_default() += 1);
        if let Some(r) = f.rejected {
            *self.rejections.entry(r).or_default() += 1;
        }
        self.candidates += f.candidates;
        self.accepted += f.accepted.len();
        if !f.accepted.is_empty() {
            self.matches.insert(f.match_id);
        }
        for (item, end_reason, split) in &f.accepted {
            self.items.add(item);
            self.end_reasons.add(end_reason);
            self.splits.add(split);
        }
    }
}

/// A `{"key": count}` value as `json.dumps(indent=2)` writes it one level down.
fn object<'a>(pairs: impl IntoIterator<Item = (&'a str, usize)>) -> String {
    let body: Vec<String> = pairs.into_iter().map(|(k, v)| format!("    {}: {v}", json_str(k))).collect();
    if body.is_empty() {
        return "{}".into();
    }
    format!("{{\n{}\n  }}", body.join(",\n"))
}

/// `datetime.now(timezone.utc).isoformat()`
fn utc_now() -> String {
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).expect("clock");
    let (secs, micros) = (now.as_secs(), now.subsec_micros());
    // civil date from days since 1970-01-01 (Howard Hinnant's algorithm)
    let z = secs / 86_400 + 719_468;
    let doe = z % 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let (day, month) = (doy - (153 * mp + 2) / 5 + 1, if mp < 10 { mp + 3 } else { mp - 9 });
    let year = yoe + z / 146_097 * 400 + u64::from(month <= 2);
    let fraction = if micros == 0 { String::new() } else { format!(".{micros:06}") };
    let (h, m, s) = (secs / 3600 % 24, secs / 60 % 60, secs % 60);
    format!("{year:04}-{month:02}-{day:02}T{h:02}:{m:02}:{s:02}{fraction}+00:00")
}

fn usage() -> ! {
    eprintln!(
        "usage: actions (--matches-dir DIR | --chunks-dir DIR) --constants-dir DIR --output actions.csv \
         --diagnostics diagnostics.json [--split-plan FILE] [--config config/phase1.json] [--threads 2] \
         [--all] [--patch-id N --game-mode N --lobby-type N]"
    );
    std::process::exit(2)
}

fn main() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let (mut split_plan, mut config) = (root.join("evaluation_split.json"), root.join("config/phase1.json"));
    let (mut matches_dir, mut chunks_dir) = (None::<PathBuf>, None::<PathBuf>);
    let (mut constants, mut output, mut diagnostics) = (None::<PathBuf>, None::<PathBuf>, None::<PathBuf>);
    let (mut patch, mut game_mode, mut lobby, mut threads) = (None, None, None, 2usize);
    let mut all = false;
    let mut it = std::env::args().skip(1);
    while let Some(k) = it.next() {
        if k == "--all" {
            all = true;
            continue;
        }
        let v = it.next().unwrap_or_else(|| usage());
        let id = || Some(v.parse::<i64>().unwrap_or_else(|_| usage()));
        match k.as_str() {
            "--matches-dir" => matches_dir = Some(v.into()),
            "--chunks-dir" => chunks_dir = Some(v.into()),
            "--constants-dir" => constants = Some(v.into()),
            "--output" => output = Some(v.into()),
            "--diagnostics" => diagnostics = Some(v.into()),
            "--split-plan" => split_plan = v.into(),
            "--config" => config = v.into(),
            "--threads" => threads = v.parse().unwrap_or_else(|_| usage()),
            "--patch-id" => patch = id(),
            "--game-mode" => game_mode = id(),
            "--lobby-type" => lobby = id(),
            _ => usage(),
        }
    }
    let (Some(constants), Some(output), Some(diagnostics)) = (constants, output, diagnostics) else { usage() };
    if matches_dir.is_some() == chunks_dir.is_some() {
        usage();
    }
    // a failed run must not leave an older result behind
    remove_outputs(&[output.clone(), diagnostics.clone()]);
    let (chunks, expected) = chunks_dir.as_deref().map(|d| chunk_dir(d).unwrap_or_else(|e| fail(&e))).unwrap_or_default();
    let (patch, game_mode, lobby) = target_constants(&constants, patch, game_mode, lobby);
    let min_rank = read_json(&config)["min_avg_rank_tier"].as_i64().expect("min_avg_rank_tier");
    let rules = load_rules(&constants, &config, &split_plan, Params { patch, game_mode, lobby, min_rank }, all);
    rayon::ThreadPoolBuilder::new().num_threads(threads.max(1)).build_global().expect("pool");

    let (tx, rx) = sync_channel::<Vec<Game>>(2);
    let reader =
        std::thread::spawn(move || read_games(matches_dir.as_deref(), &chunks, expected, usize::MAX, |_| true, tx));
    let create = || {
        for path in [&output, &diagnostics] {
            std::fs::create_dir_all(path.parent().expect("output path")).ok();
        }
        let mut csv = std::io::BufWriter::new(std::fs::File::create(&output).expect("create actions.csv"));
        let extra = if all { ",core_order" } else { "" };
        write!(csv, "{FIELDS}{extra}\r\n").expect("write actions.csv");
        csv
    };
    let mut tally = Tally::default();
    // --all writes each game as it arrives (file name order for a directory, chunk order for
    // chunks), so memory does not grow with the buys. Without it, everything is kept and sorted.
    let mut csv = all.then(create);
    let mut found: Vec<Found> = Vec::new();
    for batch in rx {
        let games: Vec<Found> = batch.par_iter().map(|g| process(g, &rules)).collect();
        match csv.as_mut() {
            Some(csv) => {
                for f in games {
                    csv.write_all(&f.csv).expect("write actions.csv");
                    tally.add(f);
                }
            }
            None => found.extend(games),
        }
    }
    finish_reading(reader, std::slice::from_ref(&output));

    // Python reads the files in name order; chunks come in any order
    found.sort_by(|a, b| a.source.cmp(&b.source));
    let mut csv = csv.unwrap_or_else(create);
    for mut f in found {
        csv.write_all(&std::mem::take(&mut f.csv)).expect("write actions.csv");
        tally.add(f);
    }
    csv.flush().expect("write actions.csv");
    if tally.repeated || tally.sources.is_empty() {
        remove_outputs(std::slice::from_ref(&output));
        fail(if tally.repeated { "a match file name appears twice" } else { "No match JSON files found" });
    }
    let fields = [
        ("schema_version", "1".to_string()),
        ("generated_at", json_str(&utc_now())),
        ("scope", json_str(if all { "all_core_item_purchases" } else { "first_core_item" })),
        ("target_patch", patch.to_string()),
        ("ranked_lobby", lobby.to_string()),
        ("ranked_game_mode", game_mode.to_string()),
        ("matches_scanned", tally.sources.len().to_string()),
        ("matches_with_accepted_actions", tally.matches.len().to_string()),
        ("candidate_records", tally.candidates.to_string()),
        ("accepted_actions", tally.accepted.to_string()),
        ("excluded_candidates", (tally.candidates - tally.accepted).to_string()),
        ("action_reasons", object(tally.reasons.iter().map(|(k, v)| (*k, *v)))),
        ("match_rejections", object(tally.rejections.iter().map(|(k, v)| (k.as_str(), *v)))),
        ("accepted_item_counts", {
            let mut items: Vec<_> = tally.items.pairs().collect();
            items.sort_by_key(|i| std::cmp::Reverse(i.1)); // most_common: ties stay in first-seen order
            object(items)
        }),
        ("accepted_end_reasons", object(tally.end_reasons.pairs())),
        ("accepted_splits", object(tally.splits.pairs())),
    ];
    let body: Vec<String> = fields.iter().map(|(k, v)| format!("  \"{k}\": {v}")).collect();
    let text = format!("{{\n{}\n}}", body.join(",\n"));
    std::fs::write(&diagnostics, &text).expect("write diagnostics.json");
    println!("{text}");
}
