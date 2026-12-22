//! Port of `src/build_snapshots.py::build_match_rows` plus the CSV cell
//! formatting of Python's `csv.DictWriter` (floats as `repr`, `\r\n` rows).
//! The code follows the Python function by function so the output stays
//! byte-identical.

pub mod games;

use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fmt::Write as _;
use std::path::Path;

const GRID: usize = 8;
const VISION_MIN: f64 = 64.0;
const VISION_MAX: f64 = 192.0;
const RECENT: i64 = 180;

// Column layout (same order as `fieldnames()` in Python).
const PLAYER_W: usize = 19;
const C_PLAYERS: usize = 6;
const C_COUNTS: usize = C_PLAYERS + 10 * PLAYER_W; // 12 vision counters
const C_BUILD: usize = C_COUNTS + 12; // 6 building counters
const C_ADV: usize = C_BUILD + 6; // 2 api advantages
const C_TEAM: usize = C_ADV + 2; // 4 metrics x 15
const C_GRID: usize = C_TEAM + 60; // 4 x 64
pub const NCOLS: usize = C_GRID + 4 * GRID * GRID;

#[derive(Clone, Copy, Debug)]
pub enum Num {
    I(i64),
    F(f64),
}
impl Num {
    pub fn f(self) -> f64 {
        match self {
            Num::I(i) => i as f64,
            Num::F(f) => f,
        }
    }
    pub fn int(self) -> i64 {
        match self {
            Num::I(i) => i,
            Num::F(f) => f as i64,
        }
    }
}

/// Python `isinstance(v, (int, float))` (bool counts as int).
pub fn num(v: &Value) -> Option<Num> {
    match v {
        Value::Number(n) => n
            .as_i64()
            .map(Num::I)
            .or_else(|| n.as_f64().map(Num::F)),
        Value::Bool(b) => Some(Num::I(*b as i64)),
        _ => None,
    }
}

pub fn truthy(v: Option<&Value>) -> bool {
    match v {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64() != Some(0.0),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

/// Python `str(v)` for the few shapes that can appear as keys/handles.
fn py_str(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Null => "None".into(),
        Value::Bool(b) => (if *b { "True" } else { "False" }).into(),
        Value::Number(_) => match num(v) {
            Some(Num::I(i)) => i.to_string(),
            Some(Num::F(f)) => py_float(f),
            None => String::new(),
        },
        other => other.to_string(),
    }
}

fn list<'a>(v: Option<&'a Value>) -> &'a [Value] {
    match v {
        Some(Value::Array(a)) => a,
        _ => &[],
    }
}

/// Python `repr(float)`.
pub fn py_float(x: f64) -> String {
    if x.is_nan() {
        return "nan".into();
    }
    if x.is_infinite() {
        return if x > 0.0 { "inf" } else { "-inf" }.into();
    }
    if x == 0.0 {
        return if x.is_sign_negative() { "-0.0" } else { "0.0" }.into();
    }
    let s = format!("{:e}", x);
    let (mant, exp) = s.split_once('e').unwrap();
    let exp: i32 = exp.parse().unwrap();
    let neg = mant.starts_with('-');
    let digits: String = mant.chars().filter(|c| c.is_ascii_digit()).collect();
    let decpt = exp + 1;
    let mut out = String::new();
    if neg {
        out.push('-');
    }
    if -4 < decpt && decpt <= 16 {
        if decpt <= 0 {
            out.push_str("0.");
            out.push_str(&"0".repeat((-decpt) as usize));
            out.push_str(&digits);
        } else if digits.len() as i32 <= decpt {
            out.push_str(&digits);
            out.push_str(&"0".repeat(decpt as usize - digits.len()));
            out.push_str(".0");
        } else {
            out.push_str(&digits[..decpt as usize]);
            out.push('.');
            out.push_str(&digits[decpt as usize..]);
        }
    } else {
        out.push_str(&digits[..1]);
        if digits.len() > 1 {
            out.push('.');
            out.push_str(&digits[1..]);
        }
        let _ = write!(out, "e{}{:02}", if exp < 0 { '-' } else { '+' }, exp.abs());
    }
    out
}

