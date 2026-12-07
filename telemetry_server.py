"""Telemetry hub for the dashboards. It never connects to the drone.

    uv run python telemetry_server.py --fake    # fake telemetry, no drone needed
    uv run python telemetry_server.py           # relay only

The mission dashboard and Open MCT connect to ws://localhost:8765. Every message
a client sends is passed on to all the other clients, so later a mission script
(which already owns the radio connection) can connect and send its telemetry
here. With --fake, the hub makes up its own telemetry ten times a second,
pausing whenever a client is sending real (or test) telemetry.

Message format, the same from every source:

    {"utc": <ms since 1970>, "values": {"drone.battery.voltage": 4.1,
     "drone.attitude.roll": 0.0, "drone.attitude.pitch": 0.0, "drone.attitude.yaw": 0.0}}
"""

import argparse
import asyncio
import http
import json
import math
import time

from websockets.asyncio.server import broadcast, serve
from websockets.exceptions import ConnectionClosed

HOST = "0.0.0.0"  # also reachable from outside a Docker container
PORT = 8765
FAKE_PERIOD = 0.1  # [s]
FAKE_PAUSE = 2.0  # [s] no fake data for this long after a client sends

clients = set()
last_relayed = 0.0  # time.monotonic() of the last message from a client


def fake_frame(elapsed: float) -> dict:
    """Made-up telemetry that drifts smoothly over time."""
    return {
        "utc": int(time.time() * 1000),
        "values": {
            "drone.battery.voltage": max(3.0, 4.2 - elapsed * 0.0005),
            "drone.attitude.roll": math.sin(elapsed * 1.2) * 12 - math.sin(elapsed * 3.1) * 1.5,
            "drone.attitude.pitch": math.sin(elapsed * 0.8 + 1.0) * 8,
            "drone.attitude.yaw": (elapsed * 15) % 360,
        },
    }


def explain_to_browsers(connection, request):
    """The hub is a data feed, not a page: say so to a browser that opens it."""
    if request.headers.get("Upgrade", "").lower() != "websocket":
        return connection.respond(
            http.HTTPStatus.OK,
            "This is the telemetry hub, a data feed for the dashboards. Open the mission "
            "dashboard (http://localhost:8443) or Open MCT "
            "(http://localhost:8080/dashboard/index.html) instead.\n",
        )
    return None


async def handle_client(websocket) -> None:
    """Pass every message from this client on to all the others."""
    global last_relayed
    clients.add(websocket)
    print(f"Client connected. Clients: {len(clients)}")
    try:
        async for message in websocket:
            last_relayed = time.monotonic()
            broadcast(clients - {websocket}, message)
    except ConnectionClosed:
        pass  # a page closed or reloaded without saying goodbye; nothing to do
    finally:
        clients.discard(websocket)
        print(f"Client disconnected. Clients: {len(clients)}")


async def send_fake_telemetry() -> None:
    start = time.monotonic()
    while True:
        if time.monotonic() - last_relayed > FAKE_PAUSE:
            broadcast(clients, json.dumps(fake_frame(time.monotonic() - start)))
        await asyncio.sleep(FAKE_PERIOD)


async def run(fake: bool) -> None:
    async with serve(handle_client, HOST, PORT, process_request=explain_to_browsers):
        print(f"Telemetry hub on ws://localhost:{PORT} ({'fake data' if fake else 'relay only'})")
        print("Press Ctrl+C to stop.")
        if fake:
            await send_fake_telemetry()
        else:
            await asyncio.Future()  # run until Ctrl+C


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", action="store_true", help="send made-up telemetry")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.fake))
    except KeyboardInterrupt:
        print("\nTelemetry hub stopped.")


if __name__ == "__main__":
    main()
