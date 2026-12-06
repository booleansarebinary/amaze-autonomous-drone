"""Regressions for maze_loop (controller and safety) using maze_sim; no hardware."""
import math
import unittest

import numpy as np

from algorithms import maze_loop as ml
from algorithms import maze_sim as sim


class TurnBookkeepingTests(unittest.TestCase):
    def test_inner_corner_turns_away_from_right_wall(self):
        c = ml.MazeLoopController("right", sim.sim_gains())
        ranges = {"front": 0.3, "back": 2.0, "left": 1.0, "right": 0.35}
        c.step(ranges, [0, 0], 0.05)
        self.assertEqual((c.front, c.wall, c.net_turns), ("left", "front", 1))

    def test_outer_corner_turns_toward_left_wall(self):
        c = ml.MazeLoopController("left", sim.sim_gains(settle_time=0.0))
        seen = {"front": 3.0, "back": 3.0, "left": 0.35, "right": 1.0}
        gone = dict(seen, left=4.0)
        c.step(seen, [0, 0], 0.05)
        x = 0.0
        while c.state != c.SETTLE and x < 2.0:
            x += 0.02
            c.step(gone, [x, 0], 0.05)
        self.assertEqual((c.front, c.wall, c.net_turns), ("left", "back", -1))
        self.assertGreaterEqual(x, c.g.clear_dist)

    def test_single_bogus_front_reading_does_not_turn(self):
        c = ml.MazeLoopController("right", sim.sim_gains(range_median=3))
        clear = {"front": 1.5, "back": 1.5, "left": 0.6, "right": 0.35}
        for x in (0.0, 0.01, 0.02):
            c.step(clear, [x, 0], 0.05)
        c.step(dict(clear, front=0.05), [0.03, 0], 0.05)
        c.step(clear, [0.04, 0], 0.05)
        self.assertEqual((c.front, c.net_turns), ("front", 0))

    def test_too_close_dropout_still_pushes_away_from_wall(self):
        """Right wall at 0.12 m, then the sensor gives no reading (too close).
        The drone must keep moving away (+y), not toward it."""
        c = ml.MazeLoopController("right", sim.sim_gains(range_median=3))
        near = {"front": 2.0, "back": 2.0, "left": 0.6, "right": 0.12}
        for _ in range(3):
            c.step(near, [0, 0], 1 / 15)
        for _ in range(10):
            v, state = c.step(dict(near, right=None), [0, 0], 1 / 15)
            self.assertGreater(v[1], 0.0)           # away from the right wall
            self.assertNotEqual(state, c.CLEAR)     # not mistaken for a corner

    def test_far_dropout_still_counts_as_clear(self):
        c = ml.MazeLoopController("right", sim.sim_gains(range_median=3))
        far = {"front": 2.0, "back": 2.0, "left": 0.6, "right": 0.9}
        c.step(far, [0, 0], 1 / 15)
        c.step(dict(far, right=None), [0, 0], 1 / 15)
        self.assertEqual(c._raw["right"], ml.BEAM_MAX_RANGE)

    def test_missing_readings_count_as_clear(self):
        c = ml.MazeLoopController("right", sim.sim_gains())
        v, state = c.step({"front": None, "back": 0.0, "left": float("nan"), "right": 0.35},
                          [0, 0], 0.05)
        self.assertEqual(state, c.FOLLOW)
        self.assertGreater(v[0], 0.0)


