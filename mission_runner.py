"""Mission runner: starts and stops the missions when the mission dashboard asks.

    uv run python telemetry_server.py            # the hub, first
    uv run python mission_runner.py              # on the laptop with the Crazyradio
    uv run python mission_runner.py --fake       # fake flights, no drone

The dashboard never talks to the drone. It sends commands to the hub:

    {"command": "startMission", "mission": 5, "guesses": [{"turnDeg": 30, "distanceIn": 40}]}
    {"command": "stopMission"}
    {"command": "missionStatus"}                 # ask for the status

and this runner, the only thing that starts mission scripts (and so uses the
radio), runs `main.py <n>` for them. It reports back through the hub:

    {"missionStatus": {"mission": 5, "state": "running", "message": "..."}}
    {"missionLog": "[  12.3s] INFO          Taking off"}

state is idle, running, stopping, done, stopped or failed; startedAt and
endedAt are ms since 1970. Stop sends the mission Ctrl+C, which lands the drone
the same way Ctrl+C in a terminal does. Ctrl+C on this runner does the same,
then quits once the drone has landed. Each mission connects to the drone when
it starts and disconnects when it ends, so the drone can be switched off and
on between missions.
The missions send their own telemetry to the hub (missions/common/telemetry.py).
"""

import argparse
import asyncio
import json
import os
import signal
import sys
import time
from pathlib import Path

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

HUB = "ws://localhost:8765"
ROOT = Path(__file__).resolve().parent
# Missions are numbered 1 to 5 in flight order, as in main.py
MISSIONS = (1, 2, 3, 4, 5)
ERID_DOCKING = 5  # flies the players' guesses


