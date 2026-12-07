"""
orbit_reactive.py

Crazyflie 2.x finds a nearby object with the Multi-ranger deck and orbits it.

MISSION
-------
  1. Take off and climb to FLIGHT_HEIGHT (~4.5 ft). Sensing only starts
     once it's actually holding that altitude.
  2. FORWARD: fly FORWARD_DISTANCE (~2 ft) straight ahead. Stops early only
     if something is within FRONT_CLEARANCE (0.45 m) ahead, or within
     SIDE_CLEARANCE of either side (passing the object).
  3. FIND, from there: sweep the front sensor around straight ahead, else
     rotate in place with all 4 sensors and take the CLOSEST thing within
     SCAN_MAX_RANGE; then aim the nose at its middle. Nothing found -> land.
  4. APPROACH: fly straight at it with the front sensor watching it, until
     it's at the orbit distance (backs up if already too close). Front
     sensor loses it for over a second -> land.
  5. Orbit: with the object straight ahead, measure its range once to work
     out where its centre is (in the Flow deck's x/y frame), then fly a
     smooth circle of position setpoints around that point, nose facing
     the centre (same approach as simple_orbit.py). Then land.

EMERGENCY STOP
--------------
Press x (no Enter needed) in the terminal at any time to cut the motors
immediately. The drone drops, and the firmware locks until it's rebooted
(recover_if_locked() handles that on the next run). Ctrl-C still lands
gently instead.
"""

import time
import math
import select
import sys
import termios
import threading
import tty

import cflib.crtp
from cflib.crazyflie import Crazyflie
from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
from cflib.crazyflie.log import LogConfig
from cflib.utils.power_switch import PowerSwitch

from orbit import reset_estimator  # same estimator setup that works in orbit.py

try:
    from algorithms.console import error, say, warn
    from algorithms.preflight import URI, preflight
except ImportError:  # run as a script from inside algorithms/
    from console import error, say, warn
    from preflight import URI, preflight

# ---------------------------------------------------------------------
# CONFIG - edit these for your setup
# ---------------------------------------------------------------------
DECKS = ("bcFlow2", "bcMultiranger")  # checked before takeoff

FLIGHT_HEIGHT = 1.37  # meters (~4.5 ft), altitude above ground
TAKEOFF_DURATION = 3.0  # seconds to climb to FLIGHT_HEIGHT
DESIRED_STANDOFF = 0.65  # meters, target gap between drone and object surface
# Mid-orbit, if the object is closer than this, temporarily widen the circle
# by ORBIT_BACKOFF, then ease back to the normal orbit distance at
# ORBIT_RETURN_SPEED once it's clear (never lands because of this).
SAFETY_DISTANCE = 0.4  # meters
ORBIT_BACKOFF = 0.2  # m to back out by when the object is too close
ORBIT_MAX_EXTRA = 0.4  # m, never back out further than this beyond the normal radius
ORBIT_RETURN_SPEED = 0.05  # m/s, how fast it comes back in afterwards
ORBIT_RETURN_DELAY = 2.0  # s after the last back-off before coming back in
# A "too close" reading must repeat this many control cycles in a row
# (~0.3 s) to count, so a single glitchy ToF reading doesn't trigger a back-off.
CLOSE_CONFIRM = 3
# For drift correction, ignore front readings more than this FARTHER than the
# expected gap (a wall behind the object). Closer readings are always used:
# they're the drone drifting in, which is exactly what must be corrected.
CORRECTION_WINDOW = 0.5  # m
# Altitude watchdog: once at altitude, if the drone sinks more than this below
# FLIGHT_HEIGHT for ALTITUDE_LOST_TIME, stop the mission and land.
ALTITUDE_DROP = 0.35  # m
ALTITUDE_LOST_TIME = 1.0  # s
# Pre-flight: the hover controller is only as good as the Flow deck's
# camera. Below this surface quality it can't see the floor at all, and the
# drone flies off chasing a phantom velocity -> refuse to take off.
MIN_SQUAL = 5
# Pre-flight: sitting still on the ground, the x/y estimate shouldn't move
# more than this in GROUND_CHECK_TIME. If it does, the velocity estimate is
# garbage and the drone will fly off on takeoff -> refuse to take off.
GROUND_DRIFT_LIMIT = 0.1  # m
GROUND_CHECK_TIME = 1.0  # s
# Crash detection: once above CRASH_ARM_HEIGHT, dropping below
# CRASH_FLOOR_HEIGHT (outside of landing) means it fell -> stop the motors.
CRASH_ARM_HEIGHT = 0.3  # m
CRASH_FLOOR_HEIGHT = 0.12  # m
CENTER_CORRECTION = 0.05  # per orbit step, how fast the front range nudges the circle centre
MAX_SENSOR_RANGE = 2.0  # meters, ignore readings beyond this (no detection)
MIN_SENSOR_RANGE = 0.05  # meters, ignore obviously invalid near-zero readings

