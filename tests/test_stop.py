# SPDX-License-Identifier: Apache-2.0
"""Evaluator stop requests and run outcomes (livingproof-sim#25)."""

import ast
import re
from pathlib import Path

import pytest

import livingproof_sim
from livingproof_sim import (
    STOP_REASON_PATTERN,
    FakeSimulator,
    RunOutcome,
    RunResult,
    StopRequest,
    StopRequested,
    classify_run,
)

# The required setup keys: trial and world, and robot (null for an open-loop run).
BASE = {"trial": "t1", "world": None, "robot": None}


ROOT = Path(__file__).resolve().parents[1]

MODEL = {
    "format": "mjcf",
    "path": "/models/robot.xml",
    "sha256": "0" * 64,
    "base_body": "pelvis",
    "keyframe": None,
    "actuators": ["hip"],
    "sensors": ["imu"],
    "control_dt_s": 0.05,
}
UPRIGHT = "hallway.stays-upright"


class Model:
    def to_config(self):
        return dict(MODEL)


class Robot:
    def __init__(self):
        self.calls = 0

    def model(self):
        return Model()

    def control(self, sensors, command):
        self.calls += 1
        return {"hip": 0.1 * self.calls}


class FallsOnTick:
    """Mock evaluator: reports the scenario spec violated from tick ``tick`` on."""

    def __init__(self, tick):
        self.tick = tick

    def check(self, tick, sensors):
        if tick >= self.tick:
            return StopRequest(UPRIGHT, tick, "base below the upright height")
        return None


class Runner:
    """Mock runner: wraps the robot, asks the evaluator before each call, honours its stop."""

    def __init__(self, robot, evaluator):
        self._robot = robot
        self._evaluator = evaluator
        self.calls = 0
        self.requested = None

    def model(self):
        return self._robot.model()

    def control(self, sensors, command):
        self.calls += 1
        if self.requested is not None:  # the first stop is final
            raise StopRequested(self.requested)
        request = self._evaluator.check(self.calls, sensors)
        if request is not None:
            self.requested = request
            raise StopRequested(request)
        return self._robot.control(sensors, command)

    def run(self, sim, steps):
        sim.setup({**BASE, "robot_model": MODEL})
        raised = None
        try:
            sim.run_with_robot({"steps": steps}, self)
        except Exception as error:  # noqa: BLE001 - the runner classifies every failure
            raised = error
        finally:
            sim.stop()
        return classify_run(
            planned_steps=steps,
            control_calls=self.calls,
            requested=self.requested,
            raised=raised,
        )


# --- mock end to end -----------------------------------------------------------------------


def test_mock_evaluator_stop_is_a_mission_failure_that_stops_the_mock_fully():
    robot = Robot()
    runner = Runner(robot, FallsOnTick(3))
    sim = FakeSimulator()
    result = runner.run(sim, steps=10)
    assert result.outcome is RunOutcome.MISSION_FAILURE
    assert result.stop == StopRequest(UPRIGHT, 3, "base below the upright height")
    assert result.error is None
    assert result.stops_run is True
    assert runner.calls == 3
    assert robot.calls == 2
    assert [call["tick"] for call in sim.control_calls] == [1, 2, 3]
    assert sim.stopped is True
    assert result.to_record() == {
        "outcome": "mission-failure",
        "planned_steps": 10,
        "control_calls": 3,
        "stop": {"reason": UPRIGHT, "tick": 3, "detail": "base below the upright height"},
        "error": None,
    }


def test_mock_run_without_a_stop_completes():
    runner = Runner(Robot(), FallsOnTick(99))
    result = runner.run(FakeSimulator(), steps=4)
    assert result == RunResult(RunOutcome.COMPLETED, 4, 4)
    assert result.stops_run is False
    assert result.to_record()["stop"] is None


def test_fake_simulator_lets_stop_requested_propagate_unchanged():
    request = StopRequest(UPRIGHT, 1)

    class Stops(Robot):
        def control(self, sensors, command):
            raise StopRequested(request)

    sim = FakeSimulator()
    sim.setup({**BASE, "robot_model": MODEL})
    with pytest.raises(StopRequested) as caught:
        sim.run_with_robot({"steps": 5}, Stops())
    assert caught.value.request is request
    assert len(sim.control_calls) == 1


