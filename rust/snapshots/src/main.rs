//! Streaming snapshot builder: reads match JSON one game at a time (plain
//! files in a directory, or `.tar.zst` chunks from scripts/pull_pi.sh) and
//! writes the same CSV + manifest as pipeline/build_snapshots_stream.py.
//! With `--requests` it writes rows at the asked times instead (state_rows).

use rayon::prelude::*;
use serde_json::Value;
use snapshots::{build_match_rows, fieldnames, write_cell, write_row, write_str_field, Cell, Params};
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::mpsc::sync_channel;

const BATCH: usize = 32;

struct Args {
    matches_dir: Option<PathBuf>,
    chunks: Vec<PathBuf>,
    constants_dir: PathBuf,
    config: PathBuf,
    output: PathBuf,
    manifest: PathBuf,
    rows_per_file: usize,
    threads: usize,
    limit: usize,
    patch: Option<i64>,
    game_mode: Option<i64>,
    lobby: Option<i64>,
    requests: Option<HashMap<String, Vec<i64>>>,
}

impl Args {
    /// In --requests mode only the asked matches are read.
    fn wants(&self, name: &str) -> bool {
        self.requests.as_ref().is_none_or(|r| r.contains_key(stem(name)))
    }
}

fn stem(name: &str) -> &str {
    Path::new(name).file_stem().and_then(|s| s.to_str()).unwrap_or("")
}

/// One match per line: `match_id t1 t2 ...` (src/state_rows.py writes it).
fn read_requests(p: &str) -> HashMap<String, Vec<i64>> {
    let text = std::fs::read_to_string(p).unwrap_or_else(|e| panic!("{p}: {e}"));
    text.lines()
        .map(|l| {
            let mut f = l.split_ascii_whitespace();
            let id = f.next().expect("match id in requests").to_string();
            (id, f.map(|t| t.parse().expect("time in requests")).collect())
        })
        .collect()
}

fn usage() -> ! {
    eprintln!(
        "usage: build-snapshots (--matches-dir DIR | --chunks-dir DIR | --chunk FILE.tar.zst ...) \
         --constants-dir DIR --output snapshots.csv --manifest manifest.jsonl \
         [--config config/phase1.json] [--rows-per-file N] [--threads 2] [--limit N] \
         [--patch-id N --game-mode N --lobby-type N] [--requests FILE (then --output is a DIR)]"
    );
    std::process::exit(2)
}

fn parse_args() -> Args {
    let mut a = Args {
        matches_dir: None,
        chunks: vec![],
        constants_dir: PathBuf::new(),
        config: PathBuf::from("config/phase1.json"),
        output: PathBuf::from("snapshots.csv"),
        manifest: PathBuf::from("snapshot_manifest.jsonl"),
        rows_per_file: 0,
        threads: 2,
        limit: usize::MAX,
        patch: None,
        game_mode: None,
        lobby: None,
        requests: None,
    };
    let mut it = std::env::args().skip(1);
    while let Some(k) = it.next() {
        let mut v = || it.next().unwrap_or_else(|| usage());
        match k.as_str() {
            "--matches-dir" => a.matches_dir = Some(v().into()),
            "--chunks-dir" => {
                let dir = PathBuf::from(v());
                let mut c: Vec<PathBuf> = std::fs::read_dir(&dir)
                    .expect("read chunks dir")
                    .filter_map(|e| e.ok().map(|e| e.path()))
                    .filter(|p| p.to_string_lossy().ends_with(".tar.zst"))
                    .collect();
                c.sort();
                a.chunks.extend(c);
            }
            "--chunk" => a.chunks.push(v().into()),
            "--constants-dir" => a.constants_dir = v().into(),
            "--config" => a.config = v().into(),
            "--output" => a.output = v().into(),
            "--manifest" => a.manifest = v().into(),
            "--rows-per-file" => a.rows_per_file = v().parse().unwrap_or_else(|_| usage()),
            "--threads" => a.threads = v().parse().unwrap_or_else(|_| usage()),
            "--limit" => a.limit = v().parse().unwrap_or_else(|_| usage()),
            "--patch-id" => a.patch = Some(v().parse().unwrap_or_else(|_| usage())),
            "--game-mode" => a.game_mode = Some(v().parse().unwrap_or_else(|_| usage())),
            "--lobby-type" => a.lobby = Some(v().parse().unwrap_or_else(|_| usage())),
            "--requests" => a.requests = Some(read_requests(&v())),
            _ => usage(),
        }
    }
    if a.matches_dir.is_none() && a.chunks.is_empty() {
        usage();
    }
    a
}

fn read_json(p: &Path) -> Value {
    serde_json::from_slice(&std::fs::read(p).unwrap_or_else(|e| panic!("{}: {e}", p.display()))).expect("json")
}