OBJECT_RADIUS = 0.15  # m, the sphere is ~1 ft across
K_RADIAL = 0.8  # (m/s)/m, slows the approach as the object gets close
ORBIT_SPEED = 0.15  # m/s along the circle
ORBIT_LAPS = 1
ORBIT_SETTLE = 1.5  # s to hold the last orbit point so the drone catches up before landing
SEARCH_YAW_RATE = 30  # deg/s, spin rate during the one-off scan
CONTROL_HZ = 10
ORBIT_HZ = 20  # position setpoint rate while orbiting

FORWARD_DISTANCE = 0.61  # m (~2 ft) to fly straight ahead before scanning
FORWARD_SPEED = 0.2  # m/s
SIDE_CLEARANCE = 0.5  # m, stop the forward leg if a side sensor sees something this close
# Stop the forward leg if something is this close ahead. Closer than the orbit
# distance is fine here: the approach step backs up to DESIRED_STANDOFF after.
FRONT_CLEARANCE = SAFETY_DISTANCE + 0.05  # m
APPROACH_SPEED = 0.2  # m/s, max speed while flying toward the object
APPROACH_TOLERANCE = 0.08  # m, "at orbit distance" if within this of DESIRED_STANDOFF
APPROACH_TIMEOUT = 15.0  # s, give up approaching after this long
LOST_TIME = 1.0  # s, front sensor losing the object this long during approach -> land
# The 4 sensors are 90 deg apart, so ~100 deg of rotation sweeps every direction.
SCAN_ANGLE = 100.0  # degrees to rotate while scanning
SCAN_MAX_RANGE = 1.8  # m, the object should be the closest thing within this
AIM_SWEEP = 30.0  # deg either side of the coarse heading for the fine aim sweep
AIM_YAW_RATE = 15.0  # deg/s during the fine aim sweep
HEIGHT_TOLERANCE = 0.1  # m, "at altitude" if within this of FLIGHT_HEIGHT
SETTLE_TIME = 1.0  # s, must hold altitude this long before sensing starts
AIRBORNE_TIMEOUT = 6.0  # s, land if it can't reach altitude in this time
# ---------------------------------------------------------------------

# Body-frame unit direction vectors for each sensor (x=forward, y=left)
SENSOR_DIRECTIONS = {
    "front": (1.0, 0.0),
    "back": (-1.0, 0.0),
    "left": (0.0, 1.0),
    "right": (0.0, -1.0),
}

_latest_ranges = {"front": None, "back": None, "left": None, "right": None}
_latest_x = None  # m, Kalman x estimate (forward from startup position)
_latest_y = None  # m, Kalman y estimate (left of startup position)
_latest_z = None  # m, Kalman height estimate
_latest_yaw = None  # deg, heading (0 = facing the way it took off)
_latest_vbat = None  # V, battery voltage
_altitude_watch = False  # True once we've reached altitude (and until landing)
_low_since = None  # monotonic time the drone first sank below the allowed band


def _range_callback(timestamp, data, logconf):
    global _latest_x, _latest_y, _latest_z, _latest_yaw
    if "stateEstimate.x" in data:
        _latest_x = data["stateEstimate.x"]
    if "stateEstimate.y" in data:
        _latest_y = data["stateEstimate.y"]
    if "stateEstimate.z" in data:
        _latest_z = data["stateEstimate.z"]
    if "stateEstimate.yaw" in data:
        _latest_yaw = data["stateEstimate.yaw"]
    # Multi-ranger reports distances in millimeters; the controller uses meters.
    for key in ("front", "back", "left", "right"):
        val = data.get(f"range.{key}")
        if val is not None:
            _latest_ranges[key] = val / 1000.0


