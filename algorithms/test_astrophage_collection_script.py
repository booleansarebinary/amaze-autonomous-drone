"""Pure planning tests for the team lead's mission script; no hardware."""

import builtins
import importlib.util
import io
import math
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from algorithms import astrophage_collection_script as mission


class GridPointConversionTests(unittest.TestCase):
    def setUp(self):
        # Test settings are temporary in-memory values, not edits to the script.
        settings = patch.multiple(mission, AREA=(0, 2, 0, 2), CELL=0.1)
        settings.start()
        self.addCleanup(settings.stop)

    def test_zero_point_is_at_origin_without_a_half_cell_offset(self):
        self.assertEqual(mission.to_meters((0, 0)), (0.0, 0.0))
        self.assertEqual(mission.to_cell(0.0, 0.0), (0, 0))

    def test_x_and_y_indices_remain_distinct(self):
        x, y = mission.to_meters((3, 2))
        self.assertAlmostEqual(x, 0.3)
        self.assertAlmostEqual(y, 0.2)
        self.assertEqual(mission.to_cell(0.3, 0.2), (3, 2))

    def test_configured_origin_and_spacing_apply_to_both_axes(self):
        with patch.multiple(mission, AREA=(-1, 1, 0.5, 1.5), CELL=0.25):
            self.assertEqual(mission.to_meters((0, 0)), (-1.0, 0.5))
            self.assertEqual(mission.to_meters((3, 2)), (-0.25, 1.0))
            self.assertEqual(mission.to_cell(-0.25, 1.0), (3, 2))

    def test_grid_points_round_trip_across_a_rectangular_area(self):
        with patch.multiple(mission, AREA=(-1, 1, 0.5, 1.5), CELL=0.25):
            for x in range(9):
                for y in range(5):
                    with self.subTest(point=(x, y)):
                        self.assertEqual(
                            mission.to_cell(*mission.to_meters((x, y))), (x, y)
                        )
            self.assertEqual(mission.to_meters((8, 4)), (1.0, 1.5))

    def test_between_point_coordinates_snap_to_nearest_grid_point(self):
        requested = (0.26, 0.34)
        point = mission.to_cell(*requested)
        self.assertEqual(point, (3, 3))
        snapped = mission.to_meters(point)
        self.assertAlmostEqual(snapped[0], 0.3)
        self.assertAlmostEqual(snapped[1], 0.3)
        self.assertNotEqual(snapped, requested)

    def test_exact_halfway_values_use_pythons_current_ties_to_even_rounding(self):
        # Binary-exact spacing makes these genuine ties rather than near-ties.
        with patch.object(mission, "CELL", 0.5):
            self.assertEqual(mission.to_cell(0.25, 0.75), (0, 2))
            self.assertEqual(mission.to_cell(1.25, 1.75), (2, 4))

    def test_negative_world_positions_use_the_configured_origin(self):
        with patch.multiple(mission, AREA=(-1, 1, -2, 0), CELL=0.5):
            self.assertEqual(mission.to_cell(-0.74, -1.24), (1, 2))
            self.assertEqual(mission.to_meters((1, 2)), (-0.5, -1.0))


class CoordinateValidationTests(unittest.TestCase):
    def test_to_cell_rejects_nonfinite_coordinates_on_either_axis(self):
        for x, y in [
            (float("nan"), 0),
            (float("inf"), 0),
            (-float("inf"), 0),
            (0, float("nan")),
            (0, float("inf")),
            (0, -float("inf")),
        ]:
            with self.subTest(x=x, y=y):
                with self.assertRaisesRegex(ValueError, "Coordinates must be finite numbers"):
                    mission.to_cell(x, y)

    def test_to_cell_rejects_non_numeric_values(self):
        for x, y in [(None, 0), ("1", 0), (True, 0)]:
            with self.subTest(x=x, y=y):
                with self.assertRaisesRegex(ValueError, "Coordinates must be finite numbers"):
                    mission.to_cell(x, y)

    def test_plan_rejects_invalid_target_before_search(self):
        with patch.object(mission, "HOME", (0.0, 0.0)), patch.object(mission, "astar") as search:
            with self.assertRaisesRegex(ValueError, "Coordinates must be finite numbers"):
                mission.plan([(float("inf"), 0)], [])
            search.assert_not_called()

    def test_plan_rejects_invalid_home_before_search(self):
        with patch.object(mission, "HOME", (0.0, float("nan"))):
            with patch.object(mission, "astar") as search:
                with self.assertRaisesRegex(ValueError, "Coordinates must be finite numbers"):
                    mission.plan([], [])
                search.assert_not_called()


class GridConfigurationTests(unittest.TestCase):
    def test_spacing_must_be_a_positive_finite_number(self):
        for spacing in [0, -0.1, float("nan"), float("inf"), True, "0.1"]:
            with self.subTest(spacing=spacing), patch.object(mission, "CELL", spacing):
                with self.assertRaisesRegex(ValueError, "CELL must be a positive finite number"):
                    mission.to_cell(0, 0)
                with self.assertRaisesRegex(ValueError, "CELL must be a positive finite number"):
                    mission.to_meters((0, 0))

    def test_area_must_contain_four_finite_numbers(self):
        for area in [(0, 2, 0), (0, float("inf"), 0, 2), (0, "2", 0, 2), (True, 2, 0, 2)]:
            with self.subTest(area=area), patch.object(mission, "AREA", area):
                with self.assertRaisesRegex(ValueError, "AREA must contain four finite numbers"):
                    mission.to_cell(0, 0)
                with self.assertRaisesRegex(ValueError, "AREA must contain four finite numbers"):
                    mission.to_meters((0, 0))

    def test_area_minimums_must_be_less_than_maximums(self):
        for area in [(2, 0, 0, 2), (0, 2, 2, 0), (0, 0, 0, 2), (0, 2, 0, 0)]:
            with self.subTest(area=area), patch.object(mission, "AREA", area):
                with self.assertRaisesRegex(ValueError, "AREA bounds must increase"):
                    mission.to_cell(0, 0)

    def test_plan_rejects_bad_grid_settings_before_search(self):
        with patch.object(mission, "CELL", 0), patch.object(mission, "astar") as search:
            with self.assertRaisesRegex(ValueError, "CELL must be a positive finite number"):
                mission.plan([], [])
            search.assert_not_called()


