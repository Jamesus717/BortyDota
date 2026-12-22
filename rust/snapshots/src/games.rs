//! Match JSON one game at a time, from a directory or `.tar.zst` chunks
//! (shared by the `snapshots` and `flatten` binaries).

use std::fs::File;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::mpsc::SyncSender;

pub const BATCH: usize = 32;

/// (file name, file bytes)
pub type Game = (String, Vec<u8>);

/// The `.tar.zst` files of a directory, in name order.
pub fn chunks_in(dir: &Path) -> Vec<PathBuf> {
    let mut c: Vec<PathBuf> = std::fs::read_dir(dir)
        .expect("read chunks dir")
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.to_string_lossy().ends_with(".tar.zst"))
        .collect();
    c.sort();
    c
}

/// Reader thread: sends games in batches so only a few are in memory.
pub fn read_games(
    matches_dir: Option<&Path>,
    chunks: &[PathBuf],
    limit: usize,
    wants: impl Fn(&str) -> bool,
    tx: SyncSender<Vec<Game>>,
) {
    let mut batch: Vec<Game> = Vec::with_capacity(BATCH);
    let mut sent = 0usize;
    let mut push = |name: String, data: Vec<u8>, batch: &mut Vec<Game>| -> bool {
        batch.push((name, data));
        sent += 1;
        if batch.len() == BATCH || sent >= limit {
            if tx.send(std::mem::take(batch)).is_err() {
                return false;
            }
        }
        sent < limit
    };
    if let Some(dir) = matches_dir {
        let mut paths: Vec<PathBuf> = std::fs::read_dir(dir)
            .expect("read matches dir")
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().is_some_and(|e| e == "json") && wants(&p.to_string_lossy()))
            .collect();
        paths.sort();
        for p in paths {
            let data = std::fs::read(&p).unwrap_or_default();
            if !push(p.to_string_lossy().into_owned(), data, &mut batch) {
                return;
            }
        }
    }
    for chunk in chunks {
        let dec = zstd::Decoder::new(File::open(chunk).expect("open chunk")).expect("zstd");
        let mut ar = tar::Archive::new(dec);
        for entry in ar.entries().expect("tar") {
            let mut e = entry.expect("tar entry");
            let name = e.path().map(|p| p.to_string_lossy().into_owned()).unwrap_or_default();
            if !name.ends_with(".json") || !wants(&name) {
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
