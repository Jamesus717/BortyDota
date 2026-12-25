"""The safety stops in scripts/full_run.sh: each one fires, and a re-run recovers.

The script runs as a copy in a temporary git repo with a made-up HOME and DATA.
Every step, cargo, systemd-run, df and /proc/meminfo are faked, so nothing big
runs and no real data is read.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="full_run.sh is Linux only")

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "full_run.sh"
STEPS = ["matrix", "actions", "state_requests", "state_rows", "crossfit",
         "aggregate", "flatten", "pack", "export"]
GB = 1024 * 1024  # in kB

# One stub for every Rust binary and Python script. FAIL_STEP names the step that
# leaves half an output behind and then fails, is killed, or takes the run with it.
STUB = r"""#!/bin/bash
args=" $* " out=
case $(basename "$0") in
  snapshots) name=snapshots; [[ $args != *--requests* ]] || name=state_rows ;;
  snap2mat) name=matrix; cat > /dev/null ;;
  python) name=$(basename "$1" .py); name=${name%_wpa}; name=${name%_v2} ;;
  *) name=$(basename "$0") ;;
esac
[ "$name" != state_rows ] || [[ $args == *--requests* ]] || name=state_requests
while [ $# -gt 0 ]; do
  case $1 in --output|--out|--minute-output) out=$2 ;; esac
  shift
done
case $name in
  matrix|state_rows|flatten) mkdir -p "$out"; out=$out/data ;;
  export) final=$out; out=$(dirname "$out")/.export.new; mkdir -p "$out"; out=$out/data ;;
esac
if [ "$name" = "${FAIL_STEP:-}" ]; then
  [ -z "$out" ] || echo HALF > "$out"
  case $FAIL_HOW in
    exit) exit 1 ;;
    oom) kill -9 $$ ;;
    all) kill -9 0 ;;
  esac
fi
[ -z "$out" ] || [ "$name" = snapshots ] || echo ok > "$out"
[ "$name" != snapshots ] || echo rows > "$out"
case $name in
  crossfit)
    echo ok > "$DATA_DIR/model/crossfit_metrics.json"
    echo ok > "$DATA_DIR/wpa/scored_actions.csv" ;;
  export) mkdir -p "$final"; mv "$out" "$final/data" ;;
