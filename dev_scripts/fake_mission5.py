"""Fake Mission 5 (Erid Docking) for testing the dashboards.

    uv run python telemetry_server.py --fake     # in another terminal
    uv run python dev_scripts/fake_mission5.py
    uv run python dev_scripts/fake_mission5.py --guess 30 40 --guess 45 36   # no questions

Asks the same questions as Mission 5 (algorithms/docking_input.py on the
mission5_dock_at_erid branch), flies each guess without a drone (turn left,
fly forward, land there), sends the telemetry to the hub, and scores the
guesses the same way.
"""

import argparse
import asyncio
import json
import math
import time

from websockets.asyncio.client import connect

HUB = "ws://localhost:8765"
INCH = 0.0254  # [m]
HEIGHT = 0.4  # [m]
SPEED = 0.3  # [m/s]
TURN_RATE = 72.0  # [deg/s], MotionCommander's default
MAX_TURN = 90.0  # [deg] left
RATE = 10  # messages per second
# The same placeholder zones as Mission 5: (x left, y forward) [in] from takeoff.
ZONES = [(0, 39.4), (20, 36), (36, 20)]


def ask_number(prompt, kind=float):
    while True:
        try:
            return kind(input(prompt))
        except ValueError:
            print("Not a number, try again.")


def ask_angle() -> float:
    while True:
        angle = ask_number(f"Guess how many degrees to turn left (0-{MAX_TURN:.0f}): ")
        if angle < 0:
            print("Turns are to the left only: enter a positive number.")
        elif angle > MAX_TURN:
            print(f"Capped at {MAX_TURN:.0f} degrees.")
            return MAX_TURN
        else:
            return angle


class FakeDrone:
    """Moves like the drone would and sends its telemetry to the hub."""

    def __init__(self, hub):
        self.hub = hub
        self.battery = 4.15
        self.x = self.y = self.z = self.yaw = 0.0
        self.speed = 0.0
        self.player = 0
        self.phase = 0  # 0 ground, 1 takeoff, 2 turn, 3 forward, 4 landing

    async def send(self):
        self.battery -= 0.0006 if self.z > 0.05 else 0.00005
        t = time.monotonic()
        await self.hub.send(
            json.dumps(
                {
                    "utc": int(time.time() * 1000),
                    "values": {
                        "drone.battery.voltage": round(self.battery, 3),
                        "drone.attitude.roll": math.sin(t * 7) * 0.8,
                        "drone.attitude.pitch": self.speed * 25 + math.sin(t * 5 + 1) * 0.8,
                        "drone.attitude.yaw": self.yaw,
                        "drone.position.x": round(self.x, 3),
                        "drone.position.y": round(self.y, 3),
                        "drone.position.z": round(self.z, 3),
                        "mission.player": self.player,
                        "mission.phase": self.phase,
                    },
                }
            )
        )
        await asyncio.sleep(1 / RATE)

    async def wait(self, seconds):
        for _ in range(round(seconds * RATE)):
            await self.send()

    async def fly(self, angle, distance):
        """Take off, turn left, fly forward, land there (no flying back)."""
        self.x = self.y = self.yaw = 0.0  # each guess starts from the takeoff spot
        self.phase = 1
        while self.z < HEIGHT:
            self.z = min(HEIGHT, self.z + 0.25 / RATE)
            await self.send()
        self.phase = 2
        while self.yaw < angle:
            self.yaw = min(angle, self.yaw + TURN_RATE / RATE)
            await self.send()
        await self.wait(0.2)
        self.phase = 3
        self.speed = SPEED
        heading = math.radians(angle)
        flown = 0.0
        while flown < distance:
            step = min(SPEED / RATE, distance - flown)
            flown += step
            self.x += step * math.cos(heading)
            self.y += step * math.sin(heading)
            await self.send()
        self.speed = 0.0
        self.phase = 4
        while self.z > 0:
            self.z = max(0.0, self.z - 0.2 / RATE)
            await self.send()
        self.phase = 0
        await self.wait(0.5)


def score(name, guess_angle, guess_distance, target_angle, target_distance):
    print(f"{name} results:")
    print(f"Target:   {target_angle:.1f} deg, {target_distance / INCH:.1f} in")
    print(f"Guess:    {guess_angle:.1f} deg, {guess_distance / INCH:.1f} in")
    angle_error = abs(guess_angle - target_angle)
    if target_angle == 0:
        print(f"Angle error:    {angle_error:.1f} deg (target is 0 deg, no % error)")
    else:
        print(f"Angle error:    {angle_error / target_angle * 100:.1f}% ({angle_error:.1f} deg)")
    distance_error = abs(guess_distance - target_distance)
    print(
        f"Distance error: {distance_error / target_distance * 100:.1f}% "
        f"({distance_error / INCH:.1f} in)"
    )


async def fly_guesses(guesses) -> None:
    """Fly the given (turn, inches) guesses, like main.py 5 --guess does."""
    async with connect(HUB) as hub:
        drone = FakeDrone(hub)
        for i, (angle, inches) in enumerate(guesses, 1):
            drone.player = i
            print(f"Flying player {i}: turn {angle:.0f} deg left, {inches:.0f} in", flush=True)
            await drone.fly(min(angle, MAX_TURN), inches * INCH)
        print("Done.", flush=True)


async def main() -> None:
    async with connect(HUB) as hub:
        drone = FakeDrone(hub)
        while True:
            print("\nFake Mission 5: Erid Docking (no drone)")
            for i, (x_in, y_in) in enumerate(ZONES, 1):
                print(f"  Zone {i}: {x_in} in left, {y_in} in ahead")
            idx = ask_number(f"What zone do you want to aim for (1-{len(ZONES)})? ", int)
            if not 1 <= idx <= len(ZONES):
                print("Invalid zone, try again.")
                continue
            x_in, y_in = ZONES[idx - 1]
            target_distance = math.hypot(x_in, y_in) * INCH
            target_angle = math.degrees(math.atan2(x_in, y_in))

            guesses = []
            for i in range(ask_number("How many people are guessing? ", int)):
                print(f"Player {i + 1}:")
                angle = ask_angle()
                distance = ask_number("Guess the forward distance in inches: ") * INCH
                guesses.append((angle, distance))

            for i, (angle, distance) in enumerate(guesses, 1):
                drone.player = i
                print(f"Flying player {i}: turn {angle:.0f} deg left, {distance / INCH:.0f} in")
                await drone.fly(angle, distance)
            drone.player = 0
            await drone.send()

            for i, (angle, distance) in enumerate(guesses, 1):
                score(f"Player {i}", angle, distance, target_angle, target_distance)
            if input("\nAnother round? (y/n) ").strip().lower() != "y":
                break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--guess", action="append", nargs=2, type=float, metavar=("TURN", "INCHES"))
    guesses = parser.parse_args().guess
    try:
        asyncio.run(fly_guesses(guesses) if guesses else main())
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except OSError:
        raise SystemExit(f"No telemetry hub at {HUB}: start telemetry_server.py first.")
