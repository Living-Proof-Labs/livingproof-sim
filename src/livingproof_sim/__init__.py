# SPDX-License-Identifier: Apache-2.0
"""Python interfaces and deterministic test doubles for simulation backends."""

from importlib.metadata import PackageNotFoundError, version

from livingproof_sim.contract import (
    FakeSimulator,
    SimulationObservation,
    Simulator,
    SteppableSimulator,
)
from livingproof_sim.registry import (
    SimInfo,
    SimResolutionError,
    available_sims,
    describe_sim,
    load_sim,
)

try:
    __version__ = version("livingproof-sim")
except PackageNotFoundError:
    __version__ = "0.1.dev0"

__all__ = [
    "FakeSimulator",
    "SimInfo",
    "SimResolutionError",
    "SimulationObservation",
    "Simulator",
    "SteppableSimulator",
    "__version__",
    "available_sims",
    "describe_sim",
    "load_sim",
]
