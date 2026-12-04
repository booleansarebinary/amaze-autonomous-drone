"""Fly to each target with A*, hover 3 seconds, move on, then return home.

All positions are in meters, measured from where the drone takes off *HOME.
Place the drone facing +x; +y is to its RIGHT. (The Crazyflie itself uses
+y = left, so y is flipped only when sending commands to it.) Needs the Flow deck.

Use the values below, or override them from the terminal:
    uv run python -m algorithms.astrophage_collection_script --target 1.0 0.5 --target 0.0 1.0
        --obstacle 0.4 0.2 0.6 0.8
Add --dry-run to print the route without flying.
"""

import argparse
import heapq
import math
import time

TARGETS = [(1.0, 1.0)]
# Each obstacle is (x_min, y_min, x_max, y_max).
OBSTACLES = [(0.49, 0.49, 0.51, 0.51), (0.99, 0.0, 1.03, 0.5)]
AREA = (0, 2, 0, 2)  # (x_min, x_max, y_min, y_max)
HOME = (1.0, 1.0) # placeholder home coordinates, can change later
CELL = 0.1
CLEARANCE = 0.15
HEIGHT = 0.3
SPEED = 0.3
HOVER_S = 3.0
URI = "radio://0/80/2M/E7E7E7E7E7"
POSITION_LOG_PERIOD_MS = 100  # Existing position-log request; actual timing is unverified.
MAX_VELOCITY_GAP_MS = 5 * POSITION_LOG_PERIOD_MS  # Provisional gap limit.


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _validate_grid():
    if not _finite_number(CELL) or CELL <= 0:
        raise ValueError("CELL must be a positive finite number")
    if not isinstance(AREA, (tuple, list)) or len(AREA) != 4:
        raise ValueError("AREA must contain four finite numbers")
    for bound in AREA:
        if not _finite_number(bound):
            raise ValueError("AREA must contain four finite numbers")
    x_min, x_max, y_min, y_max = AREA
    if x_min >= x_max or y_min >= y_max:
        raise ValueError("AREA bounds must increase")


def to_cell(x, y):
    if not _finite_number(x) or not _finite_number(y):
        raise ValueError("Coordinates must be finite numbers")
    _validate_grid()
    return round((x - AREA[0]) / CELL), round((y - AREA[2]) / CELL)


def to_meters(cell):
    _validate_grid()
    return AREA[0] + cell[0] * CELL, AREA[2] + cell[1] * CELL


# Checks wheter drone live position is too close to an obstacle
def obstacle_checker(x, y, obstacles):
    for x_min, y_min, x_max, y_max in obstacles:
        dx = max(x_min - x, 0, x - x_max)
        dy = max(y_min - y, 0, y - y_max)
        if (dx * dx + dy * dy) ** 0.5 < CLEARANCE:
            return False
        
    return True

def is_blocked(cell, obstacles):
    x, y = to_meters(cell)
    return not obstacle_checker(x, y, obstacles)


def astar(start, goal, obstacles):
    """Shortest up/down/left/right path between cells, or None."""
    width, height = to_cell(AREA[1], AREA[3])
    frontier = [(0, start)]
    came_from = {start: None}
    cost = {start: 0}
    while frontier:
        _, cell = heapq.heappop(frontier)
        if cell == goal:
            path = []
            while cell is not None:
                path.append(cell)
                cell = came_from[cell]
            return path[::-1]
        x, y = cell
        for nxt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if not (0 <= nxt[0] <= width and 0 <= nxt[1] <= height):
                continue
            if is_blocked(nxt, obstacles):
                continue
            new_cost = cost[cell] + 1
            if new_cost < cost.get(nxt, float("inf")):
                cost[nxt] = new_cost
                came_from[nxt] = cell
                manhattan = abs(goal[0] - nxt[0]) + abs(goal[1] - nxt[1])
                heapq.heappush(frontier, (new_cost + manhattan, nxt))
    return None


