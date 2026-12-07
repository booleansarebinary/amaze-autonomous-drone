"""Battery check after connecting, the same on every mission.

It only warns. It never stops a flight.
"""

try:
    from algorithms.console import say, warn
except ImportError:  # run as a script from inside algorithms/
    from console import say, warn

LOW_VOLTS = 3.7  # below this the battery may sag in flight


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