class CeilingWatchTests(unittest.TestCase):
    def test_single_bogus_reading_does_not_cut(self):
        w = ml.CeilingWatch(0.32)
        self.assertIsNone(w.check(0.05, 0.32))
        self.assertIsNone(w.check(0.6, 0.32))
        self.assertIsNone(w.check(0.05, 0.32))

    def test_sustained_close_ceiling_cuts(self):
        w = ml.CeilingWatch(0.32)
        results = [w.check(0.10, 0.4) for _ in range(3)]
        self.assertIsNone(results[0])
        self.assertIn("ceiling", results[2])

    def test_runaway_climb_cuts_but_invalid_height_does_not(self):
        w = ml.CeilingWatch(0.32)
        self.assertIsNone(w.check(None, 8.19))
        self.assertIsNone(w.check(None, 8.19))
        self.assertIsNone(w.check(None, 8.19))
        results = [w.check(None, 1.20) for _ in range(3)]   # 0.32 + 0.30 + wall height
        self.assertIn("climbed", results[2])

    def test_floor_reappearing_after_an_object_does_not_cut(self):
        """Held 0.36 m above a 0.23 m rocket, the floor then reads ~0.6 m."""
        w = ml.CeilingWatch(0.36, margin=ml.CUT_CLIMB + 0.48)
        self.assertTrue(all(w.check(None, 0.62) is None for _ in range(10)))
        self.assertIn("climbed", [w.check(None, 1.3) for _ in range(3)][2])



class CrashWatchTests(unittest.TestCase):
    def test_flipped_cuts(self):
        w = ml.CrashWatch()
        self.assertIsNone(w.check(170.0, 5.0, 0.3))
        self.assertIsNone(w.check(170.0, 5.0, 0.3))
        self.assertIn("tilted", w.check(170.0, 5.0, 0.3))

    def test_brief_low_reading_over_an_object_does_not_cut(self):
        w = ml.CrashWatch()
        results = [w.check(2.0, 1.0, 0.05) for _ in range(5)] + [w.check(2.0, 1.0, 0.3)]
        self.assertTrue(all(r is None for r in results))
        self.assertIsNone(w.check(None, None, None))

    def test_sitting_on_the_ground_cuts(self):
        w = ml.CrashWatch()
        results = [w.check(3.0, 2.0, 0.02) for _ in range(10)]
        self.assertIn("down-range", results[-1])


class DropSoftenerTests(unittest.TestCase):
    def test_floor_falling_away_is_lowered_slowly(self):
        s = ml.DropSoftener(rate=0.08)
        dt = 1 / 15
        s.update(0.32, 0.32, dt)                       # over the rocket top
        first = s.update(0.55, 0.32, dt)               # off the end: floor
        self.assertEqual(first, 0.0)                   # one reading: no lift yet
        lifted = s.update(0.55, 0.32, dt)
        self.assertGreater(lifted, 0.20)               # target follows the jump
        drop = []
        for _ in range(60):
            drop.append(-s.update(0.32 + s.offset, 0.32, dt))
        self.assertLessEqual(max(drop), 0.08 * dt + 1e-9)    # gentle way down
        self.assertLess(s.offset, 0.02)

    def test_single_spike_does_not_lift(self):
        s = ml.DropSoftener()
        s.update(2.5, 0.32, 0.05)
        s.update(0.32, 0.32, 0.05)
        self.assertEqual(s.offset, 0.0)

    def test_edge_flicker_does_not_bob(self):
        s = ml.DropSoftener()
        for _ in range(2):
            s.update(0.55, 0.32, 0.05)                 # floor
        s.update(0.32, 0.32, 0.05)                     # rocket again
        self.assertLess(s.offset, 0.02)                # raise taken back out
        self.assertGreaterEqual(s.offset, 0.0)

