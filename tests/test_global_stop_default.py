# =============================================================================
# HYDRA-UMC-BRIDGE-DROIDS - Regression: obeying the global stop is the factory setting
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""With nothing configured the bridge follows the announcement of the global stop; 0, false, no or off switches it off; starting while the stop is already announced is safe.

Run against stand-ins only: no machine, broker or vehicle is involved.
"""

import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from hydra_umc_sdk.bridge_contract import BridgeJob, CellState, JobPhase, MachineState, job_to_dict
from hydra_umc_sdk.global_stop import DEFAULT_TOPIC

from hydra_umc_bridge_droids import DroidCoordinator, SpotSessionConfig
from hydra_umc_bridge_droids.mqtt_transport import TOPIC_PREFIX, DroidMqttBridge, _on_connected, global_stop_settings_from_environment

ENVIRONMENT = "HYDRA_UMC_DROIDS_GLOBAL_STOP"
SAFE_STOP = json.dumps({"state": "SAFE_STOP"}).encode()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def from_environment(value):
    with mock.patch.dict(os.environ):
        for name in (ENVIRONMENT, ENVIRONMENT + "_STRICT", ENVIRONMENT + "_TOPIC"):
            os.environ.pop(name, None)
        if value is not None:
            os.environ[ENVIRONMENT] = value
        return global_stop_settings_from_environment()


class FactorySwitchTests(unittest.TestCase):
    def test_nothing_set_or_not_a_word_for_off_obeys_the_stop(self) -> None:
        for value in (None, "", "1", "true", "yes", "on", "offf"):
            with self.subTest(value=value):
                settings = from_environment(value)
                self.assertTrue(settings.enabled)
                self.assertFalse(settings.strict)
                self.assertEqual(settings.topic, DEFAULT_TOPIC)

    def test_the_words_for_off_switch_it_off(self) -> None:
        for value in ("0", "false", "no", "off", " OFF ", "False"):
            with self.subTest(value=value):
                self.assertFalse(from_environment(value).enabled)


class FactoryCutTests(unittest.TestCase):
    def test_the_session_is_not_cut_as_it_comes(self) -> None:
        self.assertFalse(SpotSessionConfig().cut_on_global_stop)
        with open(os.path.join(ROOT, "config", "spot_session.json"), encoding="utf-8") as handle:
            self.assertIs(json.load(handle)["cut_on_global_stop"], False)

    def test_a_stop_refuses_jobs_and_leaves_the_session_up(self) -> None:
        session = Session()
        session.config = SpotSessionConfig()
        bridge = default_bridge(session)
        bridge.note_global_stop(SAFE_STOP)
        self.assertEqual(session.cuts, [])
        job = BridgeJob("job-2", "key-2", "droid-1", JobPhase.PROCESS, MachineState.IDLE, {})
        out = bridge.handle_message(TOPIC_PREFIX + "cmd/job", json.dumps(job_to_dict(job)).encode())
        self.assertFalse(json.loads(out[0].payload)["allowed"])


class Session:
    def __init__(self) -> None:
        self.cuts: list[str] = []
        self.config = SimpleNamespace(cut_on_global_stop=True)
        self.on_cut = None

    def cut(self, reason: str) -> None:
        self.cuts.append(reason)

    def observed_machine_state(self) -> MachineState:
        return MachineState.IDLE


def default_bridge(session=None) -> DroidMqttBridge:
    with mock.patch.dict(os.environ):
        os.environ.pop(ENVIRONMENT, None)
        return DroidMqttBridge(DroidCoordinator(), lambda: CellState.READY, session, remote_settings=False)  # type: ignore[arg-type]


class FactoryBridgeTests(unittest.TestCase):
    def test_the_stop_is_subscribed_before_any_command(self) -> None:
        client = mock.Mock()
        hook = _on_connected(default_bridge())
        assert hook is not None
        self.assertTrue(hook.before_commands)
        hook(client)
        client.subscribe.assert_called_once_with(DEFAULT_TOPIC, qos=1)

    def test_a_stop_heard_without_a_robot_configured_only_refuses_jobs(self) -> None:
        bridge = default_bridge()
        self.assertEqual(bridge.note_global_stop(SAFE_STOP), "SAFE_STOP")
        job = BridgeJob("job-1", "key-1", "droid-1", JobPhase.PROCESS, MachineState.IDLE, {})
        out = bridge.handle_message(TOPIC_PREFIX + "cmd/job", json.dumps(job_to_dict(job)).encode())
        self.assertFalse(json.loads(out[0].payload)["allowed"])

    def test_with_a_session_the_stop_cuts_it_as_the_session_file_says(self) -> None:
        session = Session()
        default_bridge(session).note_global_stop(SAFE_STOP)
        self.assertEqual(len(session.cuts), 1)
        kept = Session()
        kept.config.cut_on_global_stop = False
        default_bridge(kept).note_global_stop(SAFE_STOP)
        self.assertEqual(kept.cuts, [])


if __name__ == "__main__":
    unittest.main()
