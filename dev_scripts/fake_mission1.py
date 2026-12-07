"""Fake Mission 1 (Astrophage Collection) flight for testing the dashboards.

    uv run python telemetry_server.py --fake     # in another terminal
    uv run python dev_scripts/fake_mission1.py [--loop]

Flies Mission 1's planned route (from mission1_collect_the_astrophage) at its
speed and height, without a drone, and sends the telemetry a real mission
would send to the hub. While it sends, the hub pauses its own fake data.
"""

import argparse
import asyncio
import json
import math
import time

from websockets.asyncio.client import connect

HUB = "ws://localhost:8765"
INCH = 0.0254  # [m]
HEIGHT = 0.25  # [m]
SPEED = 0.3  # [m/s]
RATE = 10  # messages per second
HOME_IN = (2, 2)  # where the drone's center starts, (x left, y forward) [in]
# The planned route [in]; the three astrophage targets are marked True.
ROUTE_IN = [
    ((6, 6), False), ((6, 7), False), ((16, 7), False), ((16, 23), False),
    ((12, 23), False), ((12, 45), False), ((0, 45), False), ((0, 48), True),
    ((12, 46), False), ((12, 28), False), ((28, 28), False), ((28, 46), False),
    ((36, 46), True), ((36, 23), False), ((40, 23), False), ((40, 15), False),
    ((48, 15), True), ((40, 7), False), ((6, 7), False), ((2, 2), False),
]  # fmt: skip


def to_drone(point_in):
    """Arena inches (x left, y forward) to the drone's frame from takeoff [m]."""
    x_in, y_in = point_in
    return ((y_in - HOME_IN[1]) * INCH, (x_in - HOME_IN[0]) * INCH)


def say(start, message):
    print(f"[{time.monotonic() - start:6.1f}s] {'INFO':<13} {message}", flush=True)


async def fly(hub) -> None:
    start = time.monotonic()
    battery = 4.15
    collected = 0
    x, y, z = 0.0, 0.0, 0.0
    vx = vy = 0.0

    async def send(phase):
        nonlocal battery
        battery -= 0.0006 if z > 0.05 else 0.00005
        t = time.monotonic() - start
        await hub.send(
            json.dumps(
                {
                    "utc": int(time.time() * 1000),
                    "values": {
                        "drone.battery.voltage": round(battery, 3),
                        # Tilt follows the speed it is flying at, plus a little wobble.
                        "drone.attitude.roll": -vy * 25 + math.sin(t * 7) * 0.8,
                        "drone.attitude.pitch": vx * 25 + math.sin(t * 5 + 1) * 0.8,
                        "drone.attitude.yaw": math.sin(t * 0.7) * 1.5,
                        "drone.position.x": round(x, 3),
                        "drone.position.y": round(y, 3),
                        "drone.position.z": round(z, 3),
                        "mission.astrophageCollected": collected,
                        "mission.phase": phase,  # 0 ground, 1 takeoff, 2 route, 3 landing
                    },
                }
            )
        )
        await asyncio.sleep(1 / RATE)

    say(start, "Fake Mission 1: Astrophage Collection (no drone)")
    for _ in range(RATE):
        await send(0)
    say(start, f"Taking off to {HEIGHT:.2f} m")
    while z < HEIGHT:
        z = min(HEIGHT, z + 0.25 / RATE)
        await send(1)

    for point_in, is_target in ROUTE_IN:
        tx, ty = to_drone(point_in)
        say(start, f"Going to ({point_in[0]}, {point_in[1]}) in")
        while (d := math.hypot(tx - x, ty - y)) > 1e-3:
            step = min(d, SPEED / RATE)
            vx, vy = (tx - x) / d * SPEED, (ty - y) / d * SPEED
            x, y = x + (tx - x) / d * step, y + (ty - y) / d * step
            await send(2)
        vx = vy = 0.0
        if is_target:
            collected += 1
            say(start, f"Astrophage {collected} of 3 collected")
            for _ in range(RATE):  # hover a moment at the target
                await send(2)

    say(start, "Landing")
    while z > 0:
        z = max(0.0, z - 0.2 / RATE)
        await send(3)
    for _ in range(RATE):
        await send(0)
    say(start, f"Done. Battery {battery:.2f} V")


async def main(loop: bool) -> None:
    async with connect(HUB) as hub:
        while True:
            await fly(hub)
            if not loop:
                break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--loop", action="store_true", help="fly the route again and again")
    try:
        asyncio.run(main(parser.parse_args().loop))
    except KeyboardInterrupt:
        print("\nStopped.")
    except OSError:
        raise SystemExit(f"No telemetry hub at {HUB}: start telemetry_server.py first.")