#[derive(Clone, Debug, PartialEq)]
pub enum Cell {
    Nil,
    I(i64),
    F(f64),
    S(String),
}

pub fn cell_of(v: Option<&Value>) -> Cell {
    match v {
        None | Some(Value::Null) => Cell::Nil,
        Some(Value::Bool(b)) => Cell::S((if *b { "True" } else { "False" }).into()),
        Some(Value::String(s)) => Cell::S(s.clone()),
        Some(x @ Value::Number(_)) => match num(x) {
            Some(Num::I(i)) => Cell::I(i),
            Some(Num::F(f)) => Cell::F(f),
            None => Cell::Nil,
        },
        Some(other) => Cell::S(other.to_string()),
    }
}

fn opt_num_cell(n: Option<Num>) -> Cell {
    match n {
        Some(Num::I(i)) => Cell::I(i),
        Some(Num::F(f)) => Cell::F(f),
        None => Cell::Nil,
    }
}

/// Append one CSV field the way `csv.writer` (QUOTE_MINIMAL) does.
pub fn write_cell(out: &mut Vec<u8>, c: &Cell) {
    match c {
        Cell::Nil => {}
        Cell::I(i) => {
            let _ = write!(Raw(out), "{i}");
        }
        Cell::F(f) => out.extend_from_slice(py_float(*f).as_bytes()),
        Cell::S(s) => write_str_field(out, s),
    }
}

pub fn write_str_field(out: &mut Vec<u8>, s: &str) {
    if s.contains([',', '"', '\r', '\n']) {
        out.push(b'"');
        for b in s.bytes() {
            if b == b'"' {
                out.push(b'"');
            }
            out.push(b);
        }
        out.push(b'"');
    } else {
        out.extend_from_slice(s.as_bytes());
    }
}

struct Raw<'a>(&'a mut Vec<u8>);
impl std::fmt::Write for Raw<'_> {
    fn write_str(&mut self, s: &str) -> std::fmt::Result {
        self.0.extend_from_slice(s.as_bytes());
        Ok(())
    }
}

pub fn write_row(out: &mut Vec<u8>, row: &[Cell]) {
    for (i, c) in row.iter().enumerate() {
        if i > 0 {
            out.push(b',');
        }
        write_cell(out, c);
    }
    out.extend_from_slice(b"\r\n");
}

/// Same order as Python `fieldnames()`.
pub fn fieldnames() -> Vec<String> {
    let mut n: Vec<String> = ["match_id", "match_start_time", "patch", "snapshot_time", "match_duration", "radiant_win"]
        .iter()
        .map(|s| s.to_string())
        .collect();
    for side in ["r", "d"] {
        for i in 0..5 {
            let p = format!("{side}{i}");
            for f in ["hero", "xp", "gold", "networth", "level", "inventory_age", "inventory_quality", "ability_quality", "ability_state"] {
                n.push(format!("{f}_{p}"));
            }
            n.extend((0..6).map(|s| format!("item_{p}_{s}")));
            n.extend((0..3).map(|s| format!("backpack_{p}_{s}")));
            n.push(format!("neutral_{p}"));
        }
    }
    for s in [
        "obs_active_r", "obs_active_d", "sen_active_r", "sen_active_d", "obs_recent_r", "obs_recent_d", "sen_recent_r",
        "sen_recent_d", "obs_removed_recent_r", "obs_removed_recent_d", "sen_removed_recent_r", "sen_removed_recent_d",
        "radiant_towers_destroyed", "dire_towers_destroyed", "radiant_barracks_destroyed", "dire_barracks_destroyed",
        "radiant_ancient_destroyed", "dire_ancient_destroyed", "radiant_gold_adv_api", "radiant_xp_adv_api",
    ] {
        n.push(s.to_string());
    }
    for m in ["xp", "gold", "networth", "level"] {
        for s in [
            "total_r", "total_d", "mean_r", "mean_d", "max_r", "max_d", "min_r", "min_d", "spread_r", "spread_d",
            "total_diff", "mean_diff", "max_diff", "min_diff", "spread_diff",
        ] {
            n.push(format!("{m}_{s}"));
        }
    }
    for kind in ["obs", "sen"] {
        for side in ["r", "d"] {
            for x in 0..GRID {
                for y in 0..GRID {
                    n.push(format!("vision_{kind}_{side}_{x}_{y}"));
                }
            }
        }
    }
    n
}

