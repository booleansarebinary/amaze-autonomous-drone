"""Radio address and checks around connecting, the same on every mission.

    recover_if_locked()     before connecting: clears a crash left by the last run,
                            and reboots the drone over the radio if it is still locked
    preflight(scf, decks)   after connecting: prints "Connected.", checks each deck,
                            reads the battery

A missing deck stops the mission before takeoff. A low battery only warns.
preflight() also starts sending telemetry to the hub (telemetry.py).
To fly another drone, set CFLIB_URI, e.g. CFLIB_URI=radio://0/80/2M/E7E7E7E7E8
"""

import os
import time

try:
    from algorithms.console import error, say, warn
except ImportError:  # run as a script from inside algorithms/
    from console import error, say, warn

URI = os.environ.get("CFLIB_URI", "radio://0/80/2M/E7E7E7E7E7")
LOW_VOLTS = 3.7  # below this the battery may sag in flight
DECK_NAMES = {"bcFlow2": "Flow deck", "bcMultiranger": "Multi-ranger"}


def recover_if_locked(uri=URI):
    """Clear a crashed/locked drone left behind by a previous run.

    After a crash or motors cut in flight, the firmware supervisor is
    'locked' and refuses to fly until the drone is rebooted. Detect that and
    reboot it over the radio. Call after cflib.crtp.init_drivers(), before
    connecting for the flight.
    """
    from cflib.crazyflie import Crazyflie
    from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
    from cflib.utils.power_switch import PowerSwitch

    with SyncCrazyflie(uri, cf=Crazyflie(rw_cache="./cache")) as scf:
        supervisor = scf.cf.supervisor
        if supervisor.is_crashed:
            warn("Drone reports a crash -- sending crash recovery request.")
            supervisor.send_crash_recovery_request()
            time.sleep(0.5)
        locked = supervisor.is_locked

    if locked:
        warn("Drone is locked from the previous run -- rebooting it over the radio...")
        PowerSwitch(uri).stm_power_cycle()
        time.sleep(4.0)  # give the firmware time to boot and the decks to init


def preflight(scf, decks):
    say("Connected.")
    for deck in decks:
        check_deck(scf, deck)
    check_battery(scf)
    try:
        from telemetry import start_telemetry

        start_telemetry(scf)
    except Exception as exc:  # telemetry must never stop a mission
        warn(f"telemetry not started ({exc})")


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