def corners(path):
    """Keep only the cells where the path turns, plus the last one."""
    # Removes intermediate steps between two waypoints
    kept = []
    for i in range(1, len(path)):
        last = i == len(path) - 1
        if last or (path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]) != (
            path[i + 1][0] - path[i][0],
            path[i + 1][1] - path[i][1],
        ):
            kept.append(to_meters(path[i]))
    return kept


def plan(targets, obstacles):
    """Return a list of legs; each leg is the waypoints to one stop."""
    legs = []
    here = to_cell(*HOME)
    for stop in list(targets) + [HOME]:
        goal = to_cell(*stop)
        if is_blocked(goal, obstacles):
            raise SystemExit(f"Target {stop} is inside or too close to an obstacle.")
        path = astar(here, goal, obstacles)
        if path is None:
            raise SystemExit(f"No path to {stop}.")
        legs.append((stop, corners(path)))
        here = goal
    return legs


def waypoint_velocity(position, active_segment, obstacles, gain, max_speed):
    """Request map-frame velocity along a horizontal or vertical segment.

    All coordinates are meters. gain is in 1/s and max_speed is in m/s.
    A failed safety check rejects travel; it cannot choose a safe detour.
    This does not send a command or confirm arrival.
    """
    # Read the drone's measured x/y position and the current route leg's ends.
    # Only the leg's end is the point we are trying to reach right now.
    try:
        x, y = position
        (start_x, start_y), (end_x, end_y) = active_segment
    except (TypeError, ValueError) as exc:
        raise ValueError("Position and segment points must be x/y pairs") from exc
    # Missing, infinite or non-numeric coordinates must not produce movement.
    for value in (x, y, start_x, start_y, end_x, end_y):
        if not _finite_number(value):
            raise ValueError("Position and segment must contain finite numbers")
    # Gain turns remaining distance in meters into requested speed in m/s.
    # Reject unusable settings before asking for any movement.
    if not _finite_number(gain) or gain <= 0:
        raise ValueError("gain must be a positive finite number")
    if not _finite_number(max_speed) or max_speed <= 0:
        raise ValueError("max_speed must be a positive finite number")

    # Check the drone's current spot and both ends against the existing map
    # margins. These checks cover points, not the whole line between them.
    # A failed check says "unsafe" but does not identify a safe way around it.
    for point_x, point_y in ((x, y), (start_x, start_y), (end_x, end_y)):
        if not boundary_checker(point_x, point_y):
            raise ValueError("Position or segment endpoint violates boundary clearance")
        if not obstacle_checker(point_x, point_y, obstacles):
            raise ValueError("Position or segment endpoint violates obstacle clearance")

    # A* moves horizontally or vertically, so ask for speed on just that axis.
    # A zero-length leg needs no travel; a diagonal leg is not a valid A* leg.
    if start_x == end_x and start_y == end_y:
        vx, vy = 0.0, 0.0
    elif start_y == end_y:
        vx, vy = (end_x - x) * gain, 0.0
    elif start_x == end_x:
        vx, vy = 0.0, (end_y - y) * gain
    else:
        raise ValueError("Active segment must be horizontal or vertical")
    # Since only one axis can move, adding their absolute speeds gives the
    # whole horizontal speed without turning the request into a diagonal move.
    speed = abs(vx) + abs(vy)
    if not math.isfinite(speed):
        raise ValueError("Velocity request must be finite")
    if speed > max_speed:
        # Reduce the active axis to max_speed while keeping its direction.
        scale = max_speed / speed
        vx *= scale
        vy *= scale
    return vx, vy


