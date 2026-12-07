#!/usr/bin/env python3
"""
maze_loop.py -- fly one lap of a loop maze and land where it took off.

    uv run python algorithms/maze_loop.py

No options: the settings that work in the real maze are the constants below.
Take off on a straight, square to the corridor, about 0.3 m from the wall on
the drone's right. The simulator and its scenarios are in maze_sim.py.

HOW IT WORKS (purely reactive wall following)
---------------------------------------------
Each tick maps the Multi-ranger readings straight to a velocity. No map. The
heading never changes; a "turn" just swaps which body axis is the travel
direction and which beam watches the wall.

    FOLLOW         keep the wall at STANDOFF, slow down as the front closes in
    inner corner   front blocked      -> turn away from the wall
    outer corner   side wall vanishes -> fly on a little, turn toward it

Obstacles:
  * low ones are flown over: the Flow deck holds height above what is below.
  * with a gap beside them they are more wall, and get followed round.
  * blocking the corridor (ahead and the turn-away side both blocked): it
    climbs, at most to 0.12 m under the wall tops. If ahead clears it flies
    over, holds height for 0.5 m and comes down; if not, it comes down and
    turns back (the lap then finishes the other way round).

Knowing it is back: the tracked path must enclose some area (going back and
forth encloses none), then it must be near takeoff, on the takeoff corridor,
flying along it either way. It stops where the front or back beam reads what
it read at takeoff, or else where odometry says it passes the takeoff point.

It stops early when:
  controller   it passed the start without recognising it  -> lands
               no wall found within 2.5 m at takeoff         -> lands
  flight       something under 0.30 m overhead               -> lands
               time limit, Ctrl+C or an error                -> lands
  motors cut   ceiling under 0.15 m, climbed far too high,
               flipped, or sitting on something (crashed)
"""

from __future__ import annotations

import math
import sys
from collections import deque
from dataclasses import dataclass

import numpy as np

try:
    from algorithms.reactive_nav import BEAM_DIRS_BODY, BEAM_FOV_DEG, BEAM_MAX_RANGE, rot, wrap_pi
except ImportError:  # run as a script from inside algorithms/
    from reactive_nav import BEAM_DIRS_BODY, BEAM_FOV_DEG, BEAM_MAX_RANGE, rot, wrap_pi

# -- flight settings ----------------------------------------------------------
URI = "radio://0/80/2M/E7E7E7E7E7"
SIDE = "right"  # wall kept beside the drone
HEIGHT = 0.32  # [m] flight height
WALL_HEIGHT = 0.48  # [m] maze walls; climbs stay 0.12 m below their tops
TIME_LIMIT = 150.0  # [s]
RATE_HZ = 15.0

# Body axes in counter-clockwise order. Index +1 is a 90-degree left turn.
AXES = ("front", "left", "back", "right")


# ----------------------------------------------------------------------------
# THE CONTROLLER
# ----------------------------------------------------------------------------


@dataclass
class MazeGains:
    standoff: float = 0.28  # [m] distance held from the followed wall
    v_cruise: float = 0.15  # [m/s] along-wall speed
    v_lateral: float = 0.15  # [m/s] cap on the standoff correction
    k_lateral: float = 1.2  # [1/s] standoff correction gain
    turn_margin: float = 0.05  # [m] inner corner when front < standoff + this
    slow_band: float = 0.60  # [m] slow down over this much front range
    min_speed_frac: float = 0.25  # floor on that slowdown
    lost_margin: float = 0.35  # [m] wall lost when side > standoff + this
    lost_ticks: int = 3  # consecutive "lost" readings before believing it
    clear_dist: float = 0.30  # [m] flown past an outer corner before turning
    reacquire_dist: float = 0.80  # [m] give up on reacquiring and turn again
    settle_time: float = 0.50  # [s] hover after every turn to kill momentum
    panic: float = 0.18  # [m] any beam closer than this pushes away
    k_panic: float = 0.6  # [m/s] push at contact
    range_median: int = 3  # per-beam median filter (1 = off)
    min_lap_path: float = 2.0  # [m] never finish a lap shorter than this
    max_seek: float = 2.5  # [m] give up looking for the first wall
    landmark_max: float = 3.5  # [m] longest range trusted as a landmark
    close_hold: float = 0.30  # [m] a beam this close that then reads nothing is still close
    close_hold_time: float = 2.0  # [s] ...for at most this long
    landmark_veto: float = 0.5  # [m] odometry overrides the range landmark beyond this
    min_lap_area: float = 0.30  # [m^2] area the path must enclose to count as a lap
    near_tol: float = 0.80  # [m] odometry distance from takeoff to start looking
    lateral_tol: float = 0.40  # [m] max sideways offset from the takeoff line
    # Obstacles (needs a height estimate; step(z=None) disables climbing).
    climb_rate: float = 0.20  # [m/s] up
    descend_rate: float = 0.10  # [m/s] down
    max_climb: float = 0.15  # [m] most it climbs above its flight height
    max_altitude: float | None = WALL_HEIGHT - 0.12  # [m] cap; None = unknown walls
    climb_clear: float = 0.20  # [m] ahead counts as clear past turn distance + this
    climb_headroom: float = 0.35  # [m] stop climbing if this close overhead
    block_margin: float = 0.05  # [m] turn-away side "blocked" within turn distance + this
    pass_dist: float = 0.50  # [m] flown at the raised height before descending


