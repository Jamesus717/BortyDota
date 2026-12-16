"""Simple desktop front end for the Dota WPA data and model pipeline."""

from __future__ import annotations

import json
import math
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Callable


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
METRICS_PATH = DATA_DIR / "model" / "metrics.json"
AUDIT_PATH = DATA_DIR / "model" / "audit.json"
WPA_METRICS_PATH = DATA_DIR / "model" / "wpa_metrics.json"
WPA_RESULTS_PATH = DATA_DIR / "wpa" / "results.json"
WPA_AUDIT_PATH = DATA_DIR / "wpa" / "audit.json"
WPA_DIAGNOSTICS_PATH = DATA_DIR / "wpa" / "diagnostics.json"
WPA_SCORING_DIAGNOSTICS_PATH = DATA_DIR / "wpa" / "scoring_diagnostics.json"
SNAPSHOTS_PATH = DATA_DIR / "snapshots.csv"
USAGE_PATH = DATA_DIR / "api_usage.json"
HEROES_PATH = DATA_DIR / "constants" / "heroes.json"
SETTINGS_PATH = DATA_DIR / "gui_settings.json"
GUI_SETTING_NAMES = (
    "limit",
    "source",
    "max_pages",
    "max_requests",
    "request_limit",
    "workers",
    "min_age_minutes",
    "wpa_split",
    "wpa_min_actions",
    "wpa_bootstrap_repetitions",
    "wpa_shuffle_repetitions",
    "wpa_shuffle_min_actions",
    "wpa_symmetry_rows",
    "wpa_trees",
    "wpa_jobs",
)
DEFAULT_GUI_SETTINGS = {
    "limit": "50",
    "source": "public",
    "max_pages": "20",
    "max_requests": "60",
    "request_limit": "1000",
    "workers": "4",
    "min_age_minutes": "30",
    "wpa_split": "test",
    "wpa_min_actions": "100",
    "wpa_bootstrap_repetitions": "500",
    "wpa_shuffle_repetitions": "100",
    "wpa_shuffle_min_actions": "50",
    "wpa_symmetry_rows": "1000",
    "wpa_trees": "300",
    "wpa_jobs": "-1",
}
WPA_STAGE_NAMES = {
    "wpa_extract": "Extract actions",
    "wpa_train": "Train action-blind model",
    "wpa_score": "Score actions",
    "wpa_aggregate": "Aggregate results",
    "wpa_audit": "Audit WPA",
}


def load_gui_settings(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"GUI settings cache must contain an object: {path}")

    settings: dict[str, str] = {}
    for name in GUI_SETTING_NAMES:
        setting = value.get(name)
        if setting is not None and not isinstance(setting, str):
            raise ValueError(
                f"GUI setting {name!r} must be a string: {path}"
            )
        if isinstance(setting, str):
            settings[name] = setting
    if settings.get("source") not in (None, "parsed", "public"):
        raise ValueError(f"GUI setting 'source' is invalid: {path}")
    if settings.get("wpa_split") not in (
        None,
        "train",
        "calibration",
        "test",
        "all",
    ):
        raise ValueError(f"GUI setting 'wpa_split' is invalid: {path}")
    return settings