#[derive(Clone, Copy)]
pub struct Params {
    pub patch: i64,
    pub lobby: i64,
    pub game_mode: i64,
    pub min_rank: i64,
}

pub fn is_radiant(slot: i64) -> bool {
    slot < 128
}

/// `match_players`: slot -> player, in first-insertion order, last value wins.
pub fn match_players(m: &Value) -> Vec<(i64, &Value)> {
    let mut out: Vec<(i64, &Value)> = Vec::new();
    for p in list(m.get("players")) {
        if let Some(slot) = p.get("player_slot").and_then(slot_int) {
            match out.iter_mut().find(|(s, _)| *s == slot) {
                Some(e) => e.1 = p,
                None => out.push((slot, p)),
            }
        }
    }
    out
}

fn slot_int(v: &Value) -> Option<i64> {
    match v {
        Value::Number(n) => n.as_i64(),
        Value::Bool(b) => Some(*b as i64),
        _ => None,
    }
}

pub fn metadata_players(m: &Value) -> HashMap<i64, &Value> {
    let mut out = HashMap::new();
    let teams = m
        .get("metadata")
        .and_then(|x| x.get("data"))
        .and_then(|x| x.get("metadata"))
        .and_then(|x| x.get("teams"));
    if let Some(Value::Array(teams)) = teams {
        for t in teams.iter().filter(|t| t.is_object()) {
            for p in list(t.get("players")) {
                if let Some(slot) = p.get("player_slot").and_then(slot_int) {
                    out.insert(slot, p);
                }
            }
        }
    }
    out
}

fn average_rank_tier(m: &Value) -> Option<f64> {
    let mut sum = 0.0f64;
    let mut int_sum: i64 = 0;
    let mut all_int = true;
    let mut n = 0usize;
    for p in list(m.get("players")) {
        if let Some(v) = p.get("rank_tier") {
            if matches!(v, Value::Bool(_)) {
                continue;
            }
            if let Some(x) = num(v) {
                if x.f() > 0.0 {
                    match x {
                        Num::I(i) => int_sum += i,
                        Num::F(f) => {
                            all_int = false;
                            sum += f;
                        }
                    }
                    n += 1;
                }
            }
        }
    }
    if n == 0 {
        return None;
    }
    Some(if all_int { int_sum as f64 / n as f64 } else { (sum + int_sum as f64) / n as f64 })
}

/// bisect_right over possibly unsorted data, exactly as CPython does it.
fn bisect_right(a: &[i64], x: i64) -> usize {
    let (mut lo, mut hi) = (0usize, a.len());
    while lo < hi {
        let mid = (lo + hi) / 2;
        if x < a[mid] {
            hi = mid;
        } else {
            lo = mid + 1;
        }
    }
    lo
}

struct Series {
    ts: Vec<i64>,
    vals: Vec<Option<Num>>,
}
impl Series {
    fn new(player: &Value, field: &str) -> Series {
        let (times, values) = match (player.get("times"), player.get(field)) {
            (Some(Value::Array(t)), Some(Value::Array(v))) => (t, v),
            _ => return Series { ts: vec![], vals: vec![] },
        };
        let mut s = Series { ts: vec![], vals: vec![] };
        for i in 0..times.len().min(values.len()) {
            if let Some(t) = num(&times[i]) {
                s.ts.push(t.int());
                s.vals.push(num(&values[i]));
            }
        }
        s
    }
    fn at(&self, t: i64) -> Option<Num> {
        let idx = bisect_right(&self.ts, t) as isize - 1;
        if idx < 0 {
            None
        } else {
            self.vals[idx as usize]
        }
    }
}

