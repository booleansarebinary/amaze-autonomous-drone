"""
deck_check.py -- is it the decks/firmware, or the floor/lighting?

Run with the drone sitting flat on the floor it will fly over, motors off:

    python dev_scripts/deck_check.py

It reads deck detection, firmware version and the Flow deck's raw sensor
values, then prints a verdict. If run in a terminal it also asks you to lift
the drone by hand, to check the height sensor and camera actually respond.
"""

import sys
import time

import cflib.crtp
from cflib.crazyflie import Crazyflie
from cflib.crazyflie.log import LogConfig
from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
from cflib.utils import uri_helper

URI = uri_helper.uri_from_env(default="radio://0/80/2M/E7E7E7E7E7")

ZRANGE_INVALID = 65535  # what the height sensor reports when it gets no reading
SHUTTER_MAX = 8191  # camera exposure pegged at maximum = almost no light reaching it


def sample(cf, seconds):
    rows = []
    lc = LogConfig(name="DeckCheck", period_in_ms=100)
    for var, kind in [
        ("motion.squal", "uint8_t"),
        ("motion.shutter", "uint16_t"),
        ("motion.maxRaw", "uint8_t"),
        ("motion.minRaw", "uint8_t"),
        ("range.zrange", "uint16_t"),
    ]:
        lc.add_variable(var, kind)
    lc.data_received_cb.add_callback(
        lambda ts, d, c: rows.append({k.split(".")[1]: v for k, v in d.items()})
    )
    cf.log.add_config(lc)
    lc.start()
    time.sleep(seconds)
    lc.delete()
    return rows


def summarize(rows):
    def col(k):
        return [r[k] for r in rows]

    z = col("zrange")
    return {
        "squal": (min(col("squal")), max(col("squal"))),
        "shutter": (min(col("shutter")), max(col("shutter"))),
        "contrast": max(r["maxRaw"] - r["minRaw"] for r in rows),
        "zrange_valid": [v for v in z if v != ZRANGE_INVALID],
        "zrange_all_invalid": all(v == ZRANGE_INVALID for v in z),
    }


def main():
    cflib.crtp.init_drivers()
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        cf = scf.cf
        problems = []

        print("== Firmware ==")
        rev = int(cf.param.get_value("firmware.revision0"))
        modified = cf.param.get_value("firmware.modified")
        print(
            f"revision {rev:08x}, modified={modified}, "
            f"protocol {cf.platform.get_protocol_version()}"
        )
        print(
            "(The firmware doesn't update itself, so if it flew on this before,"
            " firmware isn't what changed.)"
        )

        print("\n== Deck detection ==")
        for name, param in [
            ("Flow deck v2", "deck.bcFlow2"),
            ("Multi-ranger", "deck.bcMultiranger"),
        ]:
            ok = cf.param.get_value(param) == "1"
            print(f"{name}: {'detected' if ok else 'NOT DETECTED'}")
            if not ok:
                problems.append(
                    f"{name} not detected -> power off, reseat it (all pins fully "
                    "in, right orientation, no bent pins), power on"
                )

        print("\n== Flow deck, sitting on the floor (3 s) ==")
        rows = sample(cf, 3.0)
        if not rows:
            print("no data received")
            return
        s = summarize(rows)
        print(f"surface quality (squal): {s['squal'][0]}-{s['squal'][1]}")
        print(f"camera shutter: {s['shutter'][0]}-{s['shutter'][1]} (max {SHUTTER_MAX} = no light)")
        print(f"camera contrast (maxRaw-minRaw): {s['contrast']}")
        zv = s["zrange_valid"]
        print(
            f"height sensor: {'NO READINGS (65535)' if s['zrange_all_invalid'] else f'{min(zv)}-{max(zv)} mm'}"
        )

        if s["zrange_all_invalid"]:
            problems.append(
                "Flow deck HEIGHT sensor gives no readings -> it's not lighting "
                "(this sensor works in the dark). Check the deck underside for "
                "anything covering the sensors, reseat the deck, and if it persists "
                "the deck is likely damaged"
            )
        camera_dark = s["shutter"][0] >= SHUTTER_MAX - 50
        if camera_dark:
            problems.append(
                "Flow CAMERA is getting almost no light (shutter maxed) -> lens "
                "blocked/dirty, deck not seated, or the room is very dark"
            )

        if sys.stdin.isatty():
            input(
                "\nNow lift the drone slowly to ~30 cm and back down over the next 4 s. "
                "Press Enter to start..."
            )
            moved = summarize(sample(cf, 4.0))
            zv = moved["zrange_valid"]
            z_ok = len(zv) > 0 and max(zv) - min(zv) > 100
            print(
                f"height sensor while lifting: "
                f"{'NO READINGS' if not zv else f'{min(zv)}-{max(zv)} mm'} -> "
                f"{'responds' if z_ok else 'DOES NOT RESPOND'}"
            )
            print(
                f"squal while lifting: {moved['squal'][0]}-{moved['squal'][1]}, "
                f"shutter {moved['shutter'][0]}-{moved['shutter'][1]}"
            )
            if not z_ok and not s["zrange_all_invalid"]:
                problems.append(
                    "height sensor doesn't respond to lifting -> deck connection/damage"
                )

        print("\n== Verdict ==")
        if problems:
            print("HARDWARE / CONNECTION problem:")
            for p in problems:
                print(f" - {p}")
        elif s["squal"][1] < 30:
            print(
                "Decks and sensors respond normally, but surface quality is low -> FLOOR / "
                "LIGHTING. Add texture (mat, tape pattern) and brighter, even light."
            )
        else:
            print("Everything looks healthy.")


if __name__ == "__main__":
    main()