class ObstacleTests(unittest.TestCase):
    def run_scenario(self, name, **kw):
        _, world, start, side = sim.SCENARIOS[name]()
        gains = sim.sim_gains(range_median=3, **sim.SCENARIO_GAINS.get(name, {}))
        return sim.simulate(world, start, side, gains, **kw)

    def test_every_obstacle_scenario_laps_without_touching(self):
        for name in sim.OBSTACLE_SCENARIOS:
            with self.subTest(name):
                log = self.run_scenario(name)
                self.assertTrue(log["finished"], log["reason"])
                self.assertLess(log["final_error"], 0.15)
                self.assertGreater(log["clearance"].min(), 0.08)

    def test_low_box_is_flown_over_without_climbing(self):
        log = self.run_scenario("obs_low")
        self.assertFalse(log["climbed"])
        self.assertGreater(log["z"].max(), 0.40)   # height hold rode over it

    def test_blocked_corridor_is_climbed(self):
        log = self.run_scenario("obs_span")
        self.assertTrue(log["climbed"])
        self.assertEqual(log["net_turns"], 4)      # went over, not back

    def test_too_tall_blocker_turns_back_and_stays_low(self):
        log = self.run_scenario("obs_tall_span")
        self.assertTrue(log["climbed"])            # tried
        self.assertLess(log["z"].max(), 0.32 + 0.15 + 0.03)   # within max_climb

    def test_climb_continues_without_side_wall_when_wall_height_known(self):
        """As in flight: blocked just after rounding a corner, before the
        wall beside it is back in view. With --wall-height it must keep
        climbing, not give up and turn back."""
        for cap, expected in ((0.36, ml.MazeLoopController.CLIMB),
                              (None, ml.MazeLoopController.DESCEND)):
            with self.subTest(max_altitude=cap):
                c = ml.MazeLoopController("right", sim.sim_gains(max_altitude=cap))
                blocked = {"front": 0.3, "back": 2.0, "left": 0.3, "right": 0.35, "up": 1.3}
                c.step(blocked, [0, 0], 1 / 15, z=0.30)
                self.assertEqual(c.state, c.CLIMB)
                _, state = c.step(dict(blocked, right=2.0), [0, 0], 1 / 15, z=0.31)
                self.assertEqual(state, expected)
                if expected == c.CLIMB:
                    self.assertGreater(c.vz, 0.0)

    def test_no_height_means_no_climbing(self):
        c = ml.MazeLoopController("right", sim.sim_gains())
        r = {"front": 0.3, "back": 2.0, "left": 0.35, "right": 0.3}
        c.step(r, [0, 0], 0.05)
        self.assertEqual(c.state, c.SETTLE)        # turned, did not climb
        self.assertEqual(c.vz, 0.0)