class MazeLoopController:
    """step() takes body-frame Multi-ranger readings and the odometry position
    and returns a body-frame velocity (vertical speed in self.vz)."""

    SEEK_WALL = "seek_wall"
    FOLLOW = "follow"
    CLEAR = "clear_corner"
    AROUND = "around_corner"
    SETTLE = "settle"
    RETURN = "return"
    CLIMB = "climb_over"
    DESCEND = "descend"
    DONE = "done"
    ABORT = "abort"

    def __init__(self, side: str = SIDE, gains: MazeGains | None = None):
        if side not in ("left", "right"):
            raise ValueError("side must be left or right")
        self.g = gains or MazeGains()
        self.side = 1 if side == "left" else -1  # wall axis = travel + side
        self.travel = 0  # index into AXES; starts "front"
        self.state: str | None = None
        self.net_turns = 0  # +1 per turn away from the wall, -1 toward
        self.turns: list = []  # (state it came from, +1/-1)
        self.path_length = 0.0
        self.reason = ""
        self.start: np.ndarray | None = None
        self.landmark: tuple | None = None
        self._start_travel = self.travel
        self._start_side: tuple | None = None
        self._lost = 0
        self._seg_start: np.ndarray | None = None
        self._settle_left = 0.0
        self._after_settle = self.FOLLOW
        self._last_pos: np.ndarray | None = None
        self._hist = {name: deque(maxlen=max(1, self.g.range_median)) for name in AXES}
        self._last_valid: dict = {}
        self._blind = {name: 0.0 for name in AXES}
        self.area = 0.0  # signed area enclosed by the path [m^2]
        self._closed_at: float | None = None  # path length when the loop closed
        self._at_start_leg = False  # has been near takeoff on a valid finishing leg
        self._line_ref: np.ndarray | None = None  # a point on the line it flew before turning
        self.vz = 0.0  # vertical velocity command [m/s], + = up
        self._z: float | None = None
        self._base_z: float | None = None
        self._up = BEAM_MAX_RANGE
        self._elevated = False
        self._over_path = 0.0
        self._no_climb_until = 0.0
        self._clear_count = 0

    # -- beams ----------------------------------------------------------------

    def _axis(self, offset: int) -> str:
        return AXES[(self.travel + offset) % 4]

    @property
    def front(self) -> str:
        return self._axis(0)

    @property
    def wall(self) -> str:
        return self._axis(self.side)

    @property
    def opposite(self) -> str:
        return self._axis(-self.side)

    @property
    def rear(self) -> str:
        return self._axis(2)

    @property
    def lost_threshold(self) -> float:
        return self.g.standoff + self.g.lost_margin

    @property
    def turn_threshold(self) -> float:
        return self.g.standoff + self.g.turn_margin

    def _clean(self, ranges: dict, dt: float) -> dict:
        """Median-filtered ranges for decisions; raw ones kept for the panic push.

        No reading (None, zero, NaN, out of range) means nothing seen, except
        straight after a close one: the VL53L1x gives nothing when a surface
        is a few cm away, and reading that as clear pressed the drone into a
        wall. So a reading under close_hold is held for up to close_hold_time.
        The median stops single bogus short readings causing extra turns.
        """
        out, self._raw = {}, {}
        for name in AXES:
            d = ranges.get(name)
            if d is None or not math.isfinite(d) or d <= 0.0 or d > BEAM_MAX_RANGE:
                last = self._last_valid.get(name)
                if (
                    last is not None
                    and last < self.g.close_hold
                    and self._blind[name] < self.g.close_hold_time
                ):
                    d = last
                    self._blind[name] += dt
                else:
                    d = BEAM_MAX_RANGE
            else:
                self._last_valid[name] = float(d)
                self._blind[name] = 0.0
            buf = self._hist[name]
            buf.append(float(d))
            out[name] = float(np.median(buf))
            self._raw[name] = float(d)
        return out

    # -- transitions ----------------------------------------------------------

    def _turn(self, away: bool, pos: np.ndarray):
        """Swap travel axis. away=True: inner corner. False: outer corner."""
        if not self.turns:
            self._line_ref = pos.copy()
        self.travel = (self.travel - self.side) % 4 if away else (self.travel + self.side) % 4
        self.net_turns += 1 if away else -1
        self.turns.append((self.state, 1 if away else -1))
        self._lost = 0
        self._seg_start = pos.copy()
        self._settle_left = self.g.settle_time
        self._after_settle = self.FOLLOW if away else self.AROUND
        self.state = self.SETTLE

    def _record_start(self, r: dict, pos: np.ndarray):
        self.start = pos.copy()
        self._line_ref = pos.copy()
        self._start_travel = self.travel
        # A 27-degree cone parallel to a wall grazes it a fixed distance ahead
        # (about 1.2 m at the standoff), so longer front/back readings do not
        # change along the straight: only a clearly shorter one is a landmark.
        # 0.6x allows for a few degrees of heading error.
        graze = min(self.g.standoff, r[self.opposite]) / math.tan(math.radians(BEAM_FOV_DEG / 2))
        usable = min(self.g.landmark_max, 0.6 * graze)
        if r[self.front] < usable:
            self.landmark = (self.front, r[self.front])
        elif r[self.rear] < usable:
            self.landmark = (self.rear, r[self.rear])
        else:
            self.landmark = ("odometry", 0.0)
        # Side distance at takeoff, to slide back to after the lap.
        self._start_side = (self.wall, r[self.wall]) if r[self.wall] < self.g.landmark_max else None
        self._seg_start = pos.copy()
        self.state = self.FOLLOW if r[self.wall] < self.lost_threshold else self.SEEK_WALL

    def _back_at_start(self, r: dict, pos: np.ndarray, yaw: float) -> bool:
        # Lap closed, flying along the takeoff direction (either way: after
        # turning back at a tight spot it comes round the other way), near
        # takeoff, and on the takeoff corridor rather than a parallel one.
        if (
            self._closed_at is None
            or self.travel not in (self._start_travel, (self._start_travel + 2) % 4)
            or self.path_length < self.g.min_lap_path
            or float(np.linalg.norm(pos - self.start)) > self.g.near_tol
        ):
            return False
        # Sideways from the takeoff line, or the line flown before the first
        # turn: after seeking a wall at takeoff these differ, and it may come
        # back along either.
        axis_world = rot(yaw) @ BEAM_DIRS_BODY[AXES[self._start_travel]]
        lateral = min(
            abs(float(axis_world[0] * (pos - ref)[1] - axis_world[1] * (pos - ref)[0]))
            for ref in (self.start, self._line_ref)
        )
        if lateral > self.g.lateral_tol:
            return False
        self._at_start_leg = True
        axis, value = self.landmark
        direction = rot(yaw) @ BEAM_DIRS_BODY[self.front]
        along = float((pos - self.start) @ direction)  # odometry, + = past start
        # Blocked ahead on the finishing leg: that is the end wall of the
        # start straight. The drone turns before it gets as close as it took
        # off (it took off near a wall), so neither test below can succeed.
        if r[self.front] < self.turn_threshold and along >= -self.g.landmark_veto:
            return True
        if axis == "odometry":
            return along >= 0.0
        # Range landmark (drift-free): closing on it the reading falls to the
        # takeoff value, moving away it rises to it. Odometry vetoes a match
        # far too early, and forces a stop if it never matches.
        met = r[axis] <= value if axis == self.front else r[axis] >= value
        return (met and along >= -self.g.landmark_veto) or along >= self.g.landmark_veto

    # -- velocity terms -------------------------------------------------------

    def _along_speed(self, front_d: float, scale: float = 1.0) -> float:
        frac = (front_d - self.turn_threshold) / max(self.g.slow_band, 1e-6)
        return self.g.v_cruise * scale * float(np.clip(frac, self.g.min_speed_frac, 1.0))

    def _lateral(self, r: dict) -> float:
        """Positive = toward the followed wall."""
        side_d, opp_d = r[self.wall], r[self.opposite]
        target = self.g.standoff
        # Corridor narrower than two standoffs: hold the centre line instead.
        if side_d + opp_d < 2.0 * self.g.standoff + 0.10:
            target = 0.5 * (side_d + opp_d)
        return float(
            np.clip(self.g.k_lateral * (side_d - target), -self.g.v_lateral, self.g.v_lateral)
        )

    def _panic_push(self, r: dict) -> np.ndarray:
        """Push away from anything too close (unfiltered, so not delayed)."""
        push = np.zeros(2)
        for name in AXES:
            d = min(r[name], self._raw.get(name, r[name]))
            if d < self.g.panic:
                depth = (self.g.panic - d) / self.g.panic
                push -= BEAM_DIRS_BODY[name] * self.g.k_panic * min(depth, 1.0)
        return push

    # -- obstacles ------------------------------------------------------------

    def _top_z(self) -> float:
        """Highest altitude a climb may reach."""
        top = self._base_z + self.g.max_climb
        if self.g.max_altitude is not None:
            top = min(top, self.g.max_altitude)
        return top

    def _front_blocked(self, r: dict, pos: np.ndarray):
        """Something ahead. Turn-away side open: a corner, or an obstacle to go
        round. Both blocked: the corridor is shut, so try climbing over."""
        if (
            self._z is not None
            and self.path_length >= self._no_climb_until
            and r[self.opposite] < self.turn_threshold + self.g.block_margin
            and self._top_z() - self._z > 0.03
        ):
            self.state = self.CLIMB
            self._clear_count = 0
            self._seg_start = pos.copy()
        else:
            self._turn(away=True, pos=pos)

    # -- main entry point -----------------------------------------------------

    def step(self, ranges: dict, pos, dt: float, yaw: float = 0.0, z: float | None = None):
        """Returns (v_body (2,), state); vertical command in self.vz.
        z is the height estimate [m]; without it the drone never climbs."""
        self.vz = 0.0
        if z is not None and math.isfinite(z):
            self._z = float(z)
            if self._base_z is None:
                self._base_z = self._z
        up = ranges.get("up")
        self._up = (
            float(up)
            if up is not None and math.isfinite(up) and 0 < up < BEAM_MAX_RANGE
            else BEAM_MAX_RANGE
        )
        r = self._clean(ranges, dt)
        pos = np.asarray(pos, dtype=float)
        if self.state is None:
            self._record_start(r, pos)
        if self._last_pos is not None:
            self.path_length += float(np.linalg.norm(pos - self._last_pos))
            a, b = self._last_pos - self.start, pos - self.start
            self.area += 0.5 * float(a[0] * b[1] - a[1] * b[0])
        self._last_pos = pos.copy()
        if self._closed_at is None and abs(self.area) >= self.g.min_lap_area:
            self._closed_at = self.path_length

        if self.state in (self.DONE, self.ABORT):
            return np.zeros(2), self.state

        if (
            self._at_start_leg
            and self.state != self.RETURN
            and float(np.linalg.norm(pos - self.start)) > self.g.near_tol + 0.3
        ):
            self.state, self.reason = self.ABORT, "passed the start without recognising it"
            return np.zeros(2), self.state
        if self.state in (self.FOLLOW, self.AROUND) and self._back_at_start(r, pos, yaw):
            self.state = self.RETURN
            self._seg_start = pos.copy()

        moved = float(np.linalg.norm(pos - self._seg_start))

        if self.state == self.RETURN:
            # At the start along the corridor: slide sideways to the takeoff's
            # wall distance, then stop.
            axis, value = self._start_side or (self.wall, r[self.wall])
            error = r[axis] - value
            if abs(error) < 0.05 or moved > self.g.max_seek:
                self.state, self.reason = self.DONE, "back at start"
                return np.zeros(2), self.state
            lateral = float(np.clip(self.g.k_lateral * error, -self.g.v_lateral, self.g.v_lateral))
            return lateral * BEAM_DIRS_BODY[axis] + self._panic_push(r), self.state

        f = BEAM_DIRS_BODY[self.front]
        v = np.zeros(2)

        if self.state == self.SETTLE:
            self._settle_left -= dt
            if self._settle_left <= 0:
                self.state = self._after_settle
                self._seg_start = pos.copy()

        elif self.state == self.SEEK_WALL:
            if r[self.wall] < self.lost_threshold:
                self.state = self.FOLLOW
            elif moved > self.g.max_seek:
                self.state, self.reason = self.ABORT, f"no wall on the {self.wall}"
            else:
                v = self.g.v_lateral * BEAM_DIRS_BODY[self.wall]

        elif self.state == self.FOLLOW:
            if r[self.front] < self.turn_threshold:
                self._front_blocked(r, pos)
            else:
                lost = r[self.wall] > self.lost_threshold
                # Raised over an obstacle the beam can pass over the maze
                # wall's top. That is not a corner: keep straight on.
                self._lost = self._lost + 1 if lost and not self._elevated else 0
                if self._lost >= self.g.lost_ticks:
                    self.state = self.CLEAR
                    self._seg_start = pos.copy()
                lateral = 0.0 if lost else self._lateral(r)
                v = self._along_speed(r[self.front]) * f + lateral * BEAM_DIRS_BODY[self.wall]

        elif self.state == self.CLEAR:
            # Past the end of the wall. Blocked ahead: the opening is the only
            # way on, so turn into it early.
            if moved >= self.g.clear_dist or r[self.front] < self.turn_threshold:
                self._turn(away=False, pos=pos)
            else:
                v = self._along_speed(r[self.front], scale=0.7) * f

        elif self.state == self.AROUND:
            if r[self.front] < self.turn_threshold:
                self._front_blocked(r, pos)
            elif r[self.wall] < min(self.lost_threshold, self.g.clear_dist + 0.25):
                # Re-attach only to the close face just rounded; a wall further
                # off would pull it diagonally into the corner it just rounded.
                self.state = self.FOLLOW
                self._lost = 0
            elif moved > self.g.reacquire_dist:
                # Thin wall or post: it ended again. Keep turning toward it.
                self._turn(away=False, pos=pos)
            else:
                # Straight on: the wall's end face is on the blind diagonal.
                v = self._along_speed(r[self.front], scale=0.7) * f

        elif self.state == self.CLIMB:
            # Hover and rise. Ahead clears = lower than the walls: go over.
            # With the wall height known the cap keeps it below the wall tops,
            # so the wall beside it need not be in view (it often is not right
            # after a corner).
            wall_seen = r[self.wall] < self.lost_threshold
            walls_ok = wall_seen or self.g.max_altitude is not None
            clear = r[self.front] > self.turn_threshold + self.g.climb_clear
            self._clear_count = self._clear_count + 1 if clear else 0
            if self._clear_count >= 2 and walls_ok:
                self.state = self.FOLLOW
                self._elevated = True
                self._over_path = self.path_length
            elif (
                self._z >= self._top_z() - 0.01 or self._up < self.g.climb_headroom or not walls_ok
            ):
                # Too tall or no headroom: come down and treat it as a dead end.
                self.state = self.DESCEND
            else:
                # Ease off near the cap so the height lag does not overshoot.
                self.vz = min(self.g.climb_rate, max(0.03, 2.0 * (self._top_z() - self._z)))
                if wall_seen:
                    v = self._lateral(r) * BEAM_DIRS_BODY[self.wall]

        elif self.state == self.DESCEND:
            if self._z <= self._base_z + 0.02:
                self._no_climb_until = self.path_length + 0.5
                self._turn(away=True, pos=pos)
            else:
                self.vz = -self.g.descend_rate

        # Raised to clear an obstacle: hold it for pass_dist, then come down.
        if self._elevated and self.state not in (self.CLIMB, self.DESCEND):
            if self._z is None or self._z <= self._base_z + 0.02:
                self._elevated = False
            elif self.path_length - self._over_path > self.g.pass_dist:
                self.vz = -self.g.descend_rate

        v = v + self._panic_push(r)
        n = float(np.linalg.norm(v))
        if n > self.g.v_cruise:
            v = v / n * self.g.v_cruise
        return v, self.state