class ObstacleConfigurationTests(unittest.TestCase):
    def test_plan_rejects_reversed_or_flat_obstacle_rectangles_before_search(self):
        rectangles = [
            (1.0, 0.0, 0.5, 0.5),
            (0.0, 1.0, 0.5, 0.5),
            (0.5, 0.0, 0.5, 0.5),
            (0.0, 0.5, 0.5, 0.5),
        ]
        for obstacle in rectangles:
            with self.subTest(obstacle=obstacle):
                with patch.object(mission, "HOME", (0.0, 0.0)):
                    with patch.object(mission, "astar") as search:
                        with self.assertRaisesRegex(ValueError, "obstacle.*bounds"):
                            mission.plan([], [obstacle])
                        search.assert_not_called()

    def test_plan_rejects_nonfinite_obstacle_bounds_before_search(self):
        for bad_bound in (float("nan"), float("inf"), -float("inf")):
            obstacle = (0.5, 0.5, bad_bound, 1.0)
            with self.subTest(obstacle=obstacle):
                with patch.object(mission, "HOME", (0.0, 0.0)):
                    with patch.object(mission, "astar") as search:
                        with self.assertRaisesRegex(ValueError, "obstacle.*finite"):
                            mission.plan([], [obstacle])
                        search.assert_not_called()


class RequestedPositionBoundsTests(unittest.TestCase):
    def setUp(self):
        settings = patch.multiple(
            mission, AREA=(0, 1, 0, 1), CELL=0.1, CLEARANCE=0.01, HOME=(0.0, 0.0)
        )
        settings.start()
        self.addCleanup(settings.stop)

    def test_target_outside_area_is_rejected_even_if_rounding_moves_it_inside(self):
        for target in [(-0.02, 0.5), (1.02, 0.5), (0.5, -0.02), (0.5, 1.02)]:
            with self.subTest(target=target):
                with patch.object(mission, "astar") as search:
                    with self.assertRaisesRegex(ValueError, "outside AREA"):
                        mission.plan([target], [])
                    search.assert_not_called()

    def test_home_outside_area_is_rejected_before_search(self):
        for home in [(-0.02, 0.5), (1.02, 0.5), (0.5, -0.02), (0.5, 1.02)]:
            with self.subTest(home=home):
                with patch.object(mission, "HOME", home):
                    with patch.object(mission, "astar") as search:
                        with self.assertRaisesRegex(ValueError, "outside AREA"):
                            mission.plan([], [])
                        search.assert_not_called()


class PointClearanceTests(unittest.TestCase):
    def setUp(self):
        settings = patch.multiple(mission, AREA=(0, 4, 0, 3), CELL=0.25, CLEARANCE=0.375)
        settings.start()
        self.addCleanup(settings.stop)

    def test_inside_edge_near_and_distant_points_against_supplied_rectangles(self):
        obstacle = (1, 1, 2, 2)
        for point in [(6, 6), (4, 6), (3, 6)]:
            with self.subTest(point=point):
                self.assertTrue(mission.is_blocked(point, [obstacle]))
        self.assertFalse(mission.is_blocked((2, 6), [obstacle]))
        self.assertFalse(mission.is_blocked((6, 6), []))
        # A later rectangle still blocks the point when the first is far away.
        self.assertTrue(mission.is_blocked((6, 6), [(3, 2, 4, 3), obstacle]))

    def test_rectangle_corner_uses_straight_line_distance(self):
        # (0.75, 0.75) is sqrt(0.25**2 + 0.25**2) from this rectangle.
        obstacle = (1, 1, 2, 2)
        self.assertTrue(mission.is_blocked((3, 3), [obstacle]))
        with patch.object(mission, "CLEARANCE", 0.3):
            self.assertFalse(mission.is_blocked((3, 3), [obstacle]))


class GridPointSearchTests(unittest.TestCase):
    def setUp(self):
        # Inclusive point indices are x=0..4 and y=0..2 in this example.
        settings = patch.multiple(mission, AREA=(0, 4, 0, 2), CELL=1, CLEARANCE=0.25)
        settings.start()
        self.addCleanup(settings.stop)

    def assert_valid_route(self, route, start, goal, blocked_points, steps):
        self.assertTrue(route, "expected a non-empty route")
        self.assertEqual((route[0], route[-1]), (start, goal))
        self.assertEqual(len(route) - 1, steps)
        for x, y in route:
            self.assertTrue(0 <= x <= 4 and 0 <= y <= 2)
            # Independent expected obstacle points, not the production checker.
            self.assertNotIn((x, y), blocked_points)
        for first, second in zip(route, route[1:]):
            self.assertEqual(abs(first[0] - second[0]) + abs(first[1] - second[1]), 1)

    def test_open_rectangular_map_has_shortest_cardinal_routes(self):
        for start, goal, steps in [((0, 1), (4, 1), 4), ((4, 0), (4, 2), 2)]:
            with self.subTest(start=start, goal=goal):
                route = mission.astar(start, goal, [])
                self.assert_valid_route(route, start, goal, set(), steps)

    def test_single_blocked_point_requires_a_shortest_detour(self):
        obstacle = (1.75, 0.75, 2.25, 1.25)
        route = mission.astar((0, 1), (4, 1), [obstacle])
        self.assert_valid_route(route, (0, 1), (4, 1), {(2, 1)}, steps=6)

    def test_wall_separating_free_endpoints_has_no_route(self):
        obstacle = (1.75, 0, 2.25, 2)
        for start, goal in [((0, 1), (4, 1)), ((4, 1), (0, 1))]:
            with self.subTest(start=start):
                self.assertIsNone(mission.astar(start, goal, [obstacle]))

    def test_same_valid_start_and_goal_returns_one_point(self):
        route = mission.astar((1, 1), (1, 1), [])
        self.assert_valid_route(route, (1, 1), (1, 1), set(), steps=0)


