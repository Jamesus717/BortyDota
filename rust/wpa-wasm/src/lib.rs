//! Tiny LightGBM evaluator: parses the text model (`booster.save_model`) and scores one feature row.
//!
//! Follows LightGBM's own tree walk: numerical splits (`<=`, missing type None/Zero/NaN, default_left),
//! categorical bitset splits, leaf sum, then the binary objective's sigmoid. No dependencies.
//! The plain `extern "C"` exports at the bottom are what the browser calls (no wasm-bindgen).

use std::cell::RefCell;
use std::collections::HashMap;

// kZeroThreshold is the float 1e-35f in LightGBM, so as a double it is 1.0000000180025095e-35.
const ZERO_THRESHOLD: f64 = 1e-35_f32 as f64;

struct Tree {
    split_feature: Vec<usize>,
    threshold: Vec<f64>,
    decision_type: Vec<u8>,
    left: Vec<i32>,
    right: Vec<i32>,
    leaf_value: Vec<f64>,
    cat_boundaries: Vec<usize>,
    cat_threshold: Vec<u32>,
}

pub struct Model {
    trees: Vec<Tree>,
    n_features: usize,
    sigmoid: f64,
}

fn nums<T: std::str::FromStr>(s: Option<&&str>) -> Result<Vec<T>, String> {
    match s {
        None => Ok(Vec::new()),
        Some(v) => v
            .split_whitespace()
            .map(|t| t.parse::<T>().map_err(|_| format!("bad number {t:?}")))
            .collect(),
    }
}

impl Model {
    pub fn parse(text: &str) -> Result<Model, String> {
        let mut head: HashMap<&str, &str> = HashMap::new();
        let mut blocks: Vec<HashMap<&str, &str>> = Vec::new();
        let mut cur: Option<HashMap<&str, &str>> = None;
        for line in text.lines() {
            let line = line.trim();
            if line.starts_with("end of trees") {
                break;
            }
            if line.starts_with("Tree=") {
                if let Some(c) = cur.take() {
                    blocks.push(c);
                }
                cur = Some(HashMap::new());
            } else if let Some((k, v)) = line.split_once('=') {
                match cur.as_mut() {
                    Some(c) => c.insert(k, v),
                    None => head.insert(k, v),
                };
            }
        }
        if let Some(c) = cur.take() {
            blocks.push(c);
        }
        let objective = head.get("objective").copied().unwrap_or("");
        if !objective.starts_with("binary") {
            return Err(format!("unsupported objective {objective:?}"));
        }
        let sigmoid = objective
            .split_whitespace()
            .find_map(|t| t.strip_prefix("sigmoid:"))
            .and_then(|v| v.parse::<f64>().ok())
            .unwrap_or(1.0);
        let n_features = head
            .get("max_feature_idx")
            .and_then(|v| v.parse::<usize>().ok())
            .ok_or("missing max_feature_idx")?
            + 1;
        let mut trees = Vec::with_capacity(blocks.len());
        for b in &blocks {
            if b.get("is_linear").is_some_and(|v| *v != "0") {
                return Err("linear trees are not supported".into());
            }
            let t = Tree {
                split_feature: nums(b.get("split_feature"))?,
                threshold: nums(b.get("threshold"))?,
                decision_type: nums(b.get("decision_type"))?,
                left: nums(b.get("left_child"))?,
                right: nums(b.get("right_child"))?,
                leaf_value: nums(b.get("leaf_value"))?,
                cat_boundaries: nums(b.get("cat_boundaries"))?,
                cat_threshold: nums(b.get("cat_threshold"))?,
            };
            let n = t.split_feature.len();
            if t.leaf_value.is_empty()
                || t.threshold.len() != n
                || t.decision_type.len() != n
                || t.left.len() != n
                || t.right.len() != n
                || t.leaf_value.len() != n + 1
            {
                return Err("inconsistent tree arrays".into());
            }
            trees.push(t);
        }
        if trees.is_empty() {
            return Err("no trees".into());
        }
        Ok(Model { trees, n_features, sigmoid })
    }

    pub fn n_features(&self) -> usize {
        self.n_features
    }

    /// Sum of leaf values over all trees (LightGBM `raw_score`).
    pub fn raw(&self, x: &[f64]) -> f64 {
        self.trees.iter().map(|t| t.leaf(x)).sum()
    }