def start_range_logging(scf):
    log_config = LogConfig(name="Ranges", period_in_ms=int(1000 / CONTROL_HZ))
    for key in ("front", "back", "left", "right"):
        log_config.add_variable(f"range.{key}", "uint16_t")
    # Forward distance travelled, used to cap the approach leg.
    log_config.add_variable("stateEstimate.x", "float")
    log_config.add_variable("stateEstimate.y", "float")
    # Height, used to make sure we're airborne before we start sensing.
    log_config.add_variable("stateEstimate.z", "float")
    # Heading, used to place the object's centre when the orbit starts.
    log_config.add_variable("stateEstimate.yaw", "float")
    scf.cf.log.add_config(log_config)
    log_config.data_received_cb.add_callback(_range_callback)
    log_config.start()
    return log_config


def start_battery_logging(scf):
    """Battery voltage in its own log block (the range block is full)."""

    def cb(timestamp, data, logconf):
        global _latest_vbat
        _latest_vbat = data["pm.vbat"]

    lc = LogConfig(name="Battery", period_in_ms=500)
    lc.add_variable("pm.vbat", "float")
    scf.cf.log.add_config(lc)
    lc.data_received_cb.add_callback(cb)
    lc.start()
    return lc


def read_squal(scf, samples=5):
    """Average optical-flow surface quality over a few readings."""
    vals = []
    lc = LogConfig(name="Squal", period_in_ms=100)
    lc.add_variable("motion.squal", "uint8_t")
    lc.data_received_cb.add_callback(lambda t, d, c: vals.append(d["motion.squal"]))
    scf.cf.log.add_config(lc)
    lc.start()
    time.sleep(samples * 0.1 + 0.2)
    lc.delete()
    return round(sum(vals) / len(vals), 1) if vals else None


class EmergencyStop(Exception):
    """Raised in the flight code once x has been pressed."""


class LinkLost(Exception):
    """The radio link dropped; cflib won't reconnect, so no more commands reach the drone."""


_link_lost = threading.Event()


class Crashed(Exception):
    """The drone fell to the floor mid-flight."""


_crash_watch = False  # True from takeoff until landing starts
_peak_z = 0.0


class AltitudeLost(Exception):
    """The drone sank well below FLIGHT_HEIGHT mid-mission."""


_estop = threading.Event()


def emergency_stop(cf):
    """Cut the motors right now. Safe to call from any thread."""
    _estop.set()
    cf.supervisor.send_emergency_stop()
    for _ in range(3):
        cf.commander.send_stop_setpoint()
    error("EMERGENCY STOP -- motors cut")


def start_kill_switch(cf):
    """Watch the terminal for an x keypress and cut the motors when it comes.

    Puts the terminal in cbreak mode (single keypresses, Ctrl-C still works).
    Returns a function that stops watching and restores the terminal.
    """
    if not sys.stdin.isatty():
        warn(
            "no interactive terminal -- the x kill switch is OFF. "
            "Run this from a real terminal to enable it."
        )
        return lambda: None

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    done = threading.Event()

    def watch():
        while not done.is_set():
            ready, _, _ = select.select([sys.stdin], [], [], 0.05)
            if ready and sys.stdin.read(1).lower() == "x":
                emergency_stop(cf)
                return

    threading.Thread(target=watch, daemon=True).start()
    say("Kill switch armed: press x to cut the motors.")

    def stop():
        done.set()
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

    return stop


def check_flight():
    """Run before every setpoint: kill switch and altitude watchdog."""
    global _low_since
    # Never send another setpoint after an emergency stop.
    if _estop.is_set():
        raise EmergencyStop
    if _link_lost.is_set():
        raise LinkLost
    global _peak_z
    if _crash_watch and _latest_z is not None:
        _peak_z = max(_peak_z, _latest_z)
        if _peak_z > CRASH_ARM_HEIGHT and _latest_z < CRASH_FLOOR_HEIGHT:
            raise Crashed
    if not _altitude_watch or _latest_z is None:
        return
    if _latest_z < FLIGHT_HEIGHT - ALTITUDE_DROP:
        if _low_since is None:
            _low_since = time.monotonic()
        elif time.monotonic() - _low_since >= ALTITUDE_LOST_TIME:
            raise AltitudeLost
    else:
        _low_since = None


