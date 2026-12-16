"""Launch one of the DotaWPA local interfaces."""

from __future__ import annotations

import argparse
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be a whole number") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def _open_when_ready(
    process: subprocess.Popen[None],
    host: str,
    port: int,
    url: str,
) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return
        try:
            with socket.create_connection((host, port), timeout=0.25):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.1)
    print(f"Could not open the browser automatically. Open {url}", file=sys.stderr)


def _run_service(
    command: list[str],
    cwd: Path,
    *,
    url: str | None = None,
    host: str = "127.0.0.1",
    port: int | None = None,
    open_browser: bool = True,
) -> int:
    process = subprocess.Popen(command, cwd=cwd)
    opener: threading.Thread | None = None
    if open_browser and url and port is not None:
        opener = threading.Thread(
            target=_open_when_ready,
            args=(process, host, port, url),
            daemon=True,
        )
        opener.start()

    try:
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        return process.wait()


def _launch_dashboard(args: argparse.Namespace) -> int:
    port = args.port or 8050
    command = [
        sys.executable,
        str(ROOT / "dashboard" / "server.py"),
        "--port",
        str(port),
    ]
    if args.split_plan:
        command.extend(["--split-plan", args.split_plan])
    return _run_service(
        command,
        ROOT,
        url=f"http://127.0.0.1:{port}",
        port=port,
        open_browser=not args.no_browser,
    )


def _launch_desktop(args: argparse.Namespace) -> int:
    if args.split_plan:
        raise ValueError("--split-plan is only supported by the dashboard")
    if args.port:
        raise ValueError("--port is only supported by browser interfaces")
    return _run_service([sys.executable, str(ROOT / "src" / "gui.py")], ROOT)


def _launch_web(args: argparse.Namespace) -> int:
    if args.split_plan:
        raise ValueError("--split-plan is only supported by the dashboard")
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if npm is None:
        raise FileNotFoundError(
            "npm was not found. Install Node.js, then run 'npm install' in web."
        )
    port = args.port or 5173
    command = [
        npm,
        "run",
        "dev",
        "--",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    return _run_service(
        command,
        ROOT / "web",
        url=f"http://127.0.0.1:{port}",
        port=port,
        open_browser=not args.no_browser,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Launch a DotaWPA local interface."
    )
    parser.add_argument(
        "target",
        nargs="?",
        choices=("dashboard", "desktop", "web"),
        default="dashboard",
        help="interface to launch (default: dashboard)",
    )
    parser.add_argument(
        "--port",
        type=_port,
        help="port for the dashboard or web site",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="start the service without opening a browser",
    )
    parser.add_argument(
        "--split-plan",
        help="dashboard split file for experiments",
    )
    args = parser.parse_args()

    if args.target == "dashboard":
        return _launch_dashboard(args)
    if args.target == "desktop":
        return _launch_desktop(args)
    return _launch_web(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError) as exc:
        print(f"Launch failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