    /// Probability of class 1 (LightGBM `predict`).
    pub fn predict(&self, x: &[f64]) -> Result<f64, String> {
        if x.len() < self.n_features {
            return Err(format!("need {} features, got {}", self.n_features, x.len()));
        }
        // LightGBM's predictor drops |v| <= 1e-35 from the row (reads back as 0.0); match it.
        let x: Vec<f64> = x.iter().map(|&v| if v.abs() <= ZERO_THRESHOLD { 0.0 } else { v }).collect();
        Ok(1.0 / (1.0 + (-self.sigmoid * self.raw(&x)).exp()))
    }
}

impl Tree {
    fn leaf(&self, x: &[f64]) -> f64 {
        if self.split_feature.is_empty() {
            return self.leaf_value[0];
        }
        let mut node = 0usize;
        loop {
            let next = if self.goes_left(node, x[self.split_feature[node]]) {
                self.left[node]
            } else {
                self.right[node]
            };
            if next < 0 {
                return self.leaf_value[!next as usize];
            }
            node = next as usize;
        }
    }

    fn goes_left(&self, node: usize, v: f64) -> bool {
        let dt = self.decision_type[node];
        let missing = (dt >> 2) & 3; // 0 None, 1 Zero, 2 NaN
        if dt & 1 == 1 {
            // categorical: left when the (integer) category is in the node's bitset
            let mut cat = 0i64;
            if v.is_nan() {
                if missing == 2 {
                    return false;
                }
            } else {
                if v < 0.0 {
                    return false;
                }
                cat = v as i64;
            }
            let idx = self.threshold[node] as usize;
            let (lo, hi) = (self.cat_boundaries[idx], self.cat_boundaries[idx + 1]);
            let (word, bit) = ((cat / 32) as usize, (cat % 32) as u32);
            return lo + word < hi && (self.cat_threshold[lo + word] >> bit) & 1 == 1;
        }
        let mut v = v;
        if v.is_nan() && missing != 2 {
            v = 0.0;
        }
        if (missing == 1 && (-ZERO_THRESHOLD..=ZERO_THRESHOLD).contains(&v)) || (missing == 2 && v.is_nan()) {
            return dt & 2 != 0; // default_left
        }
        v <= self.threshold[node]
    }
}

// ---- browser exports (single-threaded wasm: one loaded model per module) ----

thread_local! {
    static MODEL: RefCell<Option<Model>> = const { RefCell::new(None) };
}

/// Reserve `len` bytes the host can write into (model text, feature row).
#[no_mangle]
pub extern "C" fn wpa_alloc(len: usize) -> *mut u8 {
    let mut v = Vec::<u8>::with_capacity(len.max(8));
    let p = v.as_mut_ptr();
    std::mem::forget(v);
    p
}

/// Release a buffer from `wpa_alloc` (pass the same `len`).
///
/// # Safety
/// `ptr` must come from `wpa_alloc(len)` and not be used afterwards.
#[no_mangle]
pub unsafe extern "C" fn wpa_free(ptr: *mut u8, len: usize) {
    drop(Vec::from_raw_parts(ptr, 0, len.max(8)));
}

/// Parse the model text at `ptr`; returns the feature count, or -1 on any error.
///
/// # Safety
/// `ptr..ptr+len` must be readable memory.
#[no_mangle]
pub unsafe extern "C" fn wpa_load(ptr: *const u8, len: usize) -> i32 {
    let bytes = std::slice::from_raw_parts(ptr, len);
    match std::str::from_utf8(bytes).ok().and_then(|s| Model::parse(s).ok()) {
        Some(m) => {
            let n = m.n_features() as i32;
            MODEL.with(|c| *c.borrow_mut() = Some(m));
            n
        }
        None => -1,
    }
}

/// Win probability for the `n` f64 values at `ptr` (8-byte aligned); NaN if no model or too few features.
///
/// # Safety
/// `ptr` must point to `n` readable, aligned f64 values.
#[no_mangle]
pub unsafe extern "C" fn wpa_predict(ptr: *const f64, n: usize) -> f64 {
    let x = std::slice::from_raw_parts(ptr, n);
    MODEL.with(|c| match c.borrow().as_ref() {
        Some(m) => m.predict(x).unwrap_or(f64::NAN),
        None => f64::NAN,
    })
}