def send_hover(cf, vx, vy, yawrate, z):
    check_flight()
    cf.commander.send_hover_setpoint(vx, vy, yawrate, z)


def send_position(cf, x, y, z, yaw):
    check_flight()
    cf.commander.send_position_setpoint(x, y, z, yaw)


def print_pose(tag):
    def f(v):
        return "None" if v is None else f"{v:+.2f}"

    say(f"x={f(_latest_x)} y={f(_latest_y)} z={f(_latest_z)} battery={f(_latest_vbat)} V", tag)


def takeoff(cf, target_z, duration=2.0, hz=CONTROL_HZ):
    steps = int(duration * hz)
    for i in range(steps):
        z = target_z * (i + 1) / steps
        # Plain zero-velocity climb. No position correction here: until the
        # drone is ~10 cm up the flow sensor can't see the floor, so the x/y
        # estimate is junk and correcting toward it flies off in random
        # directions.
        send_hover(cf, 0.0, 0.0, 0.0, z)
        if i % hz == 0:
            print_pose("climb")
        time.sleep(1.0 / hz)


def land(cf, start_z, duration=2.0, hz=CONTROL_HZ):
    # Descend from where we actually are, so a drone that has already sunk
    # isn't first commanded back up to start_z.
    if _latest_z is not None:
        start_z = min(start_z, max(_latest_z, 0.0))
    steps = int(duration * hz)
    for i in range(steps):
        z = start_z * (1 - (i + 1) / steps)
        send_hover(cf, 0.0, 0.0, 0.0, max(z, 0.0))
        time.sleep(1.0 / hz)


def valid_range(key):
    v = _latest_ranges[key]
    if v is not None and MIN_SENSOR_RANGE < v < MAX_SENSOR_RANGE:
        return v
    return None


def wait_until_airborne(cf, hz=CONTROL_HZ):
    """Hover until the drone has actually reached FLIGHT_HEIGHT and held it.

    Object sensing must only start once we're in the air, so nothing seen
    from the ground (or mid-climb) counts. Returns False if altitude is never
    reached within AIRBORNE_TIMEOUT.
    """
    settled_steps = 0
    for i in range(int(AIRBORNE_TIMEOUT * hz)):
        send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)
        if i % hz == 0:
            print_pose("settle")
        if _latest_z is not None and abs(_latest_z - FLIGHT_HEIGHT) <= HEIGHT_TOLERANCE:
            settled_steps += 1
            if settled_steps >= SETTLE_TIME * hz:
                # Drop any readings taken before we were at altitude.
                for k in _latest_ranges:
                    _latest_ranges[k] = None
                time.sleep(2.0 / hz)  # let fresh in-air readings arrive
                return True
        else:
            settled_steps = 0
        time.sleep(1.0 / hz)
    warn(f"Never reached {FLIGHT_HEIGHT} m (z={_latest_z}).")
    return False


def fly_forward(cf, hz=CONTROL_HZ):
    """Fly FORWARD_DISTANCE straight ahead, watching front and sides.

    Stops early if something is inside FRONT_CLEARANCE ahead, or inside
    SIDE_CLEARANCE to the left/right (we'd be passing too close to it).
    """
    x0, y0 = _latest_x or 0.0, _latest_y or 0.0
    for i in range(int(3 * FORWARD_DISTANCE / FORWARD_SPEED * hz)):  # timeout
        travelled = math.hypot((_latest_x or 0.0) - x0, (_latest_y or 0.0) - y0)
        front, left, right = valid_range("front"), valid_range("left"), valid_range("right")
        if i % 5 == 0:
            say(f"forward: travelled={travelled:.2f} m, front={front}, left={left}, right={right}")
        if travelled >= FORWARD_DISTANCE:
            break
        if front is not None and front <= FRONT_CLEARANCE:
            say(f"something {front:.2f} m ahead -- stopping the forward leg early")
            break
        side = min((r for r in (left, right) if r is not None), default=None)
        if side is not None and side <= SIDE_CLEARANCE:
            say(f"something {side:.2f} m to the side -- stopping the forward leg early")
            break
        send_hover(cf, FORWARD_SPEED, 0.0, 0.0, FLIGHT_HEIGHT)
        time.sleep(1.0 / hz)
    for _ in range(5):  # brake and settle before scanning
        send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)
        time.sleep(1.0 / hz)


