# BortyDota



Dota 2 item builds ranked by **win probability added (ΔW)**, not raw win rate.
A Dota version of coachless.gg. Based on Jalovaara (Aalto, 2024).

**Status:** current-state win-probability and first-item WPA pipelines are
running on one patch.

The current-state model remains the source of calibrated probabilities. The
first WPA slice evaluates one first completed non-consumable item per player
and match using out-of-sample, action-blind probabilities.

## Reproduce the pipeline

The pipeline has three local stages:

1. Collect completed parsed matches from OpenDota.
2. Convert each match into leakage-safe current-state snapshots.
3. Train and evaluate the win-probability models locally.

The first WPA analysis adds five local stages after snapshots are available:

1. Extract validated first-item actions from cached match metadata.
2. Train the action-blind WPA probability artifact.
3. Score action start and end states on the frozen test split.
4. Aggregate DeltaW by item, hero, and context.
5. Run action reconstruction and symmetry audits.

### 1. Install prerequisites and dependencies

Use Python 3.10 or newer. The examples below use the Windows `py` launcher;
replace `py -3` with `python` if that is how Python is registered on your
machine.

From the repository root, install the Python dependencies:

```
py -3 -m pip install -r requirements.txt
```

The project uses Python 3, `requests`, pandas, scikit-learn, LightGBM,
joblib, and python-dotenv.

### 2. Configure an OpenDota API key

An API key is optional. It can provide higher limits depending on the
associated OpenDota account, but it does not need to be committed to the
repository.

No key is the default. Without one OpenDota allows 60 calls a minute and
3,000 a day, and the collector stays under both. The Pi collector runs free
and ignores any key (paid pulls were switched off on 2026-12-15).

Do not paste a real API key into Python source or commit it to Git. The
collector loads `OPENDOTA_API_KEY` from the gitignored `.env` file and sends it
in the `Authorization` header.

Copy [.env.example](./.env.example) to a local, gitignored `.env` file and add
the key:

```
OPENDOTA_API_KEY=your-key-here
```

The `.env` file is ignored by Git. To verify that the key is loaded without
printing it:

```powershell
if ($env:OPENDOTA_API_KEY) {
    "API key is loaded"
} else {
    "API key is missing"
}
```

The Python collector also loads `.env` directly, so VS Code terminal
environment injection is not required.

### Optional: use the desktop GUI

The same workflow is available in a simple Tkinter desktop GUI:

```powershell
py -3 src\gui.py
```

The GUI provides:

- An optional masked API-key field
- Accepted-match and page-limit controls
- Minimum match-age control to avoid spending detail requests on fresh,
  usually-unparsed games
- Requests-per-minute control for authenticated accounts
- Bounded parallel match-detail workers
- A per-run API-attempt limit
- Separate buttons for pulling data, building snapshots, and training
- A `Run all three` button for the complete pipeline
- An **Audit evaluation** button for split and label-shuffle checks
- WPA controls for extracting actions, training the action-blind model,
  scoring, aggregating, and auditing
- A `Run all WPA` button for the complete first-item WPA pipeline
- WPA settings for score split, support threshold, bootstrap repetitions,
  shuffle checks, symmetry sample size, and LightGBM trees/jobs
- An interactive WPA ranking viewer for overall items, hero/item rows,
  purchase phases, and initial-probability bands
- A `Restart GUI` button that preserves cached settings but not the API key
- Live command output
- Determinate progress for accepted matches, processed match files, and
  training phases
- Per-run and cumulative monthly API usage, snapshot, and model-metric output panels

The API key entered in the GUI is passed to the child process only for that
run. It is not written to `.env`, displayed in command output, or persisted by
the GUI. If you prefer persistent configuration, use the `.env` workflow above.
The other collection settings are cached in
`data/gui_settings.json` and restored when the GUI relaunches.

The **API attempts this run** field limits all OpenDota attempts made by the
collection stage, including retries. The GUI displays both the requests used by
the last run and the cumulative count recorded in `data/api_usage.json`.

The **Requests/minute** field defaults to the free-tier limit of 60. Values
above 60 require an API key and should only be used when the associated
OpenDota account explicitly permits the higher rate. Without a key, both the
GUI and collector reject higher values.