def segment_position_error(position, active_segment):
    """Return signed x/y meters from a measured point to a finite A* segment.

    The sign gives the direction back toward the route. Take abs() of each
    result to get distance on that axis; this helper does not send a command.
    """
    # Read the measured position and both route endpoints. Missing coordinates
    # cannot be interpreted as zero because that would invent a drone position.
    try:
        x, y = position
        (start_x, start_y), (end_x, end_y) = active_segment
    except (TypeError, ValueError) as exc:
        raise ValueError("Position and segment points must be x/y pairs") from exc
    for value in (x, y, start_x, start_y, end_x, end_y):
        if not _finite_number(value):
            raise ValueError("Position and segment must contain finite numbers")

    # A* segments run along one grid axis. On a horizontal segment, the nearest
    # route y is constant; x stays at the measured x while it lies between the
    # endpoints. The min/max clamp sends an overshoot back to the endpoint.
    if start_y == end_y:
        nearest_x = min(max(x, min(start_x, end_x)), max(start_x, end_x))
        nearest_y = start_y
    elif start_x == end_x:
        # The same rule applies with the axes exchanged for a vertical leg.
        nearest_x = start_x
        nearest_y = min(max(y, min(start_y, end_y)), max(start_y, end_y))
    else:
        raise ValueError("Active segment must be horizontal or vertical")

    # Subtract the measured point from the nearest point on the finite leg.
    # A zero-length leg naturally uses its one endpoint on both axes.
    error_x, error_y = nearest_x - x, nearest_y - y
    if not math.isfinite(error_x) or not math.isfinite(error_y):
        raise ValueError("Segment position error must be finite")
    return error_x, error_y


def corrected_velocity(route_velocity, position_error, gain, max_speed):
    """Combine route travel and position correction into a map-frame request.

    route_velocity comes from waypoint_velocity() in m/s; position_error comes
    from segment_position_error() in meters. This returns m/s, not a command.
    """
    # Read both axes from the existing helpers. Neither a missing value nor an
    # invalid gain may become a movement request.
    try:
        route_x, route_y = route_velocity
        error_x, error_y = position_error
    except (TypeError, ValueError) as exc:
        raise ValueError("Route velocity and position error must be x/y pairs") from exc
    for value in (route_x, route_y, error_x, error_y):
        if not _finite_number(value):
            raise ValueError("Route velocity and position error must be finite")
    if not _finite_number(gain) or gain <= 0:
        raise ValueError("gain must be a positive finite number")
    if not _finite_number(max_speed) or max_speed <= 0:
        raise ValueError("max_speed must be a positive finite number")

    # Convert the signed position error from meters to meters per second and
    # add it to the already calculated request along the active route segment.
    # A small sideways error can therefore request movement back toward it.
    vx = route_x + gain * error_x
    vy = route_y + gain * error_y
    if not math.isfinite(vx) or not math.isfinite(vy):
        raise ValueError("Corrected velocity must be finite")

    # math.hypot measures the combined x/y speed (the square root of their
    # squared speeds). Scaling both axes equally keeps their directions and
    # relative amounts while limiting the complete horizontal request.
    speed = math.hypot(vx, vy)
    if not math.isfinite(speed):
        raise ValueError("Corrected speed must be finite")
    if speed > max_speed:
        vx = vx / speed * max_speed
        vy = vy / speed * max_speed
    return vx, vy


def velocity_error(measured_velocity, requested_velocity):
    """Return requested minus measured map-frame x/y velocity in m/s.

    This only compares values supplied by the caller; it does not read the
    drone, change a flight command, or decide whether the route is safe.
    """
    # Unpack x and y separately so a missing component cannot look like zero.
    # Both pairs must already use the same map axes and meters per second.
    try:
        measured_x, measured_y = measured_velocity
        requested_x, requested_y = requested_velocity
    except (TypeError, ValueError) as exc:
        raise ValueError("Velocities must be x/y pairs") from exc
    # Refuse unavailable or invalid measurements instead of comparing them.
    for value in (measured_x, measured_y, requested_x, requested_y):
        if not _finite_number(value):
            raise ValueError("Velocities must contain finite numbers")

    # The sign shows the direction of the difference on each map axis:
    # positive means the request is more positive, negative means more negative.
    error_x = requested_x - measured_x
    error_y = requested_y - measured_y
    # Even finite inputs can produce an unrepresentably large difference.
    if not math.isfinite(error_x) or not math.isfinite(error_y):
        raise ValueError("Velocity difference must be finite")
    return error_x, error_y