def approach_object(cf, hz=CONTROL_HZ):
    """With the object dead ahead, close to (or back off to) DESIRED_STANDOFF.

    Speed is proportional to the distance error, so it slows smoothly and
    backs up if it starts too close. Returns False if the front sensor loses
    the object for LOST_TIME or it takes longer than APPROACH_TIMEOUT.
    """
    lost = 0
    for i in range(int(APPROACH_TIMEOUT * hz)):
        front = valid_range("front")
        if i % 5 == 0:
            say(f"approach: front={front}")
        if front is None:
            lost += 1
            if lost >= LOST_TIME * hz:
                send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)
                return False
            send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)  # hold still, don't fly blind
        else:
            lost = 0
            err = front - DESIRED_STANDOFF
            if abs(err) <= APPROACH_TOLERANCE:
                send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)
                return True
            speed = max(-APPROACH_SPEED, min(APPROACH_SPEED, K_RADIAL * err))
            send_hover(cf, speed, 0.0, 0.0, FLIGHT_HEIGHT)
        time.sleep(1.0 / hz)
    send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)
    return False


# Yaw needed to bring each sensor's direction round to the front (+ = left/CCW).
TURN_TO_FRONT = {"front": 0.0, "left": 90.0, "right": -90.0, "back": 180.0}


def wrap180(deg):
    return (deg + 180.0) % 360.0 - 180.0


def turn_to(cf, target_yaw, hz=CONTROL_HZ, timeout=8.0):
    """Yaw in place to `target_yaw` (deg), using the measured heading."""
    for _ in range(int(timeout * hz)):
        err = wrap180(target_yaw - (_latest_yaw or 0.0))
        if abs(err) < 3.0:
            break
        rate = max(-SEARCH_YAW_RATE, min(SEARCH_YAW_RATE, 1.5 * err))  # + = left
        send_hover(cf, 0.0, 0.0, rate, FLIGHT_HEIGHT)
        time.sleep(1.0 / hz)
    for _ in range(5):  # settle and get fresh readings
        send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)
        time.sleep(1.0 / hz)


def aim_sweep(cf, center_heading, max_range, hz=CONTROL_HZ):
    """Sweep the front sensor +/-AIM_SWEEP around `center_heading`.

    Returns (heading of the middle of the closest object, its range), or None
    if the front sensor saw nothing within max_range. The front cone is ~27 deg
    wide, so aiming at the middle of where it was seen is much more accurate
    than "whichever heading first saw it".
    """
    turn_to(cf, center_heading - AIM_SWEEP, hz)
    samples = []  # (offset from center_heading, range)
    for _ in range(int(2 * AIM_SWEEP / AIM_YAW_RATE * hz)):
        f = valid_range("front")
        if f is not None and f <= max_range and _latest_yaw is not None:
            samples.append((wrap180(_latest_yaw - center_heading), f))
        send_hover(cf, 0.0, 0.0, AIM_YAW_RATE, FLIGHT_HEIGHT)
        time.sleep(1.0 / hz)
    if not samples:
        return None
    r_min = min(r for _, r in samples)
    hits = [off for off, r in samples if r < r_min + 0.3]  # just the closest object
    return wrap180(center_heading + sum(hits) / len(hits)), r_min


