# =============================================================================
# HYDRA-UMC-BRIDGE-DROIDS - honest stops, a missing configuration and the end of the service
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Regression tests: the names of the server, a hold that reaches nothing, a configuration path that does not exist and the closing of the robot session."""

from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stderr
from unittest import mock

from hydra_umc_sdk.bridge_contract import CellState

from hydra_umc_bridge_droids import service
from hydra_umc_bridge_droids.coordinator import DroidCoordinator
from hydra_umc_bridge_droids.mqtt_transport import STOP_ACTION_ENVIRONMENT, TOPIC_PREFIX, DroidMqttBridge


def bridge(session=None):
    return DroidMqttBridge(DroidCoordinator(), lambda: CellState.READY, session)


def said(target, verb):
    publish = target.handle_message(f"{TOPIC_PREFIX}cmd/{verb}", b"")[0]
    assert publish.topic == f"{TOPIC_PREFIX}cmd/{verb}/result", publish.topic
    return json.loads(publish.payload)


class CommonVerbTests(unittest.TestCase):
    def test_the_names_of_the_server_are_answered_and_none_pretends_to_have_acted(self):
        for verb in ("hold", "stop", "pause", "resume"):
            answer = said(bridge(mock.Mock()), verb)
            self.assertFalse(answer["allowed"], verb)
            self.assertFalse(answer["executed"], verb)

    def test_the_host_may_make_stop_cut_the_robot(self):
        session = mock.Mock(cut_reason="cut", ready=False, cut_error="", link_silent_s=0.0)
        session.cut.return_value = True
        session.observed_machine_state.return_value = None
        with mock.patch.dict(os.environ, {STOP_ACTION_ENVIRONMENT: "estop"}):
            self.assertTrue(said(bridge(session), "stop")["executed"])
        session.cut.assert_called_once()


class ServiceTests(unittest.TestCase):
    def test_a_path_that_does_not_exist_is_an_error(self):
        errors = io.StringIO()
        with redirect_stderr(errors):
            self.assertEqual(service.main(["--config", "no/such/bridge.json", "--check"]), 2)
        self.assertIn("does not exist", errors.getvalue())

    def test_the_robot_session_is_closed_when_the_loop_ends(self):
        target = mock.Mock()
        target.session.shutdown.return_value.steps = ("motors powered off",)
        with mock.patch.object(service, "build_bridge", return_value=target), mock.patch.object(service, "run_forever"), mock.patch.object(service.signal, "signal"):
            service.main(["--config", "config/bridge.json"])
        target.session.shutdown.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