class MapEdgeRouteTests(unittest.TestCase):
    def assert_inside_area(self, point, area):
        x, y = point
        self.assertTrue(
            area[0] <= x <= area[1] and area[2] <= y <= area[3],
            f"waypoint {point} lies outside AREA {area}",
        )

    def test_astar_does_not_detour_beyond_either_map_edge(self):
        # A short detour outside the map must not beat a longer legal detour.
        cases = [
            ((0, 0.26, 0, 0.2), (0.09, 0.09, 0.21, 0.11), (2, 0), (2, 2)),
            ((0, 0.2, 0, 0.26), (0.09, 0.09, 0.11, 0.21), (0, 2), (2, 2)),
        ]
        for area, obstacle, start, goal in cases:
            with self.subTest(area=area):
                with patch.multiple(mission, AREA=area, CELL=0.1, CLEARANCE=0.02):
                    route = mission.astar(start, goal, [obstacle])
                    self.assertIsNotNone(route)
                    self.assertEqual((route[0], route[-1]), (start, goal))
                    for cell in route:
                        self.assert_inside_area(mission.to_meters(cell), area)

    def test_complete_plan_does_not_export_outside_waypoints(self):
        area = (0, 0.26, 0, 0.2)
        obstacle = (0.09, 0.09, 0.21, 0.11)
        with patch.multiple(
            mission, AREA=area, CELL=0.1, CLEARANCE=0.02, HOME=(0.2, 0.0)
        ):
            legs = mission.plan([(0.2, 0.2)], [obstacle])
            self.assertEqual([stop for stop, _ in legs], [(0.2, 0.2), (0.2, 0.0)])
            for _, waypoints in legs:
                for point in waypoints:
                    self.assert_inside_area(point, area)


class ContinuousSegmentTests(unittest.TestCase):
    def assert_route_avoids_rectangle(self, legs, home, obstacle):
        x_min, y_min, x_max, y_max = obstacle
        start = home
        for stop, waypoints in legs:
            self.assertTrue(waypoints, f"expected a route to {stop}")
            for end in waypoints:
                if start[1] == end[1]:
                    crosses = (
                        y_min <= start[1] <= y_max
                        and min(start[0], end[0]) <= x_max
                        and max(start[0], end[0]) >= x_min
                    )
                elif start[0] == end[0]:
                    crosses = (
                        x_min <= start[0] <= x_max
                        and min(start[1], end[1]) <= y_max
                        and max(start[1], end[1]) >= y_min
                    )
                else:
                    self.fail(f"diagonal shortcut from {start} to {end}")
                self.assertFalse(crosses, f"segment {start} to {end} crosses {obstacle}")
                start = end

    def test_plan_detours_around_thin_obstacle_between_grid_points(self):
        cases = [
            ((0, 2, 0, 1), (2.0, 0.0), (0.45, -0.05, 0.55, 0.05)),
            ((0, 1, 0, 2), (0.0, 2.0), (-0.05, 0.45, 0.05, 0.55)),
        ]
        for area, target, obstacle in cases:
            with self.subTest(target=target):
                with patch.multiple(
                    mission, AREA=area, CELL=1, CLEARANCE=0.1, HOME=(0.0, 0.0)
                ):
                    legs = mission.plan([target], [obstacle])
                    self.assertEqual([stop for stop, _ in legs], [target, (0.0, 0.0)])
                    self.assert_route_avoids_rectangle(legs, (0.0, 0.0), obstacle)

    def test_plan_reports_no_path_when_thin_barrier_spans_the_map(self):
        barrier = (0.45, -0.1, 0.55, 1.1)
        with patch.multiple(
            mission, AREA=(0, 2, 0, 1), CELL=1, CLEARANCE=0.1, HOME=(0.0, 0.0)
        ):
            with self.assertRaisesRegex(SystemExit, "No path"):
                mission.plan([(2.0, 0.0)], [barrier])

    def assert_route_keeps_clearance(self, legs, home, obstacle, clearance):
        x_min, y_min, x_max, y_max = obstacle
        start = home
        for _, waypoints in legs:
            for end in waypoints:
                if start[1] == end[1]:
                    low, high = sorted((start[0], end[0]))
                    gap_x = max(x_min - high, low - x_max, 0)
                    gap_y = max(y_min - start[1], start[1] - y_max, 0)
                elif start[0] == end[0]:
                    low, high = sorted((start[1], end[1]))
                    gap_x = max(x_min - start[0], start[0] - x_max, 0)
                    gap_y = max(y_min - high, low - y_max, 0)
                else:
                    self.fail(f"diagonal shortcut from {start} to {end}")
                distance_squared = gap_x * gap_x + gap_y * gap_y
                # Allow floating-point rounding at an exactly clear segment.
                self.assertGreaterEqual(
                    distance_squared + 1e-12, clearance * clearance,
                    f"segment {start} to {end} is too close to {obstacle}",
                )
                start = end

    def test_plan_detours_when_segment_only_violates_clearance(self):
        cases = [
            ((0, 2, 0, 1), (2.0, 0.0), (0.45, 0.15, 0.55, 0.25)),
            ((0, 1, 0, 2), (0.0, 2.0), (0.15, 0.45, 0.25, 0.55)),
        ]
        for area, target, obstacle in cases:
            with self.subTest(target=target):
                with patch.multiple(
                    mission, AREA=area, CELL=1, CLEARANCE=0.2, HOME=(0.0, 0.0)
                ):
                    legs = mission.plan([target], [obstacle])
                    self.assert_route_keeps_clearance(legs, (0.0, 0.0), obstacle, 0.2)

    def test_plan_reports_no_path_when_only_clearance_closes_corridor(self):
        barrier = (0.45, 0.25, 0.55, 0.75)
        with patch.multiple(
            mission, AREA=(0, 2, 0, 1), CELL=1, CLEARANCE=0.3, HOME=(0.0, 0.0)
        ):
            with self.assertRaisesRegex(SystemExit, "No path"):
                mission.plan([(2.0, 0.0)], [barrier])


