//! Match JSON one game at a time, from a directory or `.tar.zst` chunks
//! (shared by the `snapshots`, `actions` and `flatten` binaries).

use std::collections::HashSet;
use std::fs::File;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::mpsc::SyncSender;
use std::thread::JoinHandle;

pub const BATCH: usize = 32;

/// (file name, file bytes)
pub type Game = (String, Vec<u8>);

/// Ends the run with a plain message.
pub fn fail(message: &str) -> ! {
    eprintln!("error: {message}");
    std::process::exit(1)
}

/// The `.tar.zst` files of a directory, in name order.
pub fn chunks_in(dir: &Path) -> Result<Vec<PathBuf>, String> {
    let mut c: Vec<PathBuf> = std::fs::read_dir(dir)
        .map_err(|e| format!("{}: {e}", dir.display()))?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.to_string_lossy().ends_with(".tar.zst"))
        .collect();
    c.sort();
    Ok(c)
}

/// What `--chunks-dir` holds: its chunks and the games they must contain, from the
/// list.txt scripts/pull_pi.sh writes beside them (without it a lost chunk would
/// only shrink the data).
pub fn chunk_dir(dir: &Path) -> Result<(Vec<PathBuf>, HashSet<String>), String> {
    let list = dir.join("list.txt");
    let text = std::fs::read_to_string(&list)
        .map_err(|e| format!("{}: {e} (scripts/pull_pi.sh writes it beside the chunks)", list.display()))?;
    Ok((chunks_in(dir)?, text.lines().filter(|l| !l.is_empty()).map(Into::into).collect()))
}

/// Deletes the outputs of an earlier or a failed run.
pub fn remove_outputs(paths: &[PathBuf]) {
    for path in paths {
        // a pipe holds no old result, and /dev/fd/N cannot be removed
        #[cfg(unix)]
        if std::fs::metadata(path).is_ok_and(|m| std::os::unix::fs::FileTypeExt::is_fifo(&m.file_type())) {
            continue;
        }
        if let Err(e) = std::fs::remove_file(path) {
            assert!(e.kind() == std::io::ErrorKind::NotFound, "{}: {e}", path.display());
        }
    }
}

/// Waits for the reader. If a chunk could not be read, or a listed game was in no
/// chunk, removes `outputs` and ends the run.
pub fn finish_reading(reader: JoinHandle<Result<(), String>>, outputs: &[PathBuf]) {
    let error = match reader.join() {
        Ok(Ok(())) => return,
        Ok(Err(e)) => e,
        Err(_) => "reading the matches failed (see above)".into(),
    };
    remove_outputs(outputs);
    fail(&error)
}

/// Reader thread: sends games in batches so only a few are in memory. Fails when
/// a game in `expected` was in no file (not checked when `limit` stops the run).
pub fn read_games(
    matches_dir: Option<&Path>,
    chunks: &[PathBuf],
    mut expected: HashSet<String>,
    limit: usize,
    wants: impl Fn(&str) -> bool,
    tx: SyncSender<Vec<Game>>,
) -> Result<(), String> {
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
                return Ok(());
            }
        }
    }
    for chunk in chunks {
        let dec = zstd::Decoder::new(File::open(chunk).expect("open chunk")).expect("zstd");
        let mut ar = tar::Archive::new(dec);
        for entry in ar.entries().expect("tar") {
            let mut e = entry.expect("tar entry");
            let name = e.path().map(|p| p.to_string_lossy().into_owned()).unwrap_or_default();
            expected.remove(Path::new(&name).file_name().and_then(|n| n.to_str()).unwrap_or(""));
            if !name.ends_with(".json") || !wants(&name) {
                continue;
            }
            let mut data = Vec::with_capacity(e.size() as usize);
            e.read_to_end(&mut data).expect("tar read");
            if !push(name, data, &mut batch) {
                return Ok(());
            }
        }
    }
    if !batch.is_empty() {
        let _ = tx.send(batch);
    }
    match expected.iter().min() {
        Some(e) => Err(format!("{} matches in list.txt are in no chunk, e.g. {e}", expected.len())),
        None => Ok(()),
    }
}
