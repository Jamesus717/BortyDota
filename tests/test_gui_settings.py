"""GUI settings cache: save_gui_settings must leave the final file, not a stray .tmp."""

from __future__ import annotations

import json

import gui


def test_save_writes_final_file_and_no_tmp(tmp_path):
    path = tmp_path / "data" / "gui_settings.json"
    gui.save_gui_settings(path, {"limit": "123", "source": "opendota"})
    assert json.loads(path.read_text(encoding="utf-8"))["limit"] == "123"
    assert not path.with_suffix(".tmp").exists()


def test_save_then_load_round_trips(tmp_path):
    path = tmp_path / "gui_settings.json"
    defaults = dict(gui.DEFAULT_GUI_SETTINGS)
    gui.save_gui_settings(path, defaults)
    assert gui.load_gui_settings(path) == defaults


def test_save_ignores_unknown_names(tmp_path):
    path = tmp_path / "gui_settings.json"
    gui.save_gui_settings(path, {"limit": "5", "api_key": "secret"})
    assert "api_key" not in json.loads(path.read_text(encoding="utf-8"))


def test_load_hero_names_missing_and_valid(tmp_path):
    assert gui.load_hero_names(tmp_path / "none.json") == {}
    p = tmp_path / "heroes.json"
    p.write_text(json.dumps({"1": {"id": 1, "localized_name": "Anti-Mage"}, "2": "bad"}), encoding="utf-8")
    assert gui.load_hero_names(p) == {1: "Anti-Mage"}
