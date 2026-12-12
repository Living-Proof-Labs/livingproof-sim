# SPDX-License-Identifier: Apache-2.0
"""Python interfaces and deterministic test doubles for simulation backends."""

from importlib.metadata import PackageNotFoundError, version

from livingproof_sim.contract import (
    ControlledSimulator,
    FakeSimulator,
    RobotController,
    SimulationObservation,
    Simulator,
)
from livingproof_sim.registry import (
    SimInfo,
    SimResolutionError,
    available_sims,
    describe_sim,
    load_sim,
)
from livingproof_sim.stop import (
    STOP_REASON_PATTERN,
    RunOutcome,
    RunResult,
    StopRequest,
    StopRequested,
    classify_run,
)
from livingproof_sim.validation import (
    ContractValidationError,
    load_schema,
    validate_setup,
    validate_targets,
    validate_trial,
    validate_values,
)

try:
    __version__ = version("livingproof-sim")
except PackageNotFoundError:
    __version__ = "0.1.dev0"

__all__ = [
    "STOP_REASON_PATTERN",
    "ContractValidationError",
    "ControlledSimulator",
    "FakeSimulator",
    "RobotController",
    "RunOutcome",
    "RunResult",
    "SimInfo",
    "SimResolutionError",
    "SimulationObservation",
    "Simulator",
    "StopRequest",
    "StopRequested",
    "__version__",
    "available_sims",
    "classify_run",
    "describe_sim",
    "load_schema",
    "load_sim",
    "validate_setup",
    "validate_targets",
    "validate_trial",
    "validate_values",
]
