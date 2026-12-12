# SPDX-License-Identifier: Apache-2.0
"""JSON Schema validation of the simulator setup config and trial.

The schemas in ``livingproof_sim/schemas`` are the source of truth for the keys a runner may pass
to ``Simulator.setup(config)`` and ``run(trial)`` / ``run_with_robot(trial, robot)``, and for the
``values`` of the observations a simulator returns. Unknown keys are rejected, so a typo or an undeclared key fails on entry
instead of being silently ignored.
"""

import json
import math
from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator, ValidationError, validators
from livingproof_robot import CONTROL_TARGETS_SCHEMA_ID, schema_registry

SETUP_SCHEMA_FILE = "setup.schema.json"
"""File name of the setup config schema in the package's ``schemas`` directory."""

TRIAL_SCHEMA_FILE = "trial.schema.json"
"""File name of the trial schema in the package's ``schemas`` directory."""

VALUES_SCHEMA_FILE = "values.schema.json"
"""File name of the observation values schema in the package's ``schemas`` directory."""


class ContractValidationError(ValueError):
    """A setup config or trial does not match its schema.

    ``key`` is the offending key as a dotted path (for example ``robot_model.colour``), or
    ``None`` when the whole document is wrong (for example not a mapping). ``unknown`` is
    true when the key is not in the schema at all.
    """

    def __init__(self, message: str, key: str | None = None, unknown: bool = False) -> None:
        super().__init__(message)
        self.key = key
        self.unknown = unknown


def _is_mapping(_checker: Any, instance: Any) -> bool:
    return isinstance(instance, Mapping)


def _is_array(_checker: Any, instance: Any) -> bool:
    return isinstance(instance, (list, tuple))


_Validator = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine_many(
        {"object": _is_mapping, "array": _is_array}
    ),
)


@cache
def load_schema(name: str) -> dict[str, Any]:
    """Return the packaged schema ``name``, for example ``setup.schema.json``."""
    text = files("livingproof_sim").joinpath("schemas", name).read_text(encoding="utf-8")
    return json.loads(text)


def validate_setup(config: Any) -> None:
    """Check a setup config against the setup schema.

    Raises :class:`ContractValidationError` (a ``ValueError``) naming the bad key.
    """
    _validate(config, SETUP_SCHEMA_FILE, "setup config")


def validate_trial(trial: Any) -> None:
    """Check a trial against the trial schema.

    Raises :class:`ContractValidationError` (a ``ValueError``) naming the bad key.
    """
    _validate(trial, TRIAL_SCHEMA_FILE, "trial")


def validate_values(values: Any) -> None:
    """Check one observation's ``values`` against the values schema.

    Raises :class:`ContractValidationError` (a ``ValueError``) naming the bad key.
    """
    _validate(values, VALUES_SCHEMA_FILE, "observation values")


def validate_targets(targets: Any, robot_model: Mapping[str, Any]) -> None:
    """Check the actuator targets a robot returned from `control()` before applying them.

    `targets` maps actuator name to a number. It is checked against livingproof-robot's
    control-targets schema (resolved offline, like `robot_model`), must hold only finite numbers
    (the schema's `number` also lets `nan` and `inf` through, which no simulator can apply), and
    every name must be one of `robot_model["actuators"]`, the setup config's `robot_model`. An
    empty mapping is valid and keeps the previous targets.

    The model is checked first: a `robot_model` without a non-empty list of actuator names
    raises with `key` `robot_model.actuators`, even for empty targets.

    Raises :class:`ContractValidationError` (a `ValueError`) whose `key` is the bad actuator
    name (`unknown` is true for a name the model does not have), or `robot_model.actuators`
    when the model has no usable actuator list.
    """
    _check_actuators(robot_model)
    actuators = robot_model["actuators"]
    errors = sorted(
        _targets_validator().iter_errors(targets),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    if errors:
        error = errors[0]
        if not error.absolute_path and error.instance is not targets:
            # A name the propertyNames rule refused: the error's instance is the name itself.
            raise ContractValidationError(
                f"control targets name {error.instance!r}: {error.message}", key=str(error.instance)
            )
        raise _describe(error, "control targets")
    for name, value in targets.items():
        try:
            finite = math.isfinite(value)
        except OverflowError:
            # An int beyond the float range (about 1.8e308) passes the schema's "number" but
            # cannot be applied; don't put its digits in the message.
            raise ContractValidationError(
                f"control targets {name!r}: an integer of {value.bit_length()} bits is too large "
                "to apply as a float",
                key=name,
            ) from None
        if not finite:
            raise ContractValidationError(
                f"control targets {name!r}: {value!r} is not a finite number", key=name
            )
    unknown = sorted(set(targets) - set(actuators))
    if unknown:
        raise ContractValidationError(
            f"control targets have unknown actuator {', '.join(map(repr, unknown))}; "
            f"the model's actuators: {', '.join(sorted(actuators))}.",
            key=unknown[0],
            unknown=True,
        )


def _check_actuators(robot_model: Any) -> None:
    if not isinstance(robot_model, Mapping):
        raise ContractValidationError(
            f"robot_model must be a mapping with an 'actuators' list, got "
            f"{type(robot_model).__name__}.",
            key="robot_model.actuators",
        )
    if "actuators" not in robot_model:
        raise ContractValidationError(
            "robot_model has no 'actuators' list, so no target can be checked against it.",
            key="robot_model.actuators",
        )
    actuators = robot_model["actuators"]
    if not isinstance(actuators, (list, tuple)) or not all(isinstance(a, str) for a in actuators):
        raise ContractValidationError(
            f"robot_model 'actuators' must be a list of actuator names, got {actuators!r}.",
            key="robot_model.actuators",
        )
    if not actuators:
        raise ContractValidationError(
            "robot_model 'actuators' is empty; a robot model names at least one actuator.",
            key="robot_model.actuators",
        )


@cache
def _targets_validator() -> Any:
    return _Validator({"$ref": CONTROL_TARGETS_SCHEMA_ID}, registry=schema_registry())


@cache
def _validator(schema_name: str) -> Any:
    # livingproof-robot's registry resolves the robot_model $ref offline, from the robot model
    # schema packaged with livingproof-robot, so the model is defined once, there.
    return _Validator(load_schema(schema_name), registry=schema_registry())


def _validate(document: Any, schema_name: str, what: str) -> None:
    errors = sorted(
        _validator(schema_name).iter_errors(document),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    if errors:
        raise _describe(errors[0], what)


def _describe(error: ValidationError, what: str) -> ContractValidationError:
    path = [str(part) for part in error.absolute_path]
    if error.validator == "additionalProperties" and isinstance(error.instance, Mapping):
        allowed = sorted(error.schema.get("properties", {}))
        unknown = sorted(str(key) for key in error.instance if key not in allowed)
        names = ", ".join(repr(".".join([*path, name])) for name in unknown)
        plural = "keys" if len(unknown) > 1 else "key"
        return ContractValidationError(
            f"{what} has unknown {plural} {names}; allowed: {', '.join(allowed)}.",
            key=".".join([*path, unknown[0]]),
            unknown=True,
        )
    if error.validator == "required" and isinstance(error.instance, Mapping):
        missing = [str(key) for key in error.validator_value if key not in error.instance]
        key = ".".join([*path, missing[0]])
        return ContractValidationError(f"{what} is missing required key {key!r}.", key=key)
    key = ".".join(path) or None
    where = f"{what} {key!r}" if key else what
    return ContractValidationError(f"{where}: {error.message}", key=key)
