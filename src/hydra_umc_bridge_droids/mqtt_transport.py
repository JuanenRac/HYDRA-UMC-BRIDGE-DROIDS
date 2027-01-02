# =============================================================================
# HYDRA-UMC-BRIDGE-DROIDS - MQTT transport over HYDRA-UMC-MQTT-BROKER
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Reach the droid coordinator over the MQTT broker, and cut the robot when the installation stops.

Topics (under the `hydra/bridges/<name>/...` convention of the broker):
  hydra/bridges/droids/state              <- retained: the session (ready, why it was cut), the machine state the gate reads, the global stop
  hydra/bridges/droids/availability       <- "online" / "offline", retained (Last Will)
  hydra/bridges/droids/cmd/status         -> (empty) publish the state now
  hydra/bridges/droids/cmd/job            -> BridgeJob JSON; the shared intake and the gate answer, nothing is sent to the robot (plan only)
  hydra/bridges/droids/cmd/hold           -> (empty) hold position: always answered, never gated
  hydra/bridges/droids/cmd/estop          -> (empty) cut the robot (the software e-stop endpoint stops being checked in)
  hydra/bridges/droids/cmd/<verb>/result  <- one JSON answer per command

  hydra/bridges/droids/settings           -> retained, from the server: the switches of Server Admin (only listened to when HYDRA_UMC_DROIDS_REMOTE_SETTINGS=1)

The global stop is the shared one of the SDK (`hydra_umc_sdk.global_stop`, followed unless `HYDRA_UMC_DROIDS_GLOBAL_STOP` says 0, false, no or off). While it is on and the server announces `SAFE_STOP`, a job is refused
(an abort is let through). The Spot session is not cut as it comes. With `cut_on_global_stop` true in the session configuration it is cut at the moment of the announcement:
the keep-alive of the software e-stop ends, which is what stops a Spot whose bridge is no longer allowed to move it. The robot is not brought back by `READY`: a cut
session is started again by the operator (a new bring-up).

`DroidMqttBridge.handle_message()` is a plain dispatcher and is tested without a broker; `run_forever()` is the only place that imports paho-mqtt (lazily).
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import threading
import time
from typing import Callable

from hydra_umc_sdk.bridge_contract import CellState, MachineState
from hydra_umc_sdk.bridge_transport import BridgeHardening, MqttPublish, hardening_from_environment, open_bridge_client
from hydra_umc_sdk.bridge_transport import MessageDispatcher as SharedMessageDispatcher
from hydra_umc_sdk.global_stop import STATE_READY, GlobalStopGuard, GlobalStopSettings, settings_from_environment

from .coordinator import DroidCoordinator
from .droid_policy import DroidPolicy
from .remote_settings import SETTINGS_TOPIC, STRICTER, SettingsVerifier, parse_remote_settings, remote_settings_allowed
from .spot_session import SpotSession

TOPIC_PREFIX = "hydra/bridges/droids/"
AVAILABILITY_TOPIC = f"{TOPIC_PREFIX}availability"
STATE_TOPIC = f"{TOPIC_PREFIX}state"
GLOBAL_STOP_ENVIRONMENT_NAME = "DROIDS"

# Obeying the global stop is the factory setting: a host switches it off with one of these words in HYDRA_UMC_DROIDS_GLOBAL_STOP.
GLOBAL_STOP_OFF_WORDS = frozenset({"0", "false", "no", "off"})


def global_stop_settings_from_environment() -> GlobalStopSettings:
    """The `HYDRA_UMC_DROIDS_GLOBAL_STOP*` switches of the host, with the stop obeyed unless the first one says 0, false, no or off."""
    value = os.environ.get(f"HYDRA_UMC_{GLOBAL_STOP_ENVIRONMENT_NAME}_GLOBAL_STOP", "").strip().lower()
    return dataclasses.replace(settings_from_environment(GLOBAL_STOP_ENVIRONMENT_NAME), enabled=value not in GLOBAL_STOP_OFF_WORDS)
