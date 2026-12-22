"""The /lab/wpa-calculator/ page: the win chance model running in the browser (Rust -> WASM). See docs/wasm-wpa.md."""

from __future__ import annotations

PATH = "/lab/wpa-calculator/"
CSS = '<link rel="stylesheet" href="/assets/wpa-calc.css">'
ASSETS = ["wpa-calc.js", "wpa-calc.css", "wpa.wasm", "wpa-model.txt", "wpa-spec.json"]

# (id, label, min, max, step, start). Radiant minus Dire for the leads.
FIELDS = [
    ("minute", "Game time (minutes)", 0, 60, 1, 20),
    ("nw", "Net worth lead, Radiant minus Dire (thousand gold)", -40, 40, 0.5, 0),
    ("xp", "Experience lead (thousand XP)", -30, 30, 0.5, 0),
    ("lv", "Hero levels lead (total across the 5 heroes)", -15, 15, 1, 0),
]
TOWERS = [("td", "Dire towers destroyed"), ("tr", "Radiant towers destroyed")]


def _field(k: str, label: str, lo, hi, step, start) -> str:
    return (f'<div class="wpa-field"><label for="wpa-{k}">{label}</label>'
            f'<input type="range" id="wpa-{k}-r" min="{lo}" max="{hi}" step="{step}" value="{start}" aria-label="{label} slider">'
            f'<input type="number" id="wpa-{k}" min="{lo}" max="{hi}" step="{step}" value="{start}" inputmode="decimal"></div>')


def body(name: str) -> str:
    fields = "".join(_field(*f) for f in FIELDS)
    towers = "".join(_field(k, label, 0, 11, 1, 0) for k, label in TOWERS)
    return f"""<section><div class="wrap"><div class="head"><span class="wpa-lab">Labs</span>
<h1 class="page-title">What-if win chance calculator</h1>
<p>Move the sliders and see how the {name} win chance model reacts. The model runs in your browser (Rust compiled to WebAssembly), so nothing you type is sent anywhere.</p></div>
<div class="wpa-grid" id="wpa-calc" data-assets="/assets/">
<form class="wpa-form" onsubmit="return false" aria-label="Game state">
{fields}<div class="wpa-two">{towers}</div></form>
<div class="wpa-result"><h2>Radiant win chance</h2>
<p class="wpa-big" id="wpa-out" role="status" aria-live="polite">...</p>
<div class="wpa-track" role="progressbar" aria-label="Radiant win chance" aria-valuemin="0" aria-valuemax="100" aria-valuenow="50"><div class="wpa-fill" id="wpa-bar"></div></div>
<p id="wpa-side"></p><p id="wpa-note" role="alert" hidden></p>
<p class="wpa-fine">A small experimental model trained on a few thousand games. Everything you don't set (heroes, items, wards, individual players) stays at typical values, so treat it as a feel for how the lead matters, not a prediction for a real game.</p></div>
</div><noscript><p>This calculator needs JavaScript and WebAssembly.</p></noscript>
<script defer src="/assets/wpa-calc.js"></script></div></section>"""
