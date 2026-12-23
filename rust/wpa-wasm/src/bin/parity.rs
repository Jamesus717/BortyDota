//! `parity <model.txt> <rows.txt>`: one prediction per input row (whitespace-separated f64, "nan" ok),
//! printed with 17 significant digits. Used by tests/test_wpa_wasm_parity.py.
use std::fs;
use wpa_wasm::Model;

fn main() {
    let a: Vec<String> = std::env::args().collect();
    if a.len() != 3 {
        eprintln!("usage: parity <model.txt> <rows.txt>");
        std::process::exit(2);
    }
    let model = Model::parse(&fs::read_to_string(&a[1]).expect("model")).expect("parse model");
    for line in fs::read_to_string(&a[2]).expect("rows").lines().filter(|l| !l.trim().is_empty()) {
        let x: Vec<f64> = line.split_whitespace().map(|t| t.parse().expect("number")).collect();
        println!("{:.17e}", model.predict(&x).expect("predict"));
    }
}
