# SPDX-License-Identifier: Apache-2.0
"""The packaged JSON Schemas for the setup config, the trial and the observation values."""

from types import MappingProxyType

import pytest

from livingproof_sim import (
    ContractValidationError,
    FakeSimulator,
    load_schema,
    validate_setup,
    validate_trial,
    validate_values,
)

DIGEST = "0" * 64

# What livingproof-verifier passes today (runner.py): the open-loop setup, then the closed-loop
# setup with the robot's model().to_config(), and with --sim media the media_dir (PR 66).
ROBOT_MODEL = {
    "format": "mjcf",
    "path": "/models/robot.xml",
    "sha256": DIGEST,
    "base_body": "base",
    "keyframe": None,
    "actuators": ["hip"],
    "sensors": ["imu"],
    "control_dt_s": 0.02,
}
VERIFIER_SETUPS = [
    {"trial": "walk", "world": {"id": "hallway-open", "version": "0.1.0"}, "robot": None},
    {"trial": "walk", "world": None, "robot": "g1"},
    {
        "trial": "walk",
        "world": {"spec": {"id": "hallway-open"}, "sha256": DIGEST, "id": "hallway-open"},
        "robot": "g1",
        "robot_model": ROBOT_MODEL,
    },
    {"trial": "walk", "world": None, "robot": "g1", "media_dir": "/tmp/media"},
    {},
]
VERIFIER_TRIALS = [
    {"name": "walk"},
    {"name": "walk", "steps": 50, "command": {"velocity_command": [0.5, 0.0, 0.0]}},
    {},
]
MEDIA = {
    "role": "video",
    "path": "walk.webm",
    "media_type": "video/webm",
    "codec": "vp9",
    "sha256": DIGEST,
    "bytes": 1024,
    "width": 640,
    "height": 480,
    "frames": 25,
    "duration_s": 1.0,
}
# What sim-mujoco returns each control period, with a free joint, and PR 396's media reference.
MUJOCO_VALUES = {
    "sensors": {"imu": [0.0, 0.0, 9.81]},
    "joints": {
        "hip": {"position": 0.1, "velocity": -0.2},
        "root": {"position": [0.0, 0.0, 0.8, 1.0, 0.0, 0.0, 0.0], "velocity": [0.0] * 6},
    },
    "base_pose": {"position": [0.0, 0.0, 0.8], "quaternion": [1.0, 0.0, 0.0, 0.0]},
    "contacts": [{"geom_a": "floor", "geom_b": "foot", "depth": 0.001}],
    "media": [MEDIA],
}


@pytest.mark.parametrize("config", VERIFIER_SETUPS)
def test_setup_configs_the_verifier_sends_are_valid(config):
    validate_setup(config)


@pytest.mark.parametrize("trial", VERIFIER_TRIALS)
def test_trials_the_verifier_sends_are_valid(trial):
    validate_trial(trial)


def test_values_a_simulator_returns_are_valid():
    validate_values(MUJOCO_VALUES)
    validate_values({"status": "ready", "simulator": "mock", "world": None})
    validate_values({"actuator_targets": {"hip": 0.5}, "robot_model": ROBOT_MODEL})


def test_any_mapping_and_tuple_are_accepted_like_dicts_and_lists():
    validate_setup(MappingProxyType({"trial": "walk"}))
    validate_values({"base_pose": {"position": (0.0, 0.0, 0.0), "quaternion": (1, 0, 0, 0)}})


@pytest.mark.parametrize(
    ("validate", "document", "key", "what"),
    [
        (validate_setup, {"trial": "walk", "medias_dir": "/tmp"}, "medias_dir", "setup config"),
        (validate_trial, {"name": "walk", "duration_s": 1.0}, "duration_s", "trial"),
        (validate_values, {**MUJOCO_VALUES, "pose": {}}, "pose", "observation values"),
        (
            validate_values,
            {"base_pose": {**MUJOCO_VALUES["base_pose"], "yaw": 0.0}},
            "base_pose.yaw",
            "observation values",
        ),
        (
            validate_values,
            {"joints": {"hip": {"position": 0, "velocity": 0, "effort": 1}}},
            "joints.hip.effort",
            "observation values",
        ),
        (
            validate_values,
            {"contacts": [{"geom_a": "a", "geom_b": "b", "depth": 0, "force": 1}]},
            "contacts.0.force",
            "observation values",
        ),
        (validate_values, {"media": [{**MEDIA, "fps": 25}]}, "media.0.fps", "observation values"),
    ],
)
def test_an_unknown_key_is_rejected_by_name(validate, document, key, what):
    with pytest.raises(ContractValidationError) as raised:
        validate(document)
    assert raised.value.key == key
    assert raised.value.unknown is True
    assert str(raised.value).startswith(f"{what} has unknown key {key!r}; allowed: ")


