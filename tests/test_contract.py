# SPDX-License-Identifier: Apache-2.0
import pytest

from livingproof_sim import ContractValidationError, FakeSimulator, SimulationObservation, Simulator
from livingproof_sim.contract import MOCK_MEDIA_FILE

# The required setup keys: trial and world, and robot (null for an open-loop run).
BASE = {"trial": "t1", "world": None, "robot": None}
HALLWAY = {"id": "hallway", "version": "1"}
ONE = {"id": "one", "version": "1"}
TWO = {"id": "two", "version": "1"}


def test_fake_simulator_satisfies_protocol():
    fake = FakeSimulator()
    assert isinstance(fake, Simulator)


def test_fake_simulator_lifecycle_and_determinism():
    expected = [SimulationObservation(step=0, time_s=0.1, values={"x": 1.0})]
    fake = FakeSimulator(observations=expected)
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called"):
        fake.run({"name": "t1"})

    fake.setup({**BASE, "world": HALLWAY})
    obs = fake.run({"name": "t1"})
    fake.stop()

    assert obs == expected
    assert fake.setup_configs == [{**BASE, "world": HALLWAY}]
    assert fake.run_trials == [{"name": "t1"}]
    assert fake.stopped is True


def test_default_observations_echo_the_setup_world():
    fake = FakeSimulator()
    world = {"id": "hallway", "version": "1"}
    fake.setup({"trial": "t1", "world": world, "robot": None})
    first, second = fake.run({"name": "t1"})
    assert (first.step, first.time_s) == (0, 0.0)
    assert first.values == {"status": "ready", "simulator": "mock", "world": world}
    assert (second.step, second.time_s) == (1, 0.02)
    assert second.values == {"status": "done"}
    assert fake.setup_configs == [{"trial": "t1", "world": world, "robot": None}]


def test_default_observations_report_no_world_when_none_is_given():
    fake = FakeSimulator()
    fake.setup(BASE)
    first, _ = fake.run({"name": "t1"})
    assert first.values == {"status": "ready", "simulator": "mock", "world": None}


def test_world_follows_the_latest_setup():
    fake = FakeSimulator()
    fake.setup({**BASE, "world": ONE})
    assert fake.run({})[0].values["world"] == ONE
    fake.stop()
    fake.setup({**BASE, "world": TWO})
    assert fake.run({})[0].values["world"] == TWO
    fake.stop()
    fake.setup(BASE)
    assert fake.run({})[0].values["world"] is None


def test_custom_observations_are_returned_untouched():
    custom = [SimulationObservation(step=7, time_s=1.5, values={"x": 1})]
    fake = FakeSimulator(observations=custom)
    fake.setup({**BASE, "world": HALLWAY})
    assert fake.run({}) == custom


class _StillRobot:
    def model(self):
        raise AssertionError("the setup config's robot_model is used")

    def control(self, sensors, command):
        return {}


ROBOT_MODEL = {
    "format": "mjcf",
    "path": "/models/robot.xml",
    "sha256": "0" * 64,
    "base_body": "pelvis",
    "keyframe": None,
    "actuators": ["hip"],
    "sensors": ["imu"],
    "control_dt_s": 0.02,
}


def test_mock_writes_a_small_non_video_file_into_media_dir_on_each_run(tmp_path):
    fake = FakeSimulator()
    fake.setup({**BASE, "world": HALLWAY, "media_dir": str(tmp_path)})
    fake.run({"name": "walk"})
    assert (tmp_path / MOCK_MEDIA_FILE).read_text(encoding="utf-8") == (
        "mock simulator media for trial 'walk'\n"
    )

    fake.setup({**BASE, "robot_model": ROBOT_MODEL, "media_dir": str(tmp_path)})
    fake.run_with_robot({"name": "loop", "steps": 2}, _StillRobot())
    assert [p.name for p in tmp_path.iterdir()] == [MOCK_MEDIA_FILE]
    assert "'loop'" in (tmp_path / MOCK_MEDIA_FILE).read_text(encoding="utf-8")


def test_without_media_dir_the_mock_writes_nothing_and_runs_as_before(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fake = FakeSimulator()
    fake.setup({**BASE, "world": HALLWAY})
    observations = fake.run({"name": "walk"})
    fake.setup({**BASE, "robot_model": ROBOT_MODEL})
    fake.run_with_robot({"name": "loop", "steps": 2}, _StillRobot())
    assert list(tmp_path.iterdir()) == []
    assert observations[0].values == {"status": "ready", "simulator": "mock", "world": HALLWAY}
    assert fake.setup_configs == [{**BASE, "world": HALLWAY}, {**BASE, "robot_model": ROBOT_MODEL}]


def test_a_later_setup_without_media_dir_writes_no_media(tmp_path):
    fake = FakeSimulator()
    fake.setup({**BASE, "media_dir": str(tmp_path)})
    fake.stop()
    fake.setup(BASE)
    fake.run({"name": "walk"})
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("media_dir", "error"),
    [
        ("missing", ContractValidationError),
        ("file.txt", ContractValidationError),
        (7, ContractValidationError),
    ],
)
def test_setup_rejects_a_media_dir_that_is_not_an_existing_directory(tmp_path, media_dir, error):
    (tmp_path / "file.txt").write_text("x", encoding="utf-8")
    if isinstance(media_dir, str):
        media_dir = str(tmp_path / media_dir)
    fake = FakeSimulator()
    with pytest.raises(error, match="media_dir") as raised:
        fake.setup({**BASE, "media_dir": media_dir})
    assert raised.value.key == "media_dir"
    assert fake.setup_configs == []
