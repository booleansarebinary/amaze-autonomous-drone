#!/usr/bin/env python3
"""
maze_sim.py -- simulator for maze_loop.py (no hardware).

    uv run python algorithms/maze_sim.py      # every scenario, then a plot
    uv run python -c "from algorithms.maze_sim import stress; stress(200)"

The scenarios are 4 x 3 m tracks built for the original tuning (0.35 m
standoff, 0.22 m/s, wall height unknown), so they run with those gains
rather than the flight settings: see sim_gains().
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

try:
    from algorithms.maze_loop import MazeGains, MazeLoopController
    from algorithms.reactive_nav import (
        BEAM_FOV_DEG,
        BEAM_MAX_RANGE,
        Rect,
        SimWorld,
        rot,
        simulate_ranger,
    )
except ImportError:  # run as a script from inside algorithms/
    from maze_loop import MazeGains, MazeLoopController
    from reactive_nav import BEAM_FOV_DEG, BEAM_MAX_RANGE, Rect, SimWorld, rot, simulate_ranger

SIM_GAINS = dict(standoff=0.35, v_cruise=0.22, range_median=1, max_altitude=None)


def sim_gains(**overrides) -> MazeGains:
    """Gains the simulated scenarios are tuned for, plus overrides."""
    return MazeGains(**{**SIM_GAINS, **overrides})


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
    w = SimWorld(
        [0, 0],
        [5, 4],
        rects=[
            Rect([1.1, 1.0], [3.9, 1.8]),  # island, long part
            Rect([3.1, 1.8], [3.9, 2.8]),  # island, L leg
            Rect([2.0, 3.6], [2.6, 4.0]),  # bump on the top border
            Rect([0.0, 2.0], [0.3, 2.6]),  # bump on the left border
        ],
    )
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


WALL_H = 0.45  # simulated maze wall height [m]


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
    return (
        "obs_free",
        _track([Block([1.6, 2.55], [1.8, 2.75], 0.6)]),
        np.array([2.0, 0.35]),
        "right",
    )


def _narrow(obstacles):
    """3.2 x 2.4 m loop with 0.6 m corridors, like the real maze."""
    return SimWorld([0, 0], [3.2, 2.4], rects=[Block([0.6, 0.6], [2.6, 1.8], WALL_H)] + obstacles)


def scenario_obs_span():
    """28 cm block filling a 0.6 m corridor: the only way on is over."""
    return (
        "obs_span",
        _narrow([Block([2.2, 0.0], [2.35, 0.6], 0.28)]),
        np.array([1.2, 0.28]),
        "right",
    )


def scenario_obs_tall_span():
    """Full-height block filling the corridor: climb fails, it turns back."""
    return (
        "obs_tall_span",
        _narrow([Block([2.2, 0.0], [2.35, 0.6], 0.6)]),
        np.array([1.2, 0.28]),
        "right",
    )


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


def simulate(
    world: SimWorld,
    start,
    side: str,
    gains: MazeGains | None = None,
    dt: float = 1 / 15,
    t_limit: float = 240.0,
    tau: float = 0.25,
    drone_radius: float = 0.09,
    sensor_delay: float = 0.0,
    range_noise: float = 0.0,
    spike_rate: float = 0.0,
    odom_scale: float = 0.0,
    odom_walk: float = 0.0,
    yaw: float = 0.0,
    seed: int = 0,
    height: float = 0.32,
    ceiling: float = 1.8,
    body: float = 0.03,
    min_range: float = 0.0,
):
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
    ctrl = MazeLoopController(side, gains or sim_gains())
    pos = np.asarray(start, dtype=float).copy()
    vel = np.zeros(2)
    odom = pos.copy()
    queue = deque(maxlen=int(math.ceil(sensor_delay / dt)) + 1)
    log = {"t": [], "pos": [], "state": [], "clearance": [], "z": []}
    t = 0.0
    collided = False
    tan_half = math.tan(math.radians(BEAM_FOV_DEG / 2))
    z_cmd = z_est = height  # MotionCommander target / estimator height
    below_f = 0.0  # estimator's lagged view of the surface height

    def surface(p):
        tops = [
            getattr(r, "h", math.inf)
            for r in world.rects
            if np.all(p >= r.lo) and np.all(p <= r.hi)
        ]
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
        return (
            SimWorld(world.bounds_lo, world.bounds_hi, seen),
            SimWorld(world.bounds_lo, world.bounds_hi, solid),
        )

    while True:
        z_true = z_est + below_f
        seen_world, solid_world = worlds(pos, z_true)
        ranges = simulate_ranger(seen_world, pos, yaw)
        if range_noise > 0:
            ranges = {k: v + rng.normal(0.0, range_noise) for k, v in ranges.items()}
        if spike_rate > 0:
            # Single-frame bogus short returns, as the VL53L1x sometimes gives.
            ranges = {
                k: (rng.uniform(0.02, 0.3) if rng.random() < spike_rate else v)
                for k, v in ranges.items()
            }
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
    colors = {
        MazeLoopController.FOLLOW: "#0b8043",
        MazeLoopController.CLEAR: "#e37400",
        MazeLoopController.AROUND: "#e37400",
        MazeLoopController.SETTLE: "#c5221f",
        MazeLoopController.SEEK_WALL: "#1f77b4",
        MazeLoopController.RETURN: "#1f77b4",
        MazeLoopController.CLIMB: "#7b1fa2",
        MazeLoopController.DESCEND: "#7b1fa2",
    }
    for ax, (name, world, start, log) in zip(axes[0], runs):
        for r in world.rects:
            low = math.isfinite(getattr(r, "h", math.inf)) and r.h < 0.4
            ax.add_patch(
                Rectangle(
                    r.lo,
                    *(r.hi - r.lo),
                    facecolor="#d08b00" if low else "#555",
                    alpha=0.5 if low else 0.35,
                )
            )
        ax.add_patch(
            Rectangle(
                world.bounds_lo,
                *(world.bounds_hi - world.bounds_lo),
                fill=False,
                lw=2,
                edgecolor="#555",
            )
        )
        pos = log["pos"]
        for state, color in colors.items():
            mask = np.array([s == state for s in log["state"]])
            if mask.any():
                ax.plot(pos[mask, 0], pos[mask, 1], ".", ms=2, color=color, label=state)
        ax.scatter(*start, marker="^", s=80, c="#0b8043", zorder=5, label="start")
        ax.scatter(*pos[-1], marker="x", s=80, c="#c5221f", zorder=5, label="stop")
        verdict = (
            "lap done" if log["finished"] else ("COLLIDED" if log["collided"] else log["reason"])
        )
        ax.set_title(
            f"{name}: {verdict}\n{log['duration']:.0f} s, stop error {log['final_error']:.2f} m",
            fontsize=10,
        )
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
        log = simulate(
            world,
            start,
            side,
            sim_gains(range_median=3, **SCENARIO_GAINS.get(name, {})),
            range_noise=rng.uniform(0.0, 0.03),
            sensor_delay=rng.uniform(0.0, 0.15),
            min_range=0.15,
            odom_scale=rng.uniform(-0.05, 0.05),
            odom_walk=rng.uniform(0.0, 0.03),
            yaw=math.radians(rng.uniform(-4, 4)),
            seed=int(rng.integers(1 << 30)),
        )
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


def main():
    runs = []
    for name, make in SCENARIOS.items():
        label, world, start, side = make()
        log = simulate(world, start, side, sim_gains(**SCENARIO_GAINS.get(name, {})))
        verdict = (
            "lap done" if log["finished"] else ("COLLIDED" if log["collided"] else log["reason"])
        )
        print(
            f"{label:12s} {verdict:10s} {log['duration']:6.1f} s  path {log['path_length']:5.2f} m  "
            f"turns {log['net_turns']:+d}  stop error {log['final_error']:.2f} m  "
            f"min clearance {log['clearance'].min():.2f} m  landmark {log['landmark'][0]}  "
            f"{'climbed, ' if log['climbed'] else ''}max height {log['z'].max():.2f} m"
        )
        runs.append((label, world, start, log))
    plot_runs(runs)


if __name__ == "__main__":
    main()