def test_every_unknown_key_is_named():
    with pytest.raises(ContractValidationError, match="unknown keys 'colour', 'size'"):
        validate_setup({"colour": 1, "size": 2})


@pytest.mark.parametrize(
    ("validate", "document", "key"),
    [
        (validate_setup, {"media_dir": 7}, "media_dir"),
        (validate_setup, {"trial": None}, "trial"),
        (validate_setup, {"robot_model": ["not", "a", "mapping"]}, "robot_model"),
        (validate_trial, {"steps": -1}, "steps"),
        (validate_trial, {"steps": True}, "steps"),
        (validate_trial, {"command": [1]}, "command"),
        (
            validate_values,
            {"base_pose": {"position": [0, 0], "quaternion": [1, 0, 0, 0]}},
            "base_pose.position",
        ),
        (validate_values, {"sensors": {"imu": "high"}}, "sensors.imu"),
        (validate_values, {"media": [{**MEDIA, "role": "screencast"}]}, "media.0.role"),
        (validate_values, {"media": [{**MEDIA, "media_type": "text/plain"}]}, "media.0.media_type"),
    ],
)
def test_a_bad_value_is_rejected_naming_its_key(validate, document, key):
    with pytest.raises(ContractValidationError) as raised:
        validate(document)
    assert raised.value.key == key
    assert raised.value.unknown is False
    assert repr(key) in str(raised.value)


@pytest.mark.parametrize("validate", [validate_setup, validate_trial, validate_values])
def test_a_document_that_is_not_a_mapping_is_rejected(validate):
    with pytest.raises(ContractValidationError) as raised:
        validate(["not", "a", "mapping"])
    assert raised.value.key is None
    assert isinstance(raised.value, ValueError)


@pytest.mark.parametrize("name", ["setup.schema.json", "trial.schema.json", "values.schema.json"])
def test_each_packaged_schema_closes_its_top_level(name):
    assert load_schema(name)["additionalProperties"] is False


def test_the_mock_rejects_an_unknown_setup_key_and_keeps_no_config():
    fake = FakeSimulator()
    with pytest.raises(ContractValidationError, match="'medias_dir'"):
        fake.setup({"trial": "walk", "medias_dir": "/tmp"})
    assert fake.setup_configs == []
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called"):
        fake.run({"name": "walk"})


class _StillRobot:
    def model(self):
        raise AssertionError("the setup config's robot_model is used")

    def control(self, sensors, command):
        return {}


def test_the_mock_rejects_an_unknown_trial_key_in_run_and_run_with_robot():
    fake = FakeSimulator()
    fake.setup({"robot_model": {"actuators": [], "sensors": [], "control_dt_s": 0.02}})
    with pytest.raises(ContractValidationError, match="'trail'"):
        fake.run({"trail": "walk"})
    with pytest.raises(ContractValidationError, match="'duration_s'"):
        fake.run_with_robot({"name": "walk", "duration_s": 1.0}, _StillRobot())
    assert fake.run_trials == []


class _Model:
    def __init__(self, config):
        self._config = config

    def to_config(self):
        return self._config


class _NumberedSensorsRobot:
    def model(self):
        return _Model({"actuators": [], "sensors": [7], "control_dt_s": 0.02})

    def control(self, sensors, command):
        return {}


def test_the_mock_checks_the_values_it_builds():
    fake = FakeSimulator()
    fake.setup({})
    with pytest.raises(ContractValidationError) as raised:
        fake.run_with_robot({"steps": 1}, _NumberedSensorsRobot())
    assert raised.value.key == "sensors"
    assert str(raised.value).startswith("observation values 'sensors': 7 is not of type")


def test_value_names_must_be_strings():
    with pytest.raises(ContractValidationError, match="'joints'"):
        validate_values({"joints": {3: {"position": 0.0, "velocity": 0.0}}})