# ----------------------------------------------------------------------------
# SAFETY
# ----------------------------------------------------------------------------


MIN_HEADROOM = 0.40  # [m] free space needed above flight height at takeoff
LAND_OVERHEAD = 0.30  # [m] land if something is this close overhead
CUT_OVERHEAD = 0.15  # [m] cut motors if something is this close overhead
CUT_CLIMB = 0.30  # [m] cut motors this far above target (+ wall height, see below)


class DropSoftener:
    """Stops the drone dropping hard when the floor falls away beneath it.

    The Flow deck holds height above whatever is below, so flying off an
    object it would drop the object's height at once. This raises the hover
    target by that jump and lowers it again at `rate`. Coming back over the
    object (flicker at its edge) takes the raise back out. It never lowers
    the target below what the Flow deck would hold anyway.
    """

    def __init__(
        self, rate: float = 0.08, threshold: float = 0.06, max_jump: float = 0.50, ticks: int = 2
    ):
        self.rate, self.threshold = rate, threshold
        self.max_jump, self.ticks = max_jump, ticks
        self.offset = 0.0  # [m] current raise of the hover target
        self._high = 0

    def update(self, zrange, target: float, dt: float) -> float:
        """zrange: raw down-range [m]; target: hover height without the raise.
        Returns the change to apply to the hover target this tick."""
        shift = 0.0
        if zrange is not None and 0.0 < zrange < 3.0:
            error = zrange - (target + self.offset)
            # Two readings in a row, so one bogus return cannot lift it.
            self._high = self._high + 1 if error > self.threshold else 0
            if self._high >= self.ticks:
                shift = min(error, self.max_jump - self.offset)
            elif error < -self.threshold and self.offset > 0.0:
                shift = -min(self.offset, -error)
        self.offset += shift
        bleed = min(self.offset, self.rate * dt)
        self.offset -= bleed
        return shift - bleed


