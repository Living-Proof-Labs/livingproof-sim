# SPDX-License-Identifier: Apache-2.0
"""Simulation backend contract and deterministic test double."""

import copy
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from numbers import Real
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from livingproof_sim.end import EndTrial
from livingproof_sim.validation import (
    ContractValidationError,
    validate_setup,
    validate_trial,
    validate_values,
)

DEFAULT_CONTROL_DT_S = 0.02
"""Control period the mock uses when no ``robot_model.control_dt_s`` is given."""

MOCK_MEDIA_FILE = "mock-media.txt"
"""Name of the plain-text file the mock writes into the setup config's ``media_dir``."""

DEFAULT_LOOP_STEPS = 3
"""Control periods the mock runs in ``run_with_robot`` when the trial has no ``steps``."""


@dataclass(frozen=True)
class SimulationObservation:
    """Single deterministic observation emitted by a simulator."""

    step: int
    time_s: float
    values: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class Simulator(Protocol):
    """Contract for setting up, running, and stopping a simulation trial."""

    def setup(self, config: dict[str, Any]) -> None:
        """Prepare the simulation backend with trial configuration."""

    def run(self, trial: dict[str, Any]) -> list[SimulationObservation]:
        """Execute a trial and return its observations."""

    def stop(self) -> None:
        """Stop the simulation backend and release resources."""


@runtime_checkable
class RobotController(Protocol):
    """The part of a robot that a simulator's run loop calls.

    This is a local structural protocol with the same two methods as
    ``livingproof_robot.ControllableRobot``, so any controllable robot satisfies it without
    this package importing ``livingproof-robot``. The dependency runs one way: the simulator
    knows the robot contract, the robot never knows about a simulator.
    """

    def model(self) -> Any:
        """Return the robot's model description; ``model().to_config()`` is a ``robot_model``."""

    def control(self, sensors: dict[str, Any], command: dict[str, Any]) -> dict[str, float]:
        """Return actuator targets (actuator name to number) for one control period."""


@runtime_checkable
class ControlledSimulator(Simulator, Protocol):
    """A :class:`Simulator` whose run loop can be driven by a robot's controller.

    ``run_with_robot`` is optional. A simulator with only ``setup``, ``run`` and ``stop`` is
    still a :class:`Simulator`, and ``run(trial)`` keeps its open-loop meaning.
    """

    def run_with_robot(
        self, trial: dict[str, Any], robot: RobotController
    ) -> list[SimulationObservation]:
        """Run the trial, calling ``robot.control(sensors, command)`` every control period.

        ``sensors`` is the latest observation's ``values`` and ``command`` is the trial's
        ``command`` (empty if absent). The returned actuator targets apply to the next
        period; an empty mapping keeps the previous targets. Raises ``RuntimeError`` before
        ``setup`` or after ``stop``.

        Only the runner may end the trial early. When ``robot.control`` raises ``EndTrial``,
        the simulator makes no further ``control`` calls, finishes its media and returns the
        observations recorded so far: step 0 up to the one that ending call received, with
        ``media`` on the last one as for a full trial. The simulator never raises ``EndTrial``
        and never ends the loop early on its own.
        """