fn normalize_slots(v: Option<&Value>, count: usize) -> Vec<i64> {
    let mut r: Vec<i64> = match v {
        Some(Value::Array(a)) => a.iter().map(|x| num(x).map_or(0, |n| n.int())).collect(),
        Some(x) => num(x).map(|n| vec![n.int()]).unwrap_or_default(),
        None => vec![],
    };
    r.resize(count.max(r.len()), 0);
    r.truncate(count);
    r
}

struct Snap {
    gt: f64,
    gt_int: i64,
    level: Option<i64>,
    items: Vec<i64>,
    backpack: Vec<i64>,
    neutral: i64,
}

struct Player {
    hero: Cell,
    xp: Series,
    gold: Series,
    nw: Series,
    snaps: Vec<Snap>,
    abilities: Option<Vec<(i64, i64)>>, // (ability id, time); None = not usable
}

impl Player {
    fn new(p: &Value, md: &Value) -> Player {
        let mut snaps: Vec<Snap> = Vec::new();
        for s in list(md.get("inventory_snapshot")) {
            let Some(g) = s.get("game_time").and_then(num) else { continue };
            // snapshot.get("neutral_item_id", snapshot.get("neutral_item", 0))
            let neutral_value = s.get("neutral_item_id").or_else(|| s.get("neutral_item"));
            let neutral = match neutral_value {
                None => 0,
                v => normalize_slots(v, 1)[0],
            };
            snaps.push(Snap {
                gt: g.f(),
                gt_int: g.int(),
                level: s.get("level").and_then(num).map(|n| n.int()),
                items: normalize_slots(s.get("item_id"), 6),
                backpack: normalize_slots(s.get("backpack_item_id"), 3),
                neutral,
            });
        }
        snaps.sort_by(|a, b| a.gt.partial_cmp(&b.gt).unwrap_or(std::cmp::Ordering::Equal));
        let mut abilities = None;
        if let (Some(Value::Array(up)), Some(Value::Array(lt))) = (md.get("ability_upgrades"), md.get("level_up_times")) {
            let up: Vec<i64> = up.iter().filter_map(num).map(|n| n.int()).collect();
            let lt: Vec<i64> = lt.iter().filter_map(num).map(|n| n.int()).collect();
            if up.is_empty() {
                abilities = Some(vec![]);
            } else if up.len() == lt.len() + 1 {
                let times = std::iter::once(0).chain(lt.iter().copied());
                abilities = Some(up.iter().copied().zip(times).collect());
            } else if up.len() == lt.len() {
                abilities = Some(up.iter().copied().zip(lt.iter().copied()).collect());
            }
        }
        Player {
            hero: cell_of(p.get("hero_id")),
            xp: Series::new(p, "xp_t"),
            gold: Series::new(p, "gold_t"),
            nw: Series::new(p, "networth_t"),
            snaps,
            abilities,
        }
    }

