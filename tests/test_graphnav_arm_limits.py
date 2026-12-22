# =============================================================================
# HYDRA-UMC-BRIDGE-DROIDS - Limits and failures of the GraphNav and arm helpers
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Exact limits, non-finite and non-numeric inputs, a clock that goes backwards and failing sinks for the waypoint walk and the pick and place (evidence: doubles)."""

import unittest
from types import SimpleNamespace

from hydra_umc_bridge_droids import DroidDispatch, SpotArmControl, SpotGraphNav, GraphNavResult


def accepted(action, **parameters):
    return DroidDispatch(True, action, "ok", parameters=parameters)


class MapDouble:
    def __init__(self, waypoint="wp-9", nav_error=None, map_error=None, status="STATUS_REACHED_GOAL", status_error=None):
        self.waypoint, self.nav_error, self.map_error, self.status, self.status_error = waypoint, nav_error, map_error, status, status_error
        self.names, self.navigations = [], []

    def waypoint_id_for(self, name):
        self.names.append(name)
        if self.map_error:
            raise self.map_error
        return self.waypoint

    def navigate_to(self, waypoint_id, end_time_secs):
        if self.nav_error:
            raise self.nav_error
        self.navigations.append((waypoint_id, end_time_secs))
        return 7

    def navigation_status(self, command_id):
        if self.status_error:
            raise self.status_error
        return self.status


class ArmDouble:
    def __init__(self, holds=False, hold_error=None, grasp_error=None, place_error=None):
        self.holds, self.hold_error, self.grasp_error, self.place_error = holds, hold_error, grasp_error, place_error
        self.calls = []

    def holding(self):
        if self.hold_error:
            raise self.hold_error
        return self.holds

    def grasp_object(self, object_id):
        if self.grasp_error:
            raise self.grasp_error
        self.calls.append(("grasp", object_id))
        return 11

    def place_at(self, x, y):
        if self.place_error:
            raise self.place_error
        self.calls.append(("place", x, y))
        return 12


class WaypointTimeoutLimitTests(unittest.TestCase):
    def test_a_timeout_that_is_not_a_finite_positive_number_sends_nothing(self):
        for bad in (True, False, 0, 0.0, -1, -0.5, float("nan"), float("inf"), float("-inf"), 10**400, -(10**400), "30", None, [30]):
            with self.subTest(bad=bad):
                sink = MapDouble()
                result = SpotGraphNav().go_to_waypoint(sink, accepted("WALK_TO"), "bench", command_timeout_s=bad)
                self.assertFalse(result.sent)
                self.assertIn("command_timeout_s", result.reason)
                self.assertEqual((sink.names, sink.navigations), ([], []))

    def test_the_smallest_positive_timeout_is_accepted_and_the_deadline_is_the_clock_plus_it(self):
        sink = MapDouble()
        result = SpotGraphNav().go_to_waypoint(sink, accepted("WALK_TO"), "bench", command_timeout_s=1e-9, clock=lambda: 1000.0)
        self.assertTrue(result.sent)
        self.assertEqual(sink.navigations, [("wp-9", 1000.0 + 1e-9)])

    def test_an_integer_timeout_is_taken_as_seconds(self):
        sink = MapDouble()
        self.assertTrue(SpotGraphNav().go_to_waypoint(sink, accepted("WALK_TO"), "bench", command_timeout_s=30, clock=lambda: 100.0).sent)
        self.assertEqual(sink.navigations[0][1], 130.0)

    def test_a_clock_that_goes_backwards_moves_the_deadline_with_it(self):
        ticks = iter([5000.0, 10.0])
        sink = MapDouble()
        nav = SpotGraphNav()
        first = nav.go_to_waypoint(sink, accepted("WALK_TO"), "bench", command_timeout_s=30, clock=lambda: next(ticks))
        second = nav.go_to_waypoint(sink, accepted("WALK_TO"), "bench", command_timeout_s=30, clock=lambda: next(ticks))
        self.assertTrue(first.sent and second.sent)
        self.assertEqual([end for _, end in sink.navigations], [5030.0, 40.0])


class WaypointNameAndDispatchTests(unittest.TestCase):
    def test_a_name_that_is_not_text_or_is_blank_is_refused_before_the_map_is_read(self):
        for bad in (None, 5, True, b"bench", ["bench"], "", "   ", "\t\n"):
            with self.subTest(bad=bad):
                sink = MapDouble()
                result = SpotGraphNav().go_to_waypoint(sink, accepted("WALK_TO"), bad, command_timeout_s=30)
                self.assertFalse(result.sent)
                self.assertIn("waypoint name", result.reason)
                self.assertEqual(sink.names, [])

    def test_the_name_is_stripped_before_the_lookup(self):
        sink = MapDouble()
        self.assertTrue(SpotGraphNav().go_to_waypoint(sink, accepted("WALK_TO"), "  bench\n", command_timeout_s=30).sent)
        self.assertEqual(sink.names, ["bench"])

    def test_an_empty_waypoint_id_counts_as_no_waypoint(self):
        for empty in (None, ""):
            with self.subTest(empty=empty):
                sink = MapDouble(waypoint=empty)
                result = SpotGraphNav().go_to_waypoint(sink, accepted("WALK_TO"), " bench ", command_timeout_s=30)
                self.assertFalse(result.sent)
                self.assertIn("'bench'", result.reason)
                self.assertEqual(sink.navigations, [])

    def test_a_refused_dispatch_or_the_wrong_action_never_touches_the_map(self):
        sink = MapDouble()
        nav = SpotGraphNav()
        refused = nav.go_to_waypoint(sink, DroidDispatch(False, "WALK_TO", "busy"), "bench", command_timeout_s=30)
        self.assertEqual((refused.sent, refused.reason), (False, "busy"))
        wrong = nav.go_to_waypoint(sink, accepted("PICK_OBJECT"), "bench", command_timeout_s=30)
        self.assertFalse(wrong.sent)
        self.assertIn("PICK_OBJECT", wrong.reason)
        refused_home = nav.return_home(sink, DroidDispatch(False, "RETURN_HOME", "fault"), command_timeout_s=30)
        self.assertEqual(refused_home.reason, "fault")
        wrong_home = nav.return_home(sink, accepted("WALK_TO"), command_timeout_s=30)
        self.assertIn("WALK_TO", wrong_home.reason)
        self.assertEqual((sink.names, sink.navigations), ([], []))

    def test_a_blank_home_waypoint_is_refused(self):
        sink = MapDouble()
        nav = SpotGraphNav(SimpleNamespace(home_waypoint="  "))
        result = nav.return_home(sink, accepted("RETURN_HOME"), command_timeout_s=30)
        self.assertFalse(result.sent)
        self.assertIn("waypoint name", result.reason)
        self.assertEqual(sink.names, [])

    def test_a_failing_map_or_navigation_is_reported_and_keeps_the_waypoint_id_when_known(self):
        unreadable = SpotGraphNav().go_to_waypoint(MapDouble(map_error=OSError("no graph")), accepted("WALK_TO"), "bench", command_timeout_s=30)
        self.assertFalse(unreadable.sent)
        self.assertIn("no graph", unreadable.reason)
        self.assertIsNone(unreadable.waypoint_id)
        failed = SpotGraphNav().go_to_waypoint(MapDouble(nav_error=RuntimeError("estop")), accepted("WALK_TO"), "bench", command_timeout_s=30)
        self.assertFalse(failed.sent)
        self.assertIn("estop", failed.reason)
        self.assertEqual(failed.waypoint_id, "wp-9")
        self.assertIsNone(failed.command_id)


class ReachedLimitTests(unittest.TestCase):
    def test_only_the_reached_status_of_a_sent_result_counts(self):
        nav = SpotGraphNav()
        sent = GraphNavResult(True, "sent", 7, "wp-9")
        self.assertTrue(nav.reached(MapDouble(), sent))
        for status in ("STATUS_STUCK", "STATUS_LOST", "STATUS_FOLLOWING_ROUTE", "status_reached_goal", "", None):
            with self.subTest(status=status):
                self.assertFalse(nav.reached(MapDouble(status=status), sent))

    def test_an_unsent_result_or_one_without_command_id_never_reads_the_robot(self):
        nav = SpotGraphNav()
        sink = MapDouble(status_error=AssertionError("must not be read"))
        self.assertFalse(nav.reached(sink, GraphNavResult(False, "no", 7, "wp-9")))
        self.assertFalse(nav.reached(sink, GraphNavResult(True, "sent", None, "wp-9")))

    def test_a_command_id_of_zero_is_still_a_command(self):
        self.assertTrue(SpotGraphNav().reached(MapDouble(), GraphNavResult(True, "sent", 0, "wp-9")))

    def test_a_failing_status_reading_is_not_arrival(self):
        self.assertFalse(SpotGraphNav().reached(MapDouble(status_error=OSError("link down")), GraphNavResult(True, "sent", 7, "wp-9")))


class PickLimitTests(unittest.TestCase):
    def test_an_object_id_that_is_missing_empty_or_not_text_is_refused(self):
        for params in ({}, {"object_id": ""}, {"object_id": None}, {"object_id": 5}, {"object_id": True}, {"object_id": b"cup"}):
            with self.subTest(params=params):
                arm = ArmDouble()
                result = SpotArmControl().pick(arm, accepted("PICK_OBJECT", **params), detected_object_ids={"", "5", "cup"})
                self.assertFalse(result.sent)
                self.assertIn("object_id", result.reason)
                self.assertEqual(arm.calls, [])

    def test_the_object_must_be_reported_exactly_as_named(self):
        for detected in (set(), (), ["Cup"], {"cup "}, frozenset({"cups"})):
            with self.subTest(detected=detected):
                arm = ArmDouble()
                result = SpotArmControl().pick(arm, accepted("PICK_OBJECT", object_id="cup"), detected_object_ids=detected)
                self.assertFalse(result.sent)
                self.assertIn("not reported", result.reason)
                self.assertEqual(arm.calls, [])

    def test_any_collection_of_detected_ids_is_read(self):
        for detected in (("cup",), ["cup"], frozenset({"cup"}), {"cup": 1}):
            with self.subTest(detected=detected):
                arm = ArmDouble()
                result = SpotArmControl().pick(arm, accepted("PICK_OBJECT", object_id="cup"), detected_object_ids=detected)
                self.assertEqual((result.sent, result.command_id), (True, 11))

    def test_a_refused_dispatch_or_the_wrong_action_never_reaches_the_arm(self):
        arm = ArmDouble(hold_error=AssertionError("must not be read"))
        control = SpotArmControl()
        refused = control.pick(arm, DroidDispatch(False, "PICK_OBJECT", "no confirmation"), detected_object_ids={"cup"})
        self.assertEqual((refused.sent, refused.reason), (False, "no confirmation"))
        wrong = control.pick(arm, accepted("PLACE_OBJECT", object_id="cup"), detected_object_ids={"cup"})
        self.assertIn("PLACE_OBJECT", wrong.reason)
        self.assertEqual(arm.calls, [])

    def test_a_full_gripper_a_failing_reading_and_a_failing_grasp_send_nothing(self):
        full = SpotArmControl().pick(ArmDouble(holds=True), accepted("PICK_OBJECT", object_id="cup"), detected_object_ids={"cup"})
        self.assertFalse(full.sent)
        self.assertIn("already holds", full.reason)
        unreadable = SpotArmControl().pick(ArmDouble(hold_error=OSError("gripper offline")), accepted("PICK_OBJECT", object_id="cup"), detected_object_ids={"cup"})
        self.assertFalse(unreadable.sent)
        self.assertIn("gripper offline", unreadable.reason)
        failed_arm = ArmDouble(grasp_error=RuntimeError("no grasp"))
        failed = SpotArmControl().pick(failed_arm, accepted("PICK_OBJECT", object_id="cup"), detected_object_ids={"cup"})
        self.assertFalse(failed.sent)
        self.assertIn("no grasp", failed.reason)
        self.assertIsNone(failed.command_id)


class PlaceLimitTests(unittest.TestCase):
    def test_a_point_that_is_not_finite_numbers_is_refused(self):
        bad_values = (True, False, "1", None, float("nan"), float("inf"), float("-inf"), 10**400, -(10**400), [1])
        for bad in bad_values:
            for params in ({"x": bad, "y": 0.1}, {"x": 0.1, "y": bad}):
                with self.subTest(params=params):
                    arm = ArmDouble(holds=True)
                    result = SpotArmControl().place(arm, accepted("PLACE_OBJECT", **params), max_reach_m=1.0)
                    self.assertFalse(result.sent)
                    self.assertIn("finite x and y", result.reason)
                    self.assertEqual(arm.calls, [])

    def test_a_missing_coordinate_is_refused(self):
        for params in ({}, {"x": 0.1}, {"y": 0.1}):
            with self.subTest(params=params):
                self.assertFalse(SpotArmControl().place(ArmDouble(holds=True), accepted("PLACE_OBJECT", **params), max_reach_m=1.0).sent)

    def test_a_reach_that_is_not_a_finite_positive_number_is_refused(self):
        for bad in (True, 0, 0.0, -1.0, float("nan"), float("inf"), 10**400, "1", None):
            with self.subTest(bad=bad):
                arm = ArmDouble(holds=True)
                result = SpotArmControl().place(arm, accepted("PLACE_OBJECT", x=0.1, y=0.1), max_reach_m=bad)
                self.assertFalse(result.sent)
                self.assertIn("max_reach_m", result.reason)
                self.assertEqual(arm.calls, [])

    def test_the_reach_limit_is_inclusive_to_the_last_bit(self):
        arm = ArmDouble(holds=True)
        on_the_limit = SpotArmControl().place(arm, accepted("PLACE_OBJECT", x=3.0, y=4.0), max_reach_m=5.0)
        self.assertTrue(on_the_limit.sent)
        self.assertEqual(arm.calls, [("place", 3.0, 4.0)])
        just_beyond = SpotArmControl().place(ArmDouble(holds=True), accepted("PLACE_OBJECT", x=3.0, y=4.0), max_reach_m=5.0 - 1e-12)
        self.assertFalse(just_beyond.sent)
        self.assertIn("beyond", just_beyond.reason)

    def test_the_distance_ignores_the_sign_and_the_origin_is_inside(self):
        for x, y in ((-3.0, -4.0), (-3.0, 4.0), (0.0, 0.0), (-0.0, 0.0)):
            with self.subTest(x=x, y=y):
                self.assertTrue(SpotArmControl().place(ArmDouble(holds=True), accepted("PLACE_OBJECT", x=x, y=y), max_reach_m=5.0).sent)

    def test_integer_coordinates_reach_the_arm_as_floats(self):
        arm = ArmDouble(holds=True)
        self.assertTrue(SpotArmControl().place(arm, accepted("PLACE_OBJECT", x=1, y=2), max_reach_m=3).sent)
        (_, x, y), = arm.calls
        self.assertIsInstance(x, float)
        self.assertIsInstance(y, float)

    def test_an_empty_gripper_a_failing_reading_and_a_failing_place_send_nothing(self):
        empty = SpotArmControl().place(ArmDouble(holds=False), accepted("PLACE_OBJECT", x=0.1, y=0.1), max_reach_m=1.0)
        self.assertFalse(empty.sent)
        self.assertIn("holds nothing", empty.reason)
        unreadable = SpotArmControl().place(ArmDouble(hold_error=OSError("offline")), accepted("PLACE_OBJECT", x=0.1, y=0.1), max_reach_m=1.0)
        self.assertIn("offline", unreadable.reason)
        failed = SpotArmControl().place(ArmDouble(holds=True, place_error=RuntimeError("blocked")), accepted("PLACE_OBJECT", x=0.1, y=0.1), max_reach_m=1.0)
        self.assertFalse(failed.sent)
        self.assertIn("blocked", failed.reason)

    def test_a_refused_dispatch_or_the_wrong_action_never_reaches_the_arm(self):
        arm = ArmDouble(holds=True, hold_error=AssertionError("must not be read"))
        refused = SpotArmControl().place(arm, DroidDispatch(False, "PLACE_OBJECT", "stopped"), max_reach_m=1.0)
        self.assertEqual((refused.sent, refused.reason), (False, "stopped"))
        wrong = SpotArmControl().place(arm, accepted("PICK_OBJECT", x=0.1, y=0.1), max_reach_m=1.0)
        self.assertIn("PICK_OBJECT", wrong.reason)


if __name__ == "__main__":
    unittest.main()