class CornerReductionTests(unittest.TestCase):
    def setUp(self):
        settings = patch.multiple(mission, AREA=(0, 4, 0, 3), CELL=1)
        settings.start()
        self.addCleanup(settings.stop)

    def test_straight_runs_keep_only_the_final_point_in_each_direction(self):
        for path, expected in [
            ([(0, 1), (1, 1), (2, 1)], [(2, 1)]),
            ([(2, 1), (1, 1), (0, 1)], [(0, 1)]),
            ([(1, 0), (1, 1), (1, 2)], [(1, 2)]),
            ([(1, 2), (1, 1), (1, 0)], [(1, 0)]),
        ]:
            with self.subTest(path=path):
                self.assertEqual(mission.corners(path), expected)

    def test_multiple_turns_and_final_point_are_retained_in_order(self):
        path = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1)]
        self.assertEqual(mission.corners(path), [(2, 0), (2, 2), (0, 2), (0, 1)])

    def test_one_step_path_omits_start_and_keeps_destination(self):
        self.assertEqual(mission.corners([(1, 1), (2, 1)]), [(2, 1)])

    def test_one_point_path_has_no_movement_commands(self):
        self.assertEqual(mission.corners([(2, 1)]), [])

    def test_retained_points_use_configured_origin_and_spacing(self):
        with patch.multiple(mission, AREA=(-1, 0, 0.5, 1.5), CELL=0.25):
            path = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)]
            self.assertEqual(mission.corners(path), [(-0.5, 0.5), (-0.5, 1.0)])


class CompletePlanTests(unittest.TestCase):
    def setUp(self):
        settings = patch.multiple(
            mission, AREA=(0, 3, 0, 2), HOME=(0.0, 0.0), CELL=1, CLEARANCE=0.25
        )
        settings.start()
        self.addCleanup(settings.stop)

    def test_supplied_targets_are_visited_in_order_then_home(self):
        targets = [(1, 0), (1, 1)]
        legs = mission.plan(targets, [])

        self.assertEqual([stop for stop, _ in legs], targets + [(0.0, 0.0)])
        self.assertEqual(legs[0][1], [(1, 0)])
        self.assertEqual(legs[1][1], [(1, 1)])
        self.assertEqual(legs[2][1][-1], (0, 0))
        self.assertEqual(targets, [(1, 0), (1, 1)])

    def test_no_targets_produces_only_an_empty_home_leg(self):
        self.assertEqual(mission.plan([], []), [((0.0, 0.0), [])])

    def test_blocked_target_reports_which_stop_failed(self):
        with self.assertRaisesRegex(SystemExit, r"Target \(1, 0\).*too close"):
            mission.plan([(1, 0)], [(0.9, -0.1, 1.1, 0.1)])

    def test_blocked_home_is_rejected(self):
        with self.assertRaisesRegex(SystemExit, r"Target \(0\.0, 0\.0\).*too close"):
            mission.plan([], [(-0.1, -0.1, 0.1, 0.1)])

    def test_unreachable_target_reports_no_path(self):
        wall = (1.75, 0, 2.25, 2)
        with self.assertRaisesRegex(SystemExit, r"No path to \(3, 0\)"):
            mission.plan([(3, 0)], [wall])


class WaypointVelocityTests(unittest.TestCase):
    def setUp(self):
        settings = patch.multiple(mission, AREA=(0, 2, 0, 2), CLEARANCE=0.1)
        settings.start()
        self.addCleanup(settings.stop)

    def test_segment_end_requests_zero_velocity(self):
        self.assertEqual(
            mission.waypoint_velocity((1.5, 1.0), ((0.5, 1.0), (1.5, 1.0)), [], 1.0, 0.3),
            (0.0, 0.0),
        )

    def test_zero_length_segment_does_not_request_movement(self):
        self.assertEqual(
            mission.waypoint_velocity((0.7, 1.1), ((1.0, 1.0), (1.0, 1.0)), [], 1.0, 0.3),
            (0.0, 0.0),
        )

    def test_request_uses_only_the_active_segment_axis(self):
        cases = [
            ((0.7, 1.1), ((0.5, 1.0), (1.5, 1.0)), (0.3, 0.0)),
            ((1.3, 0.9), ((1.5, 1.0), (0.5, 1.0)), (-0.3, 0.0)),
            ((1.1, 0.7), ((1.0, 0.5), (1.0, 1.5)), (0.0, 0.3)),
            ((0.9, 1.3), ((1.0, 1.5), (1.0, 0.5)), (0.0, -0.3)),
        ]
        for position, segment, expected in cases:
            with self.subTest(segment=segment):
                self.assertEqual(
                    mission.waypoint_velocity(position, segment, [], 1.0, 0.3), expected
                )

    def test_unsafe_position_or_segment_endpoint_rejects_travel(self):
        segment = ((0.5, 1.0), (1.5, 1.0))
        with self.assertRaisesRegex(ValueError, "boundary"):
            mission.waypoint_velocity((0.05, 1.0), segment, [], 1.0, 0.3)
        with self.assertRaisesRegex(ValueError, "obstacle"):
            mission.waypoint_velocity(
                (0.7, 1.0), segment, [(0.65, 0.95, 0.75, 1.05)], 1.0, 0.3
            )
        with self.assertRaisesRegex(ValueError, "boundary"):
            mission.waypoint_velocity(
                (0.7, 1.0), ((0.5, 1.0), (1.95, 1.0)), [], 1.0, 0.3
            )
        with self.assertRaisesRegex(ValueError, "obstacle"):
            mission.waypoint_velocity(
                (0.7, 1.0), segment, [(1.45, 0.95, 1.55, 1.05)], 1.0, 0.3
            )

    def test_diagonal_segment_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "horizontal or vertical"):
            mission.waypoint_velocity(
                (0.7, 0.7), ((0.5, 0.5), (1.5, 1.5)), [], 1.0, 0.3
            )

    def test_invalid_measurements_or_settings_do_not_produce_a_request(self):
        segment = ((0.5, 1.0), (1.5, 1.0))
        cases = [
            ((float("nan"), 1.0), segment, 1.0, 0.3),
            ((0.7, 1.0), ((0.5, 1.0), (float("inf"), 1.0)), 1.0, 0.3),
            ((0.7, 1.0), segment, 0.0, 0.3),
            ((0.7, 1.0), segment, 1.0, -0.3),
        ]
        for position, active_segment, gain, max_speed in cases:
            with self.subTest(position=position, segment=active_segment):
                with self.assertRaises(ValueError):
                    mission.waypoint_velocity(position, active_segment, [], gain, max_speed)


