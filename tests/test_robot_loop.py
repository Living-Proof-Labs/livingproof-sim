# SPDX-License-Identifier: Apache-2.0
import ast
import re
import sys
from pathlib import Path

import pytest

import livingproof_sim
from livingproof_sim import (
    ContractValidationError,
    ControlledSimulator,
    FakeSimulator,
    RobotController,
    Simulator,
    load_sim,
)

# The required setup keys: trial and world, and robot (null for an open-loop run).
BASE = {"trial": "t1", "world": None, "robot": None}
HALLWAY = {"id": "hallway", "version": "1"}


ROOT = Path(__file__).resolve().parents[1]

MODEL = {
    "format": "mjcf",
    "path": "/models/robot.xml",
    "sha256": "0" * 64,
    "base_body": "pelvis",
    "keyframe": "stand",
    "actuators": ["hip", "knee"],
    "sensors": ["imu-gyro"],
    "control_dt_s": 0.05,
}


class FakeModel:
    def __init__(self, config):
        self._config = config

    def to_config(self):
        return dict(self._config)


class Robot:
    """Structural double with the two methods of livingproof-robot's ControllableRobot."""

    def __init__(self, model=MODEL, targets=None):
        self._model = model
        self._targets = targets if targets is not None else [{"hip": 0.1, "knee": -0.2}]
        self.calls = []

    def model(self):
        return FakeModel(self._model)

    def control(self, sensors, command):
        self.calls.append((sensors, command))
        index = min(len(self.calls) - 1, len(self._targets) - 1)
        return dict(self._targets[index])


class ThreeMethodSim:
    def setup(self, config):
        pass

    def run(self, trial):
        return []

    def stop(self):
        pass


def _write_dist(root: Path, entry_points: str) -> None:
    folder = root / "plain_sims-1.0.dist-info"
    folder.mkdir(parents=True)
    folder.joinpath("METADATA").write_text(
        "Metadata-Version: 2.1\nName: plain-sims\nVersion: 1.0\n", encoding="utf-8"
    )
    folder.joinpath("entry_points.txt").write_text(entry_points, encoding="utf-8")