def find_object(cf, hz=CONTROL_HZ):
    """Find the object and aim the nose at its middle. True if front sees it.

    1. The drone is set down facing the object, so first sweep the front
       sensor +/-AIM_SWEEP around straight ahead. Found -> aim there.
    2. Otherwise rotate SCAN_ANGLE with all 4 sensors (covers 360 deg), take
       the closest reading within SCAN_MAX_RANGE, then fine-aim at it.
    Never moves anywhere, only rotates in place.
    """
    start_heading = _latest_yaw or 0.0
    say("looking straight ahead first...")
    result = aim_sweep(cf, start_heading, SCAN_MAX_RANGE, hz)

    if result is None:
        say("nothing ahead -- scanning all around")
        best = None  # (range, heading that faces it, sensor)
        for _ in range(int(SCAN_ANGLE / SEARCH_YAW_RATE * hz)):
            for k in SENSOR_DIRECTIONS:
                r = valid_range(k)
                if r is not None and r <= SCAN_MAX_RANGE and (best is None or r < best[0]):
                    best = (r, wrap180((_latest_yaw or 0.0) + TURN_TO_FRONT[k]), k)
            send_hover(cf, 0.0, 0.0, SEARCH_YAW_RATE, FLIGHT_HEIGHT)
            time.sleep(1.0 / hz)
        if best is None:
            say(f"scan: nothing within {SCAN_MAX_RANGE} m")
            return False
        r, heading, k = best
        say(f"scan: closest thing {r:.2f} m on the {k} sensor -- aiming at it")
        result = aim_sweep(cf, heading, r + 0.3, hz)
        if result is None:
            return False

    # Second pass centred on the first estimate: if the object was near the
    # edge of the first sweep, that estimate was skewed toward the middle.
    refined = aim_sweep(cf, result[0], result[1] + 0.3, hz)
    heading, r = refined or result
    turn_to(cf, heading, hz)
    front = valid_range("front")
    say(f"aimed at heading {heading:.0f} deg, object {r:.2f} m away, front now={front}")
    return front is not None


def locate_object(cf, hz=CONTROL_HZ):
    """Work out the object's centre (x, y) from the front range and heading.

    Call with the object straight ahead. Averages a few readings while
    hovering so one noisy reading off the curved surface doesn't throw it off.
    """
    readings = []
    for _ in range(hz):  # ~1 s
        send_hover(cf, 0.0, 0.0, 0.0, FLIGHT_HEIGHT)
        r = valid_range("front")
        if r is not None:
            readings.append(r)
        time.sleep(1.0 / hz)
    if not readings or _latest_x is None or _latest_yaw is None:
        return None
    dist = sum(readings) / len(readings) + OBJECT_RADIUS  # drone -> centre
    heading = math.radians(_latest_yaw)
    cx = _latest_x + dist * math.cos(heading)
    cy = _latest_y + dist * math.sin(heading)
    say(f"object centre at x={cx:+.2f} y={cy:+.2f} ({dist:.2f} m away, {len(readings)} readings)")
    return cx, cy


_close_counts = {k: 0 for k in SENSOR_DIRECTIONS}


def confirmed_close(key, limit):
    """True once `key` has read closer than `limit` CLOSE_CONFIRM times in a row.

    Call once per control cycle per sensor.
    """
    r = valid_range(key)
    _close_counts[key] = _close_counts[key] + 1 if (r is not None and r < limit) else 0
    return _close_counts[key] >= CLOSE_CONFIRM


