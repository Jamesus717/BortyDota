"""The dashboard's live log keeps sending new lines after it trims to the newest 4,000."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dashboard"))
import server  # noqa: E402


def test_log_keeps_coming_past_4000_lines(monkeypatch):
    job, seen = server.Job(), []

    class Proc:
        def __init__(self, *args, **kwargs):
            self.stdout = self.feed()

        def feed(self):
            for i in range(4500):
                yield f"line {i}\n"
                if i in (4100, 4498):   # the page polls, asking from the count it got last
                    seen.append(job.snapshot(seen[-1]["line_count"] if seen else 0))

        def wait(self):
            return 0

    monkeypatch.setattr(server.subprocess, "Popen", Proc)
    job.status = "running"
    job._run([("step", ["x.py"])])
    first, second = seen
    assert first["lines"][-1] == "line 4100"
    assert second["lines"] == [f"line {i}" for i in range(4101, 4499)]
    assert job.snapshot(second["line_count"])["lines"] == ["line 4499"]
    assert len(job.lines) == 4000