The **Workers** field controls the number of concurrent detailed-match
requests. It defaults to 4. The shared rolling rate limiter, per-run budget,
and monthly budget apply across all workers and collector processes that use
the same usage directory. The rolling limiter state is stored in
`data/api_rate_limit.json` beside the usage ledger, and its lock coordinates
separate GUI/CLI runs. Increase it only when the API account permits the
resulting concurrency; more workers do not override any OpenDota limit.

### Launch a local interface

From the repository root, the launcher opens the browser dashboard by default:

```powershell
py -3 launch.py
```

To launch a specific interface:

```powershell
py -3 launch.py desktop
py -3 launch.py web
```

The `web` option requires the web dependencies to be installed first:

```powershell
cd web
npm install
cd ..
```

Use `--no-browser` when you want to start a service without opening a browser.

### 3. Pull completed match data from OpenDota

Collect 50 accepted current-patch ranked matches:

```powershell
py -3 src\fetch_matches.py 50 --source public
```

The collector only accepts matches that have:

- Completed results
- The current patch
- Ranked matchmaking mode (currently `game_mode_all_draft` in OpenDota's
  public feed)
- Ten human players
- OpenDota parsed data
- OpenDota GC metadata
- Historical inventory snapshots for all ten players
- Ability metadata for all ten players

By default it requests candidate rows from `/publicMatches`, which lets it
discard in-progress, unranked, non-target-mode, and too-fresh rows before
spending a detail request. The default maturity window is 2 hours after
match completion because OpenDota often has not finished parsing newer games.
Deferred IDs are persisted in `data/collector_state.json` and retried once
they mature. It then fetches each eligible detailed match once with `?meta=1`.
Use `--source parsed` when you specifically want the
`/parsedMatches` scan; that endpoint returns IDs without the lobby and mode
fields needed for this pre-filter, so it normally makes more rejected detail
requests.

Useful collection options:

```
py -3 src\fetch_matches.py 5000 --source public
py -3 src\fetch_matches.py 5000 --source public --workers 4 --max-requests 240
py -3 src\fetch_matches.py 50 --source public --max-pages 20
py -3 src\fetch_matches.py 50 --source public --reset-cursor
py -3 src\fetch_matches.py 50 --source public --min-age-minutes 0
```

The collector resumes from `data/collector_state.json`. Use
`--reset-cursor` only when deliberately starting the candidate scan again.
If OpenDota rejects a saved pagination cursor with a `400`, the collector
automatically retries once from the newest candidate page.
Downloaded match JSON is cached in `data/matches/`, so rerunning the command
does not refetch existing detailed matches. The collector scans the cache
before creating detail-request workers and skips every matching ID; use
`--refresh` only when you deliberately want to redownload existing files.
The requested accepted-match count therefore applies to newly downloaded
matches, not matches already present locally.
Static constants are cached in `data/constants/`; the small patch constants
file is refreshed on each collection run so a patch change does not make the
current-patch filter stale.

#### API limits and terms

All requests, including constants, pagination, detailed matches, and retries,
pass through the same rolling limit of 60 attempts per 60-second window. The
collector has no artificial per-request delay, but it honors `Retry-After` and
backs off on transient server errors.