class SegmentPositionErrorTests(unittest.TestCase):
    def assert_error(self, position, segment, expected):
        actual = mission.segment_position_error(position, segment)
        for component, wanted in zip(actual, expected):
            self.assertAlmostEqual(component, wanted)

    def test_horizontal_segment_reports_sideways_error_with_direction(self):
        segment = ((0.5, 1.0), (1.5, 1.0))
        self.assert_error((0.7, 1.2), segment, (0.0, -0.2))
        self.assert_error((0.7, 0.8), segment, (0.0, 0.2))
        self.assert_error((1.0, 1.0), segment, (0.0, 0.0))

    def test_vertical_segment_reports_sideways_error_with_direction(self):
        segment = ((1.0, 0.5), (1.0, 1.5))
        self.assert_error((1.2, 0.7), segment, (-0.2, 0.0))
        self.assert_error((0.8, 0.7), segment, (0.2, 0.0))
        self.assert_error((1.2, 0.7), ((1.0, 1.5), (1.0, 0.5)), (-0.2, 0.0))

    def test_past_an_endpoint_error_points_back_to_the_finite_segment(self):
        self.assert_error((1.8, 1.2), ((0.5, 1.0), (1.5, 1.0)), (-0.3, -0.2))
        self.assert_error((1.2, 0.2), ((1.0, 1.5), (1.0, 0.5)), (-0.2, 0.3))

    def test_zero_length_segment_uses_its_only_point(self):
        self.assert_error((1.2, 0.8), ((1.0, 1.0), (1.0, 1.0)), (-0.2, 0.2))

    def test_invalid_measurement_or_segment_is_rejected(self):
        segment = ((0.5, 1.0), (1.5, 1.0))
        cases = [
            ((float("nan"), 1.0), segment),
            ((1.0, None), segment),
            ((1.0, 1.0), ((0.5, 1.0), (float("inf"), 1.0))),
            ((1.0, 1.0), ((0.5, 1.0), (1.5, 1.2))),
            ((1.0,), segment),
            ((-1e308, 1.0), ((1e308, 1.0), (1e308, 1.0))),
        ]
        for position, active_segment in cases:
            with self.subTest(position=position, segment=active_segment):
                with self.assertRaises(ValueError):
                    mission.segment_position_error(position, active_segment)


class CorrectedVelocityTests(unittest.TestCase):
    def assert_velocity(self, requested, error, gain, limit, expected):
        actual = mission.corrected_velocity(requested, error, gain, limit)
        for component, wanted in zip(actual, expected):
            self.assertAlmostEqual(component, wanted)

    def test_corrects_both_sides_of_a_horizontal_route(self):
        route = mission.waypoint_velocity(
            (0.7, 1.2), ((0.5, 1.0), (1.5, 1.0)), [], 1.0, 0.3
        )
        above = mission.segment_position_error((0.7, 1.2), ((0.5, 1.0), (1.5, 1.0)))
        below = mission.segment_position_error((0.7, 0.8), ((0.5, 1.0), (1.5, 1.0)))
        self.assert_velocity(route, above, 0.5, 0.5, (0.3, -0.1))
        self.assert_velocity(route, below, 0.5, 0.5, (0.3, 0.1))

    def test_corrects_vertical_route_and_endpoint_overshoot(self):
        self.assert_velocity((0.0, -0.2), (-0.2, 0.0), 0.5, 0.5, (-0.1, -0.2))
        error = mission.segment_position_error((1.8, 1.2), ((0.5, 1.0), (1.5, 1.0)))
        self.assert_velocity((0.0, 0.0), error, 0.5, 0.5, (-0.15, -0.1))

    def test_no_position_error_preserves_route_request(self):
        self.assert_velocity((0.2, 0.0), (0.0, 0.0), 1.0, 0.3, (0.2, 0.0))

    def test_combined_speed_is_limited_without_reversing_direction(self):
        actual = mission.corrected_velocity((0.3, 0.0), (0.0, -0.4), 1.0, 0.3)
        self.assertAlmostEqual(math.hypot(*actual), 0.3)
        self.assertGreater(actual[0], 0.0)
        self.assertLess(actual[1], 0.0)

    def test_invalid_inputs_are_rejected(self):
        cases = [
            ((float("nan"), 0.0), (0.0, 0.0), 1.0, 0.3),
            ((0.1, 0.0), (None, 0.0), 1.0, 0.3),
            ((0.1,), (0.0, 0.0), 1.0, 0.3),
            ((0.1, 0.0), (0.0, 0.0), 0.0, 0.3),
            ((0.1, 0.0), (0.0, 0.0), 1.0, -0.3),
            ((1e308, 0.0), (1e308, 0.0), 2.0, 0.3),
            ((1.5e308, 1.5e308), (0.0, 0.0), 1.0, 0.3),
        ]
        for route, error, gain, limit in cases:
            with self.subTest(route=route, error=error, gain=gain, limit=limit):
                with self.assertRaises(ValueError):
                    mission.corrected_velocity(route, error, gain, limit)


class WorldVelocityCommandTests(unittest.TestCase):
    def test_sends_corrected_map_velocity_in_estimator_axes(self):
        cf = SimpleNamespace(commander=MagicMock())
        request = mission.corrected_velocity((0.2, 0.0), (0.0, 0.1), 0.5, 0.3)

        mission.send_map_velocity(cf, request, 0.03)

        cf.commander.send_velocity_world_setpoint.assert_called_once()
        vx, vy, vz, yawrate = cf.commander.send_velocity_world_setpoint.call_args.args
        self.assertAlmostEqual(vx, 0.2)
        self.assertAlmostEqual(vy, -0.05)
        self.assertAlmostEqual(vz, 0.03)
        self.assertEqual(yawrate, 0.0)
        cf.commander.send_stop_setpoint.assert_not_called()
        cf.commander.send_hover_setpoint.assert_not_called()

    def test_invalid_request_never_calls_commander(self):
        for velocity, vertical_velocity in [
            ((float("nan"), 0.0), 0.0),
            ((0.1, 0.0), float("inf")),
            ((0.1,), 0.0),
            ((True, 0.0), 0.0),
            ((mission.SPEED + 0.01, 0.0), 0.0),
            ((0.0, 0.0), mission.SPEED + 0.01),
        ]:
            with self.subTest(velocity=velocity, vertical_velocity=vertical_velocity):
                cf = SimpleNamespace(commander=MagicMock())
                with self.assertRaises(ValueError):
                    mission.send_map_velocity(cf, velocity, vertical_velocity)
                cf.commander.send_velocity_world_setpoint.assert_not_called()


