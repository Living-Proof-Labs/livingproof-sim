# SPDX-License-Identifier: Apache-2.0
"""Ending a closed-loop trial early, and classifying how a closed-loop trial ended.

The runner (the verifier) decides when a trial is over before its planned control periods run
out: the robot crossed a boundary of the world, or the trial's outcome is settled. It ends the
trial by raising :class:`EndTrial` out of ``robot.control()``. The simulator catches it, makes no
further ``control`` calls, finishes its media and **returns** the observations it recorded so far,
so the recording up to the end is kept. The simulator never raises :class:`EndTrial` and never
ends a trial on its own. The first end is final: the runner keeps that first :class:`EndRequest`
and answers any later ``control`` call by counting it and raising ``EndTrial(first request)``
again. :func:`classify_run` then tells a trial that ran in full or ended early from a run
**execution error** (the simulator or the robot could not run the trial as planned).
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

END_REASON_PATTERN = re.compile(r"[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)*")
"""An end reason: a slug, or dot-separated slugs, such as ``mission-done`` or ``left-world``."""


@dataclass(frozen=True)
class EndRequest:
    """The runner's request to end the trial now.

    ``reason`` is a slug that says why, for example ``"mission-done"`` or ``"left-world"``; the
    runner owns its vocabulary. ``tick`` is the 1-based control period during which the runner
    ended the trial: that ``control`` call counts, no call follows it, and the simulator returns
    the observations up to the one that call received. ``detail`` is optional text.
    """

    reason: str
    tick: int
    detail: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not END_REASON_PATTERN.fullmatch(self.reason):
            raise ValueError(
                f"end reason must be a slug matching {END_REASON_PATTERN.pattern}, "
                f"got {self.reason!r}."
            )
        if not isinstance(self.tick, int) or isinstance(self.tick, bool) or self.tick < 1:
            raise ValueError(f"end tick must be a positive integer, got {self.tick!r}.")
        if not isinstance(self.detail, str):
            raise TypeError("end detail must be a string.")

    def to_record(self) -> dict[str, Any]:
        """Return the end as plain data to record with the run."""
        return {"reason": self.reason, "tick": self.tick, "detail": self.detail}


class EndTrial(Exception):
    """Raised by the runner from ``robot.control()`` to end the trial on that control period.

    A simulator catches it, makes no further ``control`` calls, finishes its media and returns
    the observations recorded so far from ``run_with_robot``. A simulator never raises it itself.
    """

    def __init__(self, request: EndRequest) -> None:
        if not isinstance(request, EndRequest):
            raise TypeError("EndTrial needs an EndRequest.")
        super().__init__(f"the runner ended the trial on tick {request.tick}: {request.reason}")
        self.request = request


class RunOutcome(StrEnum):
    """How a closed-loop trial ended."""

    COMPLETED = "completed"
    """Every planned control period ran and the runner did not end the trial early."""
    ENDED_EARLY = "ended-early"
    """The runner ended the trial early and the simulator returned the recording up to then."""
    EXECUTION_ERROR = "execution-error"
    """The simulator or the robot could not run the trial as planned."""


@dataclass(frozen=True)
class RunResult:
    """The classified end of a closed-loop trial; see :func:`classify_run`."""

    outcome: RunOutcome
    planned_steps: int
    control_calls: int
    end: EndRequest | None = None
    error: str | None = None

    def to_record(self) -> dict[str, Any]:
        """Return the result as plain data to record with the run."""
        return {
            "outcome": self.outcome.value,
            "planned_steps": self.planned_steps,
            "control_calls": self.control_calls,
            "end": self.end.to_record() if self.end is not None else None,
            "error": self.error,
        }


def classify_run(
    *,
    planned_steps: int,
    control_calls: int,
    ended: EndRequest | None = None,
    raised: BaseException | None = None,
    observations: int | None = None,
) -> RunResult:
    """Classify how a closed-loop trial ended.

    ``planned_steps`` is the number of control periods the trial planned, ``control_calls`` the
    number of ``control`` calls the runner saw (a call that raised counts), ``ended`` the
    **first** end the runner raised (``None`` if it raised none), ``raised`` what
    ``run_with_robot`` raised (``None`` if it returned) and ``observations`` how many observations
    it returned (``None`` to skip that check).

    - Not ended: exactly ``planned_steps`` calls and a normal return is ``completed``; a short or
      long call count, any exception (an :class:`EndTrial` included) or, when given, a count of
      observations other than ``planned_steps + 1`` is an ``execution-error``.
    - Ended on tick ``n``: ``ended-early`` only if ``run_with_robot`` returned after exactly ``n``
      calls, ``n`` is within the plan and, when given, it returned ``n`` observations (steps 0 to
      ``n - 1``, the last being the one the ending call received). Anything else, such as the
      simulator letting the end propagate or calling ``control`` again, is an ``execution-error``.
    """
    _check_count("planned_steps", planned_steps)
    _check_count("control_calls", control_calls)
    if observations is not None:
        _check_count("observations", observations)
    if ended is not None and not isinstance(ended, EndRequest):
        raise TypeError("ended must be an EndRequest or None.")

    def error(message: str) -> RunResult:
        return RunResult(RunOutcome.EXECUTION_ERROR, planned_steps, control_calls, ended, message)

    if ended is None:
        if raised is not None:
            return error(f"run_with_robot() raised {type(raised).__name__}: {raised}")
        if control_calls != planned_steps:
            return error(
                f"run_with_robot() called control() {control_calls} times, but the trial "
                f"planned {planned_steps} control ticks and the runner did not end it early."
            )
        if observations is not None and observations != planned_steps + 1:
            return error(
                f"run_with_robot() returned {observations} observations for "
                f"{planned_steps} control ticks; expected {planned_steps + 1}."
            )
        return RunResult(RunOutcome.COMPLETED, planned_steps, control_calls)

    if raised is not None:
        return error(
            f"run_with_robot() raised {type(raised).__name__} after the runner ended the trial "
            f"on tick {ended.tick}, instead of returning the observations: {raised}"
        )
    if ended.tick > planned_steps:
        return error(
            f"the runner ended the trial on tick {ended.tick}, but the trial planned only "
            f"{planned_steps} control ticks."
        )
    if control_calls != ended.tick:
        return error(
            f"run_with_robot() called control() {control_calls} times, but the runner ended the "
            f"trial on tick {ended.tick}; the run did not end there."
        )
    if observations is not None and observations != ended.tick:
        return error(
            f"run_with_robot() returned {observations} observations, but the runner ended the "
            f"trial on tick {ended.tick}; expected {ended.tick} (steps 0 to {ended.tick - 1})."
        )
    return RunResult(RunOutcome.ENDED_EARLY, planned_steps, control_calls, ended)


def _check_count(name: str, value: Any) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}.")