class CeilingWatch:
    """Cut the motors on a close ceiling or a runaway climb (3 readings in a row).

    Height is the raw down-range. Past an object it suddenly reads the floor
    again, so the margin includes the tallest thing flown over (wall height).
    """

    def __init__(self, height: float, ticks: int = 3, margin: float = CUT_CLIMB + WALL_HEIGHT):
        self.height = height
        self.ticks = ticks
        self.margin = margin
        self._close = 0
        self._high = 0

    def check(self, up, z) -> str | None:
        close = up is not None and 0.0 < up < CUT_OVERHEAD
        high = z is not None and self.height + self.margin < z < 3.0  # >3 m = invalid
        self._close = self._close + 1 if close else 0
        self._high = self._high + 1 if high else 0
        if self._close >= self.ticks:
            return f"ceiling {up:.2f} m above"
        if self._high >= self.ticks:
            return f"climbed to {z:.2f} m (target {self.height:.2f} m)"
        return None


class CrashWatch:
    """Cut the motors once crashed: flipped, or sitting on something."""

    def __init__(
        self,
        max_tilt: float = 60.0,
        ground: float = 0.08,
        tilt_ticks: int = 3,
        ground_ticks: int = 10,
    ):
        self.max_tilt, self.ground = max_tilt, ground
        self.tilt_ticks, self.ground_ticks = tilt_ticks, ground_ticks
        self._tilt = 0
        self._low = 0

    def check(self, roll, pitch, zrange) -> str | None:
        tilted = (
            roll is not None and pitch is not None and max(abs(roll), abs(pitch)) > self.max_tilt
        )
        low = zrange is not None and zrange < self.ground
        self._tilt = self._tilt + 1 if tilted else 0
        self._low = self._low + 1 if low else 0
        if self._tilt >= self.tilt_ticks:
            return f"tilted {max(abs(roll), abs(pitch)):.0f} deg (crashed)"
        if self._low >= self.ground_ticks:
            return f"down-range {zrange:.2f} m (on the ground or an object)"
        return None


