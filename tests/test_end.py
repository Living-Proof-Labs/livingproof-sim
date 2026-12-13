# SPDX-License-Identifier: Apache-2.0
"""Ending a closed-loop trial early (livingproof-verifier#73).

Outcomes are asserted by `RunOutcome` and the recorded fields, never by message text.
"""

import ast
from pathlib import Path

import pytest

import livingproof_sim
from livingproof_sim import (
    END_REASON_PATTERN,
    EndRequest,
    EndTrial,
    FakeSimulator,
    RunOutcome,
    RunResult,
    classify_run,
)
from livingproof_sim.contract import MOCK_MEDIA_FILE

ROOT = Path(__file__).resolve().parents[1]
BASE = {"trial": "t1", "world": None, "robot": None}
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
EXIT = "mission-done"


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


class Runner:
    """Mock runner: wraps the robot and ends the trial on tick `end_on`; the first end is final."""

    def __init__(self, robot, end_on, reason=EXIT):
        self._robot = robot
        self.end_on = end_on
        self.reason = reason
        self.calls = 0
        self.ended = None
        self.sensors = []

    def model(self):
        return self._robot.model()

    def control(self, sensors, command):
        self.calls += 1
        if self.ended is not None:
            raise EndTrial(self.ended)
        self.sensors.append(sensors)
        if self.calls >= self.end_on:
            self.ended = EndRequest(self.reason, self.calls, "crossed the exit")
            raise EndTrial(self.ended)
        return self._robot.control(sensors, command)

    def run(self, sim, steps, config=None):
        sim.setup(config or {**BASE, "robot_model": MODEL})
        raised, observations = None, None
        try:
            observations = sim.run_with_robot({"steps": steps}, self)
        except Exception as error:  # noqa: BLE001 - the runner classifies every failure
            raised = error
        finally:
            sim.stop()
        result = classify_run(
            planned_steps=steps,
            control_calls=self.calls,
            ended=self.ended,
            raised=raised,
            observations=None if observations is None else len(observations),
        )
        return result, observations


# --- mock end to end -------------------------------------------------------------------------


def test_an_early_end_keeps_the_recording_up_to_the_ending_call(tmp_path):
    robot = Robot()
    runner = Runner(robot, end_on=3)
    sim = FakeSimulator()
    config = {**BASE, "robot_model": MODEL, "media_dir": str(tmp_path)}
    result, observations = runner.run(sim, steps=10, config=config)
    assert result.outcome is RunOutcome.ENDED_EARLY
    assert result.end == EndRequest(EXIT, 3, "crossed the exit")
    assert result.error is None
    assert [o.step for o in observations] == [0, 1, 2]
    assert observations[-1].values == runner.sensors[-1]
    assert robot.calls == 2
    assert [call["tick"] for call in sim.control_calls] == [1, 2, 3]
    assert (tmp_path / MOCK_MEDIA_FILE).is_file()
    assert sim.stopped is True
    assert result.to_record() == {
        "outcome": "ended-early",
        "planned_steps": 10,
        "control_calls": 3,
        "end": {"reason": EXIT, "tick": 3, "detail": "crossed the exit"},
        "error": None,
    }


def test_an_end_on_the_first_tick_returns_the_initial_observation():
    result, observations = Runner(Robot(), end_on=1).run(FakeSimulator(), steps=5)
    assert result.outcome is RunOutcome.ENDED_EARLY
    assert [o.step for o in observations] == [0]


def test_a_run_the_runner_never_ends_completes_with_every_observation():
    result, observations = Runner(Robot(), end_on=99).run(FakeSimulator(), steps=4)
    assert result == RunResult(RunOutcome.COMPLETED, 4, 4)
    assert len(observations) == 5
    assert result.to_record()["end"] is None


def test_the_fake_simulator_returns_instead_of_letting_the_end_propagate():
    request = EndRequest("left-world", 2)

    class Ends(Robot):
        def control(self, sensors, command):
            self.calls += 1
            if self.calls == 2:
                raise EndTrial(request)
            return {}

    sim = FakeSimulator()
    sim.setup({**BASE, "robot_model": MODEL})
    observations = sim.run_with_robot({"steps": 5}, Ends())
    assert len(observations) == 2
    assert len(sim.control_calls) == 2


def test_the_fake_simulator_never_raises_or_builds_an_end_itself():
    tree = ast.parse((ROOT / "src" / "livingproof_sim" / "contract.py").read_text(encoding="utf-8"))
    raised = [n for n in ast.walk(tree) if isinstance(n, ast.Raise) and "EndTrial" in ast.dump(n)]
    built = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "EndRequest"
    ]
    assert raised == [] and built == []


class Misbehaves:
    """Mock simulator that mishandles the end: re-raises it, keeps going, or returns too much."""

    def __init__(self, how):
        self.how = how
        self.stopped = False

    def setup(self, config):
        pass

    def stop(self):
        self.stopped = True

    def run_with_robot(self, trial, robot):
        observations = [livingproof_sim.SimulationObservation(0, 0.0, {})]
        for tick in range(1, trial["steps"] + 1):
            try:
                robot.control({}, {})
            except EndTrial:
                if self.how == "propagate":
                    raise
                if self.how == "extra":
                    return [*observations, livingproof_sim.SimulationObservation(tick, 0.0, {})]
                if self.how == "return":
                    return observations
            observations.append(livingproof_sim.SimulationObservation(tick, 0.0, {}))
        return observations