It also maintains a local 50,000-call monthly guard in
`data/api_usage.json`. Do not bypass these guards when using the free tier.
The ledger is protected for concurrent workers and separate collector
processes, so parallel detail requests do not corrupt the usage file.
Transient Windows file-lock conflicts while replacing the ledger are retried
before the collector reports a failure.
OpenDota’s current terms and limits may change; check the official
[OpenDota API schema](https://api.opendota.com/api) and
[API-key documentation](https://www.opendota.com/api-keys) for current limits
and usage terms.

Ability-related constant endpoints are currently disabled to reduce API
requests. Ability metadata embedded in each detailed match response is still
stored.

The collector reports API attempts and rejection reasons at the end of each
run. Cached responses that are temporarily incomplete (`not_parsed`,
`missing_gcdata`, or missing player history) are rechecked automatically after
a two-hour cooldown; the cache file's write time starts that cooldown.
When a detail request—whether for a new public-feed candidate or an expired
cached response—finds an unparsed match, the collector queues
`POST /request/{match_id}`, fetches the detail response, and polls again every
60 seconds until `has_parsed` is true or five minutes have elapsed. A timeout
caches the latest response and leaves the match eligible for the normal
two-hour retry cooldown.
Permanent filter rejections remain cached. Use `--refresh` when you explicitly
want OpenDota to reprocess every existing match. Set `--min-age-minutes 0` to
disable the maturity window when freshness is more important than
accepted-match throughput.

### 4. Build state snapshots

After collection, build the normalized snapshot table:

```
py -3 src\build_snapshots.py
```

This creates one row per 60-second game-state timestamp. It reconstructs:

- Every player’s XP and gold
- Historical inventory and backpack state
- Player level
- Ability state where timestamps can be aligned
- Active observer and sentry wards using only events at or before the snapshot
- Current tower, barracks, and ancient state from prior building events

The builder excludes kills, deaths, kill logs, last hits, denies, damage,
healing, draft history, and terminal-only values.

The main output is:

```text
data\snapshots.csv
```

The per-match build report is:

```text
data\snapshot_manifest.jsonl
```

### 5. Train and evaluate the model

Train the logistic-regression baseline and calibrated LightGBM model:

```
py -3 src\train_model.py
```

The first training run creates [evaluation_split.json](./evaluation_split.json).
Its chronological
calibration and test cutoffs are frozen. When newer same-patch matches are
pulled later, every match at or after the frozen test cutoff is automatically
added to the independent test set rather than being moved into training.
Delete or explicitly reset that file only when intentionally starting a new
evaluation campaign:

```powershell
py -3 src\train_model.py --reset-split-plan
```

Training uses match-level chronological splits:

- 70% of matches for training
- 15% for sigmoid calibration
- 15% for final testing

Snapshots from one match are never split across these sets. The command writes:

```text
data\model\win_probability.joblib
data\model\metrics.json
```

`metrics.json` contains results for:

- Logistic regression baseline
- Raw LightGBM
- Globally calibrated LightGBM
- 10-minute time-bucket calibrated LightGBM

Reported metrics include log loss, Brier score, accuracy, ROC-AUC, and
20-bin expected calibration error. For this project, log loss, Brier score,
and calibration are more important than accuracy alone.

The metrics file also contains:

- Match-balanced metrics, so long matches do not dominate evaluation
- Match-level bootstrap confidence intervals for every reported metric
- Row-weighted and match-balanced breakdowns for every metric at each
  60-second game-time minute, with row and match counts
- The frozen split cutoffs and exact match IDs in each split

The minute breakdown uses `floor(snapshot_time / 60)`, so minute `0` contains
snapshots from 0 through 59 seconds. ROC-AUC is `null` for a minute that
contains only one outcome class; the other metrics remain available.

### 6. Inspect the results

Print the saved metrics:

```powershell
Get-Content data\model\metrics.json
```

Inspect the generated snapshot dimensions and match count:

```powershell
py -3 -c "import pandas as pd; d=pd.read_csv('data\snapshots.csv'); print(d.shape); print(d.match_id.nunique())"
```

The trained artifact contains the feature preprocessing, LightGBM model, and
held-out sigmoid calibrator. It can be loaded locally with joblib:

```python
import joblib

artifact = joblib.load("data/model/win_probability.joblib")
preprocessor = artifact["preprocessor"]
model = artifact["model"]
calibrator = artifact["calibrator"]
```

For new predictions, apply the same snapshot feature expansion and
preprocessing used during training, obtain the raw LightGBM probability, then
pass its logit through the saved calibrator.

### 7. Audit the evaluation

Run the evaluation audit locally:

```powershell
py -3 src\audit_model.py
```

The audit checks:

- No match appears in multiple splits
- The test set respects the frozen future cutoff
- No duplicate match/snapshot rows
- No inconsistent labels within a match
- No forbidden target-like feature names
- No negative inventory ages
- No structural-state time reversals
- A match-level label-shuffle control whose ROC-AUC should be near 0.5

The report is written to:

```text
data\model\audit.json
```

#### Interpreting the audit

The audit is a set of safety checks, not a replacement for model evaluation.
Use it before interpreting the LightGBM metrics.

| Field | Passing result | Meaning if it fails |
|---|---|---|
| `split_overlap` | `false` | The same match appears in more than one split. Stop and fix this before trusting metrics. |
| `future_test_cutoff_respected` | `true` | Every test match is at or after the frozen chronological test boundary. |
| `duplicate_snapshot_rows` | `0` | No match has duplicate snapshots at the same timestamp. |
| `inconsistent_match_labels` | `0` | Every snapshot from a match has the same final outcome label. |
| `forbidden_features` | `[]` | No obvious target, final-state, or excluded outcome feature entered the model. |
| `ability_features_used` | `[]` | The currently unreliable ability-state reconstruction is not being used by the model. |
| `negative_inventory_ages` | `0` | Inventory snapshots never come from after the state timestamp. |
| `structural_monotonicity_violations` | `0` | Tower, barracks, and ancient destruction counts never move backwards within a match. |

The label-shuffle control is especially important. It randomly assigns match
outcomes to training matches, retrains the model, and evaluates on the real
test labels. Its ROC-AUC should be close to `0.5`:

```text
0.50  expected: no predictive signal
0.45–0.55  usually acceptable for a small number of repetitions
above 0.55 or below 0.45  investigate possible leakage or an audit bug
```

Do not interpret one shuffle as definitive; use several repetitions and look
at the mean and spread. The current three-repeat audit has a mean shuffled
ROC-AUC of approximately `0.497`, which is the expected result.

The audit passing does not mean the model is perfect. Also inspect
`metrics.json`:

- **ROC-AUC:** ranking/discrimination; higher is better, but it is not a
  probability-calibration measure.
- **Log loss:** probability quality with a strong penalty for confident wrong
  predictions; lower is better.
- **Brier score:** squared probability error; lower is better.
- **ECE:** average calibration gap; lower is better, but it can be unstable
  with sparse time buckets.
- **Match-balanced metrics:** give each match equal total weight and should be
  preferred when comparing against row-weighted metrics.
- **Bootstrap intervals:** show uncertainty across independent matches. If two
  models' intervals overlap substantially, the apparent improvement may not be
  statistically meaningful.

The final test matches must not be used to choose features, tune
hyperparameters, select calibration methods, or decide when to stop
development. Future same-patch matches are added after the frozen test cutoff
and should be treated as new independent evidence.

### 8. Calculate first-item WPA

After building `data\snapshots.csv`, extract the first completed,
non-consumable item action for each player and match:

```powershell
py -3 src\extract_item_actions.py
```

This uses `purchase_log` for event timing and inventory snapshots for
validation and item-hold boundaries. It writes:

```text
data\wpa\actions.csv
data\wpa\diagnostics.json
```

Train the separate action-blind model used for item evaluation:

```powershell
py -3 src\train_model.py --action-blind
```

The action-blind mode excludes item, backpack, and neutral-item identity
features. The ordinary `py -3 src\train_model.py` command remains unchanged.
The WPA artifact and metrics are:

```text
data\model\wpa_win_probability.joblib
data\model\wpa_metrics.json
```

Score only the frozen chronological test actions by default:

```powershell
py -3 src\score_wpa.py
```

The scorer uses calibrated team-perspective probabilities and computes:

```text
DeltaW = buyer_team_probability_at_end
         - buyer_team_probability_before_purchase
```

It also enforces Radiant/Dire symmetry at prediction time. Outputs are:

```text
data\wpa\scored_actions.csv
data\wpa\scoring_diagnostics.json
```

Aggregate item and hero results with match-cluster bootstrap intervals:

```powershell
py -3 src\aggregate_wpa.py
```

The default public-support threshold is 100 actions per result. The generated
result file contains overall item rankings, hero/item rankings, purchase-time
phases, initial-probability bands, raw win rate for comparison, and support
flags:

```text
data\wpa\results.json
data\wpa\aggregation_diagnostics.json
```

Run the WPA audit before interpreting the rankings:

```powershell
py -3 src\audit_wpa.py
```

The audit checks action uniqueness, inventory reconstruction, state windows,
probability conversion, action-blind feature selection, side symmetry, and a
within-context item-label shuffle control. Its report is:

```text
data\wpa\audit.json
```

The first WPA results are observational. They should not be interpreted as
causal item effects or added together across overlapping future item windows.

## Website and tests

The public site is static HTML built from the two exported stats files
(`web/public/stats/site.json` and `draft.json`). No data pull is needed to
rebuild it:

```powershell
.venv\Scripts\python.exe site\build_site.py
.venv\Scripts\python.exe -m http.server 8090 --directory site\dist
```

`build_site.py` writes the home page, hero pages, an items index, one page per
item (`/items/<item-name>/`), the counter build page, premium and how-it-works pages
into `site/dist/`. Browser scripts and styles are in `site/static/`
(`site.js` for hero search and table filters, `draft.js` for draft scoring,
`site.css`). Browser scripts live in `site/static/`.

Hero and item pages lead with the **5-minute** ΔW (win chance 5 minutes after
the buy minus at the buy, about 2.3x tighter than "until sold or game end") and
show 2nd/3rd core item tables and timing curves (ΔW by the minute the item was
bought). That data is the `build` key in `site.json`, added by
`src/export_build.py` after `export_data.py` (patch day runs both):

```powershell
.venv\Scripts\python.exe src\export_build.py
```

**Core items** are items worth 2,000+ gold (`config/core_items.json`; change it
per run with `--min-cost 2500`). `src/core_items.py` re-ranks each player's
buys 1st/2nd/3rd under that rule, so cheap pickups like Mask of Madness or Drum
no longer take the 1st slot. Hero pages and the items list have a toggle back to
the old "first item bought" view, and item pages show a report card (grade, best
slot, best minute, heroes it helps and hurts most) plus a `report-card.png` share
image used for link previews (needs Pillow). Grade cut-offs live in
`config/core_items.json` under `grades`: see [docs/report-card-grades.md](./report-card-grades.md)
and [docs/ideas/core-items.md](./docs/ideas/core-items.md).

Run the automated tests (no network; they take about 10 seconds):

```powershell
pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest
```

## Generated data and model files

The following paths are generated locally and are ignored by Git:

| Path | Purpose |
|---|---|
| `data/matches/` | Cached raw OpenDota match responses |
| `data/constants/` | Cached static OpenDota constants |
| `data/match_manifest.jsonl` | API collection inclusion/rejection records |
| `data/collector_state.json` | Resumable candidate-pagination cursor |
| `data/api_usage.json` | Local monthly API-attempt ledger |
| `evaluation_split.json` | Frozen chronological calibration/test cutoffs |
| `data/snapshots.csv` | Normalized training/evaluation states |
| `data/snapshot_manifest.jsonl` | Snapshot-build inclusion/rejection records |
| `data/model/win_probability.joblib` | Trained preprocessing, model, and calibrators |
| `data/model/metrics.json` | Model evaluation metrics and split details |
| `data/model/audit.json` | Leakage, split-isolation, and label-shuffle audit |
| `data/model/wpa_win_probability.joblib` | Action-blind calibrated WPA model |
| `data/model/wpa_metrics.json` | Action-blind WPA model metrics |
| `data/wpa/actions.csv` | First-item action candidates and validation status |
| `data/wpa/diagnostics.json` | Action extraction coverage and exclusion reasons |
| `data/wpa/scored_actions.csv` | Out-of-sample action probabilities and DeltaW |
| `data/wpa/scoring_diagnostics.json` | WPA scoring coverage and DeltaW summary |
| `data/wpa/results.json` | Aggregated item, hero, and context results |
| `data/wpa/aggregation_diagnostics.json` | WPA aggregation coverage summary |
| `data/wpa/audit.json` | Action integrity, symmetry, and shuffle audit |
| `data/gui_settings.json` | Cached GUI collection settings (never the API key) |

See [model_plan.txt](./model_plan.txt) for the state definition, OpenDota
metadata requirements, feature exclusions, and validation plan.
See [WPA-model-plan.txt](./WPA-model-plan.txt) for the action definition,
WPA formulas, aggregation scope, and implementation phases.
