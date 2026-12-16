# DotaWPA Lab (local dashboard)

A browser UI for running the pipeline and looking at the results as charts.
It runs the same scripts in `src/` that the README describes. It doesn't change them.

## Start it

From the project folder:

```
python dashboard/server.py
```

Then open http://127.0.0.1:8050

Only your own PC can open it. Stop it with **Ctrl+C**.

## What's on each tab

**Pipeline**
- Run each step with its settings, or run a whole stage at once.
- Watch the live output and progress bar.
- Green dot = that step's output file exists.
- "Why matches get rejected" shows where API calls are wasted.

**Model**
- Accuracy and log loss by game minute.
- All model variants side by side, with 95% ranges.
- The leakage audit as a pass/fail checklist.

**Items**
- Items ranked by ΔW, with 95% ranges. Pick a hero, or see all heroes.
- Win rate vs ΔW: shows why raw win rate is misleading.
- Calibration: predicted win % vs how often those teams really won.
- Spread of ΔW per purchase, and ΔW by purchase time and game state.
- A sortable table of everything.

## Experiments without moving the test cutoff

`evaluation_split.json` freezes the train/test boundary.
To try things on other data without touching it, point the dashboard at a different split file:

```
python dashboard/server.py --split-plan data/my_split.json
```

The file is created on the first training run if it doesn't exist.

## API key

The dashboard never asks for or shows the key.
The pull step reads `OPENDOTA_API_KEY` from `.env`, the same as the command line.
