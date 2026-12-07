"""Radio address and checks after connecting, the same on every mission.

    preflight(scf, decks)   prints "Connected.", checks each deck, reads the battery

A missing deck stops the mission before takeoff. A low battery only warns.
To fly another drone, set CFLIB_URI, e.g. CFLIB_URI=radio://0/80/2M/E7E7E7E7E8
"""

import os

try:
    from algorithms.console import error, say, warn
except ImportError:  # run as a script from inside algorithms/
    from console import error, say, warn

URI = os.environ.get("CFLIB_URI", "radio://0/80/2M/E7E7E7E7E7")
LOW_VOLTS = 3.7  # below this the battery may sag in flight
DECK_NAMES = {"bcFlow2": "Flow deck", "bcMultiranger": "Multi-ranger"}


def preflight(scf, decks):
    say("Connected.")
    for deck in decks:
        check_deck(scf, deck)
    check_battery(scf)


def check_deck(scf, deck):
    """Stop the mission if the deck is not detected; warn if it cannot be read."""
    name = DECK_NAMES.get(deck, deck)
    try:
        found = int(scf.cf.param.get_value(f"deck.{deck}", timeout=2.0))
    except Exception as exc:
        warn(f"could not check the {name} ({exc})")
        return
    if not found:
        error(f"{name} not detected. Reseat it and power-cycle the drone.")
        raise SystemExit(1)
    say(f"{name}: detected")


def check_battery(scf):
    """Read the battery voltage once, print it, and warn if it is low."""
    from cflib.crazyflie.log import LogConfig
    from cflib.crazyflie.syncLogger import SyncLogger

    try:
        config = LogConfig(name="battery", period_in_ms=100)
        config.add_variable("pm.vbat", "float")
        with SyncLogger(scf, config) as logger:
            for _, data, _ in logger:
                volts = data["pm.vbat"]
                break
    except Exception as exc:
        warn(f"could not read the battery ({exc})")
        return None
    say(f"battery {volts:.2f} V")
    if volts < LOW_VOLTS:
        warn(
            "battery low -- it may sag in flight and lose height and position "
            "tracking. Consider charging or swapping it."
        )
    return volts
