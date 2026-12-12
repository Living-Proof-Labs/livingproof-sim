# SPDX-License-Identifier: Apache-2.0
"""validate_targets: control targets checked against livingproof-robot's schema and the model."""

from decimal import Decimal

import pytest

import livingproof_sim
from livingproof_sim import ContractValidationError, validate_targets

MODEL = {"actuators": ["hip", "knee"], "sensors": [], "control_dt_s": 0.02}


def test_targets_for_the_models_actuators_are_valid():
    validate_targets({"hip": 0.5, "knee": -1}, MODEL)
    validate_targets({"hip": 0.5}, MODEL)
    validate_targets({}, MODEL)
    validate_targets({"hip": 1}, {"actuators": ("hip",)})


def test_it_is_part_of_the_public_api():
    assert "validate_targets" in livingproof_sim.__all__


@pytest.mark.parametrize(
    ("targets", "key", "text"),
    [
        ({"hip": "high"}, "hip", "is not of type 'number'"),
        ({"hip": None}, "hip", "is not of type 'number'"),
        ({"hip": True}, "hip", "is not of type 'number'"),
        ({"hip": [0.1]}, "hip", "is not of type 'number'"),
        ({"": 1.0}, "", "control targets name ''"),
        (["hip"], None, "is not of type 'object'"),
        (None, None, "is not of type 'object'"),
    ],
)
def test_a_target_the_robot_schema_or_finiteness_refuses_names_its_key(targets, key, text):
    with pytest.raises(ContractValidationError) as raised:
        validate_targets(targets, MODEL)
    assert raised.value.key == key
    assert raised.value.unknown is False
    assert text in str(raised.value)
    assert isinstance(raised.value, ValueError)


@pytest.mark.parametrize(
    ("targets", "key"),
    [
        ({"hip": float("nan")}, "hip"),
        ({"hip": float("inf")}, "hip"),
        ({"knee": float("-inf")}, "knee"),
    ],
    ids=["nan", "inf", "-inf"],
)
def test_a_target_that_is_not_finite_is_refused_and_named(targets, key):
    # The error and its key are this package's contract; the message text may come from
    # livingproof-robot's schema (which bounds numbers) or from the finiteness check here.
    with pytest.raises(ContractValidationError) as raised:
        validate_targets(targets, MODEL)
    assert raised.value.key == key
    assert raised.value.unknown is False
    assert isinstance(raised.value, ValueError)


def test_a_non_string_name_is_refused():
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({3: 1.0}, MODEL)
    assert raised.value.key == "3"


def test_an_actuator_the_model_does_not_have_is_named_and_marked_unknown():
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"hip": 0.1, "wing": 1.0, "tail": 2.0}, MODEL)
    assert raised.value.key == "tail"
    assert raised.value.unknown is True
    assert str(raised.value) == (
        "control targets have unknown actuator 'tail', 'wing'; the model's actuators: hip, knee."
    )


def test_a_bad_value_is_reported_before_an_unknown_name():
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"wing": 1.0, "hip": "x"}, MODEL)
    assert raised.value.key == "hip"


@pytest.mark.parametrize(
    ("model", "text"),
    [
        ({}, "robot_model has no 'actuators' list"),
        ({"actuators": []}, "robot_model 'actuators' is empty"),
        ({"actuators": ()}, "robot_model 'actuators' is empty"),
        ({"actuators": "hip"}, "must be a list of actuator names, got 'hip'"),
        ({"actuators": [1]}, "must be a list of actuator names, got [1]"),
        (None, "robot_model must be a mapping with an 'actuators' list, got NoneType"),
        (["hip"], "robot_model must be a mapping with an 'actuators' list, got list"),
    ],
)
@pytest.mark.parametrize("targets", [{"hip": 1.0}, {}])
def test_a_model_without_actuator_names_is_refused_first_and_says_why(model, text, targets):
    with pytest.raises(ContractValidationError) as raised:
        validate_targets(targets, model)
    assert raised.value.key == "robot_model.actuators"
    assert raised.value.unknown is False
    assert text in str(raised.value)


@pytest.mark.parametrize("value", [10**400, -(10**400)], ids=["10**400", "-10**400"])
def test_an_integer_too_large_for_a_float_names_its_actuator(value):
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"knee": value}, MODEL)
    assert raised.value.key == "knee"
    assert raised.value.unknown is False
    assert isinstance(raised.value, ValueError)


def test_a_large_integer_that_fits_a_float_is_valid():
    validate_targets({"hip": 10**300}, MODEL)


@pytest.mark.parametrize("value", [10**400, -(10**400)], ids=["10**400", "-10**400"])
def test_an_integer_too_large_for_a_float_gets_a_short_message(value):
    # 10**400 has 401 digits; the message must not carry them.
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"knee": value}, MODEL)
    assert raised.value.key == "knee"
    assert len(str(raised.value)) < 120


@pytest.mark.parametrize("value", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_a_decimal_that_is_not_finite_is_refused_and_named(value):
    # Comparing a Decimal NaN or sNaN with the schema's bounds raises decimal.InvalidOperation,
    # so livingproof-robot's finiteness check (3.0.0 and later) has to run first.
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"hip": 0.5, "knee": Decimal(value)}, MODEL)
    assert raised.value.key == "knee"
    assert raised.value.unknown is False


@pytest.mark.parametrize("value", ["NaN", "sNaN"])
def test_a_bad_name_is_refused_before_its_decimal_nan_is_compared(value):
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"": Decimal(value)}, MODEL)
    assert raised.value.key == ""


def test_a_finite_decimal_is_valid():
    validate_targets({"hip": Decimal("0.5"), "knee": Decimal("-1E+300")}, MODEL)


@pytest.mark.parametrize(
    "value", [complex("nan"), complex(1, 2), complex(0, 0)], ids=["complex-nan", "1+2j", "0j"]
)
def test_a_complex_target_is_refused_and_named(value):
    # Comparing a complex with the schema's bounds raises TypeError, so livingproof-robot's
    # check (4.0.0 and later refuses complex values) has to run first.
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"hip": 0.5, "knee": value}, MODEL)
    assert raised.value.key == "knee"
    assert raised.value.unknown is False


@pytest.mark.parametrize("value", ["1E+400", "-1E+400"])
def test_a_decimal_too_large_for_a_float_is_refused_and_named(value):
    with pytest.raises(ContractValidationError) as raised:
        validate_targets({"hip": 0.5, "knee": Decimal(value)}, MODEL)
    assert raised.value.key == "knee"
    assert raised.value.unknown is False
