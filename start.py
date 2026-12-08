"""Start the whole setup with one command:

    uv run python start.py          # with the drone
    uv run python start.py --fake   # no drone: fake telemetry and fake flights

It runs the telemetry hub, the mission runner, the mission dashboard, the
leaderboard and Open MCT, with their output in this one terminal.

Ctrl+C stops everything. A mission that is flying lands first; the runner
quits once it has. (Stop mission on the dashboard only lands the mission and
leaves everything else running.)
"""

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COLORS = {"hub": 36, "runner": 33, "dashboard": 35, "leaderboard": 32, "openmct": 34}


def services(fake: bool):
    """(name, command, folder, port) for everything that runs."""
    py = sys.executable
    flag = ["--fake"] if fake else []
    return [
        ("hub", [py, "telemetry_server.py", *flag], ROOT, 8765),
        ("runner", [py, "mission_runner.py", *flag], ROOT, None),
        ("dashboard", ["pnpm", "dev"], ROOT / "mission_dashboard", 8443),
        ("leaderboard", ["npm", "run", "dev"], ROOT / "leaderboard", 5173),
        ("openmct", [py, "-m", "http.server", "8080"], ROOT, 8080),
    ]


def problems(fake: bool) -> list[str]:
    """What has to be fixed before starting, if anything."""
    found = []
    for tool, folder in (("pnpm", "mission_dashboard"), ("npm", "leaderboard")):
        if not shutil.which(tool):
            found.append(f"{tool} is not installed (needed for {folder}).")
    installs = {
        "mission_dashboard": "cd mission_dashboard && pnpm install",
        "leaderboard": "cd leaderboard && npm install",
        "openmct-tutorial": "cd openmct-tutorial && npm install",
    }
    for folder, command in installs.items():
        if not (ROOT / folder / "node_modules").is_dir():
            found.append(f"{folder} is not installed yet: {command}")
    for name, _, _, port in services(fake):
        if port and port_in_use(port):
            found.append(
                f"Port {port} ({name}) is already in use: close the terminal that runs it."
            )
    return found


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def show_output(name: str, process: subprocess.Popen) -> None:
    """Print a service's output, each line labelled with its name."""
    label = f"\033[{COLORS[name]}m{name:>11}\033[0m |"
    for line in process.stdout:
        line = line.rstrip()
        if name == "openmct" and '"GET ' in line:
            continue  # one line per file Open MCT loads
        print(f"{label} {line}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", action="store_true", help="no drone: fake telemetry and flights")
    fake = parser.parse_args().fake

    found = problems(fake)
    if found:
        raise SystemExit("Not started:\n  " + "\n  ".join(found))

    # Handle Ctrl+C even if this script was started with it ignored (as background
    # jobs are); the services then start with Ctrl+C working too.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    running = []
    for name, command, folder, _ in services(fake):
        process = subprocess.Popen(
            command,
            cwd=folder,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        threading.Thread(target=show_output, args=(name, process), daemon=True).start()
        running.append((name, process))

    print(
        "\n  Mission dashboard  http://localhost:8443"
        "\n  Leaderboard        http://localhost:5173   (setup: /?view=setup)"
        "\n  Open MCT           http://localhost:8080/dashboard/index.html"
        f"\n  {'Fake flights, no drone' if fake else 'Missions fly the drone'}. "
        "Ctrl+C stops everything (a flying mission lands first).\n",
        flush=True,
    )

    # Ctrl+C reaches every service at once (they share this terminal); wait for
    # all of them, the runner last as it may be landing the drone.
    while True:
        try:
            for name, process in running:
                process.wait()
            break
        except KeyboardInterrupt:
            print("\nStopping (a flying mission lands first)...", flush=True)
    print("Everything stopped.")


if __name__ == "__main__":
    main()