class Runner:
    def __init__(self, fake: bool):
        self.fake = fake
        self.hub = None
        self.process: asyncio.subprocess.Process | None = None
        self.status = {"mission": None, "state": "idle", "message": "Waiting for a mission"}
        self.quitting = False
        self.quit = asyncio.Event()

    async def send(self, message: dict) -> None:
        if self.hub is not None:
            try:
                await self.hub.send(json.dumps(message))
            except ConnectionClosed:
                print("(hub gone: the status is sent again on reconnect)", flush=True)

    async def set_status(self, mission, state, message) -> None:
        now = int(time.time() * 1000)
        times = {}
        if state == "running":
            times = {"startedAt": now}
        elif state == "stopping":
            times = {"startedAt": self.status.get("startedAt")}
        elif state in ("done", "stopped", "failed") and self.status.get("startedAt"):
            times = {"startedAt": self.status["startedAt"], "endedAt": now}
        self.status = {"mission": mission, "state": state, "message": message, **times}
        print(f"== {state}: {message}", flush=True)
        await self.send({"missionStatus": self.status})

    def command_for(self, mission: str, guesses: list[tuple[float, float]]) -> list[str]:
        number = str(mission)
        guess_args = [str(v) for turn, inches in guesses for v in ("--guess", turn, inches)]
        if self.fake:
            # Fake flights: Mission 5 flies the guesses, the others the Mission 1 route.
            script = "fake_mission5.py" if number == "5" else "fake_mission1.py"
            return [sys.executable, "-u", str(ROOT / "dev_scripts" / script), *guess_args]
        return [sys.executable, "-u", str(ROOT / "main.py"), number, *guess_args]

    async def start(self, mission, guesses) -> None:
        if self.process is not None:
            await self.send({"missionStatus": self.status})
            return
        if mission not in MISSIONS:
            await self.set_status(mission, "failed", f"Unknown mission {mission!r}")
            return
        try:
            names = [str(g.get("name") or "").strip() for g in guesses or []]
            guesses = [(float(g["turnDeg"]), float(g["distanceIn"])) for g in guesses or []]
        except (TypeError, KeyError, ValueError, AttributeError):
            await self.set_status(mission, "failed", "Invalid guesses")
            return
        if mission == ERID_DOCKING and not guesses:
            await self.set_status(mission, "failed", "Erid Docking needs at least one guess")
            return
        command = self.command_for(mission, guesses)
        self.process = await asyncio.create_subprocess_exec(
            *command,
            cwd=ROOT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            # Its own process group, so only this runner sends it Ctrl+C (exactly once),
            # and Ctrl+C reaches it even if this runner was started with it ignored.
            preexec_fn=_mission_process_setup,
        )
        kind = "fake " if self.fake else ""
        whose = f": flying {', '.join(names)}'s guess" if any(names) else ""
        await self.set_status(mission, "running", f"Mission {mission} {kind}running{whose}")
        asyncio.create_task(self.watch(mission, self.process))

    async def watch(self, mission, process) -> None:
        """Pass on the mission's console lines, then report how it ended."""
        async for raw in process.stdout:
            line = raw.decode(errors="replace").rstrip()
            print(line, flush=True)
            await self.send({"missionLog": line})
        code = await process.wait()
        self.process = None
        number = mission
        if self.status["state"] == "stopping":
            await self.set_status(mission, "stopped", f"Mission {number} stopped")
        elif code == 0:
            await self.set_status(mission, "done", f"Mission {number} done")
        else:
            await self.set_status(
                mission,
                "failed",
                f"Mission {number} failed ({code}): is the drone on and in range?",
            )
        if self.quitting:
            self.quit.set()

    async def stop(self) -> None:
        # Only one Ctrl+C: a second one would interrupt the landing. Never kill the
        # mission either: without its radio link the drone cuts its motors.
        if self.process is None or self.status["state"] == "stopping":
            await self.send({"missionStatus": self.status})
            return
        await self.set_status(self.status["mission"], "stopping", "Stopping: landing")
        self.process.send_signal(signal.SIGINT)  # the mission lands, as with Ctrl+C

    async def handle(self, message: str) -> None:
        try:
            data = json.loads(message)
        except json.JSONDecodeError:
            return
        command = data.get("command") if isinstance(data, dict) else None
        if command == "startMission":
            await self.start(data.get("mission"), data.get("guesses"))
        elif command == "stopMission":
            await self.stop()
        elif command == "missionStatus":
            await self.send({"missionStatus": self.status})

    def ctrl_c(self) -> None:
        """Ctrl+C on the runner: land a flying mission first, then quit."""
        if self.process is None:
            self.quit.set()
        elif not self.quitting:
            self.quitting = True
            print("\nCtrl+C: landing the mission, then quitting.", flush=True)
            asyncio.get_running_loop().create_task(self.stop())
        else:
            print("Still landing; the runner quits once the mission has ended.", flush=True)

    async def run(self) -> None:
        mode = "fake flights" if self.fake else "real missions"
        print(f"Mission runner ({mode}). Press Ctrl+C to stop.", flush=True)
        while True:
            try:
                async with connect(HUB) as hub:
                    self.hub = hub
                    print(f"Connected to the hub at {HUB}", flush=True)
                    await self.send({"missionStatus": self.status})
                    async for message in hub:
                        await self.handle(message)
            except OSError:
                print(f"No hub at {HUB}: start telemetry_server.py. Retrying...", flush=True)
            except ConnectionClosed:
                print("Hub connection lost. Retrying...", flush=True)
            self.hub = None
            await asyncio.sleep(2)


def _mission_process_setup() -> None:
    os.setsid()
    signal.signal(signal.SIGINT, signal.SIG_DFL)


async def main(fake: bool) -> None:
    runner = Runner(fake)
    asyncio.get_running_loop().add_signal_handler(signal.SIGINT, runner.ctrl_c)
    hub = asyncio.create_task(runner.run())
    await runner.quit.wait()
    hub.cancel()
    print("Mission runner stopped.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", action="store_true", help="fake flights instead of the drone")
    asyncio.run(main(parser.parse_args().fake))
