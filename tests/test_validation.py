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
    {"trial": "walk", "world": {"spec": {}, "sha256": DIGEST}, "robot": None},
]
BASE = {"trial": "walk", "world": None, "robot": None}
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
    validate_setup(MappingProxyType(BASE))
    validate_values({"base_pose": {"position": (0.0, 0.0, 0.0), "quaternion": (1, 0, 0, 0)}})


@pytest.mark.parametrize(
    ("validate", "document", "key", "what"),
    [
        (validate_setup, {**BASE, "medias_dir": "/tmp"}, "medias_dir", "setup config"),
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
        validate_setup({**BASE, "colour": 1, "size": 2})


@pytest.mark.parametrize(
    ("validate", "document", "key"),
    [
        (validate_setup, {**BASE, "media_dir": 7}, "media_dir"),
        (validate_setup, {**BASE, "trial": None}, "trial"),
        (validate_setup, {**BASE, "robot_model": ["not", "a", "mapping"]}, "robot_model"),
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
        fake.setup({**BASE, "medias_dir": "/tmp"})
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
    fake.setup({**BASE, "robot_model": ROBOT_MODEL})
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
    fake.setup(BASE)
    with pytest.raises(ContractValidationError) as raised:
        fake.run_with_robot({"steps": 1}, _NumberedSensorsRobot())
    assert raised.value.key == "sensors"
    assert str(raised.value).startswith("observation values 'sensors': 7 is not of type")


def test_value_names_must_be_strings():
    with pytest.raises(ContractValidationError, match="'joints'"):
        validate_values({"joints": {3: {"position": 0.0, "velocity": 0.0}}})


@pytest.mark.parametrize("key", ["trial", "world", "robot"])
def test_a_missing_required_setup_key_is_rejected_by_name(key):
    config = {k: v for k, v in VERIFIER_SETUPS[2].items() if k != key}
    with pytest.raises(ContractValidationError) as raised:
        validate_setup(config)
    assert raised.value.key == key
    assert str(raised.value) == f"setup config is missing required key {key!r}."


def test_media_dir_and_robot_model_stay_optional_and_world_and_robot_may_be_null():
    validate_setup(BASE)


@pytest.mark.parametrize(
    ("world", "key"),
    [
        ("hallway", "world"),
        (["hallway"], "world"),
        ({}, "world.id"),
        ({"id": "hallway"}, "world.version"),
        ({"id": "", "version": "1"}, "world.id"),
        ({"id": "hallway", "version": "1", "colour": "red"}, "world.colour"),
        ({"spec": {"id": "hallway"}}, "world.sha256"),
        ({"spec": {"id": "hallway"}, "sha256": "ABC"}, "world.sha256"),
        ({"spec": "hallway", "sha256": DIGEST}, "world.spec"),
        ({"spec": {}, "sha256": DIGEST, "document": "w.json"}, "world.document"),
        ({"sha256": DIGEST}, "world.sha256"),
    ],
)
def test_world_is_only_a_named_world_or_a_world_document(world, key):
    with pytest.raises(ContractValidationError) as raised:
        validate_setup({**BASE, "world": world})
    assert raised.value.key == key


def test_the_mock_rejects_a_string_world_and_a_setup_without_required_keys():
    fake = FakeSimulator()
    with pytest.raises(ContractValidationError, match="'world'"):
        fake.setup({**BASE, "world": "hallway"})
    with pytest.raises(ContractValidationError, match="missing required key 'trial'"):
        fake.setup({})
    assert fake.setup_configs == []


@pytest.mark.parametrize(
    ("document", "validate"),
    [
        ({**BASE, "world": {"spec": {}, "sha256": DIGEST + "\n"}}, validate_setup),
        ({"media": [{**MEDIA, "sha256": DIGEST + "\n"}]}, validate_values),
    ],
)
def test_a_digest_with_a_trailing_newline_is_rejected(document, validate):
    with pytest.raises(ContractValidationError) as raised:
        validate(document)
    assert raised.value.key.endswith("sha256")


@pytest.mark.parametrize(
    ("config", "key"),
    [
        ({**BASE, "media_dir": 123}, "media_dir"),
        ({**BASE, "robot_model": "x"}, "robot_model"),
        ({**BASE, "robot_model": None}, "robot_model"),
        ("x", None),
    ],
)
def test_the_mock_validates_the_setup_before_reading_any_key(config, key):
    fake = FakeSimulator()
    with pytest.raises(ContractValidationError) as raised:
        fake.setup(config)
    assert raised.value.key == key
    assert fake.setup_configs == []


def test_the_mock_accepts_a_path_media_dir_and_records_it_as_a_string(tmp_path):
    fake = FakeSimulator()
    fake.setup({**BASE, "media_dir": tmp_path})
    assert fake.setup_configs == [{**BASE, "media_dir": str(tmp_path)}]
    fake.run({"name": "walk"})
    assert [p.name for p in tmp_path.iterdir()] == ["mock-media.txt"]


def test_robot_model_refers_to_the_livingproof_robot_model_schema():
    from livingproof_robot import ROBOT_MODEL_SCHEMA_ID

    assert load_schema("setup.schema.json")["properties"]["robot_model"]["$ref"] == (
        ROBOT_MODEL_SCHEMA_ID
    )


def test_a_real_robot_models_config_is_a_valid_robot_model():
    from livingproof_robot import FakeRobot

    validate_setup({**BASE, "robot_model": FakeRobot().model().to_config()})
    validate_setup({**BASE, "robot_model": ROBOT_MODEL})
    validate_setup({**BASE, "robot_model": {**ROBOT_MODEL, "keyframe": "stand"}})


@pytest.mark.parametrize(
    ("robot_model", "key", "unknown"),
    [
        ({**ROBOT_MODEL, "colour": "red"}, "robot_model.colour", True),
        ({k: v for k, v in ROBOT_MODEL.items() if k != "sha256"}, "robot_model.sha256", False),
        ({**ROBOT_MODEL, "format": "urdf"}, "robot_model.format", False),
        ({**ROBOT_MODEL, "actuators": []}, "robot_model.actuators", False),
        ({**ROBOT_MODEL, "control_dt_s": 0}, "robot_model.control_dt_s", False),
        ({**ROBOT_MODEL, "path": ""}, "robot_model.path", False),
        (None, "robot_model", False),
    ],
)
def test_a_robot_model_the_robot_schema_refuses_is_refused(robot_model, key, unknown):
    with pytest.raises(ContractValidationError) as raised:
        validate_setup({**BASE, "robot_model": robot_model})
    assert raised.value.key == key
    assert raised.value.unknown is unknown


def test_the_mock_refuses_a_partial_robot_model():
    fake = FakeSimulator()
    with pytest.raises(ContractValidationError, match="robot_model.format"):
        fake.setup({**BASE, "robot_model": {"actuators": ["hip"], "control_dt_s": 0.02}})
    assert fake.setup_configs == []


# The start place (#start): the pose place a runner asks the simulator to start the robot at.
HALLWAY_DOCUMENT = {
    "id": "hallway-open",
    "places": [
        {"name": "spawn-entrance", "type": "pose", "position": [-2.5, 0.0, 0.0], "yaw_deg": 0.0},
        {
            "name": "exit",
            "type": "segment",
            "points": [[3, -1, 0], [3, 1, 0]],
            "reference": [3, 0, 0],
        },
    ],
}
WITH_DOCUMENT = {**BASE, "world": {"spec": HALLWAY_DOCUMENT, "sha256": DIGEST}}


@pytest.mark.parametrize(
    "config",
    [
        {**WITH_DOCUMENT, "start": "spawn-entrance"},
        {**BASE, "world": {"id": "hallway-open", "version": "0.2.0"}, "start": "spawn-entrance"},
        {**WITH_DOCUMENT, "robot": "g1", "robot_model": ROBOT_MODEL, "start": "spawn-entrance"},
        WITH_DOCUMENT,
    ],
)
def test_a_start_place_the_world_can_supply_is_valid_and_stays_optional(config):
    validate_setup(config)
    fake = FakeSimulator()
    fake.setup(config)
    assert fake.setup_configs == [config]


@pytest.mark.parametrize(
    "config",
    [
        {**BASE, "start": "spawn-entrance"},
        {**WITH_DOCUMENT, "start": "spawn-exit"},
        {**WITH_DOCUMENT, "start": "exit"},
        {
            **WITH_DOCUMENT,
            "world": {"spec": {"id": "hallway-open"}, "sha256": DIGEST},
            "start": "a",
        },
        {**WITH_DOCUMENT, "start": ""},
        {**WITH_DOCUMENT, "start": 7},
        {**WITH_DOCUMENT, "start": None},
    ],
)
def test_a_start_place_the_world_cannot_supply_is_refused_by_the_runner_and_the_simulator(config):
    with pytest.raises(ContractValidationError) as raised:
        validate_setup(config)
    assert raised.value.key == "start"
    fake = FakeSimulator()
    with pytest.raises(ContractValidationError) as raised:
        fake.setup(config)
    assert raised.value.key == "start"
    assert fake.setup_configs == []


def test_start_is_a_setup_key_not_a_trial_key():
    with pytest.raises(ContractValidationError) as raised:
        validate_trial({"name": "walk", "start": "spawn-entrance"})
    assert raised.value.key == "start"
    assert raised.value.unknown is True
