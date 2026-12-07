"""Fly to each target, hover 4 seconds at each, then return home and land.

    uv run python -m algorithms.astrophage_collection_script            # fly
    uv run python -m algorithms.astrophage_collection_script --dry-run  # print the route only

Positions are measured in inches from the corner of the arena. The drone's
center starts at HOME, facing INTO the field: map +y is straight ahead and
map +x is to its LEFT. Needs the Flow deck.

Before takeoff the route is planned with A* on a 1-inch grid, keeping
CLEARANCE from every obstacle and from the edge of AREA. HOME is on the edge,
so the route leaves and returns straight through HOME_ENTRY. A target that is
itself too close to the edge (e.g. in a corner) is allowed: within EDGE_RADIUS
of it the route may come closer than CLEARANCE to the edge.

In flight the drone goes to each corner of the route with the high-level
commander. Its own controller holds position and HEIGHT using the Flow deck;
nothing on the laptop sends velocities. (An earlier version did, with
vertical velocity 0, which does not hold height: the drone sank, hit the
height checks and landed. It is kept in old/.)

Override targets or obstacles from the terminal:
    ... --target 1.0 0.5 --target 0.0 1.0 --obstacle 0.4 0.2 0.6 0.8
"""

import argparse
import heapq
import math
import time

try:
    from algorithms.console import say
except ImportError:  # run as a script from inside algorithms/
    from console import say
try:
    from algorithms.battery import check_battery
except ImportError:  # run as a script from inside algorithms/
    from battery import check_battery

INCH = 0.0254  # [m]
# Measured in inches; +y straight ahead from HOME, +x to the left.
ARENA_IN = (55, 48)  # x, y
TARGETS_IN = [(0, 48), (36, 46), (48, 15)]  # astrophage, visited in this order
# (x, y, width): center and footprint of each obstacle, treated as a square
# obstacle 2 sits against the x = 0 wall, so its center is at x = 3
OBSTACLES_IN = [(8, 15, 4), (3, 36, 6), (20, 36, 4), (48, 36, 4), (32, 15, 4)]

TARGETS = [(round(x * INCH, 4), round(y * INCH, 4)) for x, y in TARGETS_IN]
# Each obstacle is (x_min, y_min, x_max, y_max) in meters.
OBSTACLES = [
    ((x - w / 2) * INCH, (y - w / 2) * INCH, (x + w / 2) * INCH, (y + w / 2) * INCH)
    for x, y, w in OBSTACLES_IN
]
AREA = (
    0.0,
    round(ARENA_IN[0] * INCH, 4),
    0.0,
    round(ARENA_IN[1] * INCH, 4),
)  # (x_min, x_max, y_min, y_max)
HOME = (2 * INCH, 2 * INCH)  # where the drone's center starts
HOME_ENTRY = (6 * INCH, 6 * INCH)
CELL = 0.0254
CLEARANCE = 0.15
EDGE_RADIUS = 0.35  # [m] around a target on the edge, the edge margin is dropped
HEIGHT = 0.25  # [m] about 10 in; keep under 1 ft
SPEED = 0.3  # [m/s] between waypoints
TAKEOFF_LANDING_SPEED = 0.1  # [m/s]
HOVER_S = 4.0
URI = "radio://0/80/2M/E7E7E7E7E7"


# ----------------------------------------------------------------------------
# Grid and checks
# ----------------------------------------------------------------------------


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
    if not all(_finite_number(bound) for bound in AREA):
        raise ValueError("AREA must contain four finite numbers")
    x_min, x_max, y_min, y_max = AREA
    if x_min >= x_max or y_min >= y_max:
        raise ValueError("AREA bounds must increase")


def _validate_obstacles(obstacles):
    for index, obstacle in enumerate(obstacles):
        if not isinstance(obstacle, (tuple, list)) or len(obstacle) != 4:
            raise ValueError(f"obstacle {index} must contain four bounds")
        if not all(_finite_number(value) for value in obstacle):
            raise ValueError(f"obstacle {index} bounds must be finite numbers")
        x_min, y_min, x_max, y_max = obstacle
        if x_min >= x_max or y_min >= y_max:
            raise ValueError(f"obstacle {index} bounds must increase")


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
    cell = to_cell(x, y)
    x_min, x_max, y_min, y_max = AREA
    if not (x_min <= x <= x_max and y_min <= y <= y_max):
        raise ValueError(f"{label} {point} is outside AREA {AREA}")
    return cell


def obstacle_checker(x, y, obstacles):
    """True if (x, y) is at least CLEARANCE from every obstacle."""
    for x_min, y_min, x_max, y_max in obstacles:
        dx = max(x_min - x, 0, x - x_max)
        dy = max(y_min - y, 0, y - y_max)
        if math.hypot(dx, dy) < CLEARANCE:
            return False
    return True


def boundary_checker(x, y):
    """True if (x, y) is at least CLEARANCE inside AREA."""
    x_min, x_max, y_min, y_max = AREA
    return (
        x_min + CLEARANCE <= x <= x_max - CLEARANCE and y_min + CLEARANCE <= y <= y_max - CLEARANCE
    )


def is_blocked(cell, obstacles):
    return not obstacle_checker(*to_meters(cell), obstacles)


def segment_has_clearance(start, end, obstacles, check_boundary=True):
    """Check the whole straight line, not only its ends.

    Each obstacle is grown by CLEARANCE (square corners, so slightly cautious)
    and the line is tested against that box.
    """
    if check_boundary and not (boundary_checker(*start) and boundary_checker(*end)):
        return False
    for left, bottom, right, top in obstacles:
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


# ----------------------------------------------------------------------------
# Route planning
# ----------------------------------------------------------------------------


