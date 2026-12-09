# SPDX-License-Identifier: Apache-2.0
import re
import sys
from pathlib import Path

import pytest

import livingproof_sim
from livingproof_sim import (
    FakeSimulator,
    SimulationObservation,
    Simulator,
    SteppableSimulator,
    load_sim,
)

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


class ThreeMethodSim:
    def setup(self, config):
        self.config = config

    def run(self, trial):
        return [SimulationObservation(step=0, time_s=0.0)]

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
    section = docs.split("### Step observation values", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| ([^|]+) \|", section, flags=re.MULTILINE)
    return {key: who.strip() for key, who in rows}


def test_steppable_simulator_is_exported():
    assert livingproof_sim.SteppableSimulator is SteppableSimulator
    assert "SteppableSimulator" in livingproof_sim.__all__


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
    assert not isinstance(ThreeMethodSim(), SteppableSimulator)
    sim = load_sim("plain")
    assert type(sim).__name__ == "ThreeMethodSim"
    assert not isinstance(sim, SteppableSimulator)


def test_fake_simulator_is_steppable():
    assert isinstance(FakeSimulator(), SteppableSimulator)
    assert isinstance(FakeSimulator(), Simulator)
    assert isinstance(load_sim("mock"), SteppableSimulator)


def test_steppable_requires_the_simulator_methods_too():
    class StepOnly:
        def step(self, command):
            return SimulationObservation(step=1, time_s=0.0)

    assert not isinstance(StepOnly(), SteppableSimulator)


def test_three_steps_advance_by_control_dt_and_record_commands():
    fake = FakeSimulator()
    fake.setup({"robot": "mock", "robot_model": MODEL})
    commands = [
        {"actuator_targets": {"hip": 0.1, "knee": -0.2}},
        {"actuator_targets": {"hip": 0.3, "knee": 0.0}},
        {},
    ]
    observations = [fake.step(command) for command in commands]
    assert [obs.time_s for obs in observations] == [0.05, 0.10, 0.15]
    assert [obs.step for obs in observations] == [1, 2, 3]
    assert fake.step_commands == commands


def test_default_control_dt_is_used_without_a_robot_model():
    fake = FakeSimulator()
    fake.setup({"world": "hallway"})
    first = fake.step({})
    second = fake.step({})
    assert (first.step, first.time_s) == (1, 0.02)
    assert (second.step, second.time_s) == (2, 0.04)
    assert first.values["robot_model"] is None


def test_step_echoes_targets_and_robot_model():
    fake = FakeSimulator()
    fake.setup({"robot_model": MODEL})
    obs = fake.step({"actuator_targets": {"hip": 0.1, "knee": -0.2}})
    assert obs.values["actuator_targets"] == {"hip": 0.1, "knee": -0.2}
    assert obs.values["robot_model"]["path"] == "/models/robot.xml"
    assert obs.values["robot_model"] == MODEL
    assert obs.values["joints"] == {
        "hip": {"position": 0.1, "velocity": 0.0},
        "knee": {"position": -0.2, "velocity": 0.0},
    }
    assert obs.values["sensors"] == {"imu-gyro": [0.0]}


@pytest.mark.parametrize("empty", [{}, {"actuator_targets": {}}, {"actuator_targets": None}])
def test_empty_command_keeps_previous_targets(empty):
    fake = FakeSimulator()
    fake.setup({"robot_model": MODEL})
    fake.step({"actuator_targets": {"hip": 0.4, "knee": 0.5}})
    obs = fake.step(empty)
    assert obs.values["actuator_targets"] == {"hip": 0.4, "knee": 0.5}
    assert obs.values["joints"]["hip"]["position"] == 0.4


def test_targets_start_empty_and_new_targets_replace_old():
    fake = FakeSimulator()
    fake.setup({"robot_model": MODEL})
    assert fake.step({}).values["actuator_targets"] == {}
    fake.step({"actuator_targets": {"hip": 0.4, "knee": 0.5}})
    obs = fake.step({"actuator_targets": {"hip": 0.6}})
    assert obs.values["actuator_targets"] == {"hip": 0.6}


def test_step_values_are_not_shared_with_the_simulator():
    fake = FakeSimulator()
    model = dict(MODEL)
    fake.setup({"robot_model": model})
    targets = {"hip": 0.1}
    obs = fake.step({"actuator_targets": targets})
    targets["hip"] = 9.0
    model["path"] = "/elsewhere.xml"
    obs.values["actuator_targets"]["hip"] = 7.0
    obs.values["robot_model"]["path"] = "/mutated.xml"
    again = fake.step({})
    assert again.values["actuator_targets"] == {"hip": 0.1}
    assert again.values["robot_model"]["path"] == "/models/robot.xml"


def test_step_before_setup_and_after_stop_raise():
    fake = FakeSimulator()
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called before step"):
        fake.step({})
    fake.setup({"robot_model": MODEL})
    fake.step({})
    fake.stop()
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called before step"):
        fake.step({})
    assert fake.step_commands == [{}]


def test_run_is_unchanged_alongside_step():
    fake = FakeSimulator()
    fake.setup({"world": "hallway", "robot_model": MODEL})
    fake.step({"actuator_targets": {"hip": 0.1}})
    first, second = fake.run({"name": "t1"})
    assert first.values == {"status": "ready", "simulator": "mock", "world": "hallway"}
    assert (second.step, second.time_s, second.values) == (1, 0.02, {"status": "done"})


def test_setup_resets_step_and_targets():
    fake = FakeSimulator()
    fake.setup({"robot_model": MODEL})
    fake.step({"actuator_targets": {"hip": 0.1}})
    fake.step({})
    fake.stop()
    fake.setup({"robot_model": {**MODEL, "control_dt_s": 0.01}})
    obs = fake.step({})
    assert (obs.step, obs.time_s) == (1, 0.01)
    assert obs.values["actuator_targets"] == {}


@pytest.mark.parametrize("bad", [0, -0.1, "0.02", True])
def test_setup_rejects_a_bad_control_dt(bad):
    fake = FakeSimulator()
    with pytest.raises(ValueError, match="control_dt_s"):
        fake.setup({"robot_model": {**MODEL, "control_dt_s": bad}})
    assert fake.setup_configs == []


def test_setup_rejects_a_non_mapping_robot_model():
    with pytest.raises(TypeError, match="robot_model"):
        FakeSimulator().setup({"robot_model": ["not", "a", "mapping"]})


@pytest.mark.parametrize(
    "command",
    [
        ["not a mapping"],
        {"actuator_targets": [0.1]},
        {"actuator_targets": {"hip": "0.1"}},
        {"actuator_targets": {"hip": True}},
    ],
)
def test_step_rejects_malformed_commands(command):
    fake = FakeSimulator()
    fake.setup({"robot_model": MODEL})
    with pytest.raises(TypeError):
        fake.step(command)
    assert fake.step_commands == []


def test_mock_step_values_have_exactly_the_documented_keys():
    documented = _documented_value_keys()
    assert {k for k, who in documented.items() if who == "every steppable simulator"} == {
        "sensors",
        "joints",
        "base_pose",
        "contacts",
    }
    fake = FakeSimulator()
    fake.setup({"robot_model": MODEL})
    obs = fake.step({})
    assert set(obs.values) == set(documented)
    assert obs.values["base_pose"] == {
        "position": [0.0, 0.0, 0.0],
        "quaternion": [1.0, 0.0, 0.0, 0.0],
    }
    assert obs.values["contacts"] == []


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
    assert "SteppableSimulator" in docs


def test_readme_documents_stepping():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for phrase in (
        "SteppableSimulator",
        "step(command)",
        "robot_model",
        "still a valid `Simulator`",
    ):
        assert phrase in readme, f"README does not mention {phrase}"
