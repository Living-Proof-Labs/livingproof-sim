# SPDX-License-Identifier: Apache-2.0
"""Simulation backend contract and deterministic test double."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from numbers import Real
from typing import Any, Protocol, runtime_checkable

DEFAULT_CONTROL_DT_S = 0.02
"""Control period the mock uses when the setup config has no ``robot_model.control_dt_s``."""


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
class SteppableSimulator(Simulator, Protocol):
    """A :class:`Simulator` that can also be advanced one control period at a time.

    The runner drives the loop: each control tick it calls :meth:`step` with the robot
    controller's ``actuator_targets``, hands the returned observation to the controller and
    sends its next targets with the following ``step``. ``step`` is optional; a simulator
    with only ``setup``, ``run`` and ``stop`` is still a :class:`Simulator`.
    """

    def step(self, command: dict[str, Any]) -> SimulationObservation:
        """Advance exactly one control period and return the resulting observation.

        ``command["actuator_targets"]`` maps actuator name to a number. An empty or missing
        ``actuator_targets`` keeps the previous targets. Raises ``RuntimeError`` before
        ``setup`` or after ``stop``.
        """


class FakeSimulator:
    """Deterministic in-memory test double implementing :class:`SteppableSimulator`.

    Registered as the ``mock`` simulator under ``livingproof.sims``. With the default
    observations, step 0 reports the ``world`` value passed to :meth:`setup` (or ``None``),
    so a reader of a run can see which world the runner asked the simulator to set up.

    :meth:`step` advances simulation time by the setup config's ``robot_model.control_dt_s``
    (default ``0.02``) and echoes the last ``actuator_targets`` and the ``robot_model`` it was
    set up with, so a reader of a run can see the model arrived. Every command is recorded in
    ``step_commands``.
    """

    def __init__(self, observations: list[SimulationObservation] | None = None) -> None:
        self._custom = list(observations) if observations is not None else None
        self._world: Any = None
        self.setup_configs: list[dict[str, Any]] = []
        self.run_trials: list[dict[str, Any]] = []
        self.stopped: bool = False
        self._is_setup: bool = False
        self.step_commands: list[dict[str, Any]] = []
        self._robot_model: dict[str, Any] | None = None
        self._control_dt_s: float = DEFAULT_CONTROL_DT_S
        self._step: int = 0
        self._targets: dict[str, float] = {}

    def setup(self, config: dict[str, Any]) -> None:
        robot_model = config.get("robot_model")
        if robot_model is not None and not isinstance(robot_model, Mapping):
            raise TypeError("setup config 'robot_model' must be a mapping.")
        control_dt_s = DEFAULT_CONTROL_DT_S
        if robot_model is not None and robot_model.get("control_dt_s") is not None:
            control_dt_s = robot_model["control_dt_s"]
            if not _is_number(control_dt_s) or control_dt_s <= 0:
                raise ValueError("robot_model 'control_dt_s' must be a positive number.")
        self.setup_configs.append(dict(config))
        self._world = config.get("world")
        self._robot_model = dict(robot_model) if robot_model is not None else None
        self._control_dt_s = float(control_dt_s)
        self._step = 0
        self._targets = {}
        self._is_setup = True
        self.stopped = False

    def run(self, trial: dict[str, Any]) -> list[SimulationObservation]:
        if not self._is_setup:
            raise RuntimeError("Simulator.setup() must be called before run().")
        self.run_trials.append(dict(trial))
        if self._custom is not None:
            return list(self._custom)
        return [
            SimulationObservation(
                step=0,
                time_s=0.0,
                values={"status": "ready", "simulator": "mock", "world": self._world},
            ),
            SimulationObservation(step=1, time_s=0.02, values={"status": "done"}),
        ]

    def step(self, command: dict[str, Any]) -> SimulationObservation:
        if not self._is_setup:
            raise RuntimeError("Simulator.setup() must be called before step().")
        if not isinstance(command, Mapping):
            raise TypeError("step command must be a mapping.")
        targets = command.get("actuator_targets") or {}
        if not isinstance(targets, Mapping):
            raise TypeError("command 'actuator_targets' must be a mapping.")
        for name, value in targets.items():
            if not _is_number(value):
                raise TypeError(f"actuator target {name!r} must be a number, got {value!r}.")
        self.step_commands.append(dict(command))
        if targets:
            self._targets = dict(targets)
        self._step += 1
        model = self._robot_model or {}
        sensors = {name: [0.0] for name in model.get("sensors") or ()}
        joints = {
            name: {"position": float(self._targets.get(name, 0.0)), "velocity": 0.0}
            for name in model.get("actuators") or ()
        }
        return SimulationObservation(
            step=self._step,
            time_s=round(self._step * self._control_dt_s, 9),
            values={
                "sensors": sensors,
                "joints": joints,
                "base_pose": {"position": [0.0, 0.0, 0.0], "quaternion": [1.0, 0.0, 0.0, 0.0]},
                "contacts": [],
                "actuator_targets": dict(self._targets),
                "robot_model": dict(self._robot_model) if self._robot_model is not None else None,
            },
        )

    def stop(self) -> None:
        self.stopped = True
        self._is_setup = False


def _is_number(value: Any) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool)