MAX_PAYLOAD_BYTES = 16 * 1024
RESULT_QOS = 1
STOP_VERBS = frozenset({"cmd/hold", "cmd/estop", "cmd/stop"})
# the names every bridge answers to (the server sends them). "stop" cuts the robot only when the host asked for it with this variable set to "estop": a cut is drastic
STOP_ACTION_ENVIRONMENT = "HYDRA_UMC_DROIDS_STOP_ACTION"
HOLD_NOT_SENT = "nothing was sent to the robot: this service cannot make it hold; use cmd/estop or the physical e-stop"
MOVING_VERBS: frozenset[str] = frozenset()  # nothing here moves on its own: a job only asks the gate, and the stops are never refused

_LOG = logging.getLogger(__name__)


def _refusal(suffix: str, reason: str) -> list[MqttPublish]:
    parts = suffix.split("/")
    if len(parts) != 2 or parts[0] != "cmd":
        return []
    return [MqttPublish(f"{TOPIC_PREFIX}{suffix}/result", json.dumps({"allowed": False, "executed": False, "reason": reason}), qos=RESULT_QOS)]


class DroidMqttBridge:
    """Topic routing of the droid bridge; `session` is optional (without it the bridge only gates jobs and has nothing to cut)."""

    def __init__(
        self,
        coordinator: DroidCoordinator,
        cell_state: Callable[[], CellState],
        session: SpotSession | None = None,
        *,
        clock: Callable[[], float] = time.time,
        global_stop: GlobalStopGuard | GlobalStopSettings | None = None,
        remote_settings: bool | None = None,
        settings_verifier: SettingsVerifier | None = None,
        policy: DroidPolicy | None = None,
    ) -> None:
        self._coordinator = coordinator
        # the signed human confirmation for the actions that move the droid; None keeps the entry as it was, the service always builds one from the configuration
        self._policy = policy
        self._cell_state = cell_state
        # which source the cell state is read from ("none", "fixed", "file", "safety_zones"), said in the answer to a job; None (a bridge built by hand) says nothing
        self.cell_source: str | None = None
        self.session = session
        self._clock = clock
        # how the state reaches the broker (set by run_forever once it is connected); None while there is no connection
        self.publisher: Callable[[str, str], None] | None = None
        self._published_key: tuple[bool, str, bool] | None = None
        if session is not None:
            session.on_cut = self._session_was_cut
        if isinstance(global_stop, GlobalStopGuard):
            self.global_stop = global_stop
        elif global_stop is not None:
            self.global_stop = GlobalStopGuard(global_stop)
        else:
            self.global_stop = GlobalStopGuard(global_stop_settings_from_environment())
        # the retained settings are followed only when the host allows them AND holds the key that signs them (settings_verifier); an unsigned message never counts
        wanted = remote_settings_allowed() if remote_settings is None else bool(remote_settings)
        self.settings_verifier = (settings_verifier if settings_verifier is not None else SettingsVerifier.from_environment()) if wanted else None
        self.remote_settings = bool(wanted and self.settings_verifier is not None and self.settings_verifier.usable)
        if wanted and not self.remote_settings:
            _LOG.warning("remote settings are allowed but there is no usable key for them: they stay off")
        if self.remote_settings:
            self._restore_remote_settings()

    # -- the switches announced by the server ------------------------------
    def _restore_remote_settings(self) -> None:
        """After a restart, apply again what the server had set that makes this bridge stricter; the rest waits for a current message."""
        assert self.settings_verifier is not None
        kept = {key: value for key, value in self.settings_verifier.remembered.items() if STRICTER.get(key) is value}
        if kept:
            self._apply_switches({key: bool(value) for key, value in kept.items()}, None)
            _LOG.info("remote settings of before the restart applied again: %s", ", ".join(f"{key}={value}" for key, value in sorted(kept.items())))

    def note_remote_settings(self, payload: bytes, client: object = None) -> dict[str, bool]:
        """Apply the switches of a settings message that tighten the bridge and return them ({} when the host does not allow remote settings, the message is not valid or it only asks to relax)."""
        if not self.remote_settings:
            return {}
        found = parse_remote_settings(payload, self.settings_verifier)
        if not found:
            return {}
        applied = {key: value for key, value in found.items() if STRICTER.get(key) is value}
        relaxing = sorted(set(found) - set(applied))
        if relaxing:
            _LOG.warning("a remote setting cannot switch a protection off, ignored: %s (use the configuration of this host)", ", ".join(f"{key}={found[key]}" for key in relaxing))
        if applied:
            self._apply_switches(applied, client)
            _LOG.info("remote settings applied: %s", ", ".join(f"{key}={value}" for key, value in sorted(applied.items())))
        if self.settings_verifier is not None:
            self.settings_verifier.remember(applied)
        return applied

    def _apply_switches(self, found: dict[str, bool], client: object) -> None:
        # every switch only TIGHTENS what the host's own configuration says: nothing here can turn a protection off
        session = self.session
        if found.get("cutOnGlobalStop") is True and session is not None:
            session.config = dataclasses.replace(session.config, cut_on_global_stop=True)
        if found.get("confirmationRequired") is True and self._policy is not None:
            self._policy.confirmation_required = True
        if found.get("returnHomeAlways") is False:
            self._coordinator.restrict_return_home()
        if found.get("globalStop") is True:
            settings = self.global_stop.settings
            self.global_stop.settings = dataclasses.replace(settings, enabled=True)
            if client is not None:
                client.subscribe(self.global_stop.topic, qos=1)  # type: ignore[attr-defined]

    # -- the global stop -------------------------------------------------
    def note_global_stop(self, payload: bytes) -> str:
        """Feed the announcement of the server; on anything but READY, cut the session when the configuration says so. Returns the state read."""
        if not self.global_stop.enabled:
            return "OFF"  # the switch is off: the announcement is not followed, nothing is cut
        state = self.global_stop.observe(payload)
        session = self.session
        if state != STATE_READY and session is not None and session.config.cut_on_global_stop:
            session.cut(f"global stop announced ({state})")
        return state

    # -- state ------------------------------------------------------------
    def state_payload(self) -> str:
        session = self.session
        machine = session.observed_machine_state() if session is not None else None
        return json.dumps(
            {
                "session_ready": bool(session and session.ready),
                "cut_reason": session.cut_reason if session is not None else "",
                "link_lost": bool(session and session.link_lost),
                "link_silent_s": round(session.link_silent_s, 1) if session is not None else 0.0,
                "machine_state": machine.value if isinstance(machine, MachineState) else None,
                "global_stop": self.global_stop.state if self.global_stop.enabled else "OFF",
                "observed_at": int(self._clock() * 1000),
            }
        )

    def _state_key(self) -> tuple[bool, str, bool]:
        session = self.session
        return (bool(session and session.ready), session.cut_reason if session is not None else "", bool(session and session.link_lost))

    def publish_state(self) -> bool:
        """Publish the retained state now (the cell that reads it learns of a cut at once, not at the next status request). False when there is no connection or the publish failed; it is tried again."""
        publisher = self.publisher
        if publisher is None:
            return False
        key = self._state_key()
        try:
            publisher(STATE_TOPIC, self.state_payload())
        except Exception:  # noqa: BLE001 - the broker may be gone; the next tick tries again
            _LOG.warning("could not publish the state of the droid session")
            return False
        self._published_key = key
        return True

    def publish_state_if_changed(self) -> bool:
        """Publish the state when what the cell reads (ready, why it was cut, link lost) differs from what was published last. True when it was published."""
        if self._state_key() == self._published_key:
            return False
        return self.publish_state()

    def _session_was_cut(self, reason: str) -> None:  # noqa: ARG002
        self.publish_state()

    # -- routing ------------------------------------------------------------
    def handle_message(self, topic: str, payload: bytes, *, retained: bool = False) -> list[MqttPublish]:
        if retained or not topic.startswith(TOPIC_PREFIX):
            return []
        suffix = topic[len(TOPIC_PREFIX) :]
        if len(payload) > MAX_PAYLOAD_BYTES:
            return _refusal(suffix, f"payload is larger than {MAX_PAYLOAD_BYTES} bytes")
        refused = self.global_stop.refusal(suffix, payload, moving=MOVING_VERBS)
        if refused is not None:
            return _refusal(suffix, refused)
        try:
            return self._dispatch(suffix, payload)
        except Exception as error:  # noqa: BLE001 - nothing a message does may end the loop
            _LOG.exception("could not handle %s", topic)
            return _refusal(suffix, f"the command could not be handled: {type(error).__name__}")

    def _dispatch(self, suffix: str, payload: bytes) -> list[MqttPublish]:
        result = f"{TOPIC_PREFIX}{suffix}/result"
        if suffix == "cmd/status":
            return [MqttPublish(STATE_TOPIC, self.state_payload(), retain=True)]
        if suffix == "cmd/job":
            return [MqttPublish(result, json.dumps(self._job_answer(payload)), qos=RESULT_QOS)]
        if suffix == "cmd/stop" and os.environ.get(STOP_ACTION_ENVIRONMENT, "").strip() == "estop":
            return [MqttPublish(result, publish.payload, publish.retain, publish.qos) if publish.topic == f"{TOPIC_PREFIX}cmd/estop/result" else publish for publish in self._dispatch("cmd/estop", payload)]
        if suffix in {"cmd/pause", "cmd/resume"}:
            body = {"allowed": False, "executed": False, "reason": f"this bridge cannot {suffix[4:]} the robot; cmd/estop cuts it"}
            return [MqttPublish(result, json.dumps(body), qos=RESULT_QOS)]
        if suffix in {"cmd/hold", "cmd/stop"}:
            # nothing here reaches the robot with a hold, so the answer must not read as if it had
            body = {"allowed": False, "executed": False, "action": DroidCoordinator.HOLD_POSITION, "mode": "plan-only", "reason": HOLD_NOT_SENT}
            return [MqttPublish(result, json.dumps(body), qos=RESULT_QOS)]
        if suffix == "cmd/estop":
            session = self.session
            if session is None:
                body = {"allowed": False, "executed": False, "reason": "no robot session to cut"}
            else:
                if session.cut("cut by an operator request over MQTT"):
                    body = {"allowed": True, "executed": True, "reason": session.cut_reason}
                else:
                    body = {"allowed": True, "executed": False, "reason": f"the cut failed and is tried again ({session.cut_error}); use the physical e-stop"}
            return [MqttPublish(result, json.dumps(body), qos=RESULT_QOS), MqttPublish(STATE_TOPIC, self.state_payload(), retain=True)]
        return []

    def _job_answer(self, payload: bytes) -> dict[str, object]:
        try:
            raw = json.loads(payload)
        except (ValueError, UnicodeDecodeError) as error:
            return {"allowed": False, "reason": f"malformed job payload: {error}"}
        if not isinstance(raw, dict):
            return {"allowed": False, "reason": "malformed job payload: not an object"}
        session = self.session
        observed = session.observed_machine_state() if session is not None else None
        verdict = None
        if self._policy is not None:
            verdict = self._policy.review(raw, self._coordinator.request_for(raw))
            if not verdict.accepted:
                # refused before the coordinator sees it: the idempotency key stays free, so the same job can be sent again with the confirmation
                return {"allowed": False, "action": self._coordinator.request_for(raw) or "none", "reason": verdict.reason, "mode": "refused", "parameters": {}, "executed": False}
        dispatch = self._coordinator.handle_message(raw, self._cell_state(), observed)
        if dispatch.accepted and self._policy is not None and verdict is not None:
            used = self._policy.use(verdict)
            if used is not None:
                return {"allowed": False, "action": dispatch.action, "reason": used, "mode": "refused", "parameters": {}, "executed": False}
        said = {} if self.cell_source is None else {"cell_source": self.cell_source}
        return {
            **said,
            "allowed": dispatch.accepted,
            "action": dispatch.action,
            "reason": HOLD_NOT_SENT if dispatch.accepted and dispatch.action == DroidCoordinator.HOLD_POSITION else dispatch.reason,
            "mode": dispatch.mode,
            "parameters": dict(dispatch.parameters),
            "executed": False,
            "code": dispatch.code,
        }