# ----------------------------------------------------------------------------
# FLIGHT
# ----------------------------------------------------------------------------


def fly(t_limit: float = TIME_LIMIT) -> int:
    """Fly one lap on a Crazyflie with Flow deck v2 and Multi-ranger."""
    try:
        import cflib.crtp
        from cflib.crazyflie import Crazyflie
        from cflib.crazyflie.log import LogConfig
        from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
        from cflib.positioning.motion_commander import MotionCommander
        from cflib.utils.multiranger import Multiranger
    except ImportError:
        print("cflib is not installed.  pip install cflib", file=sys.stderr)
        return 1
    import time

    gains = MazeGains()
    ctrl = MazeLoopController(SIDE, gains)
    dt = 1.0 / RATE_HZ
    print("=" * 60)
    print(" MODE: FLIGHT -- this will take off")
    print(f"   uri {URI}   height {HEIGHT:.2f} m   wall on the {SIDE}")
    print(f"   standoff {gains.standoff:.2f} m   speed {gains.v_cruise:.2f} m/s")
    print("   Take off on a straight, square to the corridor, ~standoff from the wall.")
    print("=" * 60)

    cflib.crtp.init_drivers()
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        for param, label in [
            ("deck.bcFlow2", "Flow deck v2"),
            ("deck.bcMultiranger", "Multi-ranger"),
        ]:
            try:
                if not int(scf.cf.param.get_value(param, timeout=2.0)):
                    print(f"{label} not detected. Aborting.", file=sys.stderr)
                    return 1
                print(f"  {label}: detected")
            except Exception:
                print(f"  ! could not verify {label}")

        est = {
            "x": 0.0,
            "y": 0.0,
            "yaw": 0.0,
            "z": None,
            "zest": None,
            "vbat": None,
            "roll": None,
            "pitch": None,
        }
        lg = LogConfig(name="pose", period_in_ms=50)  # at the 26-byte block limit
        for name, kind in [
            ("kalman.stateX", "float"),
            ("kalman.stateY", "float"),
            ("stabilizer.yaw", "float"),
            ("range.zrange", "uint16_t"),
            ("pm.vbat", "float"),
            ("kalman.stateZ", "float"),
        ]:
            lg.add_variable(name, kind)

        def _on_data(_ts, data, _cfg):
            est["x"] = data["kalman.stateX"]
            est["y"] = data["kalman.stateY"]
            est["yaw"] = math.radians(data["stabilizer.yaw"])
            est["z"] = data["range.zrange"] / 1000.0  # raw down-range [m]
            est["vbat"] = data["pm.vbat"]
            est["zest"] = data["kalman.stateZ"]

        scf.cf.log.add_config(lg)
        lg.data_received_cb.add_callback(_on_data)
        lg.start()
        att = LogConfig(name="attitude", period_in_ms=50)
        att.add_variable("stabilizer.roll", "float")
        att.add_variable("stabilizer.pitch", "float")

        def _on_att(_ts, data, _cfg):
            est["roll"] = data["stabilizer.roll"]
            est["pitch"] = data["stabilizer.pitch"]

        try:
            scf.cf.log.add_config(att)
            att.data_received_cb.add_callback(_on_att)
            att.start()
        except Exception as exc:
            print(f"  ! no attitude log ({exc}); crash check uses height only")
        time.sleep(0.5)
        if est["vbat"] is not None:
            print(f"  battery {est['vbat']:.2f} V")
            if est["vbat"] < 3.7:
                print(
                    "  ! battery low -- it may sag in flight and lose height and position "
                    "tracking. Consider charging or swapping it."
                )
        try:
            arming = getattr(scf.cf, "supervisor", None) or scf.cf.platform
            arming.send_arming_request(True)
            time.sleep(1.0)
        except AttributeError:
            pass

        # Preflight: the takeoff overshoots a little before any check runs.
        need = HEIGHT + MIN_HEADROOM
        with Multiranger(scf) as pre:
            time.sleep(0.6)
            overhead = pre.up
        if overhead is not None and overhead < need:
            print(
                f"  ! only {overhead:.2f} m above the drone on the ground; need at least "
                f"{need:.2f} m. Clear what is overhead. Not taking off."
            )
            return 1
        print(
            f"  overhead clear: {'nothing in range' if overhead is None else f'{overhead:.2f} m'}"
        )

        def emergency_stop(why: str):
            stopper = getattr(scf.cf, "supervisor", None)
            if stopper is None or not hasattr(stopper, "send_emergency_stop"):
                stopper = scf.cf.loc
            for _ in range(3):
                stopper.send_emergency_stop()
                time.sleep(0.02)
            print(f"  !!! {why} -- MOTORS CUT. Power-cycle the drone before the next flight.")

        watch = CeilingWatch(HEIGHT)
        try:
            with Multiranger(scf) as mr, MotionCommander(scf, default_height=HEIGHT) as mc:
                # Settle at height for 2 s, watching the ceiling.
                settle_end = time.monotonic() + 2.0
                while time.monotonic() < settle_end:
                    why = watch.check(mr.up, est["z"])
                    if why:
                        emergency_stop(why)
                        return 1
                    time.sleep(0.05)
                # Still on the ground: the beams see the carpet and the
                # position runs away, so never start the maze from there.
                if est["z"] is None or est["z"] < 0.5 * HEIGHT:
                    z = "unknown" if est["z"] is None else f"{est['z']:.2f} m"
                    print(
                        f"  ! did not take off (height {z}). Check the battery, then "
                        "power-cycle the drone (it locks after a crash) and retry."
                    )
                    return 1
                print(f"  airborne at {est['z']:.2f} m")
                print(
                    f"  climbing over blocked corridors allowed up to "
                    f"{min(HEIGHT + gains.max_climb, WALL_HEIGHT - 0.12):.2f} m"
                )
                origin = np.array([est["x"], est["y"]])
                yaw0 = est["yaw"]
                t0 = time.monotonic()
                previous = t0 - dt
                last_state = None
                overhead_close = 0
                z_cmd = HEIGHT  # what MotionCommander is holding
                soft = DropSoftener()
                crash = CrashWatch()
                try:
                    while time.monotonic() - t0 < t_limit:
                        now = time.monotonic()
                        step_dt, previous = now - previous, now
                        why = watch.check(mr.up, est["z"]) or crash.check(
                            est["roll"], est["pitch"], est["z"]
                        )
                        if why:
                            emergency_stop(why)
                            return 1
                        # Three readings in a row, so one bogus return cannot land it.
                        overhead_close = (
                            overhead_close + 1 if mr.up is not None and mr.up < LAND_OVERHEAD else 0
                        )
                        if overhead_close >= 3:
                            print("Obstacle overhead -- landing.")
                            break
                        ranges = {
                            "front": mr.front,
                            "back": mr.back,
                            "left": mr.left,
                            "right": mr.right,
                            "up": mr.up,
                        }
                        pos = np.array([est["x"], est["y"]]) - origin
                        yaw = est["yaw"]
                        # The controller sees height as if no softening raise.
                        zest = None if est["zest"] is None else est["zest"] - soft.offset
                        v_body, state = ctrl.step(ranges, pos, step_dt, yaw, z=zest)
                        z_cmd = max(HEIGHT, z_cmd + ctrl.vz * step_dt)
                        # MotionCommander has no call to move its height target,
                        # so shift its setpoint thread's base directly.
                        shift = soft.update(est["z"], z_cmd, step_dt)
                        if shift and getattr(mc, "_thread", None) is not None:
                            mc._thread._z_base += shift
                        watch.height = z_cmd + soft.offset
                        if state != last_state:
                            print(
                                f"  t={now - t0:5.1f}s {state:13s} "
                                f"pos=({pos[0]:+.2f},{pos[1]:+.2f}) "
                                f"travel={ctrl.front} wall={ctrl.wall} turns={ctrl.net_turns:+d} "
                                f"up={-1.0 if mr.up is None else mr.up:.2f} "
                                f"z={-1.0 if est['zest'] is None else est['zest']:.2f}"
                            )
                            last_state = state
                        if state in (ctrl.DONE, ctrl.ABORT):
                            print(f"  {state}: {ctrl.reason} -- landing.")
                            break
                        # Hold the takeoff heading; walls stay square to the beams.
                        yaw_rate = float(np.clip(2.0 * wrap_pi(yaw0 - yaw), -1.0, 1.0))
                        mc.start_linear_motion(
                            float(v_body[0]),
                            float(v_body[1]),
                            float(ctrl.vz),
                            rate_yaw=math.degrees(yaw_rate),
                        )
                        time.sleep(max(0.0, dt - (time.monotonic() - now)))
                    else:
                        print("Time limit -- landing.")
                except KeyboardInterrupt:
                    print("Ctrl+C -- landing.")
                mc.stop()
        except Exception as exc:
            print(f"\nERROR in flight loop: {exc}", file=sys.stderr)
            print("If airborne, kill power at the battery.", file=sys.stderr)
            return 1
        finally:
            lg.stop()
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(fly())
