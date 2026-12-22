//! Golden test: the Rust builder must reproduce the Python snapshots.csv for the
//! synthetic fixture in tests/golden byte for byte. (tests/test_rust_parity.py
//! checks the golden file against the live Python builder.)
use std::path::PathBuf;
use std::process::Command;

#[test]
fn matches_python_golden_bytes() {
    let golden = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../tests/golden");
    let out = std::env::temp_dir().join(format!("snap_golden_{}", std::process::id()));
    std::fs::create_dir_all(&out).unwrap();
    let status = Command::new(env!("CARGO_BIN_EXE_snapshots"))
        .args(["--matches-dir", golden.join("fixture/matches").to_str().unwrap()])
        .args(["--constants-dir", golden.join("fixture/constants").to_str().unwrap()])
        .args(["--config", PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../config/phase1.json").to_str().unwrap()])
        .args(["--output", out.join("snapshots.csv").to_str().unwrap()])
        .args(["--manifest", out.join("manifest.jsonl").to_str().unwrap()])
        .status()
        .expect("run snapshots");
    assert!(status.success());
    let got = std::fs::read(out.join("snapshots.csv")).unwrap();
    let want = std::fs::read(golden.join("snapshots.csv")).unwrap();
    assert!(got == want, "Rust snapshots.csv differs from tests/golden/snapshots.csv");
    std::fs::remove_dir_all(&out).ok();
}
