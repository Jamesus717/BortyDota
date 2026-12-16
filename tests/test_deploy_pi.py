"""deploy/pi stays in step with the code it runs."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PI = ROOT / "deploy" / "pi"


def exec_start(unit: str) -> str:
    text = (PI / unit).read_text(encoding="utf-8").replace("\\\n", " ")
    return re.search(r"^ExecStart=(.*)$", text, re.M).group(1)


def test_collector_unit_uses_real_flags_and_stays_free():
    cmd = exec_start("dotawpa-collector.service")
    source = (ROOT / "pipeline" / "pull_until.py").read_text(encoding="utf-8")
    for flag in re.findall(r"--[a-z-]+", cmd):
        assert f'"{flag}"' in source, flag
    assert "--continuous" in cmd and "--hybrid" not in cmd and "--max-paid-calls" not in cmd
    # Free tier since 2026-12-15 (Borty): no keyed OpenDota calls, even with a key left in .env.
    assert "--paid-daily-cap" not in cmd and "--paid-per-minute" not in cmd
    # All heroes since 2026-12-15 (Borty): the Bex & Bogg focus is off.
    assert "--focus-hero" not in cmd and "--focus-since" not in cmd


def test_scripts_and_units_referenced_exist():
    assert (ROOT / exec_start("dotawpa-health.service").split()[1]).exists()
    assert (ROOT / "deploy" / "pi" / "sync.sh").exists()
    setup = (PI / "setup.sh").read_text(encoding="utf-8")
    for unit in re.findall(r"dotawpa-[a-z]+\.(?:service|timer)", setup):
        assert (PI / unit).exists(), unit


def test_no_secrets_or_paid_key_in_deploy_files():
    for path in PI.iterdir():
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"STRATZ_TOKEN=[A-Za-z0-9._-]{8,}", text), path.name   # a real token value
        # An OpenDota key's value never goes here (paid pulls are off since 2026-12-15).
        assert not re.search(r"OPENDOTA_API_KEY=[A-Za-z0-9._-]{8,}", text), path.name