def save_gui_settings(path: Path, settings: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cached = {
        name: settings[name]
        for name in GUI_SETTING_NAMES
        if name in settings
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(cached, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def load_hero_names(path: Path) -> dict[int, str]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not load hero constants: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Hero constants must contain an object: {path}")

    names: dict[int, str] = {}
    for raw_id, record in value.items():
        if not isinstance(record, dict):
            continue
        hero_id = record.get("id", raw_id)
        localized_name = record.get("localized_name")
        if (
            isinstance(hero_id, int)
            and not isinstance(hero_id, bool)
            and isinstance(localized_name, str)
            and localized_name
        ):
            names[hero_id] = localized_name
    return names


def hero_id_value(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and value.isdecimal():
        return int(value)
    return None


class PipelineGui:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Dota WPA Pipeline")
        self.root.geometry("1120x900")
        self.root.minsize(900, 700)
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.process: subprocess.Popen[str] | None = None

        self.settings_warning: str | None = None
        try:
            saved_settings = load_gui_settings(SETTINGS_PATH)
        except (OSError, ValueError) as exc:
            saved_settings = {}
            self.settings_warning = f"Could not load GUI settings cache: {exc}"

        self.limit = tk.StringVar(
            value=saved_settings.get("limit", DEFAULT_GUI_SETTINGS["limit"])
        )
        self.source = tk.StringVar(
            value=saved_settings.get("source", DEFAULT_GUI_SETTINGS["source"])
        )
        self.max_pages = tk.StringVar(
            value=saved_settings.get(
                "max_pages", DEFAULT_GUI_SETTINGS["max_pages"]
            )
        )
        self.max_requests = tk.StringVar(
            value=saved_settings.get(
                "max_requests", DEFAULT_GUI_SETTINGS["max_requests"]
            )
        )
        self.request_limit = tk.StringVar(
            value=saved_settings.get(
                "request_limit", DEFAULT_GUI_SETTINGS["request_limit"]
            )
        )
        self.workers = tk.StringVar(
            value=saved_settings.get(
                "workers", DEFAULT_GUI_SETTINGS["workers"]
            )
        )
        self.min_age_minutes = tk.StringVar(
            value=saved_settings.get(
                "min_age_minutes",
                DEFAULT_GUI_SETTINGS["min_age_minutes"],
            )
        )
        self.wpa_split = tk.StringVar(
            value=saved_settings.get(
                "wpa_split",
                DEFAULT_GUI_SETTINGS["wpa_split"],
            )
        )
        self.wpa_min_actions = tk.StringVar(
            value=saved_settings.get(
                "wpa_min_actions",
                DEFAULT_GUI_SETTINGS["wpa_min_actions"],
            )
        )
        self.wpa_bootstrap_repetitions = tk.StringVar(
            value=saved_settings.get(
                "wpa_bootstrap_repetitions",
                DEFAULT_GUI_SETTINGS["wpa_bootstrap_repetitions"],
            )
        )
        self.wpa_shuffle_repetitions = tk.StringVar(
            value=saved_settings.get(
                "wpa_shuffle_repetitions",
                DEFAULT_GUI_SETTINGS["wpa_shuffle_repetitions"],
            )
        )
        self.wpa_shuffle_min_actions = tk.StringVar(
            value=saved_settings.get(
                "wpa_shuffle_min_actions",
                DEFAULT_GUI_SETTINGS["wpa_shuffle_min_actions"],
            )
        )
        self.wpa_symmetry_rows = tk.StringVar(
            value=saved_settings.get(
                "wpa_symmetry_rows",
                DEFAULT_GUI_SETTINGS["wpa_symmetry_rows"],
            )
        )
        self.wpa_trees = tk.StringVar(
            value=saved_settings.get(
                "wpa_trees",
                DEFAULT_GUI_SETTINGS["wpa_trees"],
            )
        )
        self.wpa_jobs = tk.StringVar(
            value=saved_settings.get(
                "wpa_jobs",
                DEFAULT_GUI_SETTINGS["wpa_jobs"],
            )
        )
        self.wpa_view = tk.StringVar(value="Overall items")
        self.wpa_hero_filter = tk.StringVar(value="All heroes")
        self.hero_names: dict[int, str] = {}
        self.hero_ids_by_name: dict[str, int] = {}
        self.api_key = tk.StringVar()
        self.status = tk.StringVar(value="Ready")
        self.run_usage_start: int | None = None
        self.last_run_requests: int | None = None
        self.stop_requested = False
        self.current_stage = ""
        self.collect_progress = 0
        self.build_progress = 0
        self.train_progress = 0
        self.wpa_progress = 0

        self._build_layout()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if self.settings_warning is not None:
            self.append_output(f"WARNING: {self.settings_warning}\n")
        self._poll_events()
        self.refresh_outputs()

    def _build_layout(self) -> None:
        root = ttk.Frame(self.root, padding=12)
        root.pack(fill=tk.BOTH, expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)

        heading = ttk.Label(
            root,
            text="Dota WPA current-state win probability",
            font=("Segoe UI", 16, "bold"),
        )
        heading.grid(row=0, column=0, sticky="w")
        ttk.Label(
            root,
            text="Collect completed matches, build snapshots, train, and inspect results.",
        ).grid(row=1, column=0, sticky="w", pady=(2, 12))

        settings = ttk.LabelFrame(root, text="Collection settings", padding=10)
        settings.grid(row=2, column=0, sticky="ew")
        settings.columnconfigure(7, weight=1)

        ttk.Label(settings, text="Accepted matches").grid(row=0, column=0, padx=(0, 6))
        ttk.Entry(settings, textvariable=self.limit, width=8).grid(row=0, column=1)
        ttk.Label(settings, text="Source").grid(row=0, column=2, padx=(18, 6))
        ttk.Combobox(
            settings,
            textvariable=self.source,
            values=("public", "parsed"),
            state="readonly",
            width=10,
        ).grid(row=0, column=3)
        ttk.Label(settings, text="Max pages").grid(row=0, column=4, padx=(18, 6))
        ttk.Entry(settings, textvariable=self.max_pages, width=8).grid(row=0, column=5)
        ttk.Label(settings, text="Requests/minute").grid(
            row=0, column=6, padx=(18, 6)
        )
        ttk.Entry(settings, textvariable=self.max_requests, width=8).grid(row=0, column=7)
        ttk.Label(settings, text="Attempts this run").grid(
            row=0, column=8, padx=(18, 6)
        )
        ttk.Entry(settings, textvariable=self.request_limit, width=8).grid(
            row=0, column=9
        )
        ttk.Label(settings, text="Workers").grid(
            row=1, column=8, padx=(18, 6), pady=(10, 0)
        )
        ttk.Entry(settings, textvariable=self.workers, width=8).grid(
            row=1, column=9, pady=(10, 0)
        )
        ttk.Label(settings, text="Optional API key").grid(
            row=1, column=0, sticky="w", pady=(10, 0)
        )
        ttk.Entry(
            settings,
            textvariable=self.api_key,
            show="*",
            width=48,
        ).grid(row=1, column=1, columnspan=5, sticky="ew", pady=(10, 0))
        ttk.Label(settings, text="Minimum match age (minutes)").grid(
            row=1, column=6, padx=(18, 6), pady=(10, 0)
        )
        ttk.Entry(
            settings,
            textvariable=self.min_age_minutes,
            width=8,
        ).grid(row=1, column=7, pady=(10, 0))
        ttk.Label(
            settings,
            text=(
                "Key is used for this run only; >60 requests/min requires a "
                "key. Fresh matches are deferred until mature."
            ),
        ).grid(row=2, column=0, columnspan=10, sticky="w", pady=(6, 0))

        wpa_settings = ttk.LabelFrame(
            root,
            text="WPA analysis settings",
            padding=10,
        )
        wpa_settings.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        wpa_settings.columnconfigure(10, weight=1)
        ttk.Label(wpa_settings, text="Score split").grid(
            row=0, column=0, sticky="w", padx=(0, 6)
        )
        ttk.Combobox(
            wpa_settings,
            textvariable=self.wpa_split,
            values=("test", "all", "train", "calibration"),
            state="readonly",
            width=12,
        ).grid(row=0, column=1, sticky="w")
        ttk.Label(wpa_settings, text="Min actions").grid(
            row=0, column=2, padx=(18, 6)
        )
        ttk.Entry(
            wpa_settings,
            textvariable=self.wpa_min_actions,
            width=8,
        ).grid(row=0, column=3)
        ttk.Label(wpa_settings, text="Bootstrap repeats").grid(
            row=0, column=4, padx=(18, 6)
        )
        ttk.Entry(
            wpa_settings,
            textvariable=self.wpa_bootstrap_repetitions,
            width=8,
        ).grid(row=0, column=5)
        ttk.Label(wpa_settings, text="Model trees").grid(
            row=0, column=6, padx=(18, 6)
        )
        ttk.Entry(wpa_settings, textvariable=self.wpa_trees, width=8).grid(
            row=0, column=7
        )
        ttk.Label(wpa_settings, text="Model jobs").grid(
            row=0, column=8, padx=(18, 6)
        )
        ttk.Entry(wpa_settings, textvariable=self.wpa_jobs, width=8).grid(
            row=0, column=9
        )
        ttk.Label(wpa_settings, text="Shuffle repeats").grid(
            row=1, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Entry(
            wpa_settings,
            textvariable=self.wpa_shuffle_repetitions,
            width=8,
        ).grid(row=1, column=1, sticky="w", pady=(8, 0))
        ttk.Label(wpa_settings, text="Shuffle min actions").grid(
            row=1, column=2, padx=(18, 6), pady=(8, 0)
        )
        ttk.Entry(
            wpa_settings,
            textvariable=self.wpa_shuffle_min_actions,
            width=8,
        ).grid(row=1, column=3, pady=(8, 0))
        ttk.Label(wpa_settings, text="Symmetry rows").grid(
            row=1, column=4, padx=(18, 6), pady=(8, 0)
        )
        ttk.Entry(
            wpa_settings,
            textvariable=self.wpa_symmetry_rows,
            width=8,
        ).grid(row=1, column=5, pady=(8, 0))
        ttk.Label(
            wpa_settings,
            text=(
                "The default test split is out-of-sample. Results are "
                "observational; low-support rows remain exploratory."
            ),
        ).grid(row=2, column=0, columnspan=10, sticky="w", pady=(6, 0))

        actions = ttk.Frame(root)
        actions.grid(row=4, column=0, sticky="nsew", pady=(12, 0))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        actions.rowconfigure(4, weight=1)

        buttons = ttk.Frame(actions)
        buttons.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.collect_button = ttk.Button(buttons, text="1. Pull data", command=self.collect)
        self.collect_button.pack(side=tk.LEFT, padx=(0, 6))
        self.build_button = ttk.Button(buttons, text="2. Build snapshots", command=self.build)
        self.build_button.pack(side=tk.LEFT, padx=6)
        self.train_button = ttk.Button(buttons, text="3. Train model", command=self.train)
        self.train_button.pack(side=tk.LEFT, padx=6)
        self.pipeline_button = ttk.Button(
            buttons, text="Run all three", command=self.run_pipeline
        )
        self.pipeline_button.pack(side=tk.LEFT, padx=6)
        self.audit_button = ttk.Button(
            buttons, text="Audit evaluation", command=self.audit
        )
        self.audit_button.pack(side=tk.LEFT, padx=6)
        self.stop_button = ttk.Button(
            buttons, text="Stop", command=self.stop_process, state=tk.DISABLED
        )
        self.stop_button.pack(side=tk.LEFT, padx=6)
        self.restart_button = ttk.Button(
            buttons, text="Restart GUI", command=self.restart
        )
        self.restart_button.pack(side=tk.LEFT, padx=6)
        ttk.Button(buttons, text="Refresh results", command=self.refresh_outputs).pack(
            side=tk.RIGHT
        )

        wpa_buttons = ttk.Frame(actions)
        wpa_buttons.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(wpa_buttons, text="WPA:").pack(side=tk.LEFT, padx=(0, 6))
        self.wpa_extract_button = ttk.Button(
            wpa_buttons,
            text="4. Extract actions",
            command=self.extract_wpa_actions,
        )
        self.wpa_extract_button.pack(side=tk.LEFT, padx=6)
        self.wpa_train_button = ttk.Button(
            wpa_buttons,
            text="5. Train WPA",
            command=self.train_wpa,
        )
        self.wpa_train_button.pack(side=tk.LEFT, padx=6)
        self.wpa_score_button = ttk.Button(
            wpa_buttons,
            text="6. Score WPA",
            command=self.score_wpa,
        )
        self.wpa_score_button.pack(side=tk.LEFT, padx=6)
        self.wpa_aggregate_button = ttk.Button(
            wpa_buttons,
            text="7. Aggregate WPA",
            command=self.aggregate_wpa,
        )
        self.wpa_aggregate_button.pack(side=tk.LEFT, padx=6)
        self.wpa_audit_button = ttk.Button(
            wpa_buttons,
            text="8. Audit WPA",
            command=self.audit_wpa,
        )
        self.wpa_audit_button.pack(side=tk.LEFT, padx=6)
        self.wpa_pipeline_button = ttk.Button(
            wpa_buttons,
            text="Run all WPA",
            command=self.run_wpa_pipeline,
        )
        self.wpa_pipeline_button.pack(side=tk.LEFT, padx=6)

        view_bar = ttk.Frame(actions)
        view_bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(view_bar, text="View WPA results:").pack(side=tk.LEFT)
        self.wpa_view_combo = ttk.Combobox(
            view_bar,
            textvariable=self.wpa_view,
            values=(
                "Overall items",
                "Hero/item",
                "Purchase phase",
                "Initial probability band",
            ),
            state="readonly",
            width=24,
        )
        self.wpa_view_combo.pack(side=tk.LEFT, padx=(8, 6))
        ttk.Label(view_bar, text="Hero").pack(side=tk.LEFT, padx=(12, 6))
        self.wpa_hero_combo = ttk.Combobox(
            view_bar,
            textvariable=self.wpa_hero_filter,
            values=("All heroes",),
            state="readonly",
            width=20,
        )
        self.wpa_hero_combo.pack(side=tk.LEFT)
        self.wpa_view_button = ttk.Button(
            view_bar,
            text="Show WPA ranking",
            command=self.show_wpa_results,
        )
        self.wpa_view_button.pack(side=tk.LEFT, padx=8)

        progress = ttk.LabelFrame(actions, text="Progress", padding=8)
        progress.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        progress.columnconfigure(1, weight=1)
        ttk.Label(progress, text="1. Pull data").grid(row=0, column=0, sticky="w")
        self.collect_bar = ttk.Progressbar(progress, maximum=100, mode="determinate")
        self.collect_bar.grid(row=0, column=1, sticky="ew", padx=8)
        self.collect_info = ttk.Label(progress, text="Idle")
        self.collect_info.grid(row=0, column=2, sticky="w")
        ttk.Label(progress, text="2. Build snapshots").grid(row=1, column=0, sticky="w")
        self.build_bar = ttk.Progressbar(progress, mode="indeterminate")
        self.build_bar.grid(row=1, column=1, sticky="ew", padx=8)
        self.build_info = ttk.Label(progress, text="Idle")
        self.build_info.grid(row=1, column=2, sticky="w")
        ttk.Label(progress, text="3. Train model").grid(row=2, column=0, sticky="w")
        self.train_bar = ttk.Progressbar(progress, mode="indeterminate")
        self.train_bar.grid(row=2, column=1, sticky="ew", padx=8)
        self.train_info = ttk.Label(progress, text="Idle")
        self.train_info.grid(row=2, column=2, sticky="w")
        ttk.Label(progress, text="4-8. WPA analysis").grid(
            row=3, column=0, sticky="w"
        )
        self.wpa_bar = ttk.Progressbar(progress, mode="determinate")
        self.wpa_bar.grid(row=3, column=1, sticky="ew", padx=8)
        self.wpa_info = ttk.Label(progress, text="Idle")
        self.wpa_info.grid(row=3, column=2, sticky="w")

        output_frame = ttk.LabelFrame(actions, text="Command output", padding=6)
        output_frame.grid(row=4, column=0, sticky="nsew", padx=(0, 6))
        output_frame.rowconfigure(0, weight=1)
        output_frame.columnconfigure(0, weight=1)
        self.output = ScrolledText(output_frame, wrap=tk.NONE, state=tk.DISABLED)
        self.output.grid(row=0, column=0, sticky="nsew")

        results_frame = ttk.LabelFrame(actions, text="Results", padding=6)
        results_frame.grid(row=4, column=1, sticky="nsew", padx=(6, 0))
        results_frame.rowconfigure(0, weight=1)
        results_frame.columnconfigure(0, weight=1)
        self.results = ScrolledText(results_frame, wrap=tk.NONE, state=tk.DISABLED)
        self.results.grid(row=0, column=0, sticky="nsew")

        ttk.Label(root, textvariable=self.status).grid(
            row=5,
            column=0,
            sticky="w",
            pady=(8, 0),
        )

    def append_output(self, text: str) -> None:
        self.output.configure(state=tk.NORMAL)
        self.output.insert(tk.END, text)
        self.output.see(tk.END)
        self.output.configure(state=tk.DISABLED)
        self.update_progress_from_output(text)

    def reset_progress(self) -> None:
        self.collect_progress = 0
        self.build_progress = 0
        self.train_progress = 0
        self.wpa_progress = 0
        self.collect_bar.configure(value=0)
        self.build_bar.stop()
        self.train_bar.stop()
        self.wpa_bar.stop()
        self.wpa_bar.configure(value=0, maximum=len(WPA_STAGE_NAMES))
        self.collect_info.configure(text="Idle")
        self.build_info.configure(text="Idle")
        self.train_info.configure(text="Idle")
        self.wpa_info.configure(text="Idle")

    def start_stage_progress(self, stage: str) -> None:
        self.current_stage = stage
        if stage == "collect":
            self.collect_progress = 0
            self.collect_bar.configure(maximum=max(1, int(self.limit.get())), value=0)
            self.collect_info.configure(text="0 accepted")
        elif stage == "build":
            self.build_progress = 0
            total = len(list((DATA_DIR / "matches").glob("*.json")))
            self.build_bar.configure(
                mode="determinate",
                maximum=max(1, total),
                value=0,
            )
            self.build_info.configure(text=f"0/{total} files")
        elif stage == "train":
            self.train_progress = 0
            self.train_bar.configure(mode="determinate", maximum=100, value=0)
            self.train_info.configure(text="Starting")
        elif stage in WPA_STAGE_NAMES:
            self.wpa_bar.stop()
            self.wpa_bar.configure(
                mode="determinate",
                maximum=len(WPA_STAGE_NAMES),
                value=list(WPA_STAGE_NAMES).index(stage) + 1,
            )
            self.wpa_progress = list(WPA_STAGE_NAMES).index(stage) + 1
            self.wpa_info.configure(text=WPA_STAGE_NAMES[stage])

    def update_progress_from_output(self, text: str) -> None:
        if self.current_stage == "collect":
            accepted = len(re.findall(r": accepted\b", text))
            if accepted:
                self.collect_progress += accepted
                self.collect_bar.configure(value=self.collect_progress)
                self.collect_info.configure(
                    text=f"{self.collect_progress}/{self.collect_bar['maximum']} accepted"
                )
        elif self.current_stage == "build":
            built = len(re.findall(r"\.json: \d+ snapshots", text))
            rejected = len(re.findall(r"\.json: rejected:", text))
            processed = built + rejected
            if processed:
                self.build_progress += processed
                self.build_bar.configure(value=self.build_progress)
                self.build_info.configure(
                    text=f"{self.build_progress}/{self.build_bar['maximum']} files"
                )
        elif self.current_stage == "train":
            match = re.search(r"TRAIN_PROGRESS\s+(\d+)\s+(.+)", text)
            if match:
                self.train_progress = int(match.group(1))
                self.train_bar.configure(value=self.train_progress)
                self.train_info.configure(text=match.group(2).strip())
        elif self.current_stage in WPA_STAGE_NAMES:
            if text.strip().startswith("{"):
                self.wpa_info.configure(
                    text=f"{WPA_STAGE_NAMES[self.current_stage]} output received"
                )

    def set_results(self, text: str) -> None:
        self.results.configure(state=tk.NORMAL)
        self.results.delete("1.0", tk.END)
        self.results.insert(tk.END, text)
        self.results.configure(state=tk.DISABLED)

    def command_environment(self) -> dict[str, str]:
        environment = os.environ.copy()
        key = self.api_key.get().strip()
        if key:
            environment["OPENDOTA_API_KEY"] = key
        return environment

    def save_settings(self, *, notify: bool = False) -> bool:
        settings = {
            name: getattr(self, name).get()
            for name in GUI_SETTING_NAMES
        }
        try:
            save_gui_settings(SETTINGS_PATH, settings)
        except OSError as exc:
            message = f"Could not save GUI settings cache: {exc}"
            self.status.set(message)
            if notify:
                messagebox.showwarning("Settings not saved", message)
            else:
                self.append_output(f"WARNING: {message}\n")
            return False
        return True

    def close(self) -> None:
        self.save_settings(notify=True)
        self.root.destroy()

    def start_command(
        self,
        label: str,
        arguments: list[str],
        on_success: Callable[[], None] | None = None,
        *,
        stage: str | None = None,
    ) -> None:
        if stage is None:
            stage = (
                "collect"
                if label == "Pull data"
                else "build"
                if label == "Build snapshots"
                else "train"
                if label == "Train model"
                else "audit"
            )
        self.start_sequence(
            label,
            [(stage, arguments)],
            on_success=on_success,
        )

    def start_sequence(
        self,
        label: str,
        commands: list[tuple[str, list[str]]],
        *,
        on_success: Callable[[], None] | None = None,
    ) -> None:
        if self.process is not None:
            messagebox.showinfo("Pipeline busy", "A pipeline command is already running.")
            return
        if not commands:
            raise ValueError("Cannot start an empty command sequence")
        self.run_usage_start = self.read_usage_count()
        self.last_run_requests = None
        self.stop_requested = False
        self.reset_progress()
        self.start_stage_progress(commands[0][0])
        self.append_output(f"\n> {label}\n")
        self.status.set(f"Running: {label}")
        self.set_buttons(False)

        def worker() -> None:
            try:
                for stage, arguments in commands:
                    self.events.put(("stage", stage))
                    self.process = subprocess.Popen(
                        [sys.executable, *arguments],
                        cwd=ROOT,
                        env=self.command_environment(),
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                    )
                    assert self.process.stdout is not None
                    for line in self.process.stdout:
                        self.events.put(("output", line))
                    return_code = self.process.wait()
                    if return_code != 0:
                        self.events.put(("finished", str(return_code)))
                        return
                self.events.put(("finished", "0"))
                if on_success is not None:
                    self.events.put(("callback", ""))
            except (OSError, ValueError) as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def set_buttons(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        for button in (
            self.collect_button,
            self.build_button,
            self.train_button,
            self.pipeline_button,
            self.audit_button,
            self.wpa_extract_button,
            self.wpa_train_button,
            self.wpa_score_button,
            self.wpa_aggregate_button,
            self.wpa_audit_button,
            self.wpa_pipeline_button,
            self.wpa_view_button,
        ):
            button.configure(state=state)
        self.stop_button.configure(
            state=tk.DISABLED if enabled else tk.NORMAL
        )

    def stop_process(self) -> None:
        process = self.process
        if process is None or process.poll() is not None:
            return
        self.status.set("Stopping...")
        self.stop_requested = True
        try:
            process.terminate()
        except OSError as exc:
            self.append_output(f"ERROR stopping process: {exc}\n")
            return
        self.append_output("Stop requested.\n")

    def restart(self) -> None:
        process = self.process
        if process is not None and process.poll() is None:
            should_restart = messagebox.askyesno(
                "Restart GUI",
                "A pipeline command is still running. Stop it and restart the GUI?",
            )
            if not should_restart:
                return
            self.stop_process()

        self.save_settings(notify=True)
        script = Path(sys.argv[0]).resolve()
        try:
            subprocess.Popen(
                [sys.executable, str(script), *sys.argv[1:]],
                cwd=ROOT,
                env=os.environ.copy(),
            )
        except OSError as exc:
            messagebox.showerror("Restart failed", str(exc))
            return
        self.root.destroy()

    def collect(self) -> None:
        try:
            limit = int(self.limit.get())
            max_pages = int(self.max_pages.get())
            max_requests = int(self.max_requests.get())
            request_limit = int(self.request_limit.get())
            workers = int(self.workers.get())
            min_age_minutes = float(self.min_age_minutes.get())
        except ValueError:
            messagebox.showerror(
                "Invalid settings",
                "Collection settings must contain valid numbers.",
            )
            return
        if (
            limit <= 0
            or max_pages <= 0
            or max_requests <= 0
            or request_limit <= 0
            or workers <= 0
            or not math.isfinite(min_age_minutes)
            or min_age_minutes < 0
        ):
            messagebox.showerror(
                "Invalid settings",
                "Collection settings must be positive; match age may be zero.",
            )
            return
        if max_requests > 60 and not self.api_key.get().strip():
            messagebox.showerror(
                "API key required",
                "Requests/minute above 60 requires an OpenDota API key.",
            )
            return
        self.save_settings()
        self.start_command(
            "Pull data",
            [
                str(ROOT / "src" / "fetch_matches.py"),
                str(limit),
                "--source",
                self.source.get(),
                "--max-pages",
                str(max_pages),
                "--max-requests",
                str(max_requests),
                "--request-limit",
                str(request_limit),
                "--workers",
                str(workers),
                "--min-age-minutes",
                str(min_age_minutes),
            ],
            self.refresh_outputs,
        )

    def build(self) -> None:
        self.start_command(
            "Build snapshots",
            [str(ROOT / "src" / "build_snapshots.py")],
            self.refresh_outputs,
        )

    def train(self) -> None:
        self.start_command(
            "Train model",
            [str(ROOT / "src" / "train_model.py")],
            self.refresh_outputs,
        )

    def audit(self) -> None:
        self.start_command(
            "Audit evaluation",
            [
                str(ROOT / "src" / "audit_model.py"),
                "--shuffle-repeats",
                "3",
            ],
            self.refresh_outputs,
        )

    def wpa_settings_values(self) -> dict[str, int | str] | None:
        split = self.wpa_split.get().strip()
        if split not in ("test", "all", "train", "calibration"):
            messagebox.showerror(
                "Invalid WPA settings",
                "Score split must be test, all, train, or calibration.",
            )
            return None
        try:
            values = {
                "min_actions": int(self.wpa_min_actions.get()),
                "bootstrap_repetitions": int(
                    self.wpa_bootstrap_repetitions.get()
                ),
                "shuffle_repetitions": int(
                    self.wpa_shuffle_repetitions.get()
                ),
                "shuffle_min_actions": int(
                    self.wpa_shuffle_min_actions.get()
                ),
                "symmetry_rows": int(self.wpa_symmetry_rows.get()),
                "trees": int(self.wpa_trees.get()),
                "jobs": int(self.wpa_jobs.get()),
            }
        except ValueError:
            messagebox.showerror(
                "Invalid WPA settings",
                "WPA numeric settings must contain integers.",
            )
            return None
        if (
            values["min_actions"] <= 0
            or values["bootstrap_repetitions"] <= 0
            or values["shuffle_repetitions"] <= 0
            or values["shuffle_min_actions"] <= 0
            or values["symmetry_rows"] <= 0
            or values["trees"] <= 0
            or values["jobs"] == 0
            or values["jobs"] < -1
        ):
            messagebox.showerror(
                "Invalid WPA settings",
                "WPA counts must be positive; model jobs must be -1 or positive.",
            )
            return None
        values["split"] = split
        return values

    def extract_wpa_actions(self) -> None:
        self.save_settings()
        self.start_command(
            "WPA: Extract actions",
            [str(ROOT / "src" / "extract_item_actions.py")],
            self.refresh_outputs,
            stage="wpa_extract",
        )

    def train_wpa(self) -> None:
        values = self.wpa_settings_values()
        if values is None:
            return
        self.save_settings()
        self.start_command(
            "WPA: Train action-blind model",
            [
                str(ROOT / "src" / "train_model.py"),
                "--action-blind",
                "--trees",
                str(values["trees"]),
                "--jobs",
                str(values["jobs"]),
            ],
            self.refresh_outputs,
            stage="wpa_train",
        )

    def score_wpa(self) -> None:
        values = self.wpa_settings_values()
        if values is None:
            return
        self.save_settings()
        self.start_command(
            "WPA: Score actions",
            [
                str(ROOT / "src" / "score_wpa.py"),
                "--split",
                str(values["split"]),
            ],
            self.refresh_outputs,
            stage="wpa_score",
        )

    def aggregate_wpa(self) -> None:
        values = self.wpa_settings_values()
        if values is None:
            return
        self.save_settings()
        self.start_command(
            "WPA: Aggregate results",
            [
                str(ROOT / "src" / "aggregate_wpa.py"),
                "--min-actions",
                str(values["min_actions"]),
                "--bootstrap-repetitions",
                str(values["bootstrap_repetitions"]),
            ],
            self.refresh_outputs,
            stage="wpa_aggregate",
        )

    def audit_wpa(self) -> None:
        values = self.wpa_settings_values()
        if values is None:
            return
        self.save_settings()
        self.start_command(
            "WPA: Audit pipeline",
            [
                str(ROOT / "src" / "audit_wpa.py"),
                "--shuffle-repetitions",
                str(values["shuffle_repetitions"]),
                "--shuffle-min-actions",
                str(values["shuffle_min_actions"]),
                "--symmetry-rows",
                str(values["symmetry_rows"]),
            ],
            self.refresh_outputs,
            stage="wpa_audit",
        )

    def run_wpa_pipeline(self) -> None:
        values = self.wpa_settings_values()
        if values is None:
            return
        self.save_settings()
        commands = [
            (
                "wpa_extract",
                [str(ROOT / "src" / "extract_item_actions.py")],
            ),
            (
                "wpa_train",
                [
                    str(ROOT / "src" / "train_model.py"),
                    "--action-blind",
                    "--trees",
                    str(values["trees"]),
                    "--jobs",
                    str(values["jobs"]),
                ],
            ),
            (
                "wpa_score",
                [
                    str(ROOT / "src" / "score_wpa.py"),
                    "--split",
                    str(values["split"]),
                ],
            ),
            (
                "wpa_aggregate",
                [
                    str(ROOT / "src" / "aggregate_wpa.py"),
                    "--min-actions",
                    str(values["min_actions"]),
                    "--bootstrap-repetitions",
                    str(values["bootstrap_repetitions"]),
                ],
            ),
            (
                "wpa_audit",
                [
                    str(ROOT / "src" / "audit_wpa.py"),
                    "--shuffle-repetitions",
                    str(values["shuffle_repetitions"]),
                    "--shuffle-min-actions",
                    str(values["shuffle_min_actions"]),
                    "--symmetry-rows",
                    str(values["symmetry_rows"]),
                ],
            ),
        ]
        self.start_sequence(
            "Run all WPA",
            commands,
            on_success=self.refresh_outputs,
        )

    def run_pipeline(self) -> None:
        if self.process is not None:
            messagebox.showinfo("Pipeline busy", "A pipeline command is already running.")
            return
        try:
            limit = int(self.limit.get())
            max_pages = int(self.max_pages.get())
            max_requests = int(self.max_requests.get())
            request_limit = int(self.request_limit.get())
            workers = int(self.workers.get())
            min_age_minutes = float(self.min_age_minutes.get())
        except ValueError:
            messagebox.showerror(
                "Invalid settings",
                "Collection settings must contain valid numbers.",
            )
            return
        if (
            limit <= 0
            or max_pages <= 0
            or max_requests <= 0
            or request_limit <= 0
            or workers <= 0
            or not math.isfinite(min_age_minutes)
            or min_age_minutes < 0
        ):
            messagebox.showerror(
                "Invalid settings",
                "Collection settings must be positive; match age may be zero.",
            )
            return
        if max_requests > 60 and not self.api_key.get().strip():
            messagebox.showerror(
                "API key required",
                "Requests/minute above 60 requires an OpenDota API key.",
            )
            return

        self.save_settings()
        self.run_usage_start = self.read_usage_count()
        self.last_run_requests = None
        self.stop_requested = False
        self.reset_progress()
        self.start_stage_progress("collect")
        self.append_output("\n> Run all three\n")
        self.status.set("Running full pipeline")
        self.set_buttons(False)
        commands = [
            [
                str(ROOT / "src" / "fetch_matches.py"),
                str(limit),
                "--source",
                self.source.get(),
                "--max-pages",
                str(max_pages),
                "--max-requests",
                str(max_requests),
                "--request-limit",
                str(request_limit),
                "--workers",
                str(workers),
                "--min-age-minutes",
                str(min_age_minutes),
            ],
            [str(ROOT / "src" / "build_snapshots.py")],
            [str(ROOT / "src" / "train_model.py")],
        ]

        def worker() -> None:
            try:
                for command in commands:
                    stage = (
                        "collect"
                        if command[0].endswith("fetch_matches.py")
                        else "build"
                        if command[0].endswith("build_snapshots.py")
                        else "train"
                    )
                    self.events.put(("stage", stage))
                    self.process = subprocess.Popen(
                        [sys.executable, *command],
                        cwd=ROOT,
                        env=self.command_environment(),
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                    )
                    assert self.process.stdout is not None
                    for line in self.process.stdout:
                        self.events.put(("output", line))
                    return_code = self.process.wait()
                    if return_code != 0:
                        self.events.put(("finished", str(return_code)))
                        return
                self.events.put(("finished", "0"))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def read_usage_count(self) -> int | None:
        if not USAGE_PATH.exists():
            return 0
        try:
            value = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        requests = value.get("requests") if isinstance(value, dict) else None
        return requests if isinstance(requests, int) else None

    def refresh_wpa_hero_choices(self, results: dict[str, object]) -> None:
        records = results.get("by_hero")
        hero_ids: set[int] = set()
        if isinstance(records, list):
            for record in records:
                if isinstance(record, dict):
                    hero_id = hero_id_value(record.get("hero_id"))
                    if hero_id is not None:
                        hero_ids.add(hero_id)
        self.hero_names = load_hero_names(HEROES_PATH)
        self.hero_ids_by_name = {
            self.hero_names.get(hero_id, f"Hero {hero_id}"): hero_id
            for hero_id in hero_ids
        }
        values = [
            "All heroes",
            *sorted(self.hero_ids_by_name, key=str.casefold),
        ]
        self.wpa_hero_combo.configure(values=values)
        if self.wpa_hero_filter.get() not in values:
            self.wpa_hero_filter.set("All heroes")

    def hero_display_name(self, hero_id: object) -> str:
        normalized_id = hero_id_value(hero_id)
        if normalized_id is not None:
            return self.hero_names.get(
                normalized_id,
                f"Hero {normalized_id}",
            )
        return "-"

    def wpa_records_for_view(
        self,
        results: dict[str, object],
    ) -> tuple[list[dict[str, object]], str]:
        view = self.wpa_view.get()
        if view == "Hero/item":
            records = results.get("by_hero", [])
            title = "Hero/item WPA"
        elif view == "Purchase phase":
            records = [
                record
                for record in results.get("by_context", [])
                if isinstance(record, dict)
                and record.get("context_type") == "purchase_phase"
            ]
            title = "Purchase-phase WPA"
        elif view == "Initial probability band":
            records = [
                record
                for record in results.get("by_context", [])
                if isinstance(record, dict)
                and record.get("context_type")
                == "initial_probability_band"
            ]
            title = "Initial-probability-band WPA"
        else:
            records = results.get("overall", [])
            title = "Overall item WPA"
        if not isinstance(records, list):
            return [], title
        selected_hero_id = self.hero_ids_by_name.get(
            self.wpa_hero_filter.get()
        )
        filtered = [
            record
            for record in records
            if isinstance(record, dict)
            and (
                view == "Overall items"
                or selected_hero_id is None
                or hero_id_value(record.get("hero_id"))
                == selected_hero_id
            )
        ]
        filtered.sort(
            key=lambda record: (
                record.get("rank") is None,
                record.get("rank") or 999999,
                -(float(record.get("mean_delta_w") or 0.0)),
            )
        )
        return filtered, title

    def show_wpa_results(self) -> None:
        if not WPA_RESULTS_PATH.exists():
            messagebox.showinfo(
                "WPA results unavailable",
                "Run the WPA aggregation command before viewing rankings.",
            )
            return
        try:
            results = json.loads(
                WPA_RESULTS_PATH.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            messagebox.showerror("WPA results unavailable", str(exc))
            return
        if not isinstance(results, dict):
            messagebox.showerror(
                "WPA results unavailable",
                "The WPA results file must contain an object.",
            )
            return
        self.refresh_wpa_hero_choices(results)
        records, title = self.wpa_records_for_view(results)
        lines = [
            title,
            (
                f"Actions: {results.get('action_count', '?')} | "
                f"Matches: {results.get('match_count', '?')} | "
                f"Minimum actions: {results.get('minimum_actions', '?')}"
            ),
            "",
            "Rank  Hero               Context                 Item                 N     DeltaW(pp)   W(%)   Win(%)   CI(pp)           Status",
            "-" * 122,
        ]
        for record in records[:100]:
            rank = record.get("rank") or "-"
            hero = self.hero_display_name(record.get("hero_id"))
            context = record.get("context_value", "all")
            item = str(record.get("item_name") or record.get("item_key"))
            sample_size = record.get("sample_size", "?")
            delta = record.get("match_balanced_delta_w")
            initial = record.get("mean_initial_win_probability")
            win_rate = record.get("win_rate")
            ci = record.get("delta_w_bootstrap_95_ci") or [None, None]
            if isinstance(delta, (int, float)):
                delta_text = f"{delta * 100:+.2f}"
            else:
                delta_text = "-"
            if isinstance(initial, (int, float)):
                initial_text = f"{initial * 100:.1f}"
            else:
                initial_text = "-"
            if isinstance(win_rate, (int, float)):
                win_text = f"{win_rate * 100:.1f}"
            else:
                win_text = "-"
            if (
                isinstance(ci, list)
                and len(ci) == 2
                and all(isinstance(value, (int, float)) for value in ci)
            ):
                ci_text = f"[{ci[0] * 100:+.2f}, {ci[1] * 100:+.2f}]"
            else:
                ci_text = "-"
            lines.append(
                f"{str(rank):>4}  {hero:<18.18} {str(context):<23.23} "
                f"{item:<20.20} {str(sample_size):>5} "
                f"{delta_text:>11} {initial_text:>6} {win_text:>7} "
                f"{ci_text:<16} {record.get('support_status', '-')}"
            )
        if len(records) > 100:
            lines.append(f"\nShowing 100 of {len(records)} matching rows.")
        self.set_results("\n".join(lines))

    def refresh_outputs(self) -> None:
        parts: list[str] = []
        if self.last_run_requests is not None:
            parts.append(f"Requests used by last run: {self.last_run_requests}")
        if USAGE_PATH.exists():
            try:
                usage = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
                parts.append(f"API usage: {json.dumps(usage, indent=2)}")
            except (OSError, json.JSONDecodeError):
                parts.append("API usage: unavailable")
        if SNAPSHOTS_PATH.exists():
            parts.append(f"Snapshots: {SNAPSHOTS_PATH}")
            parts.append(f"Snapshot size: {SNAPSHOTS_PATH.stat().st_size:,} bytes")
        if METRICS_PATH.exists():
            try:
                metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
                parts.append(f"Model metrics:\n{json.dumps(metrics, indent=2)}")
            except (OSError, json.JSONDecodeError):
                parts.append("Model metrics: unavailable")
        if AUDIT_PATH.exists():
            try:
                audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
                parts.append(f"Evaluation audit:\n{json.dumps(audit, indent=2)}")
            except (OSError, json.JSONDecodeError):
                parts.append("Evaluation audit: unavailable")
        if WPA_METRICS_PATH.exists():
            try:
                metrics = json.loads(
                    WPA_METRICS_PATH.read_text(encoding="utf-8")
                )
                metric_sections = {
                    key: metrics[key]
                    for key in (
                        "metrics",
                        "match_balanced_metrics",
                        "match_bootstrap_95_ci",
                        "evaluation_minute_seconds",
                        "metrics_by_minute",
                        "match_balanced_metrics_by_minute",
                    )
                    if key in metrics
                }
                parts.append(
                    "WPA model metrics:\n"
                    + json.dumps(metric_sections, indent=2)
                )
            except (OSError, json.JSONDecodeError):
                parts.append("WPA model metrics: unavailable")
        if WPA_DIAGNOSTICS_PATH.exists():
            try:
                diagnostics = json.loads(
                    WPA_DIAGNOSTICS_PATH.read_text(encoding="utf-8")
                )
                parts.append(
                    "WPA action extraction:\n"
                    + json.dumps(diagnostics, indent=2)
                )
            except (OSError, json.JSONDecodeError):
                parts.append("WPA action extraction: unavailable")
        if WPA_SCORING_DIAGNOSTICS_PATH.exists():
            try:
                diagnostics = json.loads(
                    WPA_SCORING_DIAGNOSTICS_PATH.read_text(
                        encoding="utf-8"
                    )
                )
                parts.append(
                    "WPA scoring:\n"
                    + json.dumps(diagnostics, indent=2)
                )
            except (OSError, json.JSONDecodeError):
                parts.append("WPA scoring: unavailable")
        if WPA_AUDIT_PATH.exists():
            try:
                audit = json.loads(
                    WPA_AUDIT_PATH.read_text(encoding="utf-8")
                )
                parts.append(
                    "WPA audit:\n" + json.dumps(audit, indent=2)
                )
            except (OSError, json.JSONDecodeError):
                parts.append("WPA audit: unavailable")
        if WPA_RESULTS_PATH.exists():
            try:
                results = json.loads(
                    WPA_RESULTS_PATH.read_text(encoding="utf-8")
                )
                if isinstance(results, dict):
                    self.refresh_wpa_hero_choices(results)
                    parts.append(
                        "WPA results available. Use 'Show WPA ranking' "
                        "to filter the result table."
                    )
            except (OSError, json.JSONDecodeError):
                parts.append("WPA results: unavailable")
        self.set_results("\n\n".join(parts) if parts else "No outputs yet.")

    def _poll_events(self) -> None:
        try:
            while True:
                event, value = self.events.get_nowait()
                if event == "output":
                    self.append_output(value)
                elif event == "stage":
                    self.start_stage_progress(value)
                elif event == "finished":
                    usage_end = self.read_usage_count()
                    if (
                        self.run_usage_start is not None
                        and usage_end is not None
                    ):
                        self.last_run_requests = usage_end - self.run_usage_start
                    self.process = None
                    self.set_buttons(True)
                    if self.stop_requested:
                        self.status.set("Stopped")
                    else:
                        self.status.set(
                            "Finished successfully"
                            if value == "0"
                            else f"Failed (exit {value})"
                        )
                    if value == "0" and not self.stop_requested:
                        if self.current_stage == "collect":
                            self.collect_bar.configure(value=self.collect_bar["maximum"])
                            self.collect_info.configure(text="Complete")
                        elif self.current_stage == "build":
                            self.build_bar.configure(value=self.build_bar["maximum"])
                            self.build_info.configure(text="Complete")
                        elif self.current_stage == "train":
                            self.train_bar.configure(value=100)
                            self.train_info.configure(text="Complete")
                        elif self.current_stage in WPA_STAGE_NAMES:
                            self.wpa_bar.configure(
                                value=len(WPA_STAGE_NAMES)
                            )
                            self.wpa_info.configure(text="Complete")
                    self.refresh_outputs()
                elif event == "callback":
                    self.refresh_outputs()
                elif event == "error":
                    self.process = None
                    self.set_buttons(True)
                    self.status.set("Failed")
                    self.append_output(f"ERROR: {value}\n")
                    messagebox.showerror("Pipeline error", value)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_events)


def main() -> None:
    root = tk.Tk()
    PipelineGui(root)
    root.mainloop()


if __name__ == "__main__":
    main()