class MeasuredSegmentFollowerTests(unittest.TestCase):
    def test_fresh_off_route_pose_sends_corrective_velocity(self):
        cf = SimpleNamespace(commander=MagicMock())
        samples = iter([
            (100, 0.0, (0.7, 1.2, 0.3)),
            (200, 0.1, (0.8, 1.1, 0.3)),
            (300, 0.2, (1.0, 1.0, 0.3)),
            (400, 0.3, (1.0, 1.0, 0.3)),
            (500, 0.4, (1.0, 1.0, 0.3)),
            (600, 0.5, (1.0, 1.0, 0.3)),
            (700, 0.6, (1.0, 1.0, 0.3)),
            (800, 0.7, (1.0, 1.0, 0.3)),
        ])
        latest = [None]
        clock = [0.0]

        def read_sample():
            try:
                latest[0] = next(samples)
            except StopIteration:
                pass
            return latest[0]

        def sleep(seconds):
            clock[0] += seconds

        mission.follow_segment(
            cf, ((0.5, 1.0), (1.0, 1.0)), [], read_sample,
            clock=lambda: clock[0], pause=sleep,
        )
        sent = [call.args for call in cf.commander.send_velocity_world_setpoint.call_args_list]
        self.assertTrue(any(vx > 0 and vy > 0 for vx, vy, _, _ in sent))
        self.assertTrue(all(math.hypot(vx, vy) <= mission.SPEED + 1e-12 for vx, vy, _, _ in sent))

    def test_unsafe_or_stale_pose_prevents_travel(self):
        for sample in [
            (1, 0.0, (0.7, 0.01, 0.3)),
            (1, -1.0, (0.7, 1.0, 0.3)),
        ]:
            with self.subTest(sample=sample):
                cf = SimpleNamespace(commander=MagicMock())
                with self.assertRaises(RuntimeError):
                    mission.follow_segment(
                        cf, ((0.5, 1.0), (1.0, 1.0)), [],
                        lambda: sample, clock=lambda: 0.0, pause=lambda _: None,
                    )
                cf.commander.send_velocity_world_setpoint.assert_not_called()

    def test_route_segment_crossing_a_wall_is_rejected_before_commands(self):
        cf = SimpleNamespace(commander=MagicMock())
        obstacle = [(0.7, 0.9, 0.8, 1.1)]
        clock = [0.0]
        with self.assertRaisesRegex(RuntimeError, "route segment lacks mapped clearance"):
            mission.follow_segment(
                cf, ((0.5, 1.0), (1.0, 1.0)), obstacle,
                lambda: (100, 0.0, (0.5, 1.0, 0.3)),
                clock=lambda: clock[0],
                pause=lambda seconds: clock.__setitem__(0, clock[0] + seconds),
            )
        cf.commander.send_velocity_world_setpoint.assert_not_called()

    def test_out_of_order_second_pose_never_starts_travel(self):
        cf = SimpleNamespace(commander=MagicMock())
        samples = iter([(200, 0.0, (0.7, 1.0, 0.3)),
                        (100, 0.1, (0.8, 1.0, 0.3))])
        clock = [0.0]
        with self.assertRaisesRegex(RuntimeError, "out of order"):
            mission.follow_segment(
                cf, ((0.5, 1.0), (1.0, 1.0)), [], lambda: next(samples),
                clock=lambda: clock[0], pause=lambda seconds: clock.__setitem__(0, clock[0] + seconds),
            )
        cf.commander.send_velocity_world_setpoint.assert_not_called()

    def test_target_pause_keeps_sending_feedback_until_duration_finishes(self):
        cf = SimpleNamespace(commander=MagicMock())
        clock = [0.0]

        def read_sample():
            return (round(clock[0] * 1000), clock[0], (1.0, 1.0, 0.3))

        mission.follow_segment(
            cf, ((1.0, 1.0), (1.0, 1.0)), [], read_sample,
            clock=lambda: clock[0],
            pause=lambda seconds: clock.__setitem__(0, clock[0] + seconds),
            minimum_duration=0.5,
        )
        self.assertGreaterEqual(clock[0], 0.5)
        self.assertGreaterEqual(cf.commander.send_velocity_world_setpoint.call_count, 4)


class VelocityComparisonTests(unittest.TestCase):
    def test_matching_velocities_have_no_error(self):
        self.assertEqual(mission.velocity_error((0.2, -0.1), (0.2, -0.1)), (0.0, 0.0))

    def test_comparison_keeps_both_axes_and_direction(self):
        # Requested minus measured: a positive value asks for more speed.
        self.assertAlmostEqual(mission.velocity_error((0.1, 0.0), (0.3, 0.0))[0], 0.2)
        self.assertAlmostEqual(mission.velocity_error((0.4, 0.0), (0.3, 0.0))[0], -0.1)
        self.assertAlmostEqual(mission.velocity_error((-0.1, 0.0), (-0.3, 0.0))[0], -0.2)
        self.assertEqual(mission.velocity_error((0.3, 0.1), (0.3, 0.0)), (0.0, -0.1))

    def test_invalid_or_unrepresentable_velocity_is_rejected(self):
        cases = [
            ((float("nan"), 0.0), (0.0, 0.0)),
            ((0.0, 0.0), (0.0, float("inf"))),
            ((None, 0.0), (0.0, 0.0)),
            ((-1e308, 0.0), (1e308, 0.0)),
        ]
        for measured, requested in cases:
            with self.subTest(measured=measured, requested=requested):
                with self.assertRaises(ValueError):
                    mission.velocity_error(measured, requested)


