# =============================================================================
# HYDRA-UMC-BRIDGE-DROIDS - Droid action-trigger coordinator
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Map a correlated cell job onto named droid action triggers, never raw motion.

This module deliberately never computes gait, balance or joint trajectories -
it only validates and forwards a small, named vocabulary of whole-body action
triggers (WALK_TO, PICK_OBJECT, ...) plus their real required parameters. The
droid's own onboard controller (Jetson or equivalent) keeps full authority
over how it actually walks there - the same reasoning HYDRA-UMC-BRIDGE-ROS2's
own coordinator.py already documents for topics/services/actions, applied
here to a transport-agnostic (Wi-Fi/BT/4G-5G) action-trigger link instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import Mapping

from hydra_umc_sdk.bridge_contract import BridgeJob, CellState, JobPhase, MachineState
from hydra_umc_sdk.job_intake import IdempotencyStore, JobIntake
from hydra_umc_sdk.signed_commands import CommandVerifier
from hydra_umc_sdk.phase_coordinator import PhaseCoordinator
from hydra_umc_bridge_droids.finite import is_finite


RETURN_HOME_FAULT = "RETURN_HOME_ROBOT_FAULT"
IN_DOUBT_CONSULT_ENVIRONMENT = "HYDRA_UMC_DROIDS_IN_DOUBT_CONSULT"
# what is stored for a job whose first attempt left no answer and that was answered with a reading of the droid
IN_DOUBT_PREFIX = "in doubt: none: "


@dataclass(frozen=True)
class DroidDispatch:
    """The decision for one action, with the validated parameters it was taken on.

    `parameters` holds what the gate actually checked (`x` / `y` as finite
    floats, `object_id` as a stripped string), so a transport sends exactly
    that and not whatever its caller passes alongside.
    """

    accepted: bool
    action: str
    reason: str
    mode: str = "plan-only"
    parameters: Mapping[str, float | str] = field(default_factory=dict)
    # a stable code for a refusal that a client can act on (empty when there is none)
    code: str = ""


@dataclass(frozen=True)
class DroidActionPlan:
    """Static evidence of the real action vocabulary, not a discovered device."""

    schema_version: str
    mode: str
    actions: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {"schema_version": self.schema_version, "mode": self.mode, "actions": list(self.actions)}