class MessageDispatcher(SharedMessageDispatcher):
    """Takes the messages off the network thread; the stops run on a lane of their own; the announcement of the global stop is read before the retained check."""

    def __init__(self, bridge: DroidMqttBridge, stop_verbs: frozenset[str] = STOP_VERBS, **limits: int) -> None:
        super().__init__(bridge, TOPIC_PREFIX, stop_verbs, **limits)  # type: ignore[arg-type]
        self._droid_bridge = bridge

    def on_message(self, client: object, userdata: object, message: object) -> None:
        guard = self._droid_bridge.global_stop
        if self._droid_bridge.remote_settings and getattr(message, "topic", None) == SETTINGS_TOPIC:
            self._droid_bridge.note_remote_settings(bytes(message.payload), client)  # type: ignore[attr-defined]
            return
        if guard.enabled and getattr(message, "topic", None) == guard.topic:
            self._droid_bridge.note_global_stop(bytes(message.payload))  # type: ignore[attr-defined]
            return
        super().on_message(client, userdata, message)


class BrokerLossWatch:
    """Tells when the link to the broker has been down for longer than `limit_s` (0 = never): the bridge no longer hears the stop commands then."""

    def __init__(self, limit_s: float) -> None:
        self.limit_s = limit_s
        self._down_since: float | None = None
        self._fired = False

    def check(self, connected: bool, now: float) -> bool:
        """True once per outage, the first time it has lasted longer than the limit."""
        if self.limit_s <= 0:
            return False
        if connected:
            self._down_since = None
            self._fired = False
            return False
        if self._down_since is None:
            self._down_since = now
        if not self._fired and now - self._down_since > self.limit_s:
            self._fired = True
            return True
        return False


