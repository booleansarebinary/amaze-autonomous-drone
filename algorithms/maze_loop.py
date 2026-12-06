#!/usr/bin/env python3
"""
maze_loop.py -- fly one lap of a rectangular loop maze and stop where it started.

THE MAZE
--------
A rectangular-ish corridor that closes on itself: an outer border with a
border (island) in the middle, like a running track.

    +-----------------------------+
    |                             |
    |    +-------------------+    |
    |    |      island       |    |
    |    +-------------------+    |
    |  S ->                       |
    +-----------------------------+

ALGORITHM (purely reactive wall following)
------------------------------------------
Every tick maps the current Multi-ranger readings straight to a velocity
command. There is no map and no path planning. The drone keeps one wall on a
chosen side (--side right or left) at a fixed standoff:

    FOLLOW   slide along the wall, holding the standoff with the side beam,
             slowing down as the front beam closes in.
    inner corner   front beam blocked  -> turn AWAY from the wall.
    outer corner   side wall vanishes  -> fly a little further to clear the
                   corner, then turn TOWARD the wall and pick it up again.

Heading is held constant for the whole flight. A "turn" only changes which
body axis is the travel direction and which beam watches the wall. The
Crazyflie can fly sideways and backwards as well as forwards, so the four
beams stay square to a rectangular maze and no yaw manoeuvres are needed.

Both walls of a loop corridor are closed boundaries, so following either one
brings the drone back round. Following the outer border gives four inner
corners; following the island gives four outer corners.

KNOWING IT IS BACK
------------------
Apart from the sensor-to-command mapping, the controller keeps only a few
numbers: the takeoff readings and a running total of the area its tracked
path has enclosed. It never counts corners: confusion at a corner (turning
back and forth) can fake corner counts, but it cannot fake enclosed area.

  * Lap closed: the Flow-deck path has enclosed at least --min-area square
    metres around the takeoff point (shoelace formula). Going backwards and
    returning the same way encloses almost nothing. Drift of a few percent
    hardly changes the area.
  * Back on the starting corridor: flying along the takeoff direction (either
    way: if it had to turn back at a tight spot it comes round the other way),
    within --near-tol of the takeoff point and within 0.4 m sideways of the
    takeoff line, by odometry. The sideways limit keeps a parallel corridor
    next door from counting.
  * Exact spot: where the front beam reads what it read at takeoff, or the
    back beam does. That is a range measurement, so it does not drift. It
    only works within about 0.85 m of the end wall of the starting straight:
    further out the cone grazes the side wall and the reading stops
    changing. Odometry vetoes a range match more than 0.5 m early. Without a
    usable range it stops where odometry says it passes the takeoff point.
  * If it was near takeoff on a valid finishing leg and then flies away
    again without stopping, it has missed the start: it lands rather than
    keep lapping.

OBSTACLES
---------
  * Low objects (well under flight height, e.g. 5-15 cm at 0.32 m): flown
    over with no special logic. The Flow deck holds height above whatever is
    below, so the drone rises over them and settles back. A horizontal cone
    only sees an object this low from far off, so it is not taken for a wall.
  * Tall objects with a gap beside them: wall following treats them as more
    wall and goes round. After rounding a corner it only re-attaches to a
    close face, so it does not steer into the corner it just rounded.
  * Something blocking the corridor (ahead blocked AND the turn-away side
    blocked): it hovers and climbs (--max-climb, default 0.15 m, capped
    0.12 m under --wall-height). If ahead clears while the maze wall is still
    beside it, the obstacle is lower than the walls: it flies over, holds
    height for 0.5 m, then descends. If ahead never clears, or the side wall
    disappears (it is reaching the wall tops), it comes down and treats it
    as a dead end: it turns back and finishes the lap the other way round.
  * While raised, a missing side wall is not taken for a corner.
  Leave at least 0.5 m between an obstacle and a wall it should pass.

ASSUMPTIONS
-----------
  * Walls are roughly square to each other and to the drone's takeoff
    heading. Line the drone up with the corridor.
  * Take off on a straight stretch, 0.5-0.8 m from the wall at the end of it
    (ahead or behind), with the followed wall on the chosen side. It lands at the same distance along the
    corridor, at the standoff from the wall.
  * Walls are opaque to the ToF beams at flight height. Clear plastic may not
    be.
  * The diagonals between the four ~27 degree cones are blind. The speed is
    kept low for that reason.

USAGE
-----
    python3 algorithms/maze_loop.py                       # all sim scenarios
    python3 algorithms/maze_loop.py --scenario ring_island --save lap.png
    python3 algorithms/maze_loop.py --stress --trials 100 # noise, delay, drift
    python3 algorithms/maze_loop.py --fly --side right --uri radio://0/80/2M/E7E7E7E7E7
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import deque
from dataclasses import dataclass

import numpy as np

try:
    from algorithms.reactive_nav import (BEAM_DIRS_BODY, BEAM_FOV_DEG, BEAM_MAX_RANGE, Rect,
                                         SimWorld, rot, simulate_ranger, wrap_pi)
except ImportError:  # run as a script from inside algorithms/
    from reactive_nav import (BEAM_DIRS_BODY, BEAM_FOV_DEG, BEAM_MAX_RANGE, Rect,
                              SimWorld, rot, simulate_ranger, wrap_pi)

# Body axes in counter-clockwise order. Index +1 is a 90-degree left turn.
AXES = ("front", "left", "back", "right")


# ----------------------------------------------------------------------------
# 1. THE CONTROLLER
# ----------------------------------------------------------------------------


@dataclass
class MazeGains:
    standoff: float = 0.35          # [m] distance held from the followed wall
    v_cruise: float = 0.22          # [m/s] along-wall speed
    v_lateral: float = 0.15         # [m/s] cap on the standoff correction
    k_lateral: float = 1.2          # [1/s] standoff correction gain
    turn_margin: float = 0.05       # [m] inner corner when front < standoff + this
    slow_band: float = 0.60         # [m] slow down over this much front range
    min_speed_frac: float = 0.25    # floor on that slowdown
    lost_margin: float = 0.35       # [m] wall lost when side > standoff + this
    lost_ticks: int = 3             # consecutive "lost" readings before believing it
    clear_dist: float = 0.30        # [m] flown past an outer corner before turning
    reacquire_dist: float = 0.80    # [m] give up on reacquiring and turn again
    settle_time: float = 0.50       # [s] hover after every turn to kill momentum
    panic: float = 0.18             # [m] any beam closer than this pushes away
    k_panic: float = 0.6            # [m/s] push at contact
    range_median: int = 1           # per-beam median filter; 1 = off
    min_lap_path: float = 2.0       # [m] never finish a lap shorter than this
    max_seek: float = 2.5           # [m] give up looking for the first wall
    landmark_max: float = 3.5       # [m] longest range trusted as a landmark
    close_hold: float = 0.30        # [m] a beam this close that then reads nothing is still close
    close_hold_time: float = 2.0    # [s] ...for at most this long
    landmark_veto: float = 0.5      # [m] odometry overrides the range landmark beyond this
    min_lap_area: float = 0.30      # [m^2] area the path must enclose to count as a lap
    near_tol: float = 0.80          # [m] odometry distance from takeoff to start looking
    lateral_tol: float = 0.40       # [m] max sideways offset from the takeoff line
    # Obstacles (needs a height estimate; step(z=None) disables climbing).
    climb: bool = True              # climb over corridor-blocking obstacles
    climb_rate: float = 0.20        # [m/s] up (was 0.10: slow to get over things)
    descend_rate: float = 0.10      # [m/s] down
    max_climb: float = 0.15         # [m] most it climbs above its flight height
    max_altitude: float | None = None   # [m] absolute cap, e.g. maze wall height - margin
    climb_clear: float = 0.20       # [m] ahead counts as clear past turn distance + this
    climb_headroom: float = 0.35    # [m] stop climbing if this close overhead
    block_margin: float = 0.05      # [m] turn-away side "blocked" within turn distance + this
                                    # (0.25 called a 0.8 m corridor beside an obstacle "blocked")
    pass_dist: float = 0.50         # [m] flown at the raised height before descending

    @classmethod
    def flight(cls) -> "MazeGains":
        """Hardware profile: reject single-frame ToF dropouts."""
        return cls(range_median=3)


class MazeLoopController:
    """Reactive wall follower that stops after one lap.

    step() takes Multi-ranger readings in the body frame and the odometry
    position and returns a BODY-frame velocity command. Heading is assumed held
    constant by the caller.
    """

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

    def __init__(self, side: str = "right", gains: MazeGains | None = None,
                 travel: str = "front"):
        if side not in ("left", "right"):
            raise ValueError("side must be left or right")
        if travel not in AXES:
            raise ValueError(f"travel must be one of {AXES}")
        self.g = gains or MazeGains()
        self.side = 1 if side == "left" else -1     # wall axis = travel + side
        self.travel = AXES.index(travel)
        self.state: str | None = None
        self.net_turns = 0          # +1 per turn away from the wall, -1 toward
        self.turns: list = []       # (state it came from, +1/-1) for logs/tests
        self.path_length = 0.0
        self.reason = ""
        self.start: np.ndarray | None = None
        self.landmark: tuple | None = None
        self._start_travel = self.travel
        self._start_side: float | None = None
        self._lost = 0
        self._seg_start: np.ndarray | None = None
        self._settle_left = 0.0
        self._after_settle = self.FOLLOW
        self._last_pos: np.ndarray | None = None
        self._hist = {name: deque(maxlen=max(1, self.g.range_median)) for name in AXES}
        self._last_valid: dict = {}
        self._blind = {name: 0.0 for name in AXES}
        self.area = 0.0             # signed area enclosed by the path [m^2]
        self._closed_at: float | None = None   # path length when the loop closed
        self._at_start_leg = False  # has been near takeoff on a valid finishing leg
        self._line_ref: np.ndarray | None = None   # a point on the line the lap is flown on
        self.vz = 0.0               # vertical velocity command [m/s], + = up
        self._z: float | None = None
        self._base_z: float | None = None
        self._up = BEAM_MAX_RANGE
        self._elevated = False
        self._over_path = 0.0
        self._no_climb_until = 0.0
        self._clear_count = 0

    # -- beam bookkeeping -----------------------------------------------------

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

    def _clean(self, ranges: dict, dt: float = 0.0) -> dict:
        """None, zero, NaN or beyond-range all mean 'nothing seen' -- except
        straight after a close reading. The VL53L1x gives no valid reading
        when a surface is only a few cm away, which cflib reports as None.
        Read as 'clear', that made the drone press into a wall it was
        touching. A wall cannot go from close to out of range in one tick,
        so hold the last close reading (up to close_hold_time) instead.

        Returns median-filtered ranges for every decision. Raw readings are
        kept in self._raw for the panic push only: the VL53L1x throws
        single-frame bogus short readings, and letting one through to the
        corner logic makes an extra turn (e.g. reversing after a corner).
        """
        out, self._raw = {}, {}
        for name in AXES:
            d = ranges.get(name)
            if d is None or not math.isfinite(d) or d <= 0.0 or d > BEAM_MAX_RANGE:
                last = self._last_valid.get(name)
                if (last is not None and last < self.g.close_hold
                        and self._blind[name] < self.g.close_hold_time):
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
            # Just before the first turn the drone is flying the line the lap
            # comes back along; measure "same corridor" sideways from here.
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
        # A 27-degree cone flying parallel to a wall grazes that wall a fixed
        # distance ahead (about 1.5 m at a 0.35 m standoff), so longer front or
        # back readings stay constant along the straight and are useless as a
        # landmark. Trust a reading only if it is clearly shorter than that.
        # Use the standoff, not the takeoff reading: what matters is what the
        # beam will read on the final leg, flown at the standoff.
        graze = min(self.g.standoff, r[self.opposite]) / math.tan(math.radians(BEAM_FOV_DEG / 2))
        # 0.6x leaves room for a few degrees of heading misalignment, which
        # tilts the cone toward the side wall and shortens the graze range.
        usable = min(self.g.landmark_max, 0.6 * graze)
        # Stored by body axis; heading is held, so it keeps its meaning.
        if r[self.front] < usable:
            self.landmark = (self.front, r[self.front])
        elif r[self.rear] < usable:
            self.landmark = (self.rear, r[self.rear])
        else:
            self.landmark = ("odometry", 0.0)
        # Side distance at takeoff, to slide back to after the lap if the
        # drone did not start at the standoff.
        self._start_side = ((self.wall, r[self.wall]) if r[self.wall] < self.g.landmark_max
                            else None)
        self._seg_start = pos.copy()
        self.state = self.FOLLOW if r[self.wall] < self.lost_threshold else self.SEEK_WALL

    def _back_at_start(self, r: dict, pos: np.ndarray, yaw: float) -> bool:
        if self._closed_at is None:
            return False
        # Either direction: if it had to turn back at a tight spot it comes
        # round the other way and passes the start heading backwards.
        if self.travel not in (self._start_travel, (self._start_travel + 2) % 4):
            return False
        if self.path_length < self.g.min_lap_path:
            return False
        if float(np.linalg.norm(pos - self.start)) > self.g.near_tol:
            return False
        # On the takeoff corridor itself, not a parallel one next to it.
        # Measured from the line through takeoff or the one it flew before
        # its first turn: after seeking a wall (or dodging an obstacle at
        # takeoff) these differ, and the lap may come back along either.
        # In flight it came back 0.03 m off the takeoff line but 0.55 m off
        # the other, never stopped, and crashed on a second lap.
        axis_world = rot(yaw) @ BEAM_DIRS_BODY[AXES[self._start_travel]]
        lateral = min(abs(float(axis_world[0] * (pos - ref)[1] - axis_world[1] * (pos - ref)[0]))
                      for ref in (self.start, self._line_ref))
        if lateral > self.g.lateral_tol:
            return False
        self._at_start_leg = True
        axis, value = self.landmark
        direction = rot(yaw) @ BEAM_DIRS_BODY[self.front]
        along = float((pos - self.start) @ direction)   # odometry, + = past start
        if axis == "odometry":
            return along >= 0.0
        # Closing on the landmark wall: reading falls to the takeoff value.
        # Moving away from it: reading rises to it.
        met = r[axis] <= value if axis == self.front else r[axis] >= value
        # The range is drift-free, but a reading that was not really the end
        # wall would stop us early. Odometry vetoes an obviously early match
        # and forces a stop if the landmark never matches.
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
        return float(np.clip(self.g.k_lateral * (side_d - target),
                             -self.g.v_lateral, self.g.v_lateral))

    def _panic_push(self, r: dict) -> np.ndarray:
        """Push away from anything too close. Uses the unfiltered reading so a
        real close wall is not delayed by the median window; a bogus one
        only causes a brief nudge, never a turn."""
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
        """Something within turn distance ahead.

        If the side it would turn toward is open, it is a corner or an
        obstacle with a gap beside it: turn, and wall following takes the
        drone round it. If that side is blocked too, the corridor is shut:
        try climbing over before treating it as a dead end.
        """
        if (self.g.climb and self._z is not None
                and self.path_length >= self._no_climb_until
                and r[self.opposite] < self.turn_threshold + self.g.block_margin
                and self._top_z() - self._z > 0.03):
            self.state = self.CLIMB
            self._clear_count = 0
            self._seg_start = pos.copy()
        else:
            self._turn(away=True, pos=pos)

    # -- main entry point -----------------------------------------------------

    def step(self, ranges: dict, pos, dt: float, yaw: float = 0.0, z: float | None = None):
        """Returns (v_body (2,), state). Vertical command is left in self.vz.

        z is the height estimate [m]; without it the drone never climbs.
        """
        if not math.isfinite(dt) or dt <= 0:
            raise ValueError("dt must be finite and positive")
        self.vz = 0.0
        if z is not None and math.isfinite(z):
            self._z = float(z)
            if self._base_z is None:
                self._base_z = self._z
        up = ranges.get("up")
        self._up = (float(up) if up is not None and math.isfinite(up) and 0 < up < BEAM_MAX_RANGE
                    else BEAM_MAX_RANGE)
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

        if (self._at_start_leg and self.state != self.RETURN
                and float(np.linalg.norm(pos - self.start)) > self.g.near_tol + 0.3):
            self.state, self.reason = self.ABORT, "passed the start without recognising it"
            return np.zeros(2), self.state
        if self.state in (self.FOLLOW, self.AROUND) and self._back_at_start(r, pos, yaw):
            self.state = self.RETURN
            self._seg_start = pos.copy()

        if self.state == self.RETURN:
            # Along the corridor we are at the start. Slide sideways to the
            # takeoff's wall distance (range-based), then stop.
            axis, value = self._start_side or (self.wall, r[self.wall])
            error = r[axis] - value
            moved = float(np.linalg.norm(pos - self._seg_start))
            if abs(error) < 0.05 or moved > self.g.max_seek:
                self.state, self.reason = self.DONE, "back at start"
                return np.zeros(2), self.state
            lateral = float(np.clip(self.g.k_lateral * error, -self.g.v_lateral, self.g.v_lateral))
            v = lateral * BEAM_DIRS_BODY[axis] + self._panic_push(r)
            return v, self.state

        f = BEAM_DIRS_BODY[self.front]
        moved = float(np.linalg.norm(pos - self._seg_start))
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
            # Past the end of the wall. A blocked front here means the opening
            # is the only way on, so turn into it early.
            if moved >= self.g.clear_dist or r[self.front] < self.turn_threshold:
                self._turn(away=False, pos=pos)
            else:
                v = self._along_speed(r[self.front], scale=0.7) * f

        elif self.state == self.AROUND:
            if r[self.front] < self.turn_threshold:
                self._front_blocked(r, pos)
            elif r[self.wall] < min(self.lost_threshold, self.g.clear_dist + 0.25):
                # Only re-attach to the face just rounded, which is close.
                # A wall further off (e.g. the border behind a post) would
                # pull the drone diagonally into the corner it just rounded,
                # through the blind wedge between beams.
                self.state = self.FOLLOW
                self._lost = 0
            elif moved > self.g.reacquire_dist:
                # Thin wall or post: it ended again. Keep turning toward it.
                self._turn(away=False, pos=pos)
            else:
                # Straight on, no pull toward the wall. Right after the turn
                # the wall's end face is still ahead on the diagonal, which
                # no beam can see; steering toward it cuts the corner.
                v = self._along_speed(r[self.front], scale=0.7) * f

        elif self.state == self.CLIMB:
            # Hover in place and rise. Clear ahead while the maze wall is
            # still beside us = an obstacle lower than the walls: go over.
            wall_seen = r[self.wall] < self.lost_threshold
            # With the wall height known, the altitude cap already keeps the
            # drone below the wall tops, so the wall beside it need not be in
            # view (right after a corner it often is not yet; requiring it
            # cancelled a 4 cm climb over the rocket and turned the drone back).
            walls_ok = wall_seen or self.g.max_altitude is not None
            clear = r[self.front] > self.turn_threshold + self.g.climb_clear
            self._clear_count = self._clear_count + 1 if clear else 0
            if self._clear_count >= 2 and walls_ok:
                self.state = self.FOLLOW
                self._elevated = True
                self._over_path = self.path_length
            elif (self._z >= self._top_z() - 0.01 or self._up < self.g.climb_headroom
                  or not walls_ok):
                # Too tall, no headroom, or reaching the top of the maze
                # walls: come back down and treat it as a dead end.
                self.state = self.DESCEND
            else:
                # Full rate, easing off near the cap so the lag in height
                # does not carry it past (toward the wall tops).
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
        # Still over the obstacle, the Flow deck holds height above its top.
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
# 2. SIMULATION
# ----------------------------------------------------------------------------


def scenario_ring_outer():
    """Track 4 x 3 m with a 2 x 1 m island; follow the outer border."""
    w = SimWorld([0, 0], [4, 3], rects=[Rect([1, 1], [3, 2])])
    return "ring_outer", w, np.array([2.0, 0.35]), "right"


def scenario_ring_island():
    """Same track; follow the island in the middle (outer corners only)."""
    w = SimWorld([0, 0], [4, 3], rects=[Rect([1, 1], [3, 2])])
    return "ring_island", w, np.array([2.0, 0.65]), "left"


def scenario_notched():
    """Uneven corridor widths, an L-shaped island and bumps on the border."""
    w = SimWorld([0, 0], [5, 4], rects=[
        Rect([1.1, 1.0], [3.9, 1.8]),       # island, long part
        Rect([3.1, 1.8], [3.9, 2.8]),       # island, L leg
        Rect([2.0, 3.6], [2.6, 4.0]),       # bump on the top border
        Rect([0.0, 2.0], [0.3, 2.6]),       # bump on the left border
    ])
    return "notched", w, np.array([2.5, 0.35]), "right"


def scenario_far_start():
    """Takeoff in the middle of a wide corridor; it must find the wall first."""
    w = SimWorld([0, 0], [5, 4], rects=[Rect([1.4, 1.4], [3.6, 2.6])])
    return "far_start", w, np.array([2.5, 0.7]), "right"


def scenario_near_end():
    """Takeoff 0.7 m from the end wall, so the front-range landmark is usable."""
    w = SimWorld([0, 0], [4, 3], rects=[Rect([1, 1], [3, 2])])
    return "near_end", w, np.array([3.3, 0.35]), "right"


@dataclass
class Block(Rect):
    """A box standing on the floor, h metres tall. Plain Rects are full height."""
    h: float = math.inf


WALL_H = 0.45   # simulated maze wall height [m]


def _track(obstacles):
    """4 x 3 m loop, island walls WALL_H tall, plus obstacles."""
    return SimWorld([0, 0], [4, 3], rects=[Block([1, 1], [3, 2], WALL_H)] + obstacles)


def scenario_obs_low():
    """12 cm box (like the 3D-printed pieces) on the start straight: fly over it."""
    return "obs_low", _track([Block([2.8, 0.2], [3.0, 0.5], 0.12)]), np.array([2.0, 0.35]), "right"


def scenario_obs_post():
    """Tall post against the outer wall, gap beside it: go around."""
    return "obs_post", _track([Block([2.8, 0.0], [3.05, 0.4], 0.6)]), np.array([2.0, 0.35]), "right"


def scenario_obs_free():
    """Tall block right on the drone's line, too close to the wall to pass
    that side: go around it on the island side."""
    return ("obs_free", _track([Block([1.6, 2.55], [1.8, 2.75], 0.6)]),
            np.array([2.0, 0.35]), "right")


def _narrow(obstacles):
    """3.2 x 2.4 m loop with 0.6 m corridors, like the real maze."""
    return SimWorld([0, 0], [3.2, 2.4],
                    rects=[Block([0.6, 0.6], [2.6, 1.8], WALL_H)] + obstacles)


def scenario_obs_span():
    """28 cm block filling a 0.6 m corridor: the only way on is over."""
    return ("obs_span", _narrow([Block([2.2, 0.0], [2.35, 0.6], 0.28)]),
            np.array([1.2, 0.28]), "right")


def scenario_obs_tall_span():
    """Full-height block filling the corridor: climb fails, it turns back."""
    return ("obs_tall_span", _narrow([Block([2.2, 0.0], [2.35, 0.6], 0.6)]),
            np.array([1.2, 0.28]), "right")


OBSTACLE_SCENARIOS = {
    "obs_low": scenario_obs_low,
    "obs_post": scenario_obs_post,
    "obs_free": scenario_obs_free,
    "obs_span": scenario_obs_span,
    "obs_tall_span": scenario_obs_tall_span,
}


SCENARIOS = {
    "ring_outer": scenario_ring_outer,
    "near_end": scenario_near_end,
    "ring_island": scenario_ring_island,
    "notched": scenario_notched,
    "far_start": scenario_far_start,
}
SCENARIOS.update(OBSTACLE_SCENARIOS)
SCENARIO_GAINS = {"obs_span": dict(standoff=0.28), "obs_tall_span": dict(standoff=0.28)}


def simulate(world: SimWorld, start, side: str, gains: MazeGains | None = None,
             dt: float = 1 / 15, t_limit: float = 240.0, tau: float = 0.25,
             drone_radius: float = 0.09, sensor_delay: float = 0.0,
             range_noise: float = 0.0, spike_rate: float = 0.0, odom_scale: float = 0.0,
             odom_walk: float = 0.0, yaw: float = 0.0, seed: int = 0,
             height: float = 0.32, ceiling: float = 1.8, body: float = 0.03,
             min_range: float = 0.0):
    """Fly the controller in a simulated maze.

    Heights: rects are Blocks of height h (plain Rects are full height). The
    drone holds `height` above whatever is below it, as the Flow deck does,
    with a lag. A horizontal 27-degree cone sees a block only if the block
    reaches up into it. A block collides if it is taller than the drone's
    underside (height minus `body`). The up beam reads `ceiling`.

    Velocity follows the command through a first-order lag. Optional faults:
    Gaussian range noise [m], per-beam chance of a bogus short reading
    each tick, sensor delay [s], odometry scale error
    (fraction) and odometry random walk [m/sqrt(s)].
    """
    rng = np.random.default_rng(seed)
    ctrl = MazeLoopController(side, gains)
    pos = np.asarray(start, dtype=float).copy()
    vel = np.zeros(2)
    odom = pos.copy()
    queue = deque(maxlen=int(math.ceil(sensor_delay / dt)) + 1)
    log = {"t": [], "pos": [], "state": [], "clearance": [], "z": []}
    t = 0.0
    collided = False
    tan_half = math.tan(math.radians(BEAM_FOV_DEG / 2))
    z_cmd = z_est = height          # MotionCommander target / estimator height
    below_f = 0.0                   # estimator's lagged view of the surface height

    def surface(p):
        tops = [getattr(r, "h", math.inf) for r in world.rects
                if np.all(p >= r.lo) and np.all(p <= r.hi)]
        tops = [h for h in tops if math.isfinite(h)]
        return max(tops, default=0.0)

    def worlds(p, z_true):
        seen, solid = [], []
        for r in world.rects:
            h = getattr(r, "h", math.inf)
            d = float(np.linalg.norm(np.maximum(np.maximum(r.lo - p, p - r.hi), 0.0)))
            if h > z_true - d * tan_half:
                seen.append(r)
            if h > z_true - body:
                solid.append(r)
        return (SimWorld(world.bounds_lo, world.bounds_hi, seen),
                SimWorld(world.bounds_lo, world.bounds_hi, solid))

    while True:
        z_true = z_est + below_f
        seen_world, solid_world = worlds(pos, z_true)
        ranges = simulate_ranger(seen_world, pos, yaw)
        if range_noise > 0:
            ranges = {k: v + rng.normal(0.0, range_noise) for k, v in ranges.items()}
        if spike_rate > 0:
            # Single-frame bogus short returns, as the VL53L1x sometimes gives.
            ranges = {k: (rng.uniform(0.02, 0.3) if rng.random() < spike_rate else v)
                      for k, v in ranges.items()}
        ranges["up"] = min(BEAM_MAX_RANGE, ceiling - z_true)
        # Too close for the ToF: no valid reading, which cflib gives as None.
        ranges = {k: (None if v is not None and v < min_range else v) for k, v in ranges.items()}
        queue.append(ranges)
        v_body, state = ctrl.step(queue[0], odom, dt, yaw, z=z_est)
        log["t"].append(t)
        log["pos"].append(pos.copy())
        log["state"].append(state)
        log["z"].append(z_true)
        log["clearance"].append(solid_world.clearance(pos) - drone_radius)
        if state in (ctrl.DONE, ctrl.ABORT) or t >= t_limit:
            break
        v_cmd = rot(yaw) @ v_body
        decay = math.exp(-dt / tau)
        step = v_cmd * dt + (vel - v_cmd) * tau * (1.0 - decay)
        vel = v_cmd + (vel - v_cmd) * decay
        if solid_world.segment_clearance(pos, pos + step) - drone_radius <= 0:
            collided = True
            break
        pos = pos + step
        # Vertical: target integrates vz; estimator height lags it; the
        # estimator also lags a change in the surface below (terrain follow).
        z_cmd += ctrl.vz * dt
        z_est += (z_cmd - z_est) * (1.0 - math.exp(-dt / 0.3))
        below_f += (surface(pos) - below_f) * (1.0 - math.exp(-dt / 0.25))
        odom = odom + step * (1.0 + odom_scale) + rng.normal(0.0, odom_walk * math.sqrt(dt), 2)
        t += dt

    log["pos"] = np.array(log["pos"])
    log["t"] = np.array(log["t"])
    log["clearance"] = np.array(log["clearance"])
    log["z"] = np.array(log["z"])
    log["climbed"] = bool(np.any(np.array([s == ctrl.CLIMB for s in log["state"]])))
    log["collided"] = collided
    log["finished"] = ctrl.state == ctrl.DONE and not collided
    log["final_error"] = float(np.linalg.norm(pos - np.asarray(start)))
    log["duration"] = t
    log["path_length"] = float(np.linalg.norm(np.diff(log["pos"], axis=0), axis=1).sum())
    log["net_turns"] = ctrl.net_turns
    log["landmark"] = ctrl.landmark
    log["reason"] = ctrl.reason or ("timeout" if not collided else "collided")
    return log


def plot_runs(runs, save=None):
    import matplotlib
    if save:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    fig, axes = plt.subplots(1, len(runs), figsize=(4.6 * len(runs), 4.4), squeeze=False)
    colors = {MazeLoopController.FOLLOW: "#0b8043", MazeLoopController.CLEAR: "#e37400",
              MazeLoopController.AROUND: "#e37400", MazeLoopController.SETTLE: "#c5221f",
              MazeLoopController.SEEK_WALL: "#1f77b4", MazeLoopController.RETURN: "#1f77b4",
              MazeLoopController.CLIMB: "#7b1fa2", MazeLoopController.DESCEND: "#7b1fa2"}
    for ax, (name, world, start, log) in zip(axes[0], runs):
        for r in world.rects:
            low = math.isfinite(getattr(r, "h", math.inf)) and r.h < 0.4
            ax.add_patch(Rectangle(r.lo, *(r.hi - r.lo), facecolor="#d08b00" if low else "#555",
                                   alpha=0.5 if low else 0.35))
        ax.add_patch(Rectangle(world.bounds_lo, *(world.bounds_hi - world.bounds_lo),
                               fill=False, lw=2, edgecolor="#555"))
        pos = log["pos"]
        for state, color in colors.items():
            mask = np.array([s == state for s in log["state"]])
            if mask.any():
                ax.plot(pos[mask, 0], pos[mask, 1], ".", ms=2, color=color, label=state)
        ax.scatter(*start, marker="^", s=80, c="#0b8043", zorder=5, label="start")
        ax.scatter(*pos[-1], marker="x", s=80, c="#c5221f", zorder=5, label="stop")
        verdict = "lap done" if log["finished"] else ("COLLIDED" if log["collided"] else log["reason"])
        ax.set_title(f"{name}: {verdict}\n{log['duration']:.0f} s, stop error "
                     f"{log['final_error']:.2f} m", fontsize=10)
        ax.set_aspect("equal")
        ax.set_xlim(world.bounds_lo[0] - 0.1, world.bounds_hi[0] + 0.1)
        ax.set_ylim(world.bounds_lo[1] - 0.1, world.bounds_hi[1] + 0.1)
        ax.grid(alpha=0.2)
    axes[0][0].legend(fontsize=7, loc="center")
    fig.tight_layout()
    if save:
        fig.savefig(save, dpi=130)
        print(f"Figure written to {save}")
    else:
        plt.show()


def stress(trials: int = 100, seed: int = 3):
    """Every scenario under random noise, delay, odometry drift and heading error."""
    rng = np.random.default_rng(seed)
    outcomes = {"finished": 0, "collided": 0, "other": 0}
    errors, clearances = [], []
    for k in range(trials):
        name = list(SCENARIOS)[k % len(SCENARIOS)]
        _, world, start, side = SCENARIOS[name]()
        log = simulate(world, start, side,
                       MazeGains(**{**MazeGains.flight().__dict__, **SCENARIO_GAINS.get(name, {})}),
                       range_noise=rng.uniform(0.0, 0.03),
                       sensor_delay=rng.uniform(0.0, 0.15), min_range=0.15,
                       odom_scale=rng.uniform(-0.05, 0.05),
                       odom_walk=rng.uniform(0.0, 0.03),
                       yaw=math.radians(rng.uniform(-4, 4)),
                       seed=int(rng.integers(1 << 30)))
        key = "finished" if log["finished"] else ("collided" if log["collided"] else "other")
        outcomes[key] += 1
        clearances.append(float(log["clearance"].min()))
        if log["finished"]:
            errors.append(log["final_error"])
        else:
            print(f"  trial {k} ({name}): {log['reason']}")
    print(f"{trials} noisy runs (seed {seed}):")
    for key, value in outcomes.items():
        print(f"  {key:9s} {value:4d}  ({100 * value / trials:.0f}%)")
    if errors:
        print(f"  stop error   median {np.median(errors):.2f} m, worst {max(errors):.2f} m")
    print(f"  clearance    worst {min(clearances):.2f} m (after 0.09 m drone radius)")
    return outcomes


# ----------------------------------------------------------------------------
# 3. REAL FLIGHT
# ----------------------------------------------------------------------------


MIN_HEADROOM = 0.40      # [m] free space needed above flight height at takeoff
CUT_OVERHEAD = 0.15      # [m] cut motors if something is this close overhead
CUT_CLIMB = 0.30         # [m] cut motors if this far above the target height


class DropSoftener:
    """Stops the drone dropping hard when the floor falls away beneath it.

    The Flow deck holds height above whatever is below. Flying off the end
    of an object, the down-range suddenly reads to the floor and the drone
    drops the object's height at once (too fast near the ground, it nearly
    crashed after the rocket). This raises the hover target by that jump
    and lowers it again at `rate`. Coming back over the object (a flicker
    at its edge) takes the raise back out, so edges cause no bobbing. It
    never lowers the target below what the Flow deck would hold anyway.
    """

    def __init__(self, rate: float = 0.08, threshold: float = 0.06,
                 max_jump: float = 0.50, ticks: int = 2):
        self.rate, self.threshold = rate, threshold
        self.max_jump, self.ticks = max_jump, ticks
        self.offset = 0.0               # [m] current raise of the hover target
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
    """Last-resort check against flying into the ceiling.

    Reacts only to several consecutive readings, so one bogus ToF return
    cannot cut the motors in flight. Height uses the Flow deck's raw
    down-range, not the state estimate, so a confused estimator still gets
    caught.
    """

    def __init__(self, height: float, ticks: int = 3, margin: float = CUT_CLIMB):
        self.height = height
        self.ticks = ticks
        # Over an object the down-range reads to its top and the Flow deck
        # lifts the drone by the object's height; past it the range suddenly
        # reads the floor again. The margin must cover the tallest object
        # flown over, or that jump cuts the motors (it did, over the rocket).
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
    """Cuts the motors once the drone has crashed but is still running.

    Flipped (roll or pitch past `max_tilt`) or sitting on something
    (down-range under `ground` for `ground_ticks`): otherwise the motion
    commands keep driving a crashed drone around the floor.
    """

    def __init__(self, max_tilt: float = 60.0, ground: float = 0.08,
                 tilt_ticks: int = 3, ground_ticks: int = 10):
        self.max_tilt, self.ground = max_tilt, ground
        self.tilt_ticks, self.ground_ticks = tilt_ticks, ground_ticks
        self._tilt = 0
        self._low = 0

    def check(self, roll, pitch, zrange) -> str | None:
        tilted = (roll is not None and pitch is not None
                  and max(abs(roll), abs(pitch)) > self.max_tilt)
        low = zrange is not None and zrange < self.ground
        self._tilt = self._tilt + 1 if tilted else 0
        self._low = self._low + 1 if low else 0
        if self._tilt >= self.tilt_ticks:
            return f"tilted {max(abs(roll), abs(pitch)):.0f} deg (crashed)"
        if self._low >= self.ground_ticks:
            return f"down-range {zrange:.2f} m (on the ground or an object)"
        return None


def fly(uri: str, side: str, height: float, gains: MazeGains,
        rate_hz: float = 15.0, t_limit: float = 180.0, diag: bool = False) -> int:
    """Fly one lap on a Crazyflie with Flow deck v2 and Multi-ranger.

    Lands on: lap complete, controller abort, overhead obstacle, time limit,
    Ctrl+C, or any exception (MotionCommander lands on context exit).
    NOT YET FLIGHT-TESTED. Run it with the propellers off first and watch
    the printed states.
    """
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

    ctrl = MazeLoopController(side, gains)
    dt = 1.0 / rate_hz
    cflib.crtp.init_drivers()
    with SyncCrazyflie(uri, cf=Crazyflie(rw_cache="./cache")) as scf:
        for param, label in [("deck.bcFlow2", "Flow deck v2"),
                             ("deck.bcMultiranger", "Multi-ranger")]:
            try:
                if not int(scf.cf.param.get_value(param, timeout=2.0)):
                    print(f"{label} not detected. Aborting.", file=sys.stderr)
                    return 1
                print(f"  {label}: detected")
            except Exception:
                print(f"  ! could not verify {label}")

        est = {"x": 0.0, "y": 0.0, "yaw": 0.0, "z": None, "zest": None, "vbat": None,
               "roll": None, "pitch": None}
        lg = LogConfig(name="pose", period_in_ms=50)
        lg.add_variable("kalman.stateX", "float")
        lg.add_variable("kalman.stateY", "float")
        lg.add_variable("stabilizer.yaw", "float")
        lg.add_variable("range.zrange", "uint16_t")   # Flow deck height [mm]
        lg.add_variable("pm.vbat", "float")
        lg.add_variable("kalman.stateZ", "float")     # height estimate (for climbing)

        def _on_data(_ts, data, _cfg):
            est["x"] = data["kalman.stateX"]
            est["y"] = data["kalman.stateY"]
            est["yaw"] = math.radians(data["stabilizer.yaw"])
            est["z"] = data["range.zrange"] / 1000.0
            est["vbat"] = data["pm.vbat"]
            est["zest"] = data["kalman.stateZ"]

        scf.cf.log.add_config(lg)
        lg.data_received_cb.add_callback(_on_data)
        lg.start()
        # Separate block: the pose block is at the 26-byte limit.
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
                print("  ! battery low -- it may sag in flight and lose height and position "
                      "tracking. Consider charging or swapping it.")
        try:
            arming = getattr(scf.cf, "supervisor", None) or scf.cf.platform
            arming.send_arming_request(True)
            time.sleep(1.0)
        except AttributeError:
            pass

        # Preflight: something overhead closer than this and the takeoff
        # (which overshoots a little) could reach it before any check runs.
        need = height + MIN_HEADROOM
        with Multiranger(scf) as pre:
            time.sleep(0.6)
            overhead = pre.up
        if overhead is not None and overhead < need:
            print(f"  ! only {overhead:.2f} m above the drone on the ground; need at least "
                  f"{need:.2f} m for a {height:.2f} m flight. Clear or raise what is overhead, or "
                  "lower --height. Not taking off.")
            return 1
        print(f"  overhead clear: {'nothing in range' if overhead is None else f'{overhead:.2f} m'}")

        def emergency_stop(why: str):
            stopper = getattr(scf.cf, "supervisor", None)
            if stopper is None or not hasattr(stopper, "send_emergency_stop"):
                stopper = scf.cf.loc
            for _ in range(3):
                stopper.send_emergency_stop()
                time.sleep(0.02)
            print(f"  !!! {why} -- MOTORS CUT. Power-cycle the drone before the next flight.")

        # Anything the drone may fly over is at most wall height (else assume
        # the 0.48 m maze walls). Without climbing, only low clutter.
        over = gains.max_altitude + 0.12 if gains.max_altitude is not None else 0.48
        watch = CeilingWatch(height, margin=CUT_CLIMB + (over if gains.climb else 0.0))
        try:
            with Multiranger(scf) as mr, MotionCommander(scf, default_height=height) as mc:
                # Settle at height before sensing, watching the ceiling.
                settle_end = time.monotonic() + 2.0
                while time.monotonic() < settle_end:
                    why = watch.check(mr.up, est["z"])
                    if why:
                        emergency_stop(why)
                        return 1
                    time.sleep(0.05)
                # On the ground the beams see the carpet and the Flow deck
                # position runs away, so never start the maze from there.
                if est["z"] is None or est["z"] < 0.5 * height:
                    z = "unknown" if est["z"] is None else f"{est['z']:.2f} m"
                    print(f"  ! did not take off (height {z}). Check the battery, then "
                          "power-cycle the drone (it locks after a crash) and retry.")
                    return 1
                print(f"  airborne at {est['z']:.2f} m")
                origin = np.array([est["x"], est["y"]])
                yaw0 = est["yaw"]
                t0 = time.monotonic()
                previous = t0 - dt
                last_state = None
                overhead_close = 0
                z_cmd = height          # what MotionCommander is holding
                soft = DropSoftener()
                crash = CrashWatch()
                if gains.climb:
                    print(f"  climbing over blocked corridors allowed up to "
                          f"{min(height + gains.max_climb, gains.max_altitude or 9):.2f} m")
                try:
                    while time.monotonic() - t0 < t_limit:
                        now = time.monotonic()
                        step_dt, previous = now - previous, now
                        why = (watch.check(mr.up, est["z"])
                               or crash.check(est["roll"], est["pitch"], est["z"]))
                        if why:
                            emergency_stop(why)
                            return 1
                        # Three readings in a row: one bogus ToF return must
                        # not land the drone mid-maze.
                        overhead_close = overhead_close + 1 if (mr.up is not None
                                                                and mr.up < 0.30) else 0
                        if overhead_close >= 3:
                            print("Obstacle overhead -- landing.")
                            break
                        ranges = {"front": mr.front, "back": mr.back,
                                  "left": mr.left, "right": mr.right, "up": mr.up}
                        pos = np.array([est["x"], est["y"]]) - origin
                        yaw = est["yaw"]
                        # The controller sees height as if no softening raise.
                        zest = None if est["zest"] is None else est["zest"] - soft.offset
                        v_body, state = ctrl.step(ranges, pos, step_dt, yaw, z=zest)
                        # Keep the runaway-climb check in step with a deliberate climb.
                        z_cmd = max(height, z_cmd + ctrl.vz * step_dt)
                        # MotionCommander has no call to move its height target,
                        # so shift its setpoint thread's base directly.
                        shift = soft.update(est["z"], z_cmd, step_dt)
                        if shift and getattr(mc, "_thread", None) is not None:
                            mc._thread._z_base += shift
                        watch.height = z_cmd + soft.offset
                        t = now - t0
                        if state != last_state:
                            print(f"  t={t:5.1f}s {state:13s} pos=({pos[0]:+.2f},{pos[1]:+.2f}) "
                                  f"travel={ctrl.front} wall={ctrl.wall} turns={ctrl.net_turns:+d} "
                                  f"up={-1.0 if mr.up is None else mr.up:.2f} "
                                  f"z={-1.0 if est['zest'] is None else est['zest']:.2f}")
                            last_state = state
                        if state in (ctrl.DONE, ctrl.ABORT):
                            print(f"  {state}: {ctrl.reason} -- landing.")
                            break
                        # Hold the takeoff heading; walls stay square to the beams.
                        yaw_rate = float(np.clip(2.0 * wrap_pi(yaw0 - yaw), -1.0, 1.0))
                        if diag:
                            fmt = lambda d: -1.0 if d is None else d
                            print(f"  t={t:5.1f} {state:13s} F={fmt(mr.front):.2f} "
                                  f"B={fmt(mr.back):.2f} L={fmt(mr.left):.2f} "
                                  f"R={fmt(mr.right):.2f} v=({v_body[0]:+.2f},{v_body[1]:+.2f})")
                        mc.start_linear_motion(float(v_body[0]), float(v_body[1]), float(ctrl.vz),
                                               rate_yaw=math.degrees(yaw_rate))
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


# ----------------------------------------------------------------------------
# 4. ENTRY POINT
# ----------------------------------------------------------------------------


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenario", default="all", choices=list(SCENARIOS) + ["all"])
    ap.add_argument("--save", metavar="PNG")
    ap.add_argument("--no-plot", action="store_true")
    ap.add_argument("--stress", action="store_true")
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--fly", action="store_true")
    ap.add_argument("--uri", default="radio://0/80/2M/E7E7E7E7E7")
    ap.add_argument("--side", choices=["left", "right"], default="right",
                    help="which wall to keep beside the drone (flight)")
    ap.add_argument("--height", type=float, default=0.32, help="flight height [m]")
    ap.add_argument("--standoff", type=float, default=None, help="wall distance [m]")
    ap.add_argument("--speed", type=float, default=None, help="cruise speed [m/s]")
    ap.add_argument("--min-area", type=float, default=None,
                    help="area [m^2] the path must enclose before it counts as a lap (default 0.30)")
    ap.add_argument("--near-tol", type=float, default=None,
                    help="how close to takeoff [m, odometry] before looking for the start (default 0.80)")
    ap.add_argument("--no-climb", action="store_true",
                    help="never climb over obstacles; a blocked corridor is a dead end")
    ap.add_argument("--max-climb", type=float, default=None,
                    help="most it climbs above flight height to clear an obstacle [m] (default 0.15)")
    ap.add_argument("--wall-height", type=float, default=None,
                    help="maze wall height [m]; climbs stay 0.12 m below it")
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--rate", type=float, default=15.0)
    ap.add_argument("--diag", action="store_true")
    args = ap.parse_args(argv)

    gains = MazeGains.flight() if args.fly else MazeGains()
    if args.standoff is not None:
        gains.standoff = args.standoff
    if args.speed is not None:
        gains.v_cruise = args.speed
    if args.no_climb:
        gains.climb = False
    if args.max_climb is not None:
        gains.max_climb = args.max_climb
    if args.wall_height is not None:
        gains.max_altitude = args.wall_height - 0.12
    if args.min_area is not None:
        gains.min_lap_area = args.min_area
    if args.near_tol is not None:
        gains.near_tol = args.near_tol

    if args.fly:
        print("=" * 60)
        print(" MODE: FLIGHT -- this will take off")
        print(f"   uri {args.uri}   height {args.height:.2f} m   wall on the {args.side}")
        print(f"   standoff {gains.standoff:.2f} m   speed {gains.v_cruise:.2f} m/s")
        print("   stop: loop closed (enclosed area), then the takeoff range/odometry")
        print("   Take off on a straight, square to the corridor, ~standoff from the wall.")
        print("=" * 60)
        return fly(args.uri, args.side, args.height, gains, args.rate, args.timeout, args.diag)

    if args.stress:
        stress(args.trials, args.seed)
        return 0

    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    runs = []
    for name in names:
        label, world, start, side = SCENARIOS[name]()
        g = MazeGains(**{**gains.__dict__, **SCENARIO_GAINS.get(name, {})})
        log = simulate(world, start, side, g)
        verdict = "lap done" if log["finished"] else ("COLLIDED" if log["collided"] else log["reason"])
        print(f"{label:12s} {verdict:10s} {log['duration']:6.1f} s  path {log['path_length']:5.2f} m  "
              f"turns {log['net_turns']:+d}  stop error {log['final_error']:.2f} m  "
              f"min clearance {log['clearance'].min():.2f} m  landmark {log['landmark'][0]}  "
              f"{'climbed, ' if log['climbed'] else ''}max height {log['z'].max():.2f} m")
        runs.append((label, world, start, log))
    if not args.no_plot:
        plot_runs(runs, save=args.save)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