fn params(a: &Args) -> Params {
    let c = |n: &str| read_json(&a.constants_dir.join(n));
    let id = |v: &Value| v["id"].as_i64().or_else(|| v["id"].as_str().and_then(|s| s.parse().ok())).expect("id");
    let by_name = |v: Value, name: &str| {
        v.as_object().unwrap().values().find(|x| x["name"] == name).map(|x| id(x)).expect("constant")
    };
    Params {
        patch: a.patch.unwrap_or_else(|| c("patch.json").as_array().unwrap().iter().map(id).max().unwrap()),
        game_mode: a.game_mode.unwrap_or_else(|| by_name(c("game_mode.json"), "game_mode_all_draft")),
        lobby: a.lobby.unwrap_or_else(|| by_name(c("lobby_type.json"), "lobby_type_ranked")),
        min_rank: read_json(&a.config)["min_avg_rank_tier"].as_i64().expect("min_avg_rank_tier"),
    }
}

type Game = (String, Vec<u8>);

/// Reader thread: sends games in batches so only a few are in memory.
fn read_games(a: &Args, tx: std::sync::mpsc::SyncSender<Vec<Game>>) {
    let mut batch: Vec<Game> = Vec::with_capacity(BATCH);
    let mut sent = 0usize;
    let mut push = |name: String, data: Vec<u8>, batch: &mut Vec<Game>| -> bool {
        batch.push((name, data));
        sent += 1;
        if batch.len() == BATCH || sent >= a.limit {
            if tx.send(std::mem::take(batch)).is_err() {
                return false;
            }
        }
        sent < a.limit
    };
    if let Some(dir) = &a.matches_dir {
        let mut paths: Vec<PathBuf> = std::fs::read_dir(dir)
            .expect("read matches dir")
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().is_some_and(|e| e == "json") && a.wants(&p.to_string_lossy()))
            .collect();
        paths.sort();
        for p in paths {
            let data = std::fs::read(&p).unwrap_or_default();
            if !push(p.to_string_lossy().into_owned(), data, &mut batch) {
                return;
            }
        }
    }
    for chunk in &a.chunks {
        let dec = zstd::Decoder::new(File::open(chunk).expect("open chunk")).expect("zstd");
        let mut ar = tar::Archive::new(dec);
        for entry in ar.entries().expect("tar") {
            let mut e = entry.expect("tar entry");
            let name = e.path().map(|p| p.to_string_lossy().into_owned()).unwrap_or_default();
            if !name.ends_with(".json") || !a.wants(&name) {
                continue;
            }
            let mut data = Vec::with_capacity(e.size() as usize);
            e.read_to_end(&mut data).expect("tar read");
            if !push(name, data, &mut batch) {
                return;
            }
        }
    }
    if !batch.is_empty() {
        let _ = tx.send(batch);
    }
}

struct Out {
    name: String,
    match_id: Option<String>,
    reason: String,
    rows: usize,
    csv: Vec<u8>,
}

fn process(g: &Game, p: &Params) -> Out {
    let parsed: Result<Value, _> = serde_json::from_slice(&g.1);
    let res = match &parsed {
        Ok(m) => build_match_rows(m, p, None),
        Err(e) => Err(format!("{e}")),
    };
    match res {
        Ok(rows) => {
            let mut csv = Vec::new();
            for r in &rows {
                write_row(&mut csv, r);
            }
            let id = parsed.as_ref().ok().and_then(|m| m.get("match_id")).map_or("null".to_string(), |v| v.to_string());
            Out { name: g.0.clone(), match_id: Some(id), reason: "accepted".into(), rows: rows.len(), csv }
        }
        Err(reason) => Out { name: g.0.clone(), match_id: None, reason, rows: 0, csv: vec![] },
    }
}