def orbit(cf, center):
    """Fly ORBIT_LAPS smooth circles around `center`, nose facing it.

    The circle is planned from the estimated centre, but the Flow deck's
    position estimate drifts, so each step the front range (the nose points
    at the object) gently nudges the centre to where the sensor says it is.

    Guard: object closer than SAFETY_DISTANCE -> back out a little, keep
    orbiting, then ease back in to the normal radius. Side/back sensors are
    ignored during the orbit.
    """
    cx, cy = center
    radius = max(math.hypot(_latest_x - cx, _latest_y - cy), DESIRED_STANDOFF + OBJECT_RADIUS)
    start = math.atan2(_latest_y - cy, _latest_x - cx)
    period = 2 * math.pi * radius / ORBIT_SPEED
    steps = int(period * ORBIT_LAPS * ORBIT_HZ)
    say(f"orbiting: radius={radius:.2f} m, {period:.0f} s per lap")
    nominal = radius
    last_widen = -10 * ORBIT_HZ
    for i in range(steps + 1):
        theta = start + 2 * math.pi * i / (period * ORBIT_HZ)
        x = cx + radius * math.cos(theta)
        y = cy + radius * math.sin(theta)
        yaw = math.degrees(theta + math.pi)  # point the nose at the centre
        send_position(cf, x, y, FLIGHT_HEIGHT, yaw)

        front = valid_range("front")

        # Object too close: back out a little (at most once a second)...
        if confirmed_close("front", SAFETY_DISTANCE) and i - last_widen >= ORBIT_HZ:
            radius = min(radius + ORBIT_BACKOFF, nominal + ORBIT_MAX_EXTRA)
            last_widen = i
            warn(f"object too close ({front:.2f} m) -- backing out to radius {radius:.2f} m")
        # ...then ease back in to the normal orbit distance once it's clear.
        elif radius > nominal and i - last_widen >= ORBIT_RETURN_DELAY * ORBIT_HZ:
            radius = max(nominal, radius - ORBIT_RETURN_SPEED / ORBIT_HZ)

        # Drift correction: where does the front sensor say the centre is?
        # Readings much farther than expected (a wall behind) are ignored.
        expected = radius - OBJECT_RADIUS
        if front is not None and front < expected + CORRECTION_WINDOW and _latest_yaw is not None:
            h = math.radians(_latest_yaw)
            mx = _latest_x + (front + OBJECT_RADIUS) * math.cos(h)
            my = _latest_y + (front + OBJECT_RADIUS) * math.sin(h)
            cx += CENTER_CORRECTION * (mx - cx)
            cy += CENTER_CORRECTION * (my - cy)

        if i % ORBIT_HZ == 0:
            front_txt = "none" if front is None else f"{front:.2f} m"
            say(
                f"orbit: {math.degrees(theta - start):3.0f} deg, front={front_txt}, "
                f"centre=({cx:+.2f}, {cy:+.2f}), z={_latest_z:.2f} m, battery={_latest_vbat} V"
            )
        time.sleep(1.0 / ORBIT_HZ)

    # The drone runs a little behind the moving setpoint; hold the end point
    # so it finishes the circle instead of landing short of it.
    for _ in range(int(ORBIT_SETTLE * ORBIT_HZ)):
        send_position(cf, x, y, FLIGHT_HEIGHT, yaw)
        time.sleep(1.0 / ORBIT_HZ)


def recover_if_locked():
    """Clear a crashed/locked supervisor left behind by a previous run.

    If motors are cut while flying (Ctrl-C, watchdog timeout), the firmware
    supervisor goes to 'locked' and refuses to fly again until the STM32 is
    rebooted. Detect that and power-cycle it over the radio.
    """
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        sup = scf.cf.supervisor
        if sup.is_crashed:
            warn("Drone reports a crash -- sending crash recovery request.")
            sup.send_crash_recovery_request()
            time.sleep(0.5)
        locked = sup.is_locked

    if locked:
        warn("Drone is locked from the previous run -- rebooting it over the radio...")
        PowerSwitch(URI).stm_power_cycle()
        time.sleep(4.0)  # give the firmware time to boot and the decks to init