def wall_ok(point, edge_targets=()):
    """True if point keeps CLEARANCE from the edge or is near a target on the edge."""
    return boundary_checker(*point) or any(math.dist(point, t) <= EDGE_RADIUS for t in edge_targets)


def astar(start, goal, obstacles, enforce_boundary_clearance=False, edge_targets=()):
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
    if enforce_boundary_clearance and not (
        wall_ok(to_meters(start), edge_targets) and wall_ok(to_meters(goal), edge_targets)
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
            if enforce_boundary_clearance and not wall_ok(to_meters(nxt), edge_targets):
                continue
            if is_blocked(nxt, obstacles):
                continue
            if not segment_has_clearance(
                to_meters(cell),
                to_meters(nxt),
                obstacles,
                check_boundary=False,  # both cells were checked above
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
    """Keep only the cells where the path turns, plus the last one (in meters)."""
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
    """Return a list of legs; each leg is (stop, waypoints to reach it).

    With home_entry, the route goes HOME -> home_entry in a straight line,
    plans from there keeping clear of the area edge, and comes back the same
    way. Without it, it plans straight from HOME.
    """
    _validate_grid()
    _validate_obstacles(obstacles)
    home_cell = _validate_point_in_area(HOME, "HOME")

    if home_entry is None:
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

    if not targets:
        return [(HOME, [])]
    entry_cell = _validate_point_in_area(home_entry, "HOME_ENTRY")
    if any(not math.isclose(a, b, abs_tol=1e-9) for a, b in zip(to_meters(entry_cell), home_entry)):
        raise ValueError("HOME_ENTRY must align to the configured grid")
    if not boundary_checker(*home_entry):
        raise ValueError("HOME_ENTRY must be inside the boundary clearance")
    if not segment_has_clearance(HOME, home_entry, obstacles, check_boundary=False):
        raise SystemExit("HOME entry corridor lacks mapped clearance.")

    legs = []
    here = entry_cell
    last_edge = ()  # the last stop, if it is closer than CLEARANCE to the edge
    for index, stop in enumerate(targets):
        goal = _validate_point_in_area(stop, "Target")
        if is_blocked(goal, obstacles):
            raise SystemExit(f"Target {stop} is inside or too close to an obstacle.")
        # Keep off the edge, except close to a target that is on it.
        this_edge = () if boundary_checker(*to_meters(goal)) else (to_meters(goal),)
        path = astar(
            here,
            goal,
            obstacles,
            enforce_boundary_clearance=True,
            edge_targets=last_edge + this_edge,
        )
        last_edge = this_edge
        if path is None:
            raise SystemExit(f"No path to {stop}.")
        waypoints = corners(path)
        if index == 0:
            waypoints.insert(0, tuple(home_entry))
        legs.append((stop, waypoints))
        here = goal

    path = astar(
        here, entry_cell, obstacles, enforce_boundary_clearance=True, edge_targets=last_edge
    )
    if path is None:
        raise SystemExit(f"No path back to HOME_ENTRY {home_entry}.")
    # corners() ends at the entry cell; use the exact HOME_ENTRY, then HOME.
    legs.append((HOME, corners(path)[:-1] + [tuple(home_entry), HOME]))
    return legs


# ----------------------------------------------------------------------------
# Flight
# ----------------------------------------------------------------------------


def fly(legs):
    import cflib.crtp
    from cflib.crazyflie import Crazyflie
    from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
    from cflib.positioning.position_hl_commander import PositionHlCommander
    from cflib.utils.reset_estimator import reset_estimator

    cflib.crtp.init_drivers()
    say(f"Connecting to {URI} ...")
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        say("Connected.")
        if not int(scf.cf.param.get_value("deck.bcFlow2")):
            raise SystemExit("Flow deck not detected. Reseat it and power-cycle the drone.")
        check_battery(scf)
        say("Finding position: keep the drone still on the floor...")
        reset_estimator(scf)  # makes the current spot (0, 0); waits until it settles
        scf.cf.platform.send_arming_request(True)
        time.sleep(1.0)
        # Takes off on entering the block and lands (gently) on leaving it,
        # including after Ctrl+C or an error.
        with PositionHlCommander(
            scf,
            default_height=HEIGHT,
            default_velocity=TAKEOFF_LANDING_SPEED,
            controller=PositionHlCommander.CONTROLLER_PID,
        ) as pc:
            for i, (stop, waypoints) in enumerate(legs):
                for x, y in waypoints:
                    # The drone faces map +y; its left is map +x. Its own
                    # position starts at (0, 0) on HOME.
                    pc.go_to(y - HOME[1], x - HOME[0], velocity=SPEED)
                if i < len(legs) - 1:
                    say(f"Hovering at {stop} for {HOVER_S:g} s")
                    time.sleep(HOVER_S)
            say("Home, landing")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--target", type=float, nargs=2, action="append", metavar=("X", "Y"))
    parser.add_argument(
        "--obstacle",
        type=float,
        nargs=4,
        action="append",
        metavar=("X_MIN", "Y_MIN", "X_MAX", "Y_MAX"),
    )
    parser.add_argument("--dry-run", action="store_true", help="print the route, do not fly")
    args = parser.parse_args()

    targets = [tuple(t) for t in args.target] if args.target else TARGETS
    obstacles = [tuple(o) for o in args.obstacle] if args.obstacle else OBSTACLES
    legs = plan(targets, obstacles, HOME_ENTRY)

    for stop, waypoints in legs:
        route = " -> ".join(f"({x:.2f}, {y:.2f})" for x, y in waypoints)
        say(f"To {stop}: {route}")
    if not args.dry_run:
        fly(legs)


if __name__ == "__main__":
    main()