fn json_str(s: &str) -> String {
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

struct CsvOut {
    base: PathBuf,
    per_file: usize,
    header: Vec<u8>,
    file: Option<BufWriter<File>>,
    index: usize,
    in_file: usize,
}
impl CsvOut {
    fn path(&self) -> PathBuf {
        if self.per_file == 0 {
            return self.base.clone();
        }
        let stem = self.base.file_stem().unwrap().to_string_lossy().into_owned();
        let ext = self.base.extension().map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default();
        self.base.with_file_name(format!("{stem}-{:04}{ext}", self.index))
    }
    fn write_game(&mut self, rows: usize, csv: &[u8]) {
        if self.file.is_none() || (self.per_file > 0 && self.in_file >= self.per_file) {
            if self.file.is_some() {
                self.index += 1;
            }
            let mut f = BufWriter::with_capacity(1 << 20, File::create(self.path()).expect("create output"));
            f.write_all(&self.header).unwrap();
            self.file = Some(f);
            self.in_file = 0;
        }
        self.file.as_mut().unwrap().write_all(csv).unwrap();
        self.in_file += rows;
    }
}

/// --requests mode: writes DIR/rows.csv (snapshots.csv columns minus ability_*,
/// which scoring drops) and DIR/index.csv (match_id, byte offset, byte length,
/// times) so crossfit can read one match at a time. Rejected or absent matches
/// get no index line; crossfit refuses to run if it needs one of them.
fn state_rows(a: Args, p: &Params) {
    let names = fieldnames();
    let keep: Vec<usize> = (0..names.len()).filter(|&i| !names[i].starts_with("ability_")).collect();
    std::fs::create_dir_all(&a.output).expect("create output dir");
    let create = |n: &str| BufWriter::with_capacity(1 << 20, File::create(a.output.join(n)).expect("create output"));
    let (mut rows_csv, mut index) = (create("rows.csv"), create("index.csv"));
    let mut header = Vec::new();
    write_row(&mut header, &keep.iter().map(|&i| Cell::S(names[i].clone())).collect::<Vec<_>>());
    rows_csv.write_all(&header).unwrap();
    let mut offset = header.len();

    let (tx, rx) = sync_channel::<Vec<Game>>(2);
    let a = std::sync::Arc::new(a);
    let reader = {
        let a = a.clone();
        std::thread::spawn(move || read_games(&a, tx))
    };
    let requests = a.requests.as_ref().expect("requests");
    let (mut built, mut rows_total) = (0usize, 0usize);
    for batch in rx {
        let outs: Vec<_> = batch
            .par_iter()
            .map(|(name, data)| {
                let rows = serde_json::from_slice(data)
                    .map_err(|e| e.to_string())
                    .and_then(|m| build_match_rows(&m, p, Some(&requests[stem(name)])));
                let rows = rows.map(|rows| {
                    let (mut csv, mut times) = (Vec::new(), Vec::new());
                    for r in &rows {
                        write_row(&mut csv, &keep.iter().map(|&i| r[i].clone()).collect::<Vec<_>>());
                        write_cell(&mut times, &r[3]); // snapshot_time
                        times.push(b' ');
                    }
                    times.pop();
                    (rows.len(), csv, String::from_utf8(times).unwrap())
                });
                (name, rows)
            })
            .collect();
        for (name, out) in outs {
            match out {
                Ok((n, csv, times)) => {
                    writeln!(index, "{},{offset},{},{times}", stem(name), csv.len()).unwrap();
                    rows_csv.write_all(&csv).unwrap();
                    offset += csv.len();
                    built += 1;
                    rows_total += n;
                }
                Err(reason) => eprintln!("{name}: rejected: {reason}"),
            }
        }
    }
    reader.join().unwrap();
    rows_csv.flush().unwrap();
    index.flush().unwrap();
    println!("Wrote {rows_total} state rows from {built} of {} requested matches to {}", requests.len(), a.output.display());
}

fn main() {
    let a = parse_args();
    let p = params(&a);
    rayon::ThreadPoolBuilder::new().num_threads(a.threads.max(1)).build_global().expect("pool");
    if a.requests.is_some() {
        return state_rows(a, &p);
    }
    if let Some(d) = a.output.parent() {
        std::fs::create_dir_all(d).ok();
    }
    let mut header = Vec::new();
    let names: Vec<snapshots::Cell> = fieldnames().into_iter().map(snapshots::Cell::S).collect();
    write_row(&mut header, &names);
    let _ = write_str_field;
    let mut csv = CsvOut { base: a.output.clone(), per_file: a.rows_per_file, header, file: None, index: 0, in_file: 0 };
    let mut man = BufWriter::new(File::create(&a.manifest).expect("create manifest"));

    let (tx, rx) = sync_channel::<Vec<Game>>(2);
    let a = std::sync::Arc::new(a);
    let reader = {
        let a = a.clone();
        std::thread::spawn(move || read_games(&a, tx))
    };
    let prefix = a.matches_dir.clone();
    let (mut rows_total, mut accepted, mut seen) = (0usize, 0usize, 0usize);
    for batch in rx {
        let outs: Vec<Out> = batch.par_iter().map(|g| process(g, &p)).collect();
        for o in outs {
            seen += 1;
            if let Some(id) = &o.match_id {
                csv.write_game(o.rows, &o.csv);
                rows_total += o.rows;
                accepted += 1;
                writeln!(man, "{{\"path\": {}, \"match_id\": {id}, \"accepted\": true, \"reason\": \"accepted\", \"rows\": {}}}", json_str(&o.name), o.rows).unwrap();
            } else {
                writeln!(man, "{{\"path\": {}, \"accepted\": false, \"reason\": {}, \"rows\": 0}}", json_str(&o.name), json_str(&o.reason)).unwrap();
            }
        }
        if seen % 1000 < BATCH {
            eprintln!("{seen} games, {rows_total} rows");
        }
    }
    let _ = prefix;
    reader.join().unwrap();
    if csv.file.is_none() {
        csv.write_game(0, &[]); // header-only file
    }
    csv.file.as_mut().unwrap().flush().unwrap();
    man.flush().unwrap();
    println!("Wrote {rows_total} snapshots from {accepted} matches to {}", a.output.display());
}
