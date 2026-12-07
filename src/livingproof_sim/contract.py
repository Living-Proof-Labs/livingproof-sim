# SPDX-License-Identifier: Apache-2.0
"""Simulation backend contract and deterministic test double."""

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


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


class FakeSimulator:
    """Deterministic in-memory test double implementing :class:`Simulator`."""

    def __init__(self, observations: list[SimulationObservation] | None = None) -> None:
        self._observations = (
            list(observations)
            if observations is not None
            else [
                SimulationObservation(step=0, time_s=0.0, values={"status": "ready"}),
                SimulationObservation(step=1, time_s=0.02, values={"status": "done"}),
            ]
        )
        self.setup_configs: list[dict[str, Any]] = []
        self.run_trials: list[dict[str, Any]] = []
        self.stopped: bool = False
        self._is_setup: bool = False

    def setup(self, config: dict[str, Any]) -> None:
        self.setup_configs.append(dict(config))
        self._is_setup = True
        self.stopped = False

    def run(self, trial: dict[str, Any]) -> list[SimulationObservation]:
        if not self._is_setup:
            raise RuntimeError("Simulator.setup() must be called before run().")
        self.run_trials.append(dict(trial))
        return list(self._observations)

    def stop(self) -> None:
        self.stopped = True
        self._is_setup = False