def _on_connected(bridge: DroidMqttBridge):
    """After every (re)connect: follow the announcement of the global stop (when it is on) and the retained settings of the server (when the host allows them)."""
    if not bridge.global_stop.enabled and not bridge.remote_settings:
        return None

    def on_connected(client: object) -> None:
        if bridge.remote_settings:
            client.subscribe(SETTINGS_TOPIC, qos=1)  # type: ignore[attr-defined]
        if bridge.global_stop.enabled:
            client.subscribe(bridge.global_stop.topic, qos=1)  # type: ignore[attr-defined]

    on_connected.before_commands = bridge.global_stop.enabled  # type: ignore[attr-defined]  # a retained stop is read before any command
    return on_connected


def run_forever(
    bridge: DroidMqttBridge,
    host: str,
    port: int = 1883,
    client_id: str = "hydra-umc-bridge-droids",
    *,
    max_connect_attempts: int = 5,
    connect_retry_delay_seconds: float = 2.0,
    username: str | None = None,
    password: str | None = None,
    hardening: BridgeHardening | None = None,
) -> None:
    """Connect to the broker and dispatch forever; a thread checks the session in every `tick_interval_s` while it lives."""
    if password is not None and username is None:
        raise ValueError("password was given without a username - MQTT credentials need both")
    hardening = hardening if hardening is not None else hardening_from_environment(GLOBAL_STOP_ENVIRONMENT_NAME)
    dispatcher = MessageDispatcher(bridge, **hardening.dispatcher_kwargs())  # type: ignore[arg-type]
    stop = threading.Event()
    session = bridge.session
    client_holder: list[object] = []
    if session is not None:
        interval = session.config.tick_interval_s
        broker_watch = BrokerLossWatch(session.config.cut_on_broker_loss_s)

        def keep_alive() -> None:
            while not stop.wait(interval):
                if client_holder and broker_watch.check(bool(client_holder[0].is_connected()), time.monotonic()):  # type: ignore[attr-defined]
                    session.cut("broker lost")
                session.retry_cut()
                if session.ready:
                    session.tick()
                bridge.publish_state_if_changed()  # a link lost without a cut, or a state not yet published after a reconnect

        threading.Thread(target=keep_alive, name="droids-keep-alive", daemon=True).start()
    try:
        client = open_bridge_client(
            host,
            port,
            client_id=client_id,
            topic_prefix=TOPIC_PREFIX,
            dispatcher=dispatcher,
            username=username,
            password=password,
            max_connect_attempts=max_connect_attempts,
            connect_retry_delay_seconds=connect_retry_delay_seconds,
            on_connected=_on_connected(bridge),
            **hardening.connect_kwargs(),
        )
        client_holder.append(client)
        bridge.publisher = lambda topic, payload: client.publish(topic, payload, qos=1, retain=True)  # type: ignore[attr-defined]
        client.loop_forever()  # type: ignore[attr-defined]
    finally:
        bridge.publisher = None
        stop.set()
        dispatcher.close(wait=False)


__all__ = ["BrokerLossWatch", "DroidMqttBridge", "MessageDispatcher", "run_forever", "TOPIC_PREFIX"]