esac
"""


def executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Sandbox:
    def __init__(self, root: Path):
        self.root = root
        self.repo, self.data, home, fake = root / "repo", root / "data", root / "home", root / "bin"
        self.run_dir = self.data / "run"

        executable(home / "overnight/bin/heavy", '#!/bin/bash\nexec "$@"\n')
        (home / "overnight/env.sh").write_text("")
        executable(fake / "systemd-run", '#!/bin/bash\nwhile [ "$1" != bash ]; do shift; done\nexec "$@"\n')
        executable(fake / "cargo", "#!/bin/bash\n")
        executable(fake / "df", '#!/bin/bash\necho Avail\necho "$FAKE_DISK_KB"\n')
        executable(fake / "awk", '#!/bin/bash\nargs=()\nfor a; do [ "$a" != /proc/meminfo ] || a=$FAKE_MEMINFO; '
                                 'args+=("$a"); done\nexec /usr/bin/awk "${args[@]}"\n')
        executable(fake / "python", STUB)
        for name in ("snapshots", "snap2mat", "actions", "flatten"):
            executable(self.repo / "rust/target/release" / name, STUB)

        for folder in ("rust", "src", "config", "site"):
            (self.repo / folder).mkdir(parents=True, exist_ok=True)
            (self.repo / folder / "keep").write_text("x")
        (self.repo / "scripts").mkdir()
        shutil.copy(SCRIPT, self.repo / "scripts/full_run.sh")

        (self.data / "slice3k/constants").mkdir(parents=True)
        (self.data / "slice3k/constants/items.json").write_text("{}")
        (self.data / "full").mkdir()
        (self.data / "full/list.txt").write_text("x\n" * 228000)
        (self.data / "full/chunk-000.tar.zst").write_text("x")

        self.env = {"HOME": str(home), "PATH": f"{fake}:/usr/bin:/bin", "DATA": str(self.data),
                    "PY": str(fake / "python"), "FAKE_MEMINFO": str(root / "meminfo")}
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
               "-c", "commit.gpgsign=false"]
        for cmd in (["init", "-q"], ["add", "scripts", "rust/keep", "src", "config", "site"],
                    ["commit", "-q", "-m", "x"]):
            subprocess.run(git + cmd, check=True, env=self.env)

    def old_export(self) -> Path:
        """A good export left by an earlier run."""
        path = self.run_dir / "export/data"
        path.parent.mkdir(parents=True)
        path.write_text("GOOD\n")
        return path

    def run(self, disk=40, ram=8, swap=8, fail=None, how="exit", mode=("--full", "--hq-retrain")):
        (self.root / "meminfo").write_text(f"MemAvailable: {ram * GB} kB\nSwapFree: {swap * GB} kB\n")
        env = self.env | {"FAKE_DISK_KB": str(int(disk * GB)), "FAIL_STEP": fail or "", "FAIL_HOW": how}
        done = subprocess.run(["bash", str(self.repo / "scripts/full_run.sh"), *mode],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              timeout=20, start_new_session=True)
        self.assert_nothing_running()
        return done

    def assert_nothing_running(self) -> None:
        deadline = time.monotonic() + 3
        while True:
            left = []
            for proc in Path("/proc").glob("[0-9]*"):
                try:
                    cmd = (proc / "cmdline").read_bytes()
                except OSError:
                    continue
                if os.fsencode(self.root) in cmd:
                    left.append(cmd.replace(b"\0", b" "))
            if not left:
                return
            assert time.monotonic() < deadline, f"still running: {left}"
            time.sleep(0.05)

    def done_steps(self) -> set:
        return {p.name for p in (self.run_dir / "done").glob("*") if not p.name.endswith(".time")}


def stop_lines(done) -> list:
    return [line for line in done.stdout.splitlines() if line.startswith("STOP:")]


def assert_recovers(box: Sandbox, already_done: set) -> None:
    again = box.run()
    assert again.returncode == 0, again.stdout
    assert "FINISHED:" in again.stdout
    for name in already_done:
        assert f"-- {name}: done earlier, skipped" in again.stdout
    half = [p for p in box.run_dir.rglob("*") if p.is_file() and p.name != "run.log" and b"HALF" in p.read_bytes()]
    assert not half


@pytest.mark.parametrize("mode", [["--full"], ["--slice", "5"]], ids=["full", "slice"])
def test_scope_outlives_an_oom_killed_step(tmp_path, mode):
    box = Sandbox(tmp_path)
    executable(tmp_path / "bin/systemd-run", '#!/bin/bash\necho "$@"\n')
    done = subprocess.run(["bash", str(box.repo / "scripts/full_run.sh"), *mode], env=box.env,
                          capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    assert "-p OOMPolicy=continue bash " in done.stdout


@pytest.mark.parametrize("readings, reason", [
    ({"disk": 26}, "STOP: --full --hq-retrain needs 26.7 GB of disk"),
    ({"ram": 4}, "STOP: need 5 GB available RAM, have 4 GB"),
    ({"swap": 1}, "STOP: the export needs 3 GB free swap, have 1 GB"),
], ids=["disk", "ram", "swap"])
def test_low_resources_stop_before_any_step(tmp_path, readings, reason):
    box = Sandbox(tmp_path)
    old = box.old_export()
    done = box.run(**readings)
    assert done.returncode != 0
    assert len(stop_lines(done)) == 1 and stop_lines(done)[0].startswith(reason), done.stdout
    assert not box.done_steps()
    assert old.read_text() == "GOOD\n"
    assert_recovers(box, set())


def test_never_deletes_outside_its_own_run_folder(tmp_path):
    box = Sandbox(tmp_path)
    executable(tmp_path / "bin/rm", f'#!/bin/bash\nprintf "%s\\n" "$@" >> {tmp_path}/rm.log\nexec /usr/bin/rm "$@"\n')
    keep = [box.data / "full/chunk-000.tar.zst", box.data / "full/list.txt",
            box.data / "slice3k/constants/items.json", box.data / "run-slice5/matrix/X.f32"]
    keep[-1].parent.mkdir(parents=True)
    keep[-1].write_text("older")
    before = [p.read_text() for p in keep]
    done = box.run()
    assert done.returncode == 0, done.stdout
    removed = [a for a in (tmp_path / "rm.log").read_text().splitlines() if not a.startswith("-")]
    assert removed and all(a.startswith(f"{box.run_dir}/") for a in removed), removed
    assert [p.read_text() for p in keep] == before


@pytest.mark.parametrize("mode, enough, short, need", [
    (("--full",), 23.31, 23.2, "23.3"),
    (("--full", "--hq-retrain"), 26.71, 26.6, "26.7"),
], ids=["full", "hq"])
def test_disk_limit_per_mode(tmp_path, mode, enough, short, need):
    box = Sandbox(tmp_path)
    done = box.run(disk=short, mode=mode)
    assert done.returncode != 0
    assert stop_lines(done) == [f"STOP: {' '.join(mode)} needs {need} GB of disk for {box.run_dir}, free {short} GB "
                                "(plus 0.0 GB already used by it), missing 0.1 GB"], done.stdout
    assert not box.done_steps()
    done = box.run(disk=enough, mode=mode)
    assert done.returncode == 0, done.stdout


@pytest.mark.parametrize("how", ["exit", "oom"])
@pytest.mark.parametrize("step", STEPS)
def test_failed_or_killed_step_stops_and_reruns(tmp_path, step, how):
    if step == "pack":  # pack is plain tar: fail it with a fake one
        executable(tmp_path / "bin/tar", '#!/bin/bash\necho HALF > "$4"\n' +
                   ("exit 1\n" if how == "exit" else "kill -9 $$\n"))
    box = Sandbox(tmp_path)
    old = box.old_export()
    done = box.run(fail=step, how=how)
    assert done.returncode != 0
    assert stop_lines(done) == [f"STOP: step {step} failed (see {box.run_dir}/run.log); "
                                f"the same command restarts at step {step}"], done.stdout
    finished = set(STEPS[:STEPS.index(step)])
    assert box.done_steps() == finished
    assert old.read_text() == "GOOD\n"
    (tmp_path / "bin/tar").unlink(missing_ok=True)
    assert_recovers(box, finished - {"state_rows"})  # skipped silently later on


@pytest.mark.parametrize("step", ["matrix", "crossfit", "export"])
def test_rerun_after_the_whole_run_is_killed(tmp_path, step):
    box = Sandbox(tmp_path)
    old = box.old_export()
    done = box.run(fail=step, how="all")
    assert done.returncode != 0
    assert step not in box.done_steps()
    assert old.read_text() == "GOOD\n"
    assert_recovers(box, box.done_steps() - {"state_rows"})