    fn fill(&self, row: &mut [Cell], ts: i64) {
        row[0] = self.hero.clone();
        row[1] = opt_num_cell(self.xp.at(ts));
        row[2] = opt_num_cell(self.gold.at(ts));
        row[3] = opt_num_cell(self.nw.at(ts));
        let n = self.snaps.partition_point(|s| s.gt <= ts as f64);
        let snap = if n == 0 { None } else { Some(&self.snaps[n - 1]) };
        match snap {
            Some(s) => {
                row[4] = s.level.map_or(Cell::Nil, Cell::I);
                row[5] = Cell::I(ts - s.gt_int);
                row[6] = Cell::I(s.level.is_some() as i64);
                for i in 0..6 {
                    row[9 + i] = Cell::I(s.items[i]);
                }
                for i in 0..3 {
                    row[15 + i] = Cell::I(s.backpack[i]);
                }
                row[18] = Cell::I(s.neutral);
            }
            None => {
                row[4] = Cell::Nil;
                row[5] = Cell::Nil;
                row[6] = Cell::I(0);
                for i in 9..18 {
                    row[i] = Cell::I(0);
                }
                row[18] = Cell::I(0);
            }
        }
        row[7] = Cell::I(self.abilities.is_some() as i64);
        row[8] = Cell::S(match &self.abilities {
            None => "null".into(),
            Some(a) => {
                let mut counts: BTreeMap<String, u32> = BTreeMap::new();
                for (id, t) in a {
                    if *t <= ts {
                        *counts.entry(id.to_string()).or_insert(0) += 1;
                    }
                }
                let body: Vec<String> = counts.iter().map(|(k, v)| format!("\"{k}\":{v}")).collect();
                format!("{{{}}}", body.join(","))
            }
        });
    }
}

struct Ev {
    t: i64,
    kind: usize, // 0 obs, 1 sen
    team: usize, // 0 r, 1 d
    handle: Option<String>,
    key: String,
    gx: Option<usize>,
    gy: Option<usize>,
}

fn grid_index(v: Option<&Value>) -> Option<usize> {
    let x = num(v?)?.f();
    let idx = (((x - VISION_MIN) / (VISION_MAX - VISION_MIN)) * GRID as f64) as i64;
    Some(idx.clamp(0, GRID as i64 - 1) as usize)
}

fn events(players: &[(i64, &Value)]) -> (Vec<Ev>, Vec<Ev>) {
    let (mut pl, mut rm) = (vec![], vec![]);
    for (slot, p) in players {
        let team = if is_radiant(*slot) { 0 } else { 1 };
        for (kind, pf, lf) in [(0, "obs_log", "obs_left_log"), (1, "sen_log", "sen_left_log")] {
            for (field, dst) in [(pf, &mut pl), (lf, &mut rm)] {
                for e in list(p.get(field)) {
                    if !e.is_object() {
                        continue;
                    }
                    let Some(t) = e.get("time").and_then(num) else { continue };
                    dst.push(Ev {
                        t: t.int(),
                        kind,
                        team,
                        handle: e.get("ehandle").filter(|h| !h.is_null()).map(py_str),
                        key: e.get("key").map_or(String::new(), py_str),
                        gx: grid_index(e.get("x")),
                        gy: grid_index(e.get("y")),
                    });
                }
            }
        }
    }
    pl.sort_by_key(|e| e.t);
    rm.sort_by_key(|e| e.t);
    (pl, rm)
}

const TEAM_CH: [char; 2] = ['r', 'd'];

struct Active {
    kind: usize,
    id: String,
    team: usize,
    key: String,
    gx: Option<usize>,
    gy: Option<usize>,
}