class DroidCoordinator:
    """Gate jobs before a future transport adapter reaches a real droid."""

    WALK_TO = "WALK_TO"
    PICK_OBJECT = "PICK_OBJECT"
    PLACE_OBJECT = "PLACE_OBJECT"
    RETURN_HOME = "RETURN_HOME"
    HOLD_POSITION = "HOLD_POSITION"
    # Real, near-universal legged-robot posture commands this coordinator
    # never modeled at all before - checked against Boston Dynamics'
    # real, public Spot SDK (github.com/boston-dynamics/spot-sdk
    # protos/bosdyn/api/basic_command.proto), whose own foundational
    # mobility commands are stand/sit/selfright/safe_power_off, not just
    # walk/manipulate. STAND and SIT are the two most basic real posture
    # states across legged-robot SDKs generally (a droid that can't be
    # told to sit before charging, or stand up before a job, is missing
    # a real operational primitive, not an edge case). Neither computes
    # balance/gait itself (same "onboard controller keeps authority"
    # scope as every other action here) - each is just the named
    # trigger, same as WALK_TO/PICK_OBJECT/etc.
    STAND = "STAND"
    SIT = "SIT"

    # Real, minimal per-action parameter contract - not full IK/planning
    # input, just the named string parameters this coordination boundary can
    # actually validate before forwarding an action trigger downstream.
    _REQUIRED_PARAMS: Mapping[str, tuple[str, ...]] = {
        WALK_TO: ("x", "y"),
        PICK_OBJECT: ("object_id",),
        PLACE_OBJECT: ("x", "y"),
        RETURN_HOME: (),
        HOLD_POSITION: (),
        STAND: (),
        SIT: (),
    }

    # One real action per job phase - PREPARE/PROCESS both walk (to a
    # staging point, then to the drop-off), LOAD/UNLOAD pick/place, COMPLETE
    # returns home, and ABORT freezes in place rather than continuing to
    # move - never routed through evaluate_job's own IDLE/READY requirement
    # (see that function's own "abort requests are always forwarded"
    # comment), matching every sibling bridge's own ABORT handling.
    _phase_actions = {
        JobPhase.PREPARE: WALK_TO,
        JobPhase.LOAD: PICK_OBJECT,
        JobPhase.PROCESS: WALK_TO,
        JobPhase.UNLOAD: PLACE_OBJECT,
        JobPhase.COMPLETE: RETURN_HOME,
        JobPhase.ABORT: HOLD_POSITION,
    }

    # The actions that can be forwarded whatever the state of the cell or of the machine says. Holding in place always is. Going home is a walk across the floor, and a
    # person may be on the way when the cell says SAFE_STOP or INHIBITED, so by default it goes through the same gate as every other movement (cell READY, droid IDLE
    # or READY). `return_home_always=True` (`policy.return_home_always`) forwards it whatever they say, for a place where nobody can be in the path of the droid.
    # Going home is refused while the global stop of the server is on in both cases (see mqtt_transport.py).
    SAFE_ACTIONS = frozenset({HOLD_POSITION, RETURN_HOME})

    def __init__(self, store: IdempotencyStore | None = None, *, return_home_always: bool = False, in_doubt_consult: bool | None = None) -> None:
        # what arrives as a message (handle_message) goes through the shared intake: retained and malformed messages stop there and a repeated idempotency key is not run twice.
        # Without a file-backed store the keys live in memory and are lost at a restart; pass an IdempotencyStore(path) to keep them.
        self._store = store if store is not None else IdempotencyStore()
        # a repeated key whose first attempt left no answer is refused, or (HYDRA_UMC_DROIDS_IN_DOUBT_CONSULT=1, off by default) answered with what the droid reports now; it is never run again
        consult = in_doubt_consult if in_doubt_consult is not None else os.environ.get(IN_DOUBT_CONSULT_ENVIRONMENT, "").strip() == "1"
        self._observed_now: MachineState | None = None
        self._intake = JobIntake(self._store, CommandVerifier.from_environment("DROIDS"), in_doubt_policy="consult" if consult else "refuse", status_query=self._report_for_job_in_doubt)
        # the table of phases, the required parameters, the gate and the standalone requests are the shared coordinator of the SDK;
        # what this class keeps is what is specific to a droid: the meaning of its parameters
        self._phases = self._make_phases(return_home_always)

    def _make_phases(self, return_home_always: bool) -> PhaseCoordinator:
        return PhaseCoordinator(
            self._phase_actions,
            required_parameters=self._REQUIRED_PARAMS,
            validators={
                self.WALK_TO: lambda parameters: self._coordinates(self.WALK_TO, parameters),
                self.PLACE_OBJECT: lambda parameters: self._coordinates(self.PLACE_OBJECT, parameters),
                self.PICK_OBJECT: self._object,
            },
            safe_actions=self.SAFE_ACTIONS if return_home_always else frozenset({self.HOLD_POSITION}),
            extra_actions=(self.STAND, self.SIT),
        )

    @property
    def return_home_always(self) -> bool:
        return self.RETURN_HOME in self._phases.safe_actions

    def restrict_return_home(self) -> None:
        """Put going home back through the full gate (the stricter side). It cannot be undone from outside: there is no method to widen it again."""
        self._phases = self._make_phases(False)

    def action_plan(self) -> DroidActionPlan:
        """Return the static action vocabulary without opening any real transport."""

        return DroidActionPlan("1.1", "plan-only", self._phases.vocabulary())

    @staticmethod
    def _valid_coordinates(parameters: Mapping[str, str]) -> bool:
        """Accept only finite numeric x/y targets at this safety boundary."""

        try:
            return all(is_finite(float(parameters[name])) for name in ("x", "y"))
        except (KeyError, TypeError, ValueError):
            return False

    @classmethod
    def _coordinates(cls, action: str, parameters: Mapping[str, str]) -> Mapping[str, object]:
        if not cls._valid_coordinates(parameters):
            raise ValueError(f"{action} requires finite numeric x and y coordinates")
        return {name: float(parameters[name]) for name in ("x", "y")}

    @staticmethod
    def _object(parameters: Mapping[str, str]) -> Mapping[str, object]:
        object_id = str(parameters["object_id"]).strip()
        if not object_id:
            raise ValueError("PICK_OBJECT requires a non-empty object_id")
        return {"object_id": object_id}

    def dispatch(self, job: BridgeJob, cell_state: CellState, observed_machine_state: MachineState | None = None) -> DroidDispatch:
        # `observed_machine_state` is what the droid reported about itself; the claim written in the job is not a reading, so without it the SDK gate refuses every productive job (fail-closed)
        decision = self._phases.decide(job, cell_state, observed_machine_state)
        if decision.action == self.RETURN_HOME and observed_machine_state is MachineState.FAULT:
            # one floor under both settings of return_home_always: a robot that reports FAULT is not told to walk
            return DroidDispatch(False, self.RETURN_HOME, "RETURN_HOME refused: the robot reports FAULT; hold position or clear the fault first", code=RETURN_HOME_FAULT)
        if decision.action == "none":
            return DroidDispatch(False, "none", "job phase has no mapped droid action trigger")
        return DroidDispatch(decision.accepted, decision.action, decision.reason, parameters=dict(decision.parameters))  # type: ignore[arg-type]

    def handle_message(self, payload: Mapping[str, object], cell_state: CellState, observed_machine_state: MachineState | None = None, *, retained: bool = False) -> DroidDispatch:
        """The entry point for a job that arrived as a message: retained and malformed ones are refused, a repeat of an idempotency key is not run a second time.

        The phases whose action is always forwarded (ABORT holds position, and COMPLETE goes home only with `return_home_always`) are the exception: they are forwarded again on a repeat, because repeating it is harmless
        and a first attempt that died half way must not leave the droid walking. The answer given for a key is stored with it.
        """

        intake = self._intake.accept(payload, retained=retained, topic="hydra/bridges/droids/cmd/job")
        if intake.job is None:
            return DroidDispatch(False, "none", intake.reason)
        job = intake.job
        if not intake.accepted:
            if self._phases.action_for(job.phase) in self._phases.safe_actions:
                return self.dispatch(job, cell_state, observed_machine_state)
            if intake.in_doubt:
                self._observed_now = observed_machine_state
                try:
                    answer = self._intake.resolve_in_doubt(job)
                finally:
                    self._observed_now = None
                if answer is not None:
                    return DroidDispatch(False, "none", answer.removeprefix(IN_DOUBT_PREFIX))
            else:
                stored = self._intake.recall(job.idempotency_key)
                if stored is not None and stored.startswith(IN_DOUBT_PREFIX):
                    return DroidDispatch(False, "none", stored.removeprefix(IN_DOUBT_PREFIX))
            return DroidDispatch(False, "none", intake.reason)
        result = self.dispatch(job, cell_state, observed_machine_state)
        self._store.remember(job.idempotency_key, f"{'accepted' if result.accepted else 'refused'}: {result.action}: {result.reason}")
        return result

    def _report_for_job_in_doubt(self, job: BridgeJob) -> str | None:
        """What the droid says now about a job whose first attempt left no answer (the `status_query` of the shared intake).

        It is a reading, not a decision: the job is not evaluated and nothing is sent. The reading is the state the droid reported with the repeat; without one there is no answer and the repeat stays refused.
        """

        state = self._observed_now
        if state is None:
            return None
        return f"{IN_DOUBT_PREFIX}the first attempt of this job left no answer; the droid now reports {state.value} and the job is not run again"

    def request_for(self, payload: Mapping[str, object]) -> str | None:
        """The name of the action a job in `payload` maps onto (None when the phase cannot be read or has none)."""

        phase = payload.get("phase")
        if not isinstance(phase, str):
            return None
        try:
            return self._phases.action_for(JobPhase(phase.strip().upper()))
        except ValueError:
            return None

    def sit_request(self) -> DroidDispatch:
        """Real, standalone SIT request - deliberately outside the
        JobPhase-driven dispatch() flow above, same reasoning as
        HOLD_POSITION's own ABORT-phase handling: sitting is a real
        de-escalation into a safe, stable, low-energy resting posture
        (the real precondition most legged-robot SDKs require before
        charging - see this coordinator's own STAND/SIT comment), so an
        operator must always be able to request it, not just when the
        cell happens to be READY."""

        decision = self._phases.always_forwarded(self.SIT, "sit requested")
        return DroidDispatch(decision.accepted, self.SIT, decision.reason)

    def stand_request(self, cell_state: CellState, machine_state: MachineState) -> DroidDispatch:
        """Real, standalone STAND request - unlike SIT above, standing up
        is a real productive-readiness transition (the real precondition
        most legged-robot SDKs require before WALK_TO/PICK_OBJECT/etc.
        can run at all), so it goes through the same READY-cell +
        IDLE-machine gate `evaluate_job()` applies to every other
        productive action - accepting `cell_state`/`machine_state`
        directly rather than a full BridgeJob since standing isn't tied
        to any correlated job. The decision is taken by `evaluate_job()` itself
        (on a minimal job that carries only the state), so the rule has one
        source and cannot drift from the SDK's."""

        decision = self._phases.gated_request(self.STAND, cell_state, machine_state)
        return DroidDispatch(decision.accepted, self.STAND, decision.reason)