class MeasuredVelocityTests(unittest.TestCase):
    def test_first_sample_has_no_velocity(self):
        self.assertIsNone(mission.measured_velocity(None, (1000, (1.0, 1.0, 0.3)), 500))

    def test_each_new_position_uses_elapsed_device_time(self):
        samples = [
            (1000, (1.0, 1.0, 0.3)),
            (1100, (1.02, 0.99, 0.31)),
            (1200, (1.05, 0.99, 0.31)),
        ]
        first = mission.measured_velocity(samples[0], samples[1], 500)
        second = mission.measured_velocity(samples[1], samples[2], 500)
        for actual, expected in zip(first, (0.2, -0.1, 0.1)):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(second, (0.3, 0.0, 0.0)):
            self.assertAlmostEqual(actual, expected)

    def test_repeated_out_of_order_and_widely_spaced_samples_have_no_velocity(self):
        previous = (1000, (1.0, 1.0, 0.3))
        for timestamp in (1000, 900, 1600):
            with self.subTest(timestamp=timestamp):
                self.assertIsNone(
                    mission.measured_velocity(previous, (timestamp, (1.1, 1.0, 0.3)), 500)
                )

    def test_device_timestamp_wrap_uses_forward_elapsed_time(self):
        previous = ((1 << 24) - 50, (1.0, 1.0, 0.3))
        current = (50, (1.02, 1.0, 0.3))
        velocity = mission.measured_velocity(previous, current, 500)
        self.assertAlmostEqual(velocity[0], 0.2)
        self.assertEqual(velocity[1:], (0.0, 0.0))

    def test_invalid_coordinates_timestamps_and_gap_setting_are_rejected(self):
        good = (1000, (1.0, 1.0, 0.3))
        cases = [
            (None, (1000, (float("nan"), 1.0, 0.3)), 500),
            (good, (1100, (1.0, float("inf"), 0.3)), 500),
            (good, (1100, (1.0, 1.0)), 500),
            (good, (-1, (1.0, 1.0, 0.3)), 500),
            (good, (1100.5, (1.0, 1.0, 0.3)), 500),
            (good, (1100, (1.0, 1.0, 0.3)), 0),
            ((1000, (-1e308, 1.0, 0.3)), (1100, (1e308, 1.0, 0.3)), 500),
        ]
        for previous, current, max_gap_ms in cases:
            with self.subTest(previous=previous, current=current):
                with self.assertRaises(ValueError):
                    mission.measured_velocity(previous, current, max_gap_ms)

    def test_position_callback_updates_velocity_without_hardware(self):
        callbacks = []
        position_log = MagicMock()
        position_log.data_received_cb.add_callback.side_effect = callbacks.append
        cf = SimpleNamespace(
            param=SimpleNamespace(get_value=lambda name: "1"),
            log=MagicMock(),
            platform=MagicMock(),
            commander=MagicMock(),
        )
        connection = MagicMock()
        connection.__enter__.return_value = SimpleNamespace(cf=cf)
        commander = MagicMock()
        commander.CONTROLLER_PID = "pid"

        def fake_module(name, **members):
            module = ModuleType(name)
            module.__dict__.update(members)
            return module

        crtp = fake_module("cflib.crtp", init_drivers=MagicMock())
        modules = {
            "cflib": fake_module("cflib", crtp=crtp),
            "cflib.crtp": crtp,
            "cflib.crazyflie": fake_module(
                "cflib.crazyflie", Crazyflie=MagicMock(return_value=cf)
            ),
            "cflib.crazyflie.syncCrazyflie": fake_module(
                "cflib.crazyflie.syncCrazyflie", SyncCrazyflie=MagicMock(return_value=connection)
            ),
            "cflib.crazyflie.log": fake_module(
                "cflib.crazyflie.log", LogConfig=MagicMock(return_value=position_log)
            ),
            "cflib.positioning": fake_module("cflib.positioning"),
            "cflib.positioning.position_hl_commander": fake_module(
                "cflib.positioning.position_hl_commander", PositionHlCommander=commander
            ),
            "cflib.utils": fake_module("cflib.utils"),
            "cflib.utils.reset_estimator": fake_module(
                "cflib.utils.reset_estimator", reset_estimator=MagicMock()
            ),
        }

        def emit_fake_positions(prompt):
            self.assertEqual(len(callbacks), 1)
            for timestamp, x, y, z in [
                (1000, 0.0, 0.0, 0.3),
                (1100, 0.02, 0.01, 0.31),
                (1100, 0.5, 0.01, 0.31),  # Duplicate time must not replace 1100 ms.
                (900, 0.5, 0.01, 0.31),  # Older packet must not replace it either.
                (1200, 0.04, 0.02, 0.32),
                (2000, 0.5, 0.02, 0.32),  # Long gap starts a new baseline.
                (2100, 0.52, 0.02, 0.32),
            ]:
                callbacks[0](timestamp, {
                    "stateEstimate.x": x, "stateEstimate.y": y,
                    "stateEstimate.z": z,
                }, position_log)
            return ""

        output = io.StringIO()
        with (
            patch.dict(sys.modules, modules),
            patch.object(mission.time, "sleep"),
            patch("builtins.input", side_effect=emit_fake_positions),
            redirect_stdout(output),
        ):
            mission.fly([], [])

        self.assertEqual(output.getvalue().count("velocity: x=0.200, y=-0.100, z=0.100 m/s"), 2)
        self.assertIn("velocity: x=0.200, y=0.000, z=0.000 m/s", output.getvalue())
        self.assertEqual(output.getvalue().count("Velocity unavailable"), 4)
        modules["cflib.crazyflie.log"].LogConfig.assert_called_once_with(
            name="Position", period_in_ms=mission.POSITION_LOG_PERIOD_MS
        )
        position_log.stop.assert_called_once()

    def test_clearance_fault_releases_velocity_priority_for_landing(self):
        position_log = MagicMock()
        cf = SimpleNamespace(
            param=SimpleNamespace(get_value=lambda name: "1"),
            log=MagicMock(), platform=MagicMock(), commander=MagicMock(),
        )
        connection = MagicMock()
        connection.__enter__.return_value = SimpleNamespace(cf=cf)
        commander = MagicMock()
        commander.CONTROLLER_PID = "pid"

        def fake_module(name, **members):
            module = ModuleType(name)
            module.__dict__.update(members)
            return module

        crtp = fake_module("cflib.crtp", init_drivers=MagicMock())
        modules = {
            "cflib": fake_module("cflib", crtp=crtp),
            "cflib.crtp": crtp,
            "cflib.crazyflie": fake_module("cflib.crazyflie", Crazyflie=MagicMock(return_value=cf)),
            "cflib.crazyflie.syncCrazyflie": fake_module(
                "cflib.crazyflie.syncCrazyflie", SyncCrazyflie=MagicMock(return_value=connection)
            ),
            "cflib.crazyflie.log": fake_module(
                "cflib.crazyflie.log", LogConfig=MagicMock(return_value=position_log)
            ),
            "cflib.positioning": fake_module("cflib.positioning"),
            "cflib.positioning.position_hl_commander": fake_module(
                "cflib.positioning.position_hl_commander", PositionHlCommander=commander
            ),
            "cflib.utils": fake_module("cflib.utils"),
            "cflib.utils.reset_estimator": fake_module(
                "cflib.utils.reset_estimator", reset_estimator=MagicMock()
            ),
        }
        with patch.dict(sys.modules, modules), patch.object(mission.time, "sleep"):
            with patch.object(mission, "follow_segment", side_effect=RuntimeError("clearance")):
                with self.assertRaisesRegex(RuntimeError, "clearance"):
                    mission.fly([((1.2, 1.0), [(1.2, 1.0)])], [])

        cf.commander.send_notify_setpoint_stop.assert_called_once()
        cf.commander.send_stop_setpoint.assert_not_called()
        commander.return_value.__exit__.assert_called_once()
        position_log.stop.assert_called_once()

    def test_flight_position_updates_use_the_active_segment(self):
        callbacks = []
        position_log = MagicMock()
        position_log.data_received_cb.add_callback.side_effect = callbacks.append
        cf = SimpleNamespace(
            param=SimpleNamespace(get_value=lambda name: "1"),
            log=MagicMock(), platform=MagicMock(), commander=MagicMock(),
        )
        connection = MagicMock()
        connection.__enter__.return_value = SimpleNamespace(cf=cf)
        commander = MagicMock()
        commander.CONTROLLER_PID = "pid"
        pc = commander.return_value.__enter__.return_value

        def fake_module(name, **members):
            module = ModuleType(name)
            module.__dict__.update(members)
            return module

        crtp = fake_module("cflib.crtp", init_drivers=MagicMock())
        modules = {
            "cflib": fake_module("cflib", crtp=crtp),
            "cflib.crtp": crtp,
            "cflib.crazyflie": fake_module("cflib.crazyflie", Crazyflie=MagicMock(return_value=cf)),
            "cflib.crazyflie.syncCrazyflie": fake_module(
                "cflib.crazyflie.syncCrazyflie", SyncCrazyflie=MagicMock(return_value=connection)
            ),
            "cflib.crazyflie.log": fake_module(
                "cflib.crazyflie.log", LogConfig=MagicMock(return_value=position_log)
            ),
            "cflib.positioning": fake_module("cflib.positioning"),
            "cflib.positioning.position_hl_commander": fake_module(
                "cflib.positioning.position_hl_commander", PositionHlCommander=commander
            ),
            "cflib.utils": fake_module("cflib.utils"),
            "cflib.utils.reset_estimator": fake_module(
                "cflib.utils.reset_estimator", reset_estimator=MagicMock()
            ),
        }

        def emit(timestamp, x, y):
            self.assertEqual(len(callbacks), 1)
            callbacks[0](timestamp, {
                "stateEstimate.x": x - mission.HOME[0],
                "stateEstimate.y": mission.HOME[1] - y,
                "stateEstimate.z": 0.3,
            }, position_log)

        def first_leg(*args):
            emit(1100, 1.1, 1.05)
            emit(1100, 1.15, 1.05)  # Repeated packet is not new route evidence.

        def return_leg(*args):
            emit(1300, 1.1, 1.0)

        commander.return_value.__enter__.side_effect = lambda: (emit(1000, 1.0, 1.0), pc)[1]
        route_updates = iter((first_leg, lambda: emit(1200, 1.2, 1.0), return_leg))
        def mocked_follow(*args, **kwargs):
            next(route_updates)()
        def after_landing(prompt):
            emit(1400, 1.0, 1.0)
            emit(2000, 1.0, 1.0)  # Gap exceeds MAX_VELOCITY_GAP_MS.
            return ""
        output = io.StringIO()
        with (
            patch.dict(sys.modules, modules),
            patch.object(mission.time, "sleep"),
            patch("builtins.input", side_effect=after_landing),
            patch.object(mission, "segment_position_error", wraps=mission.segment_position_error) as error,
            patch.object(mission, "follow_segment", side_effect=mocked_follow) as follower,
            redirect_stdout(output),
        ):
            mission.fly([
                ((1.2, 1.0), [(1.2, 1.0)]),
                ((1.0, 1.0), [(1.0, 1.0)]),
            ], [])

        self.assertEqual([call.args[1] for call in error.call_args_list], [
            ((1.0, 1.0), (1.0, 1.0)),
            ((1.0, 1.0), (1.2, 1.0)),
            ((1.2, 1.0), (1.2, 1.0)),
            ((1.2, 1.0), (1.0, 1.0)),
            ((1.0, 1.0), (1.0, 1.0)),
        ])
        self.assertIn("route error:", output.getvalue())
        self.assertEqual(follower.call_count, 3)
        self.assertEqual([call.args[1] for call in follower.call_args_list], [
            ((1.0, 1.0), (1.2, 1.0)), ((1.2, 1.0), (1.2, 1.0)),
            ((1.2, 1.0), (1.0, 1.0)),
        ])
        pc.go_to.assert_not_called()
        cf.commander.send_notify_setpoint_stop.assert_called_once()
        position_log.stop.assert_called_once()