def measured_velocity(previous_sample, current_sample, max_gap_ms):
    """Calculate x/y/z m/s from two map-frame positions and device times.

    Each sample is (24-bit timestamp in ms, (x, y, z) in meters).
    None means the samples cannot establish a usable velocity.
    """
    # A device log timestamp wraps after 2**24 milliseconds. Keep the
    # permitted gap short enough to distinguish forward time from old packets.
    if (
        isinstance(max_gap_ms, bool)
        or not isinstance(max_gap_ms, int)
        or not 0 < max_gap_ms < 1 << 23
    ):
        raise ValueError("max_gap_ms must be a positive integer below half the timestamp range")
    try:
        current_time, (x, y, z) = current_sample
        if previous_sample is not None:
            previous_time, (old_x, old_y, old_z) = previous_sample
    except (TypeError, ValueError) as exc:
        raise ValueError("Samples must contain time and x/y/z position") from exc
    samples = (current_sample,) if previous_sample is None else (previous_sample, current_sample)
    for timestamp, position in samples:
        if (
            isinstance(timestamp, bool)
            or not isinstance(timestamp, int)
            or not 0 <= timestamp < 1 << 24
        ):
            raise ValueError("Device timestamp must be a 24-bit integer in milliseconds")
        if not all(_finite_number(value) for value in position):
            raise ValueError("Position must contain finite x/y/z coordinates")
    if previous_sample is None:
        return None  # One point cannot establish movement.

    elapsed_ms = (current_time - previous_time) % (1 << 24)
    if elapsed_ms == 0 or elapsed_ms > max_gap_ms:
        return None  # Duplicate, old, or widely separated evidence.
    elapsed_seconds = elapsed_ms / 1000
    # Change in measured position divided by elapsed time is average velocity.
    velocity = (
        (x - old_x) / elapsed_seconds,
        (y - old_y) / elapsed_seconds,
        (z - old_z) / elapsed_seconds,
    )
    if not all(math.isfinite(value) for value in velocity):
        raise ValueError("Calculated velocity must be finite")
    return velocity