def test_fake_simulator_never_raises_or_builds_a_stop_itself():
    source = (ROOT / "src" / "livingproof_sim" / "contract.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert "StopRequested" not in names
    assert "StopRequest" not in names
    robot = Robot()
    sim = FakeSimulator()
    sim.setup({**BASE, "robot_model": MODEL})
    sim.run_with_robot({"steps": 7}, robot)
    assert robot.calls == 7


class Swallower:
    """Mock simulator that catches StopRequested and carries on, then re-raises or returns."""

    def __init__(self, finish):
        self.finish = finish  # "last", "first" or "return"
        self.control_calls = []
        self.stopped = False

    def setup(self, config):
        pass

    def stop(self):
        self.stopped = True

    def run_with_robot(self, trial, robot):
        caught = []
        for tick in range(1, trial["steps"] + 1):
            self.control_calls.append(tick)
            try:
                robot.control({}, {})
            except StopRequested as stop:
                caught.append(stop)
        if self.finish == "return":
            return []
        raise caught[-1] if self.finish == "last" else caught[0]


@pytest.mark.parametrize("finish", ["last", "first"])
def test_a_simulator_that_catches_the_stop_keeps_going_and_reraises_is_an_execution_error(finish):
    runner = Runner(Robot(), FallsOnTick(3))
    sim = Swallower(finish)
    result = runner.run(sim, steps=10)
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "did not stop fully" in result.error
    assert result.stop.tick == 3
    assert result.stop.detail == "base below the upright height"
    assert result.control_calls == 10
    assert sim.control_calls == list(range(1, 11))
    assert result.to_record()["stop"]["tick"] == 3


def test_a_simulator_that_catches_the_stop_and_returns_records_the_first_stop_tick():
    runner = Runner(Robot(), FallsOnTick(3))
    result = runner.run(Swallower("return"), steps=10)
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "returned instead of letting StopRequested propagate" in result.error
    assert result.stop.tick == 3
    assert result.control_calls == 10


def test_the_runner_latches_the_first_stop_and_does_not_call_the_evaluator_or_robot_again():
    robot = Robot()
    evaluator = FallsOnTick(3)
    checked = []
    original = evaluator.check
    evaluator.check = lambda tick, sensors: checked.append(tick) or original(tick, sensors)
    runner = Runner(robot, evaluator)
    runner.run(Swallower("last"), steps=6)
    assert checked == [1, 2, 3]
    assert robot.calls == 2
    assert runner.requested.tick == 3


# --- StopRequest -----------------------------------------------------------------------------


@pytest.mark.parametrize("reason", [UPRIGHT, "fall", "hallway.reach-goal.within-60s", "a1"])
def test_stop_reason_accepts_spec_slugs(reason):
    assert StopRequest(reason, 1).reason == reason
    assert STOP_REASON_PATTERN.fullmatch(reason)


@pytest.mark.parametrize(
    "reason", ["", "Fell", "robot fell", "1fall", "hallway.", ".upright", "a..b", "a.1b", "x/y"]
)
def test_stop_reason_rejects_free_text(reason):
    with pytest.raises(ValueError, match="slug"):
        StopRequest(reason, 1)


@pytest.mark.parametrize("reason", [None, 7, b"fall"])
def test_stop_reason_must_be_a_string(reason):
    with pytest.raises(ValueError, match="slug"):
        StopRequest(reason, 1)


@pytest.mark.parametrize("tick", [0, -1, True, 1.0, "1", None])
def test_stop_tick_must_be_a_positive_integer(tick):
    with pytest.raises(ValueError, match="tick"):
        StopRequest(UPRIGHT, tick)


def test_stop_detail_must_be_a_string():
    with pytest.raises(TypeError, match="detail"):
        StopRequest(UPRIGHT, 1, detail=None)


def test_stop_request_is_frozen_and_records_plain_data():
    request = StopRequest(UPRIGHT, 4)
    with pytest.raises(AttributeError):
        request.tick = 5
    assert request.to_record() == {"reason": UPRIGHT, "tick": 4, "detail": ""}


def test_stop_requested_carries_a_stop_request_only():
    request = StopRequest(UPRIGHT, 2)
    error = StopRequested(request)
    assert error.request is request
    assert UPRIGHT in str(error) and "tick 2" in str(error)
    with pytest.raises(TypeError, match="StopRequest"):
        StopRequested(UPRIGHT)


# --- classify_run: no evaluator stop ----------------------------------------------------------


def test_exact_count_without_a_stop_completes():
    assert classify_run(planned_steps=5, control_calls=5).outcome is RunOutcome.COMPLETED


@pytest.mark.parametrize("calls", [0, 4, 6], ids=["none", "short", "long"])
def test_short_or_long_count_without_a_stop_is_an_execution_error(calls):
    result = classify_run(planned_steps=5, control_calls=calls)
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert f"{calls} times" in result.error and "no evaluator stop" in result.error
    assert result.stop is None and result.stops_run is True


def test_infrastructure_exception_is_an_execution_error_even_with_the_full_count():
    result = classify_run(planned_steps=5, control_calls=5, raised=RuntimeError("engine died"))
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "RuntimeError: engine died" in result.error


def test_a_stop_the_evaluator_did_not_request_is_an_execution_error():
    raised = StopRequested(StopRequest(UPRIGHT, 2))
    result = classify_run(planned_steps=5, control_calls=2, raised=raised)
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "did not request" in result.error
    assert result.stop is None


# --- classify_run: evaluator stop -------------------------------------------------------------


def test_stop_raised_on_its_tick_is_a_mission_failure():
    request = StopRequest(UPRIGHT, 3)
    for raised in (StopRequested(request), StopRequested(StopRequest(UPRIGHT, 3))):
        result = classify_run(planned_steps=5, control_calls=3, requested=request, raised=raised)
        assert result == RunResult(RunOutcome.MISSION_FAILURE, 5, 3, request)


def test_a_simulator_that_swallows_the_stop_and_returns_is_an_execution_error():
    request = StopRequest(UPRIGHT, 3)
    result = classify_run(planned_steps=5, control_calls=3, requested=request)
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "returned instead of letting StopRequested propagate" in result.error
    assert result.stop == request


def test_stop_on_the_last_planned_tick_is_a_mission_failure():
    request = StopRequest(UPRIGHT, 5)
    result = classify_run(
        planned_steps=5, control_calls=5, requested=request, raised=StopRequested(request)
    )
    assert result.outcome is RunOutcome.MISSION_FAILURE


@pytest.mark.parametrize("calls", [2, 4, 9], ids=["short", "kept-going", "long"])
def test_a_run_that_did_not_stop_fully_on_the_stop_tick_is_an_execution_error(calls):
    request = StopRequest(UPRIGHT, 3)
    result = classify_run(
        planned_steps=5, control_calls=calls, requested=request, raised=StopRequested(request)
    )
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "did not stop fully" in result.error
    assert result.stop == request


def test_another_exception_after_a_stop_is_an_execution_error():
    request = StopRequest(UPRIGHT, 3)
    result = classify_run(
        planned_steps=5, control_calls=3, requested=request, raised=OSError("disk full")
    )
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "OSError" in result.error


def test_a_different_stop_than_the_one_requested_is_an_execution_error():
    request = StopRequest(UPRIGHT, 3)
    forged = StopRequested(StopRequest("hallway.reach-goal", 3))
    result = classify_run(planned_steps=5, control_calls=3, requested=request, raised=forged)
    assert result.outcome is RunOutcome.EXECUTION_ERROR


def test_a_stop_past_the_planned_ticks_is_an_execution_error():
    request = StopRequest(UPRIGHT, 6)
    result = classify_run(
        planned_steps=5, control_calls=6, requested=request, raised=StopRequested(request)
    )
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert "planned only 5" in result.error


def test_requested_must_be_a_stop_request():
    with pytest.raises(TypeError, match="StopRequest"):
        classify_run(planned_steps=1, control_calls=1, requested={"reason": UPRIGHT, "tick": 1})


@pytest.mark.parametrize("field", ["planned_steps", "control_calls"])
@pytest.mark.parametrize("value", [-1, True, 1.0, None])
def test_counts_must_be_non_negative_integers(field, value):
    counts = {"planned_steps": 1, "control_calls": 1, field: value}
    with pytest.raises(ValueError, match=field):
        classify_run(**counts)


def test_execution_error_records_the_error_and_requested_stop():
    request = StopRequest(UPRIGHT, 2)
    record = classify_run(
        planned_steps=5, control_calls=4, requested=request, raised=StopRequested(request)
    ).to_record()
    assert record["outcome"] == "execution-error"
    assert record["stop"] == request.to_record()
    assert "did not stop fully" in record["error"]


# --- exports and docs -------------------------------------------------------------------------


def test_stop_contract_is_exported():
    for name in (
        "STOP_REASON_PATTERN",
        "RunOutcome",
        "RunResult",
        "StopRequest",
        "StopRequested",
        "classify_run",
    ):
        assert name in livingproof_sim.__all__
        assert hasattr(livingproof_sim, name)
    assert [outcome.value for outcome in RunOutcome] == [
        "completed",
        "mission-failure",
        "execution-error",
    ]


def test_docs_record_the_decision_and_every_outcome():
    docs = (ROOT / "docs" / "simulators.md").read_text(encoding="utf-8")
    section = docs.split("## Stopping a trial early", 1)[1].split("\n## ", 1)[0]
    assert "livingproof-sim/issues/25" in section
    assert "evaluator's job, not the simulator's" in section
    assert "The first stop is final" in section
    assert "did not stop fully" in section
    for outcome in RunOutcome:
        assert re.search(rf"\| `{outcome.value}`", section), outcome.value
    for name in ("StopRequest(", "StopRequested(", "classify_run(", "RunResult", "to_record()"):
        assert name in section, name
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Stopping a trial early" in readme
    assert "mission-failure" in readme and "execution-error" in readme
    assert "The first stop is final" in readme
    stop_source = (ROOT / "src" / "livingproof_sim" / "stop.py").read_text(encoding="utf-8")
    assert "The first stop is final:" in stop_source  # module docstring
    assert "The first stop is final. The runner keeps" in stop_source  # StopRequested docstring