def _documented_value_keys() -> dict[str, str]:
    docs = (ROOT / "docs" / "simulators.md").read_text(encoding="utf-8")
    section = docs.split("### Observation values in a robot loop", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| ([^|]+) \|", section, flags=re.MULTILINE)
    return {key: who.strip() for key, who in rows}


def _ready(model=MODEL) -> FakeSimulator:
    fake = FakeSimulator()
    fake.setup({**BASE, "robot_model": model} if model is not None else BASE)
    return fake


def test_protocols_are_exported():
    assert livingproof_sim.ControlledSimulator is ControlledSimulator
    assert livingproof_sim.RobotController is RobotController
    for name in ("ControlledSimulator", "RobotController"):
        assert name in livingproof_sim.__all__


def test_step_is_not_part_of_the_contract():
    assert not hasattr(livingproof_sim, "SteppableSimulator")
    assert "SteppableSimulator" not in livingproof_sim.__all__
    assert not hasattr(FakeSimulator, "step")
    assert not hasattr(FakeSimulator(), "step_commands")


def test_three_method_sim_is_still_a_simulator_and_loads(monkeypatch, tmp_path):
    (tmp_path / "plain_sim.py").write_text(
        "class ThreeMethodSim:\n"
        "    def setup(self, config):\n        pass\n"
        "    def run(self, trial):\n        return []\n"
        "    def stop(self):\n        pass\n"
        "def build():\n"
        "    return ThreeMethodSim()\n",
        encoding="utf-8",
    )
    _write_dist(tmp_path, "[livingproof.sims]\nplain = plain_sim:build\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "plain_sim", raising=False)
    assert isinstance(ThreeMethodSim(), Simulator)
    assert not isinstance(ThreeMethodSim(), ControlledSimulator)
    sim = load_sim("plain")
    assert type(sim).__name__ == "ThreeMethodSim"
    assert not isinstance(sim, ControlledSimulator)


def test_fake_simulator_is_controlled_and_a_simulator():
    assert isinstance(FakeSimulator(), ControlledSimulator)
    assert isinstance(FakeSimulator(), Simulator)
    assert isinstance(load_sim("mock"), ControlledSimulator)


def test_controlled_simulator_requires_the_simulator_methods_too():
    class LoopOnly:
        def run_with_robot(self, trial, robot):
            return []

    assert not isinstance(LoopOnly(), ControlledSimulator)


def test_robot_controller_needs_model_and_control():
    class ControlOnly:
        def control(self, sensors, command):
            return {}

    assert isinstance(Robot(), RobotController)
    assert not isinstance(ControlOnly(), RobotController)
    assert not isinstance(object(), RobotController)


def test_run_without_a_robot_is_unchanged_after_setup_with_a_robot_model():
    fake = FakeSimulator()
    fake.setup({**BASE, "world": HALLWAY, "robot_model": MODEL})
    first, second = fake.run({"name": "t1"})
    assert first.values == {"status": "ready", "simulator": "mock", "world": HALLWAY}
    assert (second.step, second.time_s, second.values) == (1, 0.02, {"status": "done"})
    assert fake.control_calls == []


def test_control_is_called_once_per_period_at_each_control_dt():
    fake = _ready()
    robot = Robot()
    observations = fake.run_with_robot({"steps": 3}, robot)
    assert len(robot.calls) == 3
    assert [call["tick"] for call in fake.control_calls] == [1, 2, 3]
    assert [call["time_s"] for call in fake.control_calls] == [0.0, 0.05, 0.10]
    assert [obs.step for obs in observations] == [0, 1, 2, 3]
    assert [obs.time_s for obs in observations] == [0.0, 0.05, 0.10, 0.15]


def test_default_steps_and_control_dt_without_a_robot_model_anywhere():
    fake = _ready(model=None)
    robot = Robot(model={"actuators": ["hip"]})
    observations = fake.run_with_robot({}, robot)
    assert len(robot.calls) == 3
    assert [obs.time_s for obs in observations] == [0.0, 0.02, 0.04, 0.06]


def test_robot_model_falls_back_to_the_robots_own_model():
    fake = _ready(model=None)
    robot = Robot(model={**MODEL, "control_dt_s": 0.1})
    observations = fake.run_with_robot({"steps": 2}, robot)
    assert [obs.time_s for obs in observations] == [0.0, 0.1, 0.2]
    assert observations[0].values["robot_model"] == {**MODEL, "control_dt_s": 0.1}


def test_setup_robot_model_wins_over_the_robots_own_model():
    fake = _ready()
    observations = fake.run_with_robot({"steps": 1}, Robot(model={**MODEL, "control_dt_s": 0.5}))
    assert observations[-1].time_s == 0.05
    assert observations[-1].values["robot_model"]["path"] == "/models/robot.xml"


def test_zero_steps_makes_no_control_calls():
    fake = _ready()
    robot = Robot()
    observations = fake.run_with_robot({"steps": 0}, robot)
    assert robot.calls == []
    assert [obs.step for obs in observations] == [0]


def test_control_receives_previous_observation_values_and_the_trial_command():
    fake = _ready()
    robot = Robot(targets=[{"hip": 0.1, "knee": -0.2}, {"hip": 0.3, "knee": 0.0}])
    command = {"velocity_command": [0.5, 0.0, 0.0]}
    observations = fake.run_with_robot({"steps": 2, "command": command}, robot)
    first_sensors, first_command = robot.calls[0]
    second_sensors, second_command = robot.calls[1]
    assert first_sensors == observations[0].values
    assert first_sensors["actuator_targets"] == {}
    assert second_sensors == observations[1].values
    assert second_sensors["actuator_targets"] == {"hip": 0.1, "knee": -0.2}
    assert first_command == command == second_command
    assert first_command is not command


def test_command_defaults_to_empty():
    fake = _ready()
    robot = Robot()
    fake.run_with_robot({"steps": 1}, robot)
    assert robot.calls[0][1] == {}
    assert fake.control_calls[0]["command"] == {}


def test_targets_apply_to_the_next_period_and_are_echoed():
    fake = _ready()
    robot = Robot(targets=[{"hip": 0.1, "knee": -0.2}, {"hip": 0.3, "knee": 0.0}])
    observations = fake.run_with_robot({"steps": 2}, robot)
    assert observations[1].values["actuator_targets"] == {"hip": 0.1, "knee": -0.2}
    assert observations[2].values["actuator_targets"] == {"hip": 0.3, "knee": 0.0}
    assert observations[2].values["joints"] == {
        "hip": {"position": 0.3, "velocity": 0.0},
        "knee": {"position": 0.0, "velocity": 0.0},
    }
    assert observations[0].values["sensors"] == {"imu-gyro": [0.0]}
    assert observations[1].values["robot_model"] == MODEL


def test_empty_targets_keep_the_previous_targets():
    fake = _ready()
    robot = Robot(targets=[{"hip": 0.4, "knee": 0.5}, {}])
    observations = fake.run_with_robot({"steps": 2}, robot)
    assert observations[2].values["actuator_targets"] == {"hip": 0.4, "knee": 0.5}


def test_control_calls_record_sensors_by_value():
    fake = _ready()
    fake.run_with_robot({"steps": 2}, Robot(targets=[{"hip": 0.1}, {"hip": 0.2}]))
    assert fake.control_calls[0]["sensors"]["actuator_targets"] == {}
    assert fake.control_calls[1]["sensors"]["actuator_targets"] == {"hip": 0.1}


def test_robot_cannot_change_the_simulator_state_through_sensors():
    class Mutating(Robot):
        def control(self, sensors, command):
            sensors["actuator_targets"]["hip"] = 99.0
            sensors["robot_model"]["path"] = "/mutated.xml"
            return {"hip": 0.1}

    fake = _ready()
    observations = fake.run_with_robot({"steps": 2}, Mutating())
    assert observations[1].values["robot_model"]["path"] == "/models/robot.xml"
    assert fake.control_calls[1]["sensors"]["actuator_targets"] == {"hip": 0.1}


def test_run_with_robot_before_setup_and_after_stop_raise():
    fake = FakeSimulator()
    robot = Robot()
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called before run_with_robot"):
        fake.run_with_robot({}, robot)
    fake.setup(BASE)
    fake.run_with_robot({"steps": 1}, robot)
    fake.stop()
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called before run_with_robot"):
        fake.run_with_robot({}, robot)
    assert len(robot.calls) == 1


def test_robot_without_control_is_rejected():
    class ModelOnly:
        def model(self):
            return FakeModel(MODEL)

    fake = _ready()
    with pytest.raises(TypeError, match="control"):
        fake.run_with_robot({}, ModelOnly())
    assert fake.control_calls == []


@pytest.mark.parametrize("bad", [-1, 1.5, "3", True])
def test_bad_steps_are_rejected(bad):
    fake = _ready()
    robot = Robot()
    with pytest.raises(ValueError, match="steps"):
        fake.run_with_robot({"steps": bad}, robot)
    assert robot.calls == []


def test_bad_command_is_rejected():
    with pytest.raises(TypeError, match="command"):
        _ready().run_with_robot({"command": [1]}, Robot())


@pytest.mark.parametrize(
    "returned", [[0.1], {"hip": "0.1"}, {"hip": True}], ids=["list", "string", "bool"]
)
def test_bad_control_results_are_rejected(returned):
    class Bad(Robot):
        def control(self, sensors, command):
            return returned

    with pytest.raises(TypeError):
        _ready().run_with_robot({"steps": 1}, Bad())


def test_none_control_result_counts_as_no_change():
    class Quiet(Robot):
        def control(self, sensors, command):
            return None

    observations = _ready().run_with_robot({"steps": 2}, Quiet())
    assert observations[-1].values["actuator_targets"] == {}


@pytest.mark.parametrize("bad", [0, -0.1, "0.02", True])
def test_setup_rejects_a_bad_control_dt(bad):
    fake = FakeSimulator()
    with pytest.raises(ValueError, match="control_dt_s"):
        fake.setup({**BASE, "robot_model": {**MODEL, "control_dt_s": bad}})
    assert fake.setup_configs == []


def test_a_bad_control_dt_from_the_robots_own_model_is_rejected():
    fake = _ready(model=None)
    with pytest.raises(ValueError, match="control_dt_s"):
        fake.run_with_robot({}, Robot(model={**MODEL, "control_dt_s": 0}))


def test_setup_rejects_a_non_mapping_robot_model():
    with pytest.raises(ContractValidationError, match="robot_model"):
        FakeSimulator().setup({**BASE, "robot_model": ["not", "a", "mapping"]})


def test_loop_observation_values_have_exactly_the_documented_keys():
    documented = _documented_value_keys()
    assert {k for k, who in documented.items() if who == "every controlled simulator"} == {
        "sensors",
        "joints",
        "base_pose",
        "contacts",
    }
    observations = _ready().run_with_robot({"steps": 1}, Robot())
    for obs in observations:
        assert set(obs.values) == set(documented)
    assert observations[0].values["base_pose"] == {
        "position": [0.0, 0.0, 0.0],
        "quaternion": [1.0, 0.0, 0.0, 0.0],
    }
    assert observations[0].values["contacts"] == []


def test_setup_config_keys_are_documented():
    docs = (ROOT / "docs" / "simulators.md").read_text(encoding="utf-8")
    for key in ("trial", "world", "robot", "robot_model"):
        assert f"| `{key}` |" in docs, f"setup key {key} is not documented"
    for key in (
        "format",
        "path",
        "sha256",
        "base_body",
        "keyframe",
        "actuators",
        "sensors",
        "control_dt_s",
    ):
        assert f"| `{key}` |" in docs, f"robot_model key {key} is not documented"
    for phrase in ("ControlledSimulator", "run_with_robot", "RobotController", "control_calls"):
        assert phrase in docs, f"docs do not mention {phrase}"
    assert "Steppable" not in docs and "`step(" not in docs


def test_readme_documents_the_robot_loop():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for phrase in (
        "ControlledSimulator",
        "run_with_robot",
        "robot_model",
        "still a valid `Simulator`",
        "robot never knows about a simulator",
    ):
        assert phrase in readme, f"README does not mention {phrase}"
    assert "Steppable" not in readme


def test_the_simulator_imports_only_the_robot_schema_registry():
    """livingproof-sim uses livingproof-robot only for its schemas and their registry (#30)."""
    imported = set()
    for path in (ROOT / "src" / "livingproof_sim").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("livingproof_robot"), path.name
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "livingproof_robot"
            ):
                imported |= {(path.name, node.module, alias.name) for alias in node.names}
    assert imported == {
        ("validation.py", "livingproof_robot", "CONTROL_TARGETS_SCHEMA_ID"),
        ("validation.py", "livingproof_robot", "RobotSchemaError"),
        ("validation.py", "livingproof_robot", "schema_registry"),
        ("validation.py", "livingproof_robot", "validate_targets"),
    }