/// Writes the 12 counters at row[C_COUNTS..] and the grids.
fn vision_state(row: &mut [Cell], pl: &[Ev], rm: &[Ev], ts: i64) {
    let mut active: Vec<Active> = Vec::new();
    for e in pl {
        if e.t > ts {
            break;
        }
        let id = match &e.handle {
            Some(h) => format!("handle:{h}"),
            None => format!("fallback:{}:{}:{}", TEAM_CH[e.team], e.key, e.t),
        };
        let a = Active { kind: e.kind, id, team: e.team, key: e.key.clone(), gx: e.gx, gy: e.gy };
        match active.iter().position(|x| x.kind == a.kind && x.id == a.id) {
            Some(i) => active[i] = a,
            None => active.push(a),
        }
    }
    for e in rm {
        if e.t > ts {
            break;
        }
        match &e.handle {
            Some(h) => {
                let id = format!("handle:{h}");
                if let Some(i) = active.iter().position(|x| x.kind == e.kind && x.id == id) {
                    active.remove(i);
                }
            }
            None => {
                if let Some(i) = active.iter().position(|x| x.kind == e.kind && x.team == e.team && x.key == e.key) {
                    active.remove(i);
                }
            }
        }
    }
    let mut c = [0i64; 12]; // order: [active, recent, removed_recent] x [obs_r obs_d sen_r sen_d]
    let mut grid = vec![0i64; 4 * GRID * GRID];
    for a in &active {
        c[a.kind * 2 + a.team] += 1;
        if let (Some(x), Some(y)) = (a.gx, a.gy) {
            grid[(a.kind * 2 + a.team) * GRID * GRID + x * GRID + y] += 1;
        }
    }
    for e in pl {
        if (ts - RECENT) < e.t && e.t <= ts {
            c[4 + e.kind * 2 + e.team] += 1;
        }
    }
    for e in rm {
        if (ts - RECENT) < e.t && e.t <= ts {
            c[8 + e.kind * 2 + e.team] += 1;
        }
    }
    // Python key order: obs_active_r, obs_active_d, sen_active_r, sen_active_d, ...
    for (i, v) in c.iter().enumerate() {
        row[C_COUNTS + i] = Cell::I(*v);
    }
    for (i, v) in grid.iter().enumerate() {
        row[C_GRID + i] = Cell::I(*v);
    }
}

/// Compensated float sum as CPython 3.12+ `sum()` does it.
fn py_sum(xs: &[f64]) -> f64 {
    let mut f = 0.0f64;
    let mut c = 0.0f64;
    for &x in xs {
        let t = f + x;
        if !t.is_finite() {
            // CPython falls back to plain addition once a non-finite shows up.
            return xs.iter().fold(0.0, |a, b| a + b);
        }
        if f.abs() >= x.abs() {
            c += (f - t) + x;
        } else {
            c += (x - t) + f;
        }
        f = t;
    }
    if c != 0.0 && c.is_finite() {
        f += c;
    }
    f
}

fn team_features(row: &mut [Cell]) {
    for (mi, metric_off) in [1usize, 2, 3, 4].iter().enumerate() {
        let get = |side: usize| -> Vec<f64> {
            (0..5)
                .filter_map(|i| match &row[C_PLAYERS + (side * 5 + i) * PLAYER_W + metric_off] {
                    Cell::I(v) => Some(*v as f64),
                    Cell::F(v) => Some(*v),
                    _ => None,
                })
                .collect()
        };
        let (r, d) = (get(0), get(1));
        if r.is_empty() || d.is_empty() {
            continue;
        }
        let stats = |v: &[f64]| {
            let total = py_sum(v);
            let mean = total / v.len() as f64;
            let max = v.iter().copied().fold(v[0], f64::max);
            let min = v.iter().copied().fold(v[0], f64::min);
            (total, mean, max, min, max - min)
        };
        let (a, b) = (stats(&r), stats(&d));
        let base = C_TEAM + mi * 15;
        let vals = [
            a.0, b.0, a.1, b.1, a.2, b.2, a.3, b.3, a.4, b.4, a.0 - b.0, a.1 - b.1, a.2 - b.2, a.3 - b.3, a.4 - b.4,
        ];
        for (i, v) in vals.iter().enumerate() {
            row[base + i] = Cell::F(*v);
        }
    }
}

fn adv(m: &Value, field: &str, ts: i64) -> Cell {
    match m.get(field) {
        Some(Value::Array(v)) if !v.is_empty() => {
            let idx = (ts.div_euclid(60).max(0) as usize).min(v.len() - 1);
            opt_num_cell(num(&v[idx]))
        }
        _ => Cell::Nil,
    }
}