class CommandLineSafetyTests(unittest.TestCase):
    def test_import_does_not_import_crazyflie_or_start_radio_access(self):
        spec = importlib.util.spec_from_file_location(
            "astrophage_import_safety_probe", Path(mission.__file__)
        )
        module = importlib.util.module_from_spec(spec)
        original_import = builtins.__import__

        def reject_crazyflie_import(name, *args, **kwargs):
            if name == "cflib" or name.startswith("cflib."):
                raise AssertionError(f"unexpected Crazyflie import: {name}")
            return original_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=reject_crazyflie_import):
            spec.loader.exec_module(module)

        self.assertTrue(callable(module.main))

    def test_dry_run_prints_route_without_calling_fly(self):
        settings = patch.multiple(
            mission,
            AREA=(0, 2, 0, 2),
            HOME=(0, 0),
            CELL=0.1,
            CLEARANCE=0.01,
            TARGETS=[(0.2, 0.0)],
            OBSTACLES=[],
        )
        with settings, patch.object(mission, "fly") as fly:
            with patch("sys.argv", ["astrophage_collection_script", "--dry-run"]):
                output = io.StringIO()
                with redirect_stdout(output):
                    mission.main()

        fly.assert_not_called()
        self.assertIn("To (0.2, 0.0)", output.getvalue())
        self.assertIn("To (0, 0)", output.getvalue())


if __name__ == "__main__":
    unittest.main()
