//! snap2mat: stream snapshots.csv into a compact on-disk matrix for training.
//!
//! Output directory:
//!   X.f32.zst   row-major little-endian float32, n_rows x n_features (empty cell = NaN), one zstd frame
//!               per BLOCK_ROWS rows (`zstd -d` gives the plain file)
//!   X.idx       little-endian uint64: byte offset of every frame, then the file size
//!   meta.i64    row-major little-endian int64, n_rows x 6 (META_COLS order)
//!   matrix.json {"n_rows", "block_rows", "feature_columns", "meta_columns"}
//! snapshot_time is in both (it is a model feature). The ability_state_* / ability_quality_* columns are dropped (the models never
//! use them). RAM use is one block of rows, whatever the file size.
//!
//! usage: snap2mat --snapshots snapshots.csv --out DIR
use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};

const META_COLS: [&str; 6] = ["match_id", "match_start_time", "snapshot_time", "radiant_win", "patch", "match_duration"];
const BLOCK_ROWS: u64 = 4096;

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

/// Compress the buffered rows as one frame, note where the next one starts.
fn write_block(x: &mut impl Write, block: &mut Vec<u8>, offsets: &mut Vec<u64>) {
    if block.is_empty() {
        return;
    }
    let frame = zstd::encode_all(&block[..], 1).unwrap();
    x.write_all(&frame).unwrap();
    offsets.push(offsets[offsets.len() - 1] + frame.len() as u64);
    block.clear();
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

    let mut x = BufWriter::with_capacity(1 << 20, File::create(format!("{out}/X.f32.zst")).unwrap());
    let (mut block, mut offsets) = (Vec::new(), vec![0u64]);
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
            block.extend_from_slice(&v.to_le_bytes());
        }
        n_rows += 1;
        if n_rows % BLOCK_ROWS == 0 {
            write_block(&mut x, &mut block, &mut offsets);
        }
        if n_rows % 500_000 == 0 {
            eprintln!("{n_rows} rows");
        }
    }
    write_block(&mut x, &mut block, &mut offsets);
    x.flush().unwrap();
    std::fs::write(format!("{out}/X.idx"), offsets.iter().flat_map(|o| o.to_le_bytes()).collect::<Vec<u8>>()).unwrap();
    meta.flush().unwrap();
    let names = |idx: &[usize]| idx.iter().map(|&i| format!("{:?}", header[i])).collect::<Vec<_>>().join(",");
    std::fs::write(
        format!("{out}/matrix.json"),
        format!("{{\"n_rows\":{n_rows},\"block_rows\":{BLOCK_ROWS},\"feature_columns\":[{}],\"meta_columns\":[{}]}}\n", names(&feat_idx), names(&meta_idx)),
    )
    .unwrap();
    eprintln!("wrote {n_rows} rows x {} features to {out}", feat_idx.len());
}