@pytest.mark.parametrize("how", ["propagate", "continue", "extra"])
def test_a_simulator_that_mishandles_the_end_is_an_execution_error(how):
    result, _ = Runner(Robot(), end_on=3).run(Misbehaves(how), steps=6)
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert result.end.tick == 3
    assert result.to_record()["end"]["tick"] == 3


def test_a_simulator_that_handles_the_end_is_ended_early():
    result, _ = Runner(Robot(), end_on=3).run(Misbehaves("return"), steps=6)
    assert result.outcome is RunOutcome.ENDED_EARLY


def test_the_runner_latches_the_first_end_and_does_not_call_the_robot_again():
    robot = Robot()
    runner = Runner(robot, end_on=2)
    runner.run(Misbehaves("continue"), steps=5)
    assert robot.calls == 1
    assert runner.ended.tick == 2
    assert runner.calls == 5


# --- EndRequest and EndTrial ------------------------------------------------------------------


@pytest.mark.parametrize("reason", [EXIT, "left-world", "adapter-or-scenario-done", "a.b-c"])
def test_end_reason_accepts_slugs(reason):
    assert EndRequest(reason, 1).reason == reason
    assert END_REASON_PATTERN.fullmatch(reason)


@pytest.mark.parametrize("reason", ["Mission done", "", "left world", "-x", "x."])
def test_end_reason_rejects_free_text(reason):
    with pytest.raises(ValueError):
        EndRequest(reason, 1)


@pytest.mark.parametrize("tick", [0, -1, True, 1.0, "1"])
def test_end_tick_must_be_a_positive_integer(tick):
    with pytest.raises(ValueError):
        EndRequest(EXIT, tick)


def test_end_detail_must_be_a_string():
    with pytest.raises(TypeError):
        EndRequest(EXIT, 1, detail=3)


def test_end_trial_carries_an_end_request_only():
    request = EndRequest(EXIT, 2)
    assert EndTrial(request).request is request
    with pytest.raises(TypeError):
        EndTrial("mission-done")


# --- classify_run -----------------------------------------------------------------------------


def classify(**kwargs):
    return classify_run(**{"planned_steps": 5, "control_calls": 5, **kwargs}).outcome


@pytest.mark.parametrize(
    "kwargs, outcome",
    [
        ({}, RunOutcome.COMPLETED),
        ({"observations": 6}, RunOutcome.COMPLETED),
        ({"observations": 5}, RunOutcome.EXECUTION_ERROR),
        ({"control_calls": 4}, RunOutcome.EXECUTION_ERROR),
        ({"control_calls": 6}, RunOutcome.EXECUTION_ERROR),
        ({"raised": RuntimeError("boom")}, RunOutcome.EXECUTION_ERROR),
        ({"raised": EndTrial(EndRequest(EXIT, 5))}, RunOutcome.EXECUTION_ERROR),
        ({"control_calls": 3, "ended": EndRequest(EXIT, 3)}, RunOutcome.ENDED_EARLY),
        (
            {"control_calls": 3, "ended": EndRequest(EXIT, 3), "observations": 3},
            RunOutcome.ENDED_EARLY,
        ),
        (
            {"control_calls": 3, "ended": EndRequest(EXIT, 3), "observations": 4},
            RunOutcome.EXECUTION_ERROR,
        ),
        ({"ended": EndRequest(EXIT, 5)}, RunOutcome.ENDED_EARLY),
        ({"control_calls": 4, "ended": EndRequest(EXIT, 3)}, RunOutcome.EXECUTION_ERROR),
        (
            {
                "control_calls": 3,
                "ended": EndRequest(EXIT, 3),
                "raised": EndTrial(EndRequest(EXIT, 3)),
            },
            RunOutcome.EXECUTION_ERROR,
        ),
        ({"control_calls": 6, "ended": EndRequest(EXIT, 6)}, RunOutcome.EXECUTION_ERROR),
    ],
)
def test_classify_run(kwargs, outcome):
    assert classify(**kwargs) is outcome


def test_an_execution_error_records_the_error_and_the_end():
    result = classify_run(planned_steps=5, control_calls=4, ended=EndRequest(EXIT, 3))
    assert result.outcome is RunOutcome.EXECUTION_ERROR
    assert isinstance(result.error, str) and result.error
    assert result.end == EndRequest(EXIT, 3)


def test_ended_must_be_an_end_request():
    with pytest.raises(TypeError):
        classify_run(planned_steps=1, control_calls=1, ended="mission-done")


@pytest.mark.parametrize("field", ["planned_steps", "control_calls", "observations"])
@pytest.mark.parametrize("value", [-1, 1.5, True, "2"])
def test_counts_must_be_non_negative_integers(field, value):
    with pytest.raises(ValueError):
        classify_run(**{"planned_steps": 2, "control_calls": 2, field: value})


# --- exports ----------------------------------------------------------------------------------


def test_the_end_contract_is_exported_and_the_old_stop_path_is_gone():
    for name in (
        "END_REASON_PATTERN",
        "EndRequest",
        "EndTrial",
        "RunOutcome",
        "RunResult",
        "classify_run",
    ):
        assert name in livingproof_sim.__all__
        assert hasattr(livingproof_sim, name)
    for name in ("STOP_REASON_PATTERN", "StopRequest", "StopRequested"):
        assert name not in livingproof_sim.__all__
        assert not hasattr(livingproof_sim, name)
    assert [outcome.value for outcome in RunOutcome] == [
        "completed",
        "ended-early",
        "execution-error",
    ]
    with pytest.raises(TypeError):
        classify_run(planned_steps=1, control_calls=1, requested=None)