def fly(legs, obstacles):
    import cflib.crtp
    from cflib.crazyflie import Crazyflie
    from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
    from cflib.positioning.position_hl_commander import PositionHlCommander
    from cflib.utils.reset_estimator import reset_estimator
    from cflib.crazyflie.log import LogConfig

    cflib.crtp.init_drivers()
    print(f"Connecting to {URI} ...")
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        print("Connected.")
        if not int(scf.cf.param.get_value("deck.bcFlow2")):
            raise SystemExit(
                "Flow deck not detected. Reseat it and power-cycle the drone."
            )
        print("Finding position: keep the drone still on the floor...")
        reset_estimator(scf)  # makes the current spot (0, 0); waits until it settles

        last_position_sample = None
        # The route starts at the configured HOME. Until a waypoint is active,
        # compare measured positions with that one point (a zero-length leg).
        # HOME is still an assumption here, not a verified measured origin.
        active_segment = (HOME, HOME)

        """I will have no idea how this works tommorrow, only god can answer ur questions sorry"""
        def current_position_received(timestamp, data, log_config): # Library should automatically pass parameters...
            nonlocal last_position_sample
            # Extracts x, y, and z from the passed packet
            # Prints the x, y, and z
            x = HOME[0] + data["stateEstimate.x"]
            y = HOME[1] - data["stateEstimate.y"]
            z = data["stateEstimate.z"]

            # Each new position packet gets compared with the last usable one.
            # The first packet, a repeat, or a large time gap has no velocity.
            current_sample = (timestamp, (x, y, z))
            accepted_position = False
            try:
                velocity = measured_velocity(
                    last_position_sample, current_sample, MAX_VELOCITY_GAP_MS
                )
            except ValueError as exc:
                print(f"Velocity unavailable: {exc}")
            else:
                # Advance the baseline for forward time and a genuine wrap.
                # Do not base a later estimate on a repeated or old packet.
                if (
                    last_position_sample is None
                    or timestamp > last_position_sample[0]
                    or (
                        last_position_sample[0] >= (1 << 24) - MAX_VELOCITY_GAP_MS
                        and timestamp < MAX_VELOCITY_GAP_MS
                    )
                ):
                    # The first sample can establish a position. After that,
                    # require a timely second sample; a long gap only restarts
                    # the velocity baseline, not route-error evidence.
                    accepted_position = last_position_sample is None or velocity is not None
                    last_position_sample = current_sample
                if velocity is None:
                    print("Velocity unavailable: need two timely position samples")
                else:
                    vx, vy, vz = velocity
                    print(f"velocity: x={vx:.3f}, y={vy:.3f}, z={vz:.3f} m/s")

            # Compare every accepted position packet with the route piece that
            # was active when this callback ran. This continues while go_to()
            # blocks, during waypoint pauses, and after the last route leg.
            # It reports error only; it does not change or stop flight.
            if accepted_position:
                try:
                    error_x, error_y = segment_position_error((x, y), active_segment)
                except ValueError as exc:
                    print(f"Route error unavailable: {exc}")
                else:
                    print(f"route error: x={error_x:.3f}, y={error_y:.3f} m")
        
            print (
                f"position: x={x:.3f}m, "
                f"y={y:.3f} m, "
                f"z={z:.3f} m"
            )

            if not boundary_checker(x,y):
                print("Too close to an edge")

            if not obstacle_checker(x, y, obstacles):
                print("Too close to an obstacle")
        
        # Adds logging for telemetry data
        position_log = LogConfig(name="Position", period_in_ms=POSITION_LOG_PERIOD_MS)
        position_log.add_variable("stateEstimate.x", "float")
        position_log.add_variable("stateEstimate.y", "float")
        position_log.add_variable("stateEstimate.z", "float")
        
        position_log.data_received_cb.add_callback(current_position_received)
        scf.cf.log.add_config(position_log)
        position_log.start()

        """Added Try Finally block to stop telemetry stream even if code breaks and flight fails"""
        try:
            scf.cf.platform.send_arming_request(True)
            time.sleep(1.0)
            # Takes off on entering the block and lands on leaving it.
            with PositionHlCommander(
                scf,
                default_height=HEIGHT,
                default_velocity=SPEED,
                controller=PositionHlCommander.CONTROLLER_PID,
            ) as pc:
                previous_waypoint = HOME
                for i, (stop, waypoints) in enumerate(legs):
                    for x, y in waypoints:
                        # Set the active leg before the blocking movement call
                        # so incoming position packets use the correct route.
                        active_segment = (previous_waypoint, (x, y))
                        pc.go_to(x - HOME[0], HOME[1] - y)  # our +y is right; Crazyflie's +y is left
                        previous_waypoint = (x, y)
                        # While waiting at this waypoint, compare with its point.
                        active_segment = (previous_waypoint, previous_waypoint)
                    if i < len(legs) - 1:
                        print(f"Hovering at {stop} for {HOVER_S:g} s")
                        time.sleep(HOVER_S)
                print("Home, landing")
            input("Telemetry is running. Move the drone manually, then press Enter...\n")
        finally:
            position_log.stop()

# Checks whether drone live position is within the bounds of the area
def boundary_checker(x, y):
    x_min, x_max, y_min, y_max = AREA

    return (
        x_min + CLEARANCE <= x <= x_max - CLEARANCE
        and y_min + CLEARANCE <= y <= y_max - CLEARANCE
    )

def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--target", type=float, nargs=2, action="append", metavar=("X", "Y")
    )
    parser.add_argument(
        "--obstacle",
        type=float,
        nargs=4,
        action="append",
        metavar=("X_MIN", "Y_MIN", "X_MAX", "Y_MAX"),
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the route, do not fly"
    )
    args = parser.parse_args()

    targets = [tuple(t) for t in args.target] if args.target else TARGETS
    obstacles = [tuple(o) for o in args.obstacle] if args.obstacle else OBSTACLES
    legs = plan(targets, obstacles)

    for stop, waypoints in legs:
        route = " -> ".join(f"({x:.2f}, {y:.2f})" for x, y in waypoints)
        print(f"To {stop}: {route}")
    if not args.dry_run:
        fly(legs, obstacles)


if __name__ == "__main__":
    main()
