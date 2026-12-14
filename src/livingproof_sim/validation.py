# SPDX-License-Identifier: Apache-2.0
"""JSON Schema validation of the simulator setup config and trial.

The schemas in ``livingproof_sim/schemas`` are the source of truth for the keys a runner may pass
to ``Simulator.setup(config)`` and ``run(trial)`` / ``run_with_robot(trial, robot)``, and for the
``values`` of the observations a simulator returns. Unknown keys are rejected, so a typo or an undeclared key fails on entry
instead of being silently ignored.
"""

import json
from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator, ValidationError, validators
from livingproof_robot import CONTROL_TARGETS_SCHEMA_ID, RobotSchemaError, schema_registry
from livingproof_robot import validate_targets as _robot_validate_targets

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

    Raises :class:`ContractValidationError` (a ``ValueError``) naming the bad key. A ``start``
    place also has to fit the ``world``: with no world, or with a parsed world document that
    has no pose place of that name, the error's ``key`` is ``start``.
    """
    _validate(config, SETUP_SCHEMA_FILE, "setup config")
    _check_start(config)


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
    control-targets schema (resolved offline, like `robot_model`), each value must pass
    livingproof-robot's `validate_targets` (a finite number a float can hold), and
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
    if isinstance(targets, Mapping):
        # Names first, then each value through livingproof-robot's validate_targets, both before
        # this module's schema pass below: that pass compares every value with the schema's
        # bounds, and comparing a Decimal NaN or sNaN raises a raw decimal.InvalidOperation.
        _raise_for_names(_targets_validator().iter_errors(dict.fromkeys(targets, 0)), targets)
        # livingproof-robot refuses NaN, infinity (float or Decimal), a complex value and a number
        # too large for a float (10**400, Decimal 1E+400) without printing its digits, one name at
        # a time so the key is the actuator name whatever robot's own key looks like.
        for name, value in sorted(targets.items(), key=lambda item: str(item[0])):
            try:
                _robot_validate_targets({name: value})
            except RobotSchemaError as error:
                raise ContractValidationError(str(error), key=str(name)) from None
    errors = sorted(
        _targets_validator().iter_errors(targets),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    _raise_for_names(errors, targets)
    if errors:
        raise _describe(errors[0], "control targets")
    unknown = sorted(set(targets) - set(actuators))
    if unknown:
        raise ContractValidationError(
            f"control targets have unknown actuator {', '.join(map(repr, unknown))}; "
            f"the model's actuators: {', '.join(sorted(actuators))}.",
            key=unknown[0],
            unknown=True,
        )


def _raise_for_names(errors: Any, targets: Any) -> None:
    """Raise for the first schema error about a name (or the whole document), if there is one."""
    errors = sorted(errors, key=lambda error: [str(part) for part in error.absolute_path])
    if not errors or errors[0].absolute_path:
        return
    error = errors[0]
    if error.instance is not targets and not isinstance(error.instance, Mapping):
        # A name the propertyNames rule refused: the error's instance is the name itself.
        raise ContractValidationError(
            f"control targets name {error.instance!r}: {error.message}", key=str(error.instance)
        )
    raise _describe(error, "control targets")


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


def _check_start(config: Any) -> None:
    """Refuse a ``start`` the world cannot supply, once the schema has checked its type.

    A world named only by id and version is not resolved here: the simulator that builds it
    checks the place when it sets the world up.
    """
    if not isinstance(config, Mapping) or "start" not in config:
        return
    start = config["start"]
    world = config.get("world")
    if world is None:
        raise ContractValidationError(
            f"setup config 'start' names place {start!r} but there is no world.", key="start"
        )
    spec = world.get("spec") if isinstance(world, Mapping) else None
    if not isinstance(spec, Mapping):
        return
    places = spec.get("places")
    places = places if isinstance(places, (list, tuple)) else ()
    if not any(
        isinstance(place, Mapping) and place.get("name") == start and place.get("type") == "pose"
        for place in places
    ):
        raise ContractValidationError(
            f"setup config 'start' {start!r} is not a pose place in the world.", key="start"
        )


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