/// The first checks `build_match_rows` and `extract_item_actions.validate_match`
/// share; returns radiant_win.
pub fn check_result(m: &Value, p: &Params) -> Result<bool, String> {
    let od = m.get("od_data").filter(|v| v.is_object());
    let Some(od) = od else { return Err("match is not parsed".into()) };
    if !truthy(od.get("has_parsed")) {
        return Err("match is not parsed".into());
    }
    if !truthy(od.get("has_gcdata")) {
        return Err("match has no GC metadata".into());
    }
    let eq = |k: &str, want: i64| m.get(k).and_then(num).is_some_and(|n| n.f() == want as f64);
    if !eq("patch", p.patch) {
        return Err("match is not on the target patch".into());
    }
    if !eq("lobby_type", p.lobby) {
        return Err("match is not ranked".into());
    }
    if !eq("game_mode", p.game_mode) {
        return Err("match is not ranked All Pick".into());
    }
    if !eq("human_players", 10) {
        return Err("match does not have ten human players".into());
    }
    let Some(Value::Bool(radiant_win)) = m.get("radiant_win") else { return Err("match has no result".into()) };
    Ok(*radiant_win)
}

/// (slot -> player in file order, slot -> metadata player, radiant then dire slots)
pub type Lineup<'a> = (Vec<(i64, &'a Value)>, HashMap<i64, &'a Value>, Vec<i64>);

/// The rank floor and the ten player slots.
pub fn check_players<'a>(m: &'a Value, p: &Params) -> Result<Lineup<'a>, String> {
    match average_rank_tier(m) {
        None => return Err("match has no player ranks".into()),
        Some(a) if (a.round_ties_even() as i64) < p.min_rank => return Err("match is below the rank floor".into()),
        _ => {}
    }

    let players = match_players(m);
    let metadata = metadata_players(m);
    let mut radiant: Vec<i64> = players.iter().map(|x| x.0).filter(|s| is_radiant(*s)).collect();
    let mut dire: Vec<i64> = players.iter().map(|x| x.0).filter(|s| !is_radiant(*s)).collect();
    radiant.sort();
    dire.sort();
    if radiant.len() != 5 || dire.len() != 5 {
        return Err("match does not contain five players per team".into());
    }
    let slots: Vec<i64> = radiant.iter().chain(dire.iter()).copied().collect();
    let a: BTreeSet<i64> = slots.iter().copied().collect();
    let b: BTreeSet<i64> = metadata.keys().copied().collect();
    if a != b {
        return Err("match and metadata player slots do not match".into());
    }
    if slots.iter().any(|s| !matches!(metadata[s].get("inventory_snapshot"), Some(Value::Array(_)))) {
        return Err("one or more players have no inventory snapshots".into());
    }
    Ok((players, metadata, slots))
}

pub fn read_json(p: &Path) -> Value {
    serde_json::from_slice(&std::fs::read(p).unwrap_or_else(|e| panic!("{}: {e}", p.display())))
        .unwrap_or_else(|e| panic!("{}: {e}", p.display()))
}

/// (patch, game mode, lobby type): the given ids, else read from the constants.
pub fn target_constants(dir: &Path, patch: Option<i64>, game_mode: Option<i64>, lobby: Option<i64>) -> (i64, i64, i64) {
    let c = |n: &str| read_json(&dir.join(n));
    let id = |v: &Value| v["id"].as_i64().or_else(|| v["id"].as_str().and_then(|s| s.parse().ok())).expect("id");
    let by_name = |v: Value, name: &str| {
        v.as_object().unwrap().values().find(|x| x["name"] == name).map(|x| id(x)).expect("constant")
    };
    (
        patch.unwrap_or_else(|| c("patch.json").as_array().unwrap().iter().map(id).max().unwrap()),
        game_mode.unwrap_or_else(|| by_name(c("game_mode.json"), "game_mode_all_draft")),
        lobby.unwrap_or_else(|| by_name(c("lobby_type.json"), "lobby_type_ranked")),
    )
}

