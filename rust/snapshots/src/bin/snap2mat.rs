//! snap2mat: stream snapshots.csv into a compact on-disk matrix for training.
//!
//! Output directory:
//!   X.f32       row-major little-endian float32, n_rows x n_features (empty cell = NaN)
//!   meta.i64    row-major little-endian int64, n_rows x 6 (META_COLS order)
//!   matrix.json {"n_rows", "feature_columns", "meta_columns"}
//! snapshot_time is in both (it is a model feature). The ability_state_* / ability_quality_* columns are dropped (the models never
//! use them). RAM use is one CSV line, whatever the file size.
//!
//! usage: snap2mat --snapshots snapshots.csv --out DIR
use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};

const META_COLS: [&str; 6] = ["match_id", "match_start_time", "snapshot_time", "radiant_win", "patch", "match_duration"];

/// Split one CSV line into fields (RFC 4180 quotes; no field contains a newline).
fn split_line(line: &str, out: &mut Vec<String>) {
    out.clear();
    let mut cur = String::new();
    let mut quoted = false;
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        match (c, quoted) {
            ('"', true) if chars.peek() == Some(&'"') => {
                cur.push('"');
                chars.next();
            }
            ('"', _) => quoted = !quoted,
            (',', false) => out.push(std::mem::take(&mut cur)),
            _ => cur.push(c),
        }
    }
    out.push(cur);
}

fn die(msg: String) -> ! {
    eprintln!("snap2mat: {msg}");
    std::process::exit(1)
}

fn main() {
    let mut args = std::env::args().skip(1);
    let (mut input, mut out) = (None, None);
    while let Some(k) = args.next() {
        match k.as_str() {
            "--snapshots" => input = args.next(),
            "--out" => out = args.next(),
            _ => die("usage: snap2mat --snapshots snapshots.csv --out DIR".into()),
        }
    }
    let (input, out) = (input.unwrap_or_else(|| die("missing --snapshots".into())), out.unwrap_or_else(|| die("missing --out".into())));
    std::fs::create_dir_all(&out).unwrap_or_else(|e| die(format!("{out}: {e}")));
    let mut lines = BufReader::with_capacity(1 << 20, File::open(&input).unwrap_or_else(|e| die(format!("{input}: {e}")))).lines();
    let mut header = Vec::new();
    split_line(&lines.next().unwrap_or_else(|| die("empty file".into())).unwrap(), &mut header);

    let meta_idx: Vec<usize> = META_COLS
        .iter()
        .map(|m| header.iter().position(|h| h == m).unwrap_or_else(|| die(format!("missing column {m}"))))
        .collect();
    let feat_idx: Vec<usize> = (0..header.len())
        .filter(|&i| !header[i].starts_with("ability_state_") && !header[i].starts_with("ability_quality_") && (!meta_idx.contains(&i) || header[i] == "snapshot_time"))
        .collect();

    let mut x = BufWriter::with_capacity(1 << 20, File::create(format!("{out}/X.f32")).unwrap());
    let mut meta = BufWriter::with_capacity(1 << 20, File::create(format!("{out}/meta.i64")).unwrap());
    let mut fields = Vec::new();
    let mut n_rows = 0u64;
    for line in lines {
        let line = line.unwrap();
        if line.is_empty() {
            continue;
        }
        split_line(&line, &mut fields);
        if fields.len() != header.len() {
            die(format!("row {} has {} fields, header has {}", n_rows + 2, fields.len(), header.len()));
        }
        for &i in &meta_idx {
            let v: i64 = match fields[i].as_str() {
                "True" => 1,
                "False" => 0,
                s => s.parse::<i64>().or_else(|_| s.parse::<f64>().map(|f| f as i64)).unwrap_or_else(|_| die(format!("row {}: bad {} {s:?}", n_rows + 2, header[i]))),
            };
            meta.write_all(&v.to_le_bytes()).unwrap();
        }
        for &i in &feat_idx {
            let s = fields[i].as_str();
            let v: f32 = match s {
                "" => f32::NAN,
                "True" => 1.0,
                "False" => 0.0,
                _ => s.parse::<f64>().map(|f| f as f32).unwrap_or_else(|_| die(format!("row {}: bad {} {s:?}", n_rows + 2, header[i]))),
            };
            x.write_all(&v.to_le_bytes()).unwrap();
        }
        n_rows += 1;
        if n_rows % 500_000 == 0 {
            eprintln!("{n_rows} rows");
        }
    }
    x.flush().unwrap();
    meta.flush().unwrap();
    let names = |idx: &[usize]| idx.iter().map(|&i| format!("{:?}", header[i])).collect::<Vec<_>>().join(",");
    std::fs::write(
        format!("{out}/matrix.json"),
        format!("{{\"n_rows\":{n_rows},\"feature_columns\":[{}],\"meta_columns\":[{}]}}\n", names(&feat_idx), names(&meta_idx)),
    )
    .unwrap();
    eprintln!("wrote {n_rows} rows x {} features to {out}", feat_idx.len());
}