class FakeSimulator:
    """Deterministic in-memory test double implementing :class:`ControlledSimulator`.

    Registered as the ``mock`` simulator under ``livingproof.sims``. With the default
    observations, step 0 reports the ``world`` value passed to :meth:`setup` (or ``None``),
    so a reader of a run can see which world the runner asked the simulator to set up.

    :meth:`setup` checks the config with :func:`validate_setup` and each run checks the trial
    with :func:`validate_trial`, so an unknown key raises ``ContractValidationError``.

    When the setup config has a ``media_dir``, each run writes :data:`MOCK_MEDIA_FILE`, a small
    plain-text file naming the trial, into it. It is not a video, so a runner that records only
    ``video/*`` media records nothing from the mock.

    :meth:`run_with_robot` closes the loop: it calls the robot's ``control`` once per control
    period (``robot_model.control_dt_s`` from the setup config, else the robot's own model,
    else ``0.02``) and records each call in ``control_calls``.
    """

    def __init__(self, observations: list[SimulationObservation] | None = None) -> None:
        self._custom = list(observations) if observations is not None else None
        self._world: Any = None
        self.setup_configs: list[dict[str, Any]] = []
        self.run_trials: list[dict[str, Any]] = []
        self.control_calls: list[dict[str, Any]] = []
        self.stopped: bool = False
        self._is_setup: bool = False
        self._robot_model: dict[str, Any] | None = None
        self._media_dir: Path | None = None

    def setup(self, config: dict[str, Any]) -> None:
        if isinstance(config, Mapping) and isinstance(config.get("media_dir"), os.PathLike):
            config = {**config, "media_dir": os.fspath(config["media_dir"])}
        validate_setup(config)
        robot_model = config.get("robot_model")
        if robot_model is not None:
            _control_dt(robot_model)
        media_dir = _media_dir(config.get("media_dir"))
        self.setup_configs.append(dict(config))
        self._world = config.get("world")
        self._robot_model = dict(robot_model) if robot_model is not None else None
        self._media_dir = media_dir
        self._is_setup = True
        self.stopped = False

    def run(self, trial: dict[str, Any]) -> list[SimulationObservation]:
        if not self._is_setup:
            raise RuntimeError("Simulator.setup() must be called before run().")
        validate_trial(trial)
        self.run_trials.append(dict(trial))
        self._write_media(trial)
        if self._custom is not None:
            return list(self._custom)
        observations = [
            SimulationObservation(
                step=0,
                time_s=0.0,
                values={"status": "ready", "simulator": "mock", "world": self._world},
            ),
            SimulationObservation(step=1, time_s=0.02, values={"status": "done"}),
        ]
        for observation in observations:
            validate_values(observation.values)
        return observations

    def run_with_robot(
        self, trial: dict[str, Any], robot: RobotController
    ) -> list[SimulationObservation]:
        if not self._is_setup:
            raise RuntimeError("Simulator.setup() must be called before run_with_robot().")
        if not isinstance(robot, RobotController):
            raise TypeError("robot must have model() and control(sensors, command).")
        steps = trial.get("steps", DEFAULT_LOOP_STEPS)
        if not isinstance(steps, int) or isinstance(steps, bool) or steps < 0:
            raise ValueError("trial 'steps' must be a non-negative integer.")
        command = trial.get("command") or {}
        if not isinstance(command, Mapping):
            raise TypeError("trial 'command' must be a mapping.")
        validate_trial(trial)
        model = self._robot_model
        if model is None:
            model = dict(robot.model().to_config())
        control_dt_s = _control_dt(model)
        self.run_trials.append(dict(trial))
        self._write_media(trial)
        targets: dict[str, float] = {}
        observations = [_observe(0, 0.0, model, targets)]
        for tick in range(1, steps + 1):
            sensors = copy.deepcopy(observations[-1].values)
            self.control_calls.append(
                {
                    "tick": tick,
                    "time_s": observations[-1].time_s,
                    "sensors": sensors,
                    "command": dict(command),
                }
            )
            try:
                returned = robot.control(copy.deepcopy(sensors), dict(command)) or {}
            except EndTrial:
                # The runner ended the trial: keep the recording up to the observation it saw.
                return observations
            if not isinstance(returned, Mapping):
                raise TypeError("robot.control() must return a mapping of actuator targets.")
            for name, value in returned.items():
                if not _is_number(value):
                    raise TypeError(f"actuator target {name!r} must be a number, got {value!r}.")
            if returned:
                targets = dict(returned)
            observations.append(_observe(tick, round(tick * control_dt_s, 9), model, targets))
        return observations

    def stop(self) -> None:
        self.stopped = True
        self._is_setup = False

    def _write_media(self, trial: Mapping[str, Any]) -> None:
        if self._media_dir is not None:
            text = f"mock simulator media for trial {trial.get('name')!r}\n"
            (self._media_dir / MOCK_MEDIA_FILE).write_text(text, encoding="utf-8")


def _media_dir(raw: str | None) -> Path | None:
    if raw is None:
        return None
    path = Path(raw)
    if not path.is_dir():
        raise ContractValidationError(
            f"setup config 'media_dir' is not an existing directory: {path}", key="media_dir"
        )
    return path


def _observe(
    step: int, time_s: float, model: Mapping[str, Any], targets: dict[str, float]
) -> SimulationObservation:
    values = {
        "sensors": {name: [0.0] for name in model.get("sensors") or ()},
        "joints": {
            name: {"position": float(targets.get(name, 0.0)), "velocity": 0.0}
            for name in model.get("actuators") or ()
        },
        "base_pose": {"position": [0.0, 0.0, 0.0], "quaternion": [1.0, 0.0, 0.0, 0.0]},
        "contacts": [],
        "actuator_targets": dict(targets),
        "robot_model": dict(model),
    }
    validate_values(values)
    return SimulationObservation(step=step, time_s=time_s, values=values)


def _control_dt(robot_model: Any) -> float:
    if not isinstance(robot_model, Mapping):
        raise TypeError("setup config 'robot_model' must be a mapping.")
    control_dt_s = robot_model.get("control_dt_s")
    if control_dt_s is None:
        return DEFAULT_CONTROL_DT_S
    if not _is_number(control_dt_s) or control_dt_s <= 0:
        raise ValueError("robot_model 'control_dt_s' must be a positive number.")
    return float(control_dt_s)


def _is_number(value: Any) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool)
