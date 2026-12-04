"""Simulation regressions for maze_loop; no radio or hardware access."""
import math
import unittest

import numpy as np

from algorithms import maze_loop as ml


class TurnBookkeepingTests(unittest.TestCase):
    def test_inner_corner_turns_away_from_right_wall(self):
        c = ml.MazeLoopController("right")
        ranges = {"front": 0.3, "back": 2.0, "left": 1.0, "right": 0.35}
        c.step(ranges, [0, 0], 0.05)
        self.assertEqual((c.front, c.wall, c.net_turns), ("left", "front", 1))

    def test_outer_corner_turns_toward_left_wall(self):
        c = ml.MazeLoopController("left", ml.MazeGains(settle_time=0.0))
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
        c = ml.MazeLoopController("right", ml.MazeGains.flight())
        clear = {"front": 1.5, "back": 1.5, "left": 0.6, "right": 0.35}
        for x in (0.0, 0.01, 0.02):
            c.step(clear, [x, 0], 0.05)
        c.step(dict(clear, front=0.05), [0.03, 0], 0.05)
        c.step(clear, [0.04, 0], 0.05)
        self.assertEqual((c.front, c.net_turns), ("front", 0))

    def test_missing_readings_count_as_clear(self):
        c = ml.MazeLoopController("right")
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
        results = [w.check(None, 0.70) for _ in range(3)]
        self.assertIn("climbed", results[2])


class LapTests(unittest.TestCase):
    def test_every_scenario_completes_one_lap_near_start(self):
        for name, make in ml.SCENARIOS.items():
            with self.subTest(name):
                _, world, start, side = make()
                log = ml.simulate(world, start, side)
                self.assertTrue(log["finished"], log["reason"])
                self.assertEqual(abs(log["net_turns"]), 4)
                self.assertLess(log["final_error"], 0.15)
                self.assertGreater(log["clearance"].min(), 0.15)

    def test_range_landmark_used_near_end_wall(self):
        _, world, start, side = ml.scenario_near_end()
        log = ml.simulate(world, start, side, odom_scale=0.05)
        self.assertEqual(log["landmark"][0], "front")
        self.assertLess(log["final_error"], 0.1)   # despite 5% odometry error

    def test_grazing_side_wall_is_not_a_landmark(self):
        _, world, start, side = ml.scenario_ring_outer()
        log = ml.simulate(world, start, side, yaw=math.radians(4))
        self.assertEqual(log["landmark"][0], "odometry")

    def test_going_back_and_forth_is_not_a_lap(self):
        """Fly 1.2 m backwards and return along the same line: no area."""
        c = ml.MazeLoopController("right", ml.MazeGains(min_lap_path=0.5))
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
                _, world, start, side = ml.SCENARIOS[name]()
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
                    log = ml.simulate(world, start, side)
                finally:
                    ml.MazeLoopController.step = original
                self.assertTrue(log["finished"], log["reason"])
                self.assertLess(log["final_error"], 0.3)

    def test_lap_flown_the_other_way_round_stops_at_start(self):
        """As in flight: it turns back at a tight spot and never recovers,
        circling the other way. It must still stop at takeoff."""
        for name in ("ring_outer", "near_end"):
            with self.subTest(name):
                _, world, start, side = ml.SCENARIOS[name]()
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
                    log = ml.simulate(world, start, side)
                finally:
                    ml.MazeLoopController.step = original
                self.assertTrue(log["finished"], log["reason"])
                self.assertLess(log["final_error"], 0.3)

    def test_noisy_runs_do_not_collide(self):
        rng = np.random.default_rng(11)
        for k in range(10):
            name = list(ml.SCENARIOS)[k % len(ml.SCENARIOS)]
            _, world, start, side = ml.SCENARIOS[name]()
            log = ml.simulate(world, start, side, ml.MazeGains.flight(),
                              range_noise=0.03, sensor_delay=0.15,
                              odom_scale=rng.uniform(-0.05, 0.05), odom_walk=0.02,
                              yaw=math.radians(rng.uniform(-4, 4)), seed=k)
            self.assertFalse(log["collided"], name)


if __name__ == "__main__":
    unittest.main()