def main():
    global _altitude_watch, _crash_watch
    cflib.crtp.init_drivers()

    recover_if_locked()

    say(f"Connecting to {URI} ...")
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        cf = scf.cf
        cf.connection_lost.add_callback(lambda uri, msg: _link_lost.set())

        # Hover setpoints need a Flow deck to measure speed and height; the
        # Multi-ranger finds the object.
        preflight(scf, DECKS)

        # Selects the Kalman estimator and waits until it has converged.
        # Only wait on height: x/y is relative to wherever we start, and on the
        # ground the flow sensor is too close to the floor for x/y variance to
        # settle, so waiting on it just times out.
        say("Resetting estimator...")
        reset_estimator(scf, variables=("kalman.varPZ",))

        # Optical-flow quality check: hover/velocity control relies on this.
        squal = read_squal(scf)
        say(f"Flow surface quality (motion.squal): {squal}")
        if squal is not None and squal < MIN_SQUAL:
            error(
                f"NOT TAKING OFF: flow camera quality {squal} < {MIN_SQUAL}. It can't see "
                "the floor, so the drone can't hold position and will fly off. Check the "
                "Flow deck lens is clean/unblocked and the deck is seated firmly."
            )
            return

        say("Starting range sensor logging...")
        log_config = start_range_logging(scf)
        battery_log = start_battery_logging(scf)
        time.sleep(1.0)  # let a few readings come in

        # Ground check: sitting still, the position estimate shouldn't move.
        x0, y0 = _latest_x, _latest_y
        time.sleep(GROUND_CHECK_TIME)
        if None not in (x0, y0, _latest_x, _latest_y):
            drift = math.hypot(_latest_x - x0, _latest_y - y0)
            say(
                f"Ground drift check: {drift:.2f} m in {GROUND_CHECK_TIME:.0f} s while sitting still"
            )
            if drift > GROUND_DRIFT_LIMIT:
                error(
                    "NOT TAKING OFF: the position estimate is drifting while the drone is "
                    "sitting still, so its velocity estimate is wrong and it would fly off. "
                    "Usually the Flow deck camera isn't working -- check it, then retry."
                )
                log_config.stop()
                battery_log.stop()
                return

        arming = cf.supervisor
        interrupted = False
        stop_kill_switch = start_kill_switch(cf)
        try:
            arming.send_arming_request(True)
            time.sleep(1.0)

            say("Taking off...")
            _crash_watch = True
            takeoff(cf, FLIGHT_HEIGHT, TAKEOFF_DURATION)

            # Don't start looking for the object until we're actually up.
            found = False
            if not wait_until_airborne(cf):
                say("Couldn't reach altitude -- landing.")
            else:
                _altitude_watch = True  # from here on, sinking aborts the mission
                say(f"At altitude -- flying forward {FORWARD_DISTANCE} m...")
                fly_forward(cf)
                say("Scanning for the object...")
                if find_object(cf):
                    say("Object found -- approaching to orbit distance...")
                    found = approach_object(cf)
                    if not found:
                        say("Lost the object while approaching.")

            center = locate_object(cf) if found else None
            if center is None:
                say("No object found nearby -- landing.")
            else:
                orbit(cf, center)
        except KeyboardInterrupt:
            # Don't cut motors in the air: the firmware treats that as an
            # emergency and locks until reboot. Land first instead.
            # (Press Ctrl-C again during landing to cut motors immediately.)
            interrupted = True
            say("Ctrl+C -- landing (Ctrl+C again to cut motors).")
        except Crashed:
            error(
                f"CRASH: the drone fell (z={_latest_z:.2f} m after reaching {_peak_z:.2f} m) "
                "-- stopping motors."
            )
        except LinkLost:
            error(
                "RADIO LINK LOST -- the drone can't hear us any more. Its own "
                "safety timeout will cut the motors in ~2 s. Move the radio "
                "closer / away from WiFi, or try another channel."
            )
        except AltitudeLost:
            error(
                f"LOST ALTITUDE: z={_latest_z:.2f} m (wanted {FLIGHT_HEIGHT} m), "
                f"battery={_latest_vbat} V -- landing."
            )
        except EmergencyStop:
            pass  # motors already cut by the kill switch; skip landing
        finally:
            _altitude_watch = False  # sinking is the point now
            crashed = (
                _crash_watch
                and _peak_z > CRASH_ARM_HEIGHT
                and (_latest_z or 0) < CRASH_FLOOR_HEIGHT
            )
            _crash_watch = False
            try:
                if not _estop.is_set() and not _link_lost.is_set() and not crashed:
                    say("Landing...")
                    land(cf, FLIGHT_HEIGHT, TAKEOFF_DURATION)
            except (EmergencyStop, LinkLost):
                pass  # x pressed / radio dropped during landing
            finally:
                stop_kill_switch()
                # Motors are on the ground now, so stopping won't lock the drone.
                cf.commander.send_stop_setpoint()
                time.sleep(0.1)
                log_config.stop()
                battery_log.stop()
                arming.send_arming_request(False)
                time.sleep(0.1)  # let the disarm packet go out before disconnecting

        if interrupted:
            raise KeyboardInterrupt
        say("Done.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        say("Ctrl+C -- stopped.")
        sys.exit(1)