/// A JSON string as `json.dumps(ensure_ascii=True)` writes it (no \t, \r escapes needed here).
pub fn json_str(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            c if (c as u32) < 0x20 || (c as u32) > 0x7e => {
                let mut b = [0u16; 2];
                for u in c.encode_utf16(&mut b) {
                    o.push_str(&format!("\\u{:04x}", u));
                }
            }
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

/// `at` = Python's `timestamps` argument: rows at these seconds instead of the
/// match's minute grid (sorted, deduplicated, outside 0..duration dropped).
pub fn build_match_rows(m: &Value, p: &Params, at: Option<&[i64]>) -> Result<Vec<Vec<Cell>>, String> {
    let radiant_win = check_result(m, p)?;
    let (players, metadata, slots) = check_players(m, p)?;

    // snapshot_times
    let duration = m.get("duration").and_then(num).filter(|d| d.f() > 0.0);
    let mut times: BTreeSet<i64> = BTreeSet::new();
    if let Some(d) = duration {
        if let Some(at) = at {
            times.extend(at.iter().copied().filter(|&t| 0 <= t && (t as f64) < d.f()));
        }
        for pl in list(m.get("players")).iter().filter(|_| at.is_none()) {
            for t in list(pl.get("times")) {
                if let Some(t) = num(t) {
                    if 0.0 <= t.f() && t.f() < d.f() {
                        times.insert(t.int());
                    }
                }
            }
        }
    }
    if times.is_empty() {
        return Err("match has no valid snapshot times".into());
    }

    let pmap: HashMap<i64, &Value> = players.iter().copied().collect();
    let prepared: Vec<Player> = slots.iter().map(|s| Player::new(pmap[s], metadata[s])).collect();
    let (pl_ev, rm_ev) = events(&players);
    // building_state: (time, team, category)
    let mut buildings: Vec<(i64, usize, usize)> = vec![];
    for o in list(m.get("objectives")) {
        if !o.is_object() || o.get("type").and_then(|t| t.as_str()) != Some("building_kill") {
            continue;
        }
        let Some(t) = o.get("time").and_then(num) else { continue };
        let key = o.get("key").map_or(String::new(), py_str);
        let team = if key.contains("goodguys") {
            0
        } else if key.contains("badguys") {
            1
        } else {
            continue;
        };
        let cat = if key.contains("tower") {
            0
        } else if key.contains("rax") || key.contains("barracks") {
            1
        } else if key.contains("fort") || key.contains("ancient") {
            2
        } else {
            continue;
        };
        buildings.push((t.int(), team, cat));
    }

    let mut rows = Vec::with_capacity(times.len());
    for ts in times {
        let mut row = vec![Cell::Nil; NCOLS];
        row[0] = cell_of(m.get("match_id"));
        row[1] = cell_of(m.get("start_time"));
        row[2] = cell_of(m.get("patch"));
        row[3] = Cell::I(ts);
        row[4] = cell_of(m.get("duration"));
        row[5] = Cell::I(radiant_win as i64);
        for (i, pl) in prepared.iter().enumerate() {
            let o = C_PLAYERS + i * PLAYER_W;
            pl.fill(&mut row[o..o + PLAYER_W], ts);
        }
        vision_state(&mut row, &pl_ev, &rm_ev, ts);
        let mut bs = [0i64; 6]; // radiant_towers, dire_towers, radiant_barracks, dire_barracks, radiant_ancient, dire_ancient
        for (t, team, cat) in &buildings {
            if *t <= ts {
                bs[cat * 2 + team] += 1;
            }
        }
        for (i, v) in bs.iter().enumerate() {
            row[C_BUILD + i] = Cell::I(*v);
        }
        row[C_ADV] = adv(m, "radiant_gold_adv", ts);
        row[C_ADV + 1] = adv(m, "radiant_xp_adv", ts);
        team_features(&mut row);
        rows.push(row);
    }
    Ok(rows)
}
