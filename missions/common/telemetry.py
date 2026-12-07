"""Send the drone's telemetry to the telemetry hub (telemetry_server.py), for
Open MCT and the mission dashboard.

preflight() calls start_telemetry(scf) for every mission. It logs battery,
attitude and position ten times a second and sends them from a background
thread. It never stops a mission: if the hub is not running it warns once
and keeps trying. To use another hub, set AMAZE_HUB, e.g. ws://10.0.0.5:8765
"""

import json
import os
import queue
import threading
import time

try:
    from algorithms.console import say, warn
except ImportError:  # run from the mission's folder
    from console import say, warn

HUB = os.environ.get("AMAZE_HUB", "ws://localhost:8765")
PERIOD_MS = 100
# Crazyflie log variable -> name on the hub. Two blocks: a block holds at most
# 26 bytes, so 6 floats.
BLOCKS = {
    "hub_attitude": {
        "pm.vbat": "drone.battery.voltage",
        "stabilizer.roll": "drone.attitude.roll",
        "stabilizer.pitch": "drone.attitude.pitch",
        "stabilizer.yaw": "drone.attitude.yaw",
    },
    "hub_position": {
        "stateEstimate.x": "drone.position.x",
        "stateEstimate.y": "drone.position.y",
        "stateEstimate.z": "drone.position.z",
    },
}


def start_telemetry(scf):
    """Start logging and sending; returns at once."""
    from cflib.crazyflie.log import LogConfig

    frames = queue.Queue(maxsize=50)

    def on_data(_timestamp, data, logconf):
        names = BLOCKS[logconf.name]
        frame = {"utc": int(time.time() * 1000), "values": {names[k]: v for k, v in data.items()}}
        try:
            frames.put_nowait(frame)
        except queue.Full:
            pass  # hub not keeping up: drop it

    for name, variables in BLOCKS.items():
        try:
            config = LogConfig(name=name, period_in_ms=PERIOD_MS)
            for variable in variables:
                config.add_variable(variable, "float")
            scf.cf.log.add_config(config)
            config.data_received_cb.add_callback(on_data)
            config.start()
        except Exception as exc:
            warn(f"telemetry: could not log {name} ({exc})")
    threading.Thread(target=_send_forever, args=(frames,), daemon=True).start()


def _send_forever(frames):
    from websockets.sync.client import connect

    warned = False
    while True:
        try:
            with connect(HUB, open_timeout=2) as hub:
                if warned:
                    say(f"telemetry: connected to the hub at {HUB}")
                warned = False
                while True:
                    hub.send(json.dumps(frames.get()))
        except Exception:
            if not warned:
                warn(f"telemetry: no hub at {HUB}; the mission flies anyway")
                warned = True
            while not frames.empty():  # old frames are no use later
                frames.get_nowait()
            time.sleep(2)
