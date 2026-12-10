# SPDX-License-Identifier: Apache-2.0
"""Evaluator stop requests and run outcomes for a closed-loop trial.

Stopping a trial early is the evaluator's decision, never the simulator's. The runner (the
verifier) checks the evaluator during the loop; when the evaluator finds that the robot violated
the scenario spec, the runner raises :class:`StopRequested` out of ``robot.control()``. The
simulator lets it propagate and makes no further ``control`` calls. The first stop is final:
the runner keeps that first :class:`StopRequest`, never asks the evaluator or calls the robot
again, and answers any later ``control`` call by counting it and raising
``StopRequested(first request)`` again. :func:`classify_run` then
tells a robot **mission failure** (the evaluator stopped the run) apart from a run
**execution error** (the simulator or the robot could not run the trial as planned).
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

STOP_REASON_PATTERN = re.compile(r"[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)*")
"""A stop reason: a slug, or dot-separated slugs, naming the violated scenario spec."""


@dataclass(frozen=True)
class StopRequest:
    """An evaluator's request to stop the trial because the scenario spec was violated.

    ``reason`` is a code or slug that references the violated scenario spec, for example
    ``"hallway.stays-upright"``. ``tick`` is the 1-based control period during which the
    evaluator first requested the stop: that ``control`` call counts, and no call follows it.
    ``detail`` is optional human-readable text.
    """

    reason: str
    tick: int
    detail: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not STOP_REASON_PATTERN.fullmatch(self.reason):
            raise ValueError(
                "stop reason must be a slug naming the violated scenario spec, "
                f"matching {STOP_REASON_PATTERN.pattern}, got {self.reason!r}."
            )
        if not isinstance(self.tick, int) or isinstance(self.tick, bool) or self.tick < 1:
            raise ValueError(f"stop tick must be a positive integer, got {self.tick!r}.")
        if not isinstance(self.detail, str):
            raise TypeError("stop detail must be a string.")

    def to_record(self) -> dict[str, Any]:
        """Return the stop as plain data to record with the run."""
        return {"reason": self.reason, "tick": self.tick, "detail": self.detail}


class StopRequested(Exception):
    """Raised by the runner from ``robot.control()`` to carry an evaluator's stop request.

    A simulator must let it propagate out of ``run_with_robot`` unchanged and must not call
    ``control`` again. A simulator never raises it itself.

    The first stop is final. The runner keeps the first :class:`StopRequest` it carries and does
    not ask the evaluator or call the robot again. If the simulator calls ``control`` anyway, the
    runner counts the call and raises ``StopRequested`` with that same first request, so a
    simulator that catches the stop and carries on cannot change the recorded stop.
    """

    def __init__(self, request: StopRequest) -> None:
        if not isinstance(request, StopRequest):
            raise TypeError("StopRequested needs a StopRequest.")
        super().__init__(f"evaluator requested a stop on tick {request.tick}: {request.reason}")
        self.request = request


class RunOutcome(StrEnum):
    """How a closed-loop trial ended."""

    COMPLETED = "completed"
    """Every planned control period ran and no stop was requested."""
    MISSION_FAILURE = "mission-failure"
    """The evaluator stopped the run because the robot violated the scenario spec."""
    EXECUTION_ERROR = "execution-error"
    """The simulator or the robot could not run the trial as planned."""


@dataclass(frozen=True)
class RunResult:
    """The classified end of a closed-loop trial; see :func:`classify_run`."""

    outcome: RunOutcome
    planned_steps: int
    control_calls: int
    stop: StopRequest | None = None
    error: str | None = None

    @property
    def stops_run(self) -> bool:
        """True when the run ends here and goes on to no other checks."""
        return self.outcome is not RunOutcome.COMPLETED

    def to_record(self) -> dict[str, Any]:
        """Return the result as plain data to record with the run."""
        return {
            "outcome": self.outcome.value,
            "planned_steps": self.planned_steps,
            "control_calls": self.control_calls,
            "stop": self.stop.to_record() if self.stop is not None else None,
            "error": self.error,
        }


def classify_run(
    *,
    planned_steps: int,
    control_calls: int,
    requested: StopRequest | None = None,
    raised: BaseException | None = None,
) -> RunResult:
    """Classify how a closed-loop trial ended.

    ``planned_steps`` is the number of control periods the trial planned, ``control_calls``
    the number of ``control`` calls the runner saw (a call that raised counts), ``requested``
    the **first** stop the evaluator asked for through the runner (``None`` if it asked for
    none; a later stop never replaces it) and ``raised`` what ``run_with_robot`` raised (``None`` if it returned).

    - No stop requested: exactly ``planned_steps`` calls and a normal return is
      ``completed``; a short or long call count, any exception, or a :class:`StopRequested`
      the evaluator did not ask for (the simulator stopping on its own) is an
      ``execution-error``.
    - Stop requested: the run is a ``mission-failure`` only if ``run_with_robot`` raised that
      same stop, after exactly ``tick`` calls, within the plan. Otherwise (for example the
      simulator swallowed the stop or kept calling ``control``) it is an ``execution-error``.
    """
    _check_count("planned_steps", planned_steps)
    _check_count("control_calls", control_calls)
    if requested is not None and not isinstance(requested, StopRequest):
        raise TypeError("requested must be a StopRequest or None.")

    def error(message: str) -> RunResult:
        return RunResult(
            RunOutcome.EXECUTION_ERROR, planned_steps, control_calls, requested, message
        )

    if requested is None:
        if isinstance(raised, StopRequested):
            return error(
                "run_with_robot() raised a stop the evaluator did not request "
                f"({raised.request.reason} on tick {raised.request.tick})."
            )
        if raised is not None:
            return error(f"run_with_robot() raised {type(raised).__name__}: {raised}")
        if control_calls != planned_steps:
            return error(
                f"run_with_robot() called control() {control_calls} times, but the trial "
                f"planned {planned_steps} control ticks and no evaluator stop was requested."
            )
        return RunResult(RunOutcome.COMPLETED, planned_steps, control_calls)

    if raised is None:
        return error(
            f"the evaluator requested a stop on tick {requested.tick}, but run_with_robot() "
            "returned instead of letting StopRequested propagate."
        )
    if not (isinstance(raised, StopRequested) and raised.request == requested):
        return error(
            f"run_with_robot() raised {type(raised).__name__} after the evaluator requested "
            f"a stop on tick {requested.tick}: {raised}"
        )
    if requested.tick > planned_steps:
        return error(
            f"the evaluator requested a stop on tick {requested.tick}, but the trial planned "
            f"only {planned_steps} control ticks."
        )
    if control_calls != requested.tick:
        return error(
            f"run_with_robot() called control() {control_calls} times, but the evaluator "
            f"requested a stop on tick {requested.tick}; the run did not stop fully there."
        )
    return RunResult(RunOutcome.MISSION_FAILURE, planned_steps, control_calls, requested)


def _check_count(name: str, value: Any) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}.")