class LapTests(unittest.TestCase):
    def test_every_scenario_completes_one_lap_near_start(self):
        for name, make in sim.SCENARIOS.items():
            if name in sim.OBSTACLE_SCENARIOS:
                continue
            with self.subTest(name):
                _, world, start, side = make()
                log = sim.simulate(world, start, side)
                self.assertTrue(log["finished"], log["reason"])
                self.assertEqual(abs(log["net_turns"]), 4)
                self.assertLess(log["final_error"], 0.15)
                self.assertGreater(log["clearance"].min(), 0.15)

    def test_range_landmark_used_near_end_wall(self):
        _, world, start, side = sim.scenario_near_end()
        log = sim.simulate(world, start, side, odom_scale=0.05)
        self.assertEqual(log["landmark"][0], "front")
        self.assertLess(log["final_error"], 0.1)   # despite 5% odometry error

    def test_grazing_side_wall_is_not_a_landmark(self):
        _, world, start, side = sim.scenario_ring_outer()
        log = sim.simulate(world, start, side, yaw=math.radians(4))
        self.assertEqual(log["landmark"][0], "odometry")

    def test_going_back_and_forth_is_not_a_lap(self):
        """Fly 1.2 m backwards and return along the same line: no area."""
        c = ml.MazeLoopController("right", sim.sim_gains(min_lap_path=0.5))
        ranges = {"front": 0.6, "back": 2.0, "left": 0.6, "right": 0.35}
        xs = list(np.linspace(0, -1.2, 60)) + list(np.linspace(-1.2, 0.2, 70))
        for x in xs:
            _, state = c.step(ranges, [x, 0.01 * math.sin(7 * x)], 1 / 15)
        self.assertNotIn(state, (c.RETURN, c.DONE))
        self.assertIsNone(c._closed_at)

    def test_confusion_at_first_corner_still_stops_at_start(self):
        """As seen in flight: it reverses early, then recovers. Turn counting
        was fooled by this; the enclosed-area check must not be."""
        for name in ("ring_outer", "near_end"):
            with self.subTest(name):
                _, world, start, side = sim.SCENARIOS[name]()
                original = ml.MazeLoopController.step
                calls = {"n": 0}

                def confused(self, *a, **k):
                    calls["n"] += 1
                    if calls["n"] in (30, 60):   # reverse ~2 s in, recover ~2 s later
                        self._turn(True, np.asarray(a[1], dtype=float))
                        self._turn(True, np.asarray(a[1], dtype=float))
                    return original(self, *a, **k)

                ml.MazeLoopController.step = confused
                try:
                    log = sim.simulate(world, start, side)
                finally:
                    ml.MazeLoopController.step = original
                self.assertTrue(log["finished"], log["reason"])
                self.assertLess(log["final_error"], 0.3)

    def test_lap_ending_on_takeoff_line_after_seeking_wall_stops(self):
        """As in flight: took off 0.5 m from the wall, sought it, turned at
        once, and came back along the takeoff line itself."""
        c = ml.MazeLoopController("right", sim.sim_gains(min_lap_path=0.5))
        c.step({"front": 2.0, "back": 2.0, "left": 2.0, "right": 2.0}, [0, 0], 0.05)
        c.start = np.array([0.0, 0.0])
        c._line_ref = np.array([0.0, -0.52])
        c._closed_at = 1.0
        c.path_length = 6.0
        c.travel = c._start_travel
        c.landmark = ("odometry", 0.0)
        self.assertTrue(c._back_at_start(dict.fromkeys(ml.AXES, 2.0), np.array([0.21, 0.03]), 0.0))
        self.assertFalse(c._back_at_start(dict.fromkeys(ml.AXES, 2.0), np.array([0.21, 0.60]), 0.0))

    def test_blocked_at_start_on_finishing_leg_stops(self):
        """As in flight: it took off near the wall behind it, came back
        heading toward that wall, and turned 4 cm short of the takeoff point
        (odometry) without the range ever reaching the takeoff reading."""
        for landmark in (("odometry", 0.0), ("back", 0.25)):
            with self.subTest(landmark=landmark[0]):
                c = ml.MazeLoopController("right", sim.sim_gains(range_median=3))
                c.step({"front": 2.0, "back": 2.0, "left": 2.0, "right": 0.3}, [0, 0], 0.05)
                c._closed_at, c.path_length = 1.0, 6.0
                c.travel = (c._start_travel + 2) % 4          # heading back
                c.landmark = landmark
                r = {"front": 1.0, "back": 1.0, "left": 0.3, "right": 1.0}
                self.assertFalse(c._back_at_start(r, np.array([0.04, -0.03]), 0.0))
                r["back"] = 0.30                               # wall ahead, inside turn distance
                self.assertTrue(c._back_at_start(r, np.array([0.04, -0.03]), 0.0))
                self.assertFalse(c._back_at_start(r, np.array([0.70, -0.03]), 0.0))  # too early

    def test_lap_flown_the_other_way_round_stops_at_start(self):
        """As in flight: it turns back at a tight spot and never recovers,
        circling the other way. It must still stop at takeoff."""
        for name in ("ring_outer", "near_end"):
            with self.subTest(name):
                _, world, start, side = sim.SCENARIOS[name]()
                original = ml.MazeLoopController.step
                calls = {"n": 0}

                def reverse(self, *a, **k):
                    calls["n"] += 1
                    if calls["n"] == 30:
                        self._turn(True, np.asarray(a[1], dtype=float))
                        self._turn(True, np.asarray(a[1], dtype=float))
                    return original(self, *a, **k)

                ml.MazeLoopController.step = reverse
                try:
                    log = sim.simulate(world, start, side)
                finally:
                    ml.MazeLoopController.step = original
                self.assertTrue(log["finished"], log["reason"])
                self.assertLess(log["final_error"], 0.3)

    def test_noisy_runs_do_not_collide(self):
        rng = np.random.default_rng(11)
        for k in range(10):
            name = list(sim.SCENARIOS)[k % len(sim.SCENARIOS)]
            _, world, start, side = sim.SCENARIOS[name]()
            log = sim.simulate(world, start, side, sim.sim_gains(range_median=3),
                              range_noise=0.03, sensor_delay=0.15,
                              odom_scale=rng.uniform(-0.05, 0.05), odom_walk=0.02,
                              yaw=math.radians(rng.uniform(-4, 4)), seed=k)
            self.assertFalse(log["collided"], name)


if __name__ == "__main__":
    unittest.main()
