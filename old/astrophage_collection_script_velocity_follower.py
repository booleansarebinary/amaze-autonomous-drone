"""Fly to each target with A*, hover 4 seconds, move on, then return home.

All positions are in meters from HOME; the configured values were converted
from the supplied inch measurements. CLI coordinates are also in meters.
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

TARGETS = [(-1.143, 0.6096), (-1.143, 1.651), (0.0, 1.7526)]
# Each obstacle is (x_min, y_min, x_max, y_max).
OBSTACLES = [
    (-1.3462, 1.1684, -1.0922, 1.3208),
    (-0.6604, 1.6256, -0.4826, 1.8034),
]
AREA = (-1.397, 0.254, 0.0, 2.032)  # (x_min, x_max, y_min, y_max)
INITIAL_POSITION = (0.0, 0.0, 0.0)
HOME = INITIAL_POSITION[:2]
HOME_ENTRY = (0.0, 0.254)
CELL = 0.0254
CLEARANCE = 0.15
HEIGHT = 0.3
SPEED = 0.3
TAKEOFF_LANDING_SPEED = 0.1
HOVER_S = 4.0
URI = "radio://0/80/2M/E7E7E7E7E7"
POSITION_LOG_PERIOD_MS = (
    100  # Existing position-log request; actual timing is unverified.
)
MAX_VELOCITY_GAP_MS = 5 * POSITION_LOG_PERIOD_MS  # Provisional gap limit.
# Follower timing is in seconds; these values need measurement on the drone.
FOLLOW_PERIOD_S = POSITION_LOG_PERIOD_MS / 1000
MAX_POSE_AGE_S = MAX_VELOCITY_GAP_MS / 1000
SEGMENT_TIMEOUT_S = 15.0  # Provisional; no physical timing evidence yet.
# Arrival needs a small position error (meters), low speed (m/s), and time (s).
WAYPOINT_TOLERANCE_M = 0.05
HOME_CORRIDOR_TOLERANCE_M = 0.05
ALTITUDE_TOLERANCE_M = 0.05
TAKEOFF_ALTITUDE_TOLERANCE_M = 0.02
TAKEOFF_ALTITUDE_TIMEOUT_S = 5.0
ARRIVAL_SPEED_M_S = 0.05
SETTLING_TIME_S = 0.3
FOLLOW_GAIN = 1.0  # Per second: position error in meters becomes speed in m/s.


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _map_position_from_origin(raw_position, origin):
    raw_x, raw_y, raw_z = raw_position
    origin_x, origin_y, origin_z = origin
    return (
        INITIAL_POSITION[0] + raw_x - origin_x,
        INITIAL_POSITION[1] - (raw_y - origin_y),
        INITIAL_POSITION[2] + raw_z - origin_z,
    )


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


def _validate_point_in_area(point, label):
    x, y = point
    to_cell(x, y)
    x_min, x_max, y_min, y_max = AREA
    if not (x_min <= x <= x_max and y_min <= y <= y_max):
        raise ValueError(f"{label} {point} is outside AREA {AREA}")
    return to_cell(x, y)


def _validate_obstacles(obstacles):
    for index, obstacle in enumerate(obstacles):
        if not isinstance(obstacle, (tuple, list)) or len(obstacle) != 4:
            raise ValueError(f"obstacle {index} must contain four bounds")
        if not all(_finite_number(value) for value in obstacle):
            raise ValueError(f"obstacle {index} bounds must be finite numbers")
        x_min, y_min, x_max, y_max = obstacle
        if x_min >= x_max or y_min >= y_max:
            raise ValueError(f"obstacle {index} bounds must increase")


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


def astar(start, goal, obstacles, enforce_boundary_clearance=False):
    """Shortest up/down/left/right path between cells, or None."""
    width = math.floor((AREA[1] - AREA[0]) / CELL + 1e-12)
    height = math.floor((AREA[3] - AREA[2]) / CELL + 1e-12)
    if not (
        0 <= start[0] <= width
        and 0 <= start[1] <= height
        and 0 <= goal[0] <= width
        and 0 <= goal[1] <= height
    ):
        return None
    if enforce_boundary_clearance and (
        not boundary_checker(*to_meters(start))
        or not boundary_checker(*to_meters(goal))
    ):
        return None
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
            if enforce_boundary_clearance and not boundary_checker(*to_meters(nxt)):
                continue
            if is_blocked(nxt, obstacles):
                continue
            if not segment_has_clearance(
                to_meters(cell),
                to_meters(nxt),
                obstacles,
                check_boundary=enforce_boundary_clearance,
            ):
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


def plan(targets, obstacles, home_entry=None):
    """Return a list of legs; each leg is the waypoints to one stop."""
    _validate_grid()
    _validate_obstacles(obstacles)
    home_cell = _validate_point_in_area(HOME, "HOME")
    if home_entry is not None:
        if not targets:
            return [(HOME, [])]
        entry_cell = _validate_point_in_area(home_entry, "HOME_ENTRY")
        snapped_entry = to_meters(entry_cell)
        if any(
            not math.isclose(actual, requested, abs_tol=1e-9)
            for actual, requested in zip(snapped_entry, home_entry)
        ):
            raise ValueError("HOME_ENTRY must align to the configured grid")
        if not boundary_checker(*home_entry):
            raise ValueError("HOME_ENTRY must be inside the boundary clearance")
        if not segment_has_clearance(
            HOME, home_entry, obstacles, home_entry, allow_home_edge=True
        ):
            raise SystemExit("HOME entry corridor lacks mapped clearance.")

        legs = []
        here = entry_cell
        for index, stop in enumerate(targets):
            goal = _validate_point_in_area(stop, "Target")
            if is_blocked(goal, obstacles):
                raise SystemExit(
                    f"Target {stop} is inside or too close to an obstacle."
                )
            path = astar(here, goal, obstacles, enforce_boundary_clearance=True)
            if path is None:
                raise SystemExit(f"No path to {stop}.")
            waypoints = corners(path)
            if index == 0:
                waypoints.insert(0, tuple(home_entry))
            legs.append((stop, waypoints))
            here = goal

        entry_path = astar(here, entry_cell, obstacles, enforce_boundary_clearance=True)
        if entry_path is None:
            raise SystemExit(f"No path back to HOME_ENTRY {home_entry}.")
        return_waypoints = corners(entry_path)
        if not return_waypoints:
            return_waypoints.append(tuple(home_entry))
        elif all(
            math.isclose(actual, requested, abs_tol=1e-9)
            for actual, requested in zip(return_waypoints[-1], home_entry)
        ):
            return_waypoints[-1] = tuple(home_entry)
        else:
            return_waypoints.append(tuple(home_entry))
        return_waypoints.append(HOME)
        legs.append((HOME, return_waypoints))
        return legs

    legs = []
    here = home_cell
    for stop in list(targets) + [HOME]:
        goal = _validate_point_in_area(stop, "Target")
        if is_blocked(goal, obstacles):
            raise SystemExit(f"Target {stop} is inside or too close to an obstacle.")
        path = astar(here, goal, obstacles)
        if path is None:
            raise SystemExit(f"No path to {stop}.")
        legs.append((stop, corners(path)))
        here = goal
    return legs


def waypoint_velocity(
    position, active_segment, obstacles, gain, max_speed, home_entry=None
):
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
    allow_home_edge = is_home_corridor_segment(active_segment, home_entry)
    for point in ((x, y), (start_x, start_y), (end_x, end_y)):
        if not _point_has_boundary_clearance(point, home_entry, allow_home_edge):
            raise ValueError("Position or segment endpoint violates boundary clearance")
        if not obstacle_checker(point[0], point[1], obstacles):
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


def send_map_velocity(crazyflie, velocity, vertical_velocity):
    """Send one map-frame velocity request through the low-level commander.

    This is one setpoint, not a hold, takeoff, landing, or complete follower.
    Only a single validated command loop may call it during flight.
    """
    # Read the two horizontal components in the script's map axes, plus an
    # explicit vertical request. Missing or invalid values must not reach the
    # radio command boundary.
    try:
        map_vx, map_vy = velocity
    except (TypeError, ValueError) as exc:
        raise ValueError("Velocity must be an x/y pair") from exc
    if not all(_finite_number(value) for value in (map_vx, map_vy, vertical_velocity)):
        raise ValueError("Velocity components must be finite numbers")
    if not _finite_number(SPEED) or SPEED <= 0:
        raise ValueError("SPEED must be a positive finite number")
    if math.hypot(map_vx, map_vy) > SPEED or abs(vertical_velocity) > SPEED:
        raise ValueError("Velocity exceeds configured SPEED")

    # Existing fly() coordinates use map +y to the right and estimator +y to
    # the left. Flip y exactly once when sending a world-frame setpoint.
    # This assumes the map axes are aligned with estimator world axes; that
    # assumption still needs a physical frame check before live use.
    crazyflie.commander.send_velocity_world_setpoint(
        map_vx, -map_vy, vertical_velocity, 0.0
    )


def is_home_corridor_segment(segment, home_entry):
    if home_entry is None:
        return False
    start, end = segment
    return (start == HOME and end == tuple(home_entry)) or (
        end == HOME and start == tuple(home_entry)
    )


def _within_home_corridor(point, home_entry):
    x, y = point
    home_x, home_y = HOME
    entry_x, entry_y = home_entry
    tolerance = HOME_CORRIDOR_TOLERANCE_M
    if home_x == entry_x:
        return (
            abs(x - home_x) <= tolerance
            and min(home_y, entry_y) - tolerance
            <= y
            <= max(home_y, entry_y) + tolerance
        )
    return (
        abs(y - home_y) <= tolerance
        and min(home_x, entry_x) - tolerance <= x <= max(home_x, entry_x) + tolerance
    )


def _point_has_boundary_clearance(point, home_entry=None, allow_home_edge=False):
    x, y = point
    if boundary_checker(x, y):
        return True
    return (
        allow_home_edge
        and home_entry is not None
        and _within_home_corridor(point, home_entry)
        and boundary_checker(
            x, y, allow_edge=True, edge_tolerance=HOME_CORRIDOR_TOLERANCE_M
        )
    )


def segment_has_clearance(
    start, end, obstacles, home_entry=None, allow_home_edge=False, check_boundary=True
):
    """Check the whole finite movement line, not only its endpoints."""
    if not all(_finite_number(value) for point in (start, end) for value in point):
        return False
    if check_boundary:
        if allow_home_edge and (
            home_entry is None
            or not is_home_corridor_segment((start, end), home_entry)
            and not all(
                _within_home_corridor(point, home_entry) for point in (start, end)
            )
        ):
            return False
        if not _point_has_boundary_clearance(
            start, home_entry, allow_home_edge
        ) or not _point_has_boundary_clearance(end, home_entry, allow_home_edge):
            return False
    # A line inside the rectangular flight bounds stays inside those bounds.
    # Expand each obstacle by CLEARANCE, then intersect the finite movement
    # line with that rectangle. Square corners are deliberately conservative.
    for left, bottom, right, top in obstacles:
        # entry/exit mark where the line enters and leaves the expanded box.
        # If their ranges overlap, some part of the movement touches the box.
        entry, exit = 0.0, 1.0
        for origin, delta, low, high in (
            (start[0], end[0] - start[0], left - CLEARANCE, right + CLEARANCE),
            (start[1], end[1] - start[1], bottom - CLEARANCE, top + CLEARANCE),
        ):
            if delta == 0:
                if not low <= origin <= high:
                    entry, exit = 1.0, 0.0
                    break
            else:
                first, last = (low - origin) / delta, (high - origin) / delta
                entry = max(entry, min(first, last))
                exit = min(exit, max(first, last))
        if entry <= exit:
            return False
    return True


def follow_segment(
    crazyflie,
    active_segment,
    obstacles,
    read_sample,
    clock=time.monotonic,
    pause=time.sleep,
    minimum_duration=0.0,
    home_entry=None,
):
    """Send updated travel/hold requests from fresh measured poses.

    read_sample returns device time, host receipt time, and map x/y/z in
    meters. minimum_duration keeps feedback active during a target pause.
    Returning means measured settling was observed, not physical proof of
    arrival. The caller handles a raised travel fault and landing handoff.
    """
    if not _finite_number(minimum_duration) or minimum_duration < 0:
        raise ValueError("minimum_duration must be nonnegative seconds")
    start, target = active_segment
    allow_home_edge = is_home_corridor_segment(active_segment, home_entry)
    if not segment_has_clearance(start, target, obstacles, home_entry, allow_home_edge):
        raise RuntimeError("Active route segment lacks mapped clearance")
    started = clock()
    previous = None
    settling_since = None
    while clock() - started <= SEGMENT_TIMEOUT_S:
        sample = read_sample()  # (device milliseconds, host receipt time, x/y/z)
        if sample is None:
            if clock() - started > MAX_POSE_AGE_S:
                raise RuntimeError("No fresh measured position")
            pause(FOLLOW_PERIOD_S)
            continue
        timestamp, received_at, position = sample
        if (
            not _finite_number(received_at)
            or received_at > clock()
            or clock() - received_at > MAX_POSE_AGE_S
        ):
            raise RuntimeError("Measured position is stale or invalid")
        if previous is not None and timestamp == previous[0]:
            pause(FOLLOW_PERIOD_S)  # Reusing a packet cannot establish arrival.
            continue
        try:
            x, y, z = position
            if not all(_finite_number(value) for value in position):
                raise ValueError("Invalid measured position")
            velocity = measured_velocity(
                previous, (timestamp, position), MAX_VELOCITY_GAP_MS
            )
            if previous is not None and velocity is None:
                raise ValueError("Position packets are out of order or too far apart")
            route = waypoint_velocity(
                (x, y), active_segment, obstacles, FOLLOW_GAIN, SPEED, home_entry
            )
            error = segment_position_error((x, y), active_segment)
            request = corrected_velocity(route, error, FOLLOW_GAIN, SPEED)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"Cannot continue travel: {exc}") from exc
        if abs(z - HEIGHT) > ALTITUDE_TOLERANCE_M:
            raise RuntimeError(
                f"Measured altitude {z:.3f} m is outside travel tolerance "
                f"for {HEIGHT:.3f} m"
            )
        if velocity is None:
            # Two coherent samples are needed before making a travel request.
            previous = (timestamp, position)
            pause(FOLLOW_PERIOD_S)
            continue
        # Check the next short requested movement before sending it. This
        # horizon does not yet include a measured braking-distance allowance.
        proposed = (x + request[0] * FOLLOW_PERIOD_S, y + request[1] * FOLLOW_PERIOD_S)
        if not segment_has_clearance(
            (x, y), proposed, obstacles, home_entry, allow_home_edge
        ):
            raise RuntimeError("Proposed movement lacks mapped clearance")
        distance = math.hypot(target[0] - x, target[1] - y)
        speed = math.hypot(velocity[0], velocity[1])
        # Each fresh packet must show the drone near the target and slow;
        # leaving either limit restarts the continuous settling interval.
        if distance <= WAYPOINT_TOLERANCE_M and speed <= ARRIVAL_SPEED_M_S:
            if settling_since is None:
                settling_since = clock()
            if (
                clock() - settling_since >= SETTLING_TIME_S
                and clock() - started >= minimum_duration
            ):
                send_map_velocity(crazyflie, (0.0, 0.0), 0.0)
                return
        else:
            settling_since = None
        send_map_velocity(crazyflie, request, 0.0)
        previous = (timestamp, position)
        pause(FOLLOW_PERIOD_S)
    raise RuntimeError("Measured waypoint arrival timed out")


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
        raise ValueError(
            "max_gap_ms must be a positive integer below half the timestamp range"
        )
    try:
        current_time, (x, y, z) = current_sample
        if previous_sample is not None:
            previous_time, (old_x, old_y, old_z) = previous_sample
    except (TypeError, ValueError) as exc:
        raise ValueError("Samples must contain time and x/y/z position") from exc
    samples = (
        (current_sample,)
        if previous_sample is None
        else (previous_sample, current_sample)
    )
    for timestamp, position in samples:
        if (
            isinstance(timestamp, bool)
            or not isinstance(timestamp, int)
            or not 0 <= timestamp < 1 << 24
        ):
            raise ValueError(
                "Device timestamp must be a 24-bit integer in milliseconds"
            )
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


def wait_for_takeoff_altitude(read_sample, clock=time.monotonic, pause=time.sleep):
    """Wait for fresh altitude samples to settle near HEIGHT before travel."""
    started = clock()
    settling_since = None
    last_timestamp = None
    last_altitude = None

    while clock() - started <= TAKEOFF_ALTITUDE_TIMEOUT_S:
        sample = read_sample()
        if sample is not None:
            try:
                timestamp, received_at, position = sample
                x, y, z = position
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "Takeoff samples must contain time and x/y/z position"
                ) from exc
            if (
                _finite_number(timestamp)
                and _finite_number(received_at)
                and received_at <= clock()
                and clock() - received_at <= MAX_POSE_AGE_S
                and timestamp != last_timestamp
                and all(_finite_number(value) for value in (x, y, z))
            ):
                last_timestamp = timestamp
                last_altitude = z
                if abs(z - HEIGHT) <= TAKEOFF_ALTITUDE_TOLERANCE_M:
                    if settling_since is None:
                        settling_since = clock()
                    elif clock() - settling_since >= SETTLING_TIME_S:
                        return
                else:
                    settling_since = None
        pause(FOLLOW_PERIOD_S)

    if last_altitude is None:
        raise RuntimeError("No fresh altitude measurements during takeoff")
    raise RuntimeError(
        f"Takeoff altitude did not settle: measured {last_altitude:.3f} m, "
        f"target {HEIGHT:.3f} m"
    )


def fly(legs, obstacles, home_entry=None):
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
        latest_position_sample = None
        position_origin = None
        # The route starts at the configured HOME. Until a waypoint is active,
        # compare measured positions with that one point (a zero-length leg).
        # HOME is still an assumption here, not a verified measured origin.
        active_segment = (HOME, HOME)

        # The logging library calls this when a position packet arrives.
        # It records accepted evidence; the main loop alone sends movement.
        def current_position_received(timestamp, data, log_config):
            nonlocal last_position_sample, latest_position_sample, position_origin
            # Extracts x, y, and z from the passed packet
            # Prints the x, y, and z
            raw_position = (
                data["stateEstimate.x"],
                data["stateEstimate.y"],
                data["stateEstimate.z"],
            )
            if position_origin is None:
                if not all(_finite_number(value) for value in raw_position):
                    print("Position origin unavailable: invalid initial measurement")
                    return
                position_origin = raw_position
                print(
                    "Initial position set to (0, 0, 0) m from estimator sample "
                    f"({position_origin[0]:.3f}, {position_origin[1]:.3f}, "
                    f"{position_origin[2]:.3f}) m"
                )
            x, y, z = _map_position_from_origin(raw_position, position_origin)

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
                    accepted_position = (
                        last_position_sample is None or velocity is not None
                    )
                    last_position_sample = current_sample
                if velocity is None:
                    print("Velocity unavailable: need two timely position samples")
                else:
                    vx, vy, vz = velocity
                    print(f"velocity: x={vx:.3f}, y={vy:.3f}, z={vz:.3f} m/s")

            # Report error for the active route piece. The command loop reads
            # the accepted sample below and decides whether to correct travel.
            if accepted_position:
                latest_position_sample = (timestamp, time.monotonic(), (x, y, z))
                try:
                    error_x, error_y = segment_position_error((x, y), active_segment)
                except ValueError as exc:
                    print(f"Route error unavailable: {exc}")
                else:
                    print(f"route error: x={error_x:.3f}, y={error_y:.3f} m")

            print(f"position: x={x:.3f}m, y={y:.3f} m, z={z:.3f} m")

            at_home_on_corridor = (
                home_entry is not None
                and (
                    active_segment == (HOME, HOME)
                    or is_home_corridor_segment(active_segment, home_entry)
                )
                and _within_home_corridor((x, y), home_entry)
                and boundary_checker(
                    x,
                    y,
                    allow_edge=True,
                    edge_tolerance=HOME_CORRIDOR_TOLERANCE_M,
                )
            )
            if not boundary_checker(x, y) and not at_home_on_corridor:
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
                default_velocity=TAKEOFF_LANDING_SPEED,
                controller=PositionHlCommander.CONTROLLER_PID,
            ):
                wait_for_takeoff_altitude(lambda: latest_position_sample)
                try:
                    previous_waypoint = HOME
                    for i, (stop, waypoints) in enumerate(legs):
                        for x, y in waypoints:
                            # The command loop owns movement and recomputes the
                            # request from each accepted measured position.
                            active_segment = (previous_waypoint, (x, y))
                            follow_segment(
                                scf.cf,
                                active_segment,
                                obstacles,
                                lambda: latest_position_sample,
                                home_entry=home_entry,
                            )
                            previous_waypoint = (x, y)
                            active_segment = (previous_waypoint, previous_waypoint)
                        if i < len(legs) - 1:
                            print(f"Hovering at {stop} for {HOVER_S:g} s")
                            # Keep correcting toward this target for the
                            # configured pause; a plain sleep would not hold.
                            active_segment = (previous_waypoint, previous_waypoint)
                            follow_segment(
                                scf.cf,
                                active_segment,
                                obstacles,
                                lambda: latest_position_sample,
                                minimum_duration=HOVER_S,
                            )
                    print("Home, landing")
                finally:
                    # Low-level velocity setpoints preempt high-level control.
                    # Release that priority before the context requests a
                    # controlled high-level landing. This is not motor-stop.
                    scf.cf.commander.send_notify_setpoint_stop()
            input(
                "Telemetry is running. Move the drone manually, then press Enter...\n"
            )
        finally:
            position_log.stop()


# Checks whether drone live position is within the bounds of the area
def boundary_checker(x, y, allow_edge=False, edge_tolerance=0.0):
    x_min, x_max, y_min, y_max = AREA
    margin = 0 if allow_edge else CLEARANCE

    return (
        x_min + margin - edge_tolerance <= x <= x_max - margin + edge_tolerance
        and y_min + margin - edge_tolerance <= y <= y_max - margin + edge_tolerance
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
    legs = plan(targets, obstacles, HOME_ENTRY)

    for stop, waypoints in legs:
        route = " -> ".join(f"({x:.2f}, {y:.2f})" for x, y in waypoints)
        print(f"To {stop}: {route}")
    if not args.dry_run:
        fly(legs, obstacles, HOME_ENTRY)


if __name__ == "__main__":
    main()
