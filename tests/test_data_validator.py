from pathlib import Path
from typing import Dict, Any, List, Union, Optional, Type

import pytest
from unittest.mock import call
from pytest_mock import MockerFixture

from RUFAS.data_validator import DataValidator, ElementState, ElementsCounter, CrossValidator, Modifiability


def mock_input_array_data_for_fix_data() -> dict[str | int, Any] | list[Any]:
    return {
        "element1": [1, 2, 3],
        "element2": [1, 2, 3, 4, 5],
        "element3": [],
        "element4": {
            "element5": [1, 2],
        },
        "element6": [1, 2, 3],
        "element7": [1, 2, 3, 4, 5],
        "element8": [],
        "element9": {
            "element10": [1, 2],
        },
    }


@pytest.mark.parametrize(
    "input_data_value, dummy_variable_properties, expected_result",
    [
        (True, {}, True),
        (False, {}, True),
        ("hello", {}, False),
        (2, {}, False),
        (3.5, {}, False),
        ({}, {}, False),
        ([], {}, False),
        (None, {}, False),
        (None, {"nullable": True}, True),
    ],
)
def test_bool_type_validator(
    input_data_value: bool,
    dummy_variable_properties: dict[str, Any],
    expected_result: bool,
    mocker: MockerFixture,
) -> None:
    """
    Unit test for function _bool_type_validator in file input_manager.py
    """
    # Arrange
    input_path: Path = Path("path/to/input")
    var_path: list[str | int] = ["dummy_var_path"]
    variable_properties: dict[str, Any] = dummy_variable_properties
    dummy_properties_key = "dummy_variable_properties"
    dummy_input_data: dict[str | int, Any] | list[Any] = {"a": 1, "b": 2}
    dummy_counter = mocker.MagicMock(autospec=ElementsCounter)
    unused_bool_input = False
    patch_extract = mocker.patch.object(DataValidator, "_extract_data_by_key_list", return_value=input_data_value)
    patch_path_to_str = mocker.patch.object(DataValidator, "convert_variable_path_to_str", return_value="dummy_name")

    dv = DataValidator()

    # Act
    result = dv._bool_type_validator(
        var_path,
        variable_properties,
        dummy_input_data,
        unused_bool_input,
        dummy_properties_key,
        dummy_counter,
        unused_bool_input,
        {"string", "number", "bool"},
        input_path,
    )

    # Assert
    patch_extract.assert_called_once_with(
        dummy_input_data, var_path, variable_properties, unused_bool_input, input_path
    )
    if dummy_variable_properties.get("nullable", False) is False:
        patch_path_to_str.assert_called_once_with(var_path)
    if not expected_result:
        info_map = {
            "class": DataValidator.__name__,
            "function": DataValidator._bool_type_validator.__name__,
        }
        properties_violation_message = (
            f"Violates properties defined in metadata properties section" f" '{dummy_properties_key}'."
        )
        variable_path_str = dv.convert_variable_path_to_str(var_path)
        assert dv.event_logs == [
            {
                "warning": "Validation: bool variable is not a bool",
                "message": (
                    f"Variable: '{variable_path_str}' in '{input_path}' has value: '{input_data_value}', is type: "
                    f"'{type(input_data_value)}'. {properties_violation_message}"
                ),
                "info_map": info_map,
            }
        ]
    else:
        assert dv.event_logs == []
    assert result == expected_result


@pytest.mark.parametrize(
    "dummy_value, dummy_variable_properties, expected_result",
    [
        (1, {"minimum": 3, "maximum": 7}, False),
        (3, {"minimum": 3, "maximum": 7}, True),
        (5, {"minimum": 3}, True),
        (7, {"minimum": 3, "maximum": 7}, True),
        (9, {"maximum": 7}, False),
        (-1, {"minimum": 3, "maximum": 7}, False),
        (None, {"maximum": 1, "minimum": 0}, False),
        ("42", {"minimum": 4, "maximum": 32}, False),
        (None, {"nullable": True}, True),
    ],
)
def test_number_type_validator(
    dummy_value: int,
    dummy_variable_properties: dict[str, int],
    expected_result: bool,
    mocker: MockerFixture,
) -> None:
    """Unit test for function _number_type_validator in file input_manager.py"""

    # Arrange
    input_path: Path = Path("path/to/input")
    dummy_var_path: list[str | int] = ["dummy_num"]
    dummy_input_data: dict[str | int, Any] | list[Any] = {"a": 1}
    dummy_properties_key = "dummy_variable_properties"
    unused_bool_input = False
    dummy_counter = mocker.MagicMock(autospec=ElementsCounter)
    patch_extract = mocker.patch.object(DataValidator, "_extract_data_by_key_list", return_value=dummy_value)
    patch_path_to_str = mocker.patch.object(DataValidator, "convert_variable_path_to_str", return_value="dummy_name")

    dv = DataValidator()

    result = dv._number_type_validator(
        dummy_var_path,
        dummy_variable_properties,
        dummy_input_data,
        unused_bool_input,
        dummy_properties_key,
        dummy_counter,
        unused_bool_input,
        {"string", "number", "bool"},
        input_path,
    )

    patch_extract.assert_called_once_with(
        dummy_input_data, dummy_var_path, dummy_variable_properties, unused_bool_input, input_path
    )
    if dummy_variable_properties.get("nullable", False) is False:
        patch_path_to_str.assert_called_once_with(dummy_var_path)
    assert result == expected_result
    if not expected_result:
        assert len(dv.event_logs) == 1


@pytest.mark.parametrize(
    "dummy_value, dummy_variable_properties, expected_result",
    [
        ("cow", {"pattern": r"cow", "minimum_length": 1, "maximum_length": 5}, True),
        ("cow", {"pattern": r".{3}", "minimum_length": 1}, True),
        (
            "COW",
            {"pattern": r"cow", "minimum_length": 1, "maximum_length": 5},
            False,
        ),
        ("cow", {"minimum_length": 1, "maximum_length": 5}, True),
        ("cow", {"minimum_length": 5}, False),
        ("cow", {"maximum_length": 1}, False),
        (None, {"pattern": r"cow", "minimum_length": 1}, False),
        (42.0, {"pattern": r"cow", "maximum_length": 3}, False),
        (None, {"nullable": True}, True),
    ],
)
def test_string_type_validator(
    dummy_value: int,
    dummy_variable_properties: Dict[str, int],
    expected_result: bool,
    mocker: MockerFixture,
) -> None:
    """Unit test for _string_type_validator function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    var_path: list[str | int] = ["dummy_var_path"]
    dummy_properties_key = "dummy_variable_properties"
    dummy_input_data: dict[str | int, Any] | list[Any] = {"a": 1, "b": 2}
    dummy_counter = mocker.MagicMock(autospec=ElementsCounter)
    unused_bool_input = False
    patch_extract = mocker.patch.object(DataValidator, "_extract_data_by_key_list", return_value=dummy_value)
    patch_path_to_str = mocker.patch.object(DataValidator, "convert_variable_path_to_str", return_value="dummy_name")

    dv = DataValidator()

    result = dv._string_type_validator(
        var_path,
        dummy_variable_properties,
        dummy_input_data,
        unused_bool_input,
        dummy_properties_key,
        dummy_counter,
        unused_bool_input,
        {"string", "number", "bool"},
        input_path,
    )

    patch_extract.assert_called_once_with(
        dummy_input_data, var_path, dummy_variable_properties, unused_bool_input, input_path
    )
    if dummy_variable_properties.get("nullable", False) is False:
        patch_path_to_str.assert_called_once_with(var_path)
    assert result == expected_result
    if not expected_result:
        assert len(dv.event_logs) == 1


@pytest.mark.parametrize(
    "dummy_variable_properties, dummy_element_hierarchy, expected_value, expected_result",
    [
        (
            {
                "type": "array",
                "default": [1, 2, 3, 4, 5],
                "minimum_length": 5,
                "maximum_length": 10,
            },
            ["element1"],
            [1, 2, 3, 4, 5],
            True,
        ),
        (
            {
                "type": "array",
                "default": [],
                "minimum_length": 0,
                "maximum_length": 5,
            },
            ["element2"],
            [],
            True,
        ),
        (
            {
                "type": "array",
                "default": [1, 2, 3, 4, 5],
                "minimum_length": 5,
                "maximum_length": 10,
            },
            ["element3"],
            [1, 2, 3, 4, 5],
            True,
        ),
        (
            {
                "type": "array",
                "default": [1, 2, 3],
                "minimum_length": 2,
                "maximum_length": 5,
            },
            ["element4", "element5"],
            [1, 2, 3],
            True,
        ),
    ],
)
def test_fix_array_type_fixable_data(
    dummy_variable_properties: dict[str, Any],
    dummy_element_hierarchy: list[str | int],
    expected_value: list[Any],
    expected_result: bool,
) -> None:
    """Unit test for fixable array-type data for _fix_data function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = mock_input_array_data_for_fix_data()
    dummy_properties_key = "dummy_variable_properties"
    properties_violation_message = (
        f"Violates properties defined in metadata properties section '{dummy_properties_key}'."
    )
    variable_parent: dict[str | int, Any] | list[Any] = dummy_input_data
    for key in dummy_element_hierarchy[:-1]:
        if isinstance(variable_parent, list):
            variable_parent = variable_parent[int(key)]
        else:
            variable_parent = variable_parent[key] if isinstance(key, str | int) else variable_parent[str(key)]
    element_path = ".".join([str(element) for element in dummy_element_hierarchy])
    if isinstance(variable_parent, list):
        original_invalid_value = variable_parent[int(dummy_element_hierarchy[-1])]
    else:
        original_invalid_value = variable_parent.get(dummy_element_hierarchy[-1])
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._fix_data.__name__,
    }

    dv = DataValidator()

    result = dv._fix_data(
        dummy_variable_properties, dummy_element_hierarchy, dummy_input_data, dummy_properties_key, input_path
    )

    variable_to_check = dummy_input_data
    for key in dummy_element_hierarchy:
        if isinstance(variable_to_check, list):
            variable_to_check = variable_to_check[int(key)]
        else:
            variable_to_check = variable_to_check[key]
    assert variable_to_check == expected_value
    assert result == expected_result
    assert dv.event_logs == [
        {
            "warning": "Validation: invalid data found",
            "message": f"Variable: '{element_path}' in '{input_path}' has value:"
            f" {original_invalid_value}. {properties_violation_message}",
            "info_map": info_map,
        },
        {
            "warning": "Validation: data fixed",
            "message": f"Invalid data from '{input_path}' fixed: '{element_path}' value changed from"
            f" {original_invalid_value} to "
            f"{dummy_variable_properties['default']}. Fix enabled by default value specified in "
            f"'{dummy_properties_key}'.",
            "info_map": info_map,
        },
    ]


@pytest.mark.parametrize(
    "dummy_variable_properties, dummy_element_hierarchy, expected_result",
    [
        (
            {
                "type": "array",
                "minimum_length": 5,
                "maximum_length": 10,
            },
            ["element6"],
            False,
        ),
        (
            {
                "type": "array",
                "minimum_length": 0,
                "maximum_length": 5,
            },
            ["element7"],
            False,
        ),
        (
            {
                "type": "array",
                "minimum_length": 2,
                "maximum_length": 5,
            },
            ["element8"],
            False,
        ),
        (
            {
                "type": "array",
                "minimum_length": 2,
                "maximum_length": 5,
            },
            ["element9", "element10"],
            False,
        ),
    ],
)
def test_fix_array_type_critical_data(
    dummy_variable_properties: dict[str, Any],
    dummy_element_hierarchy: list[str | int],
    expected_result: bool,
) -> None:
    """Unit test for critical array-type data for _fix_data function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = mock_input_array_data_for_fix_data()
    dummy_properties_key = "dummy_variable_properties"
    variable_parent: dict[str | int, Any] | list[Any] = dummy_input_data
    for key in dummy_element_hierarchy[:-1]:
        if isinstance(variable_parent, list):
            variable_parent = variable_parent[int(key)]
        else:
            variable_parent = variable_parent[key]
    properties_violation_message = (
        f"Violates properties defined in metadata properties section '{dummy_properties_key}'."
    )
    invalid_value = (
        variable_parent.get(dummy_element_hierarchy[-1], "missing required value")
        if isinstance(variable_parent, dict)
        else variable_parent[int(dummy_element_hierarchy[-1])]
    )
    error_message = (
        f"Variable: '{dummy_element_hierarchy[-1]}' in '{input_path}' has invalid value: '{invalid_value}'"
        f", and cannot be changed to a default value. {properties_violation_message}"
    )
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._fix_data.__name__,
    }

    dv = DataValidator()

    result = dv._fix_data(
        dummy_variable_properties, dummy_element_hierarchy, dummy_input_data, dummy_properties_key, input_path
    )

    assert result == expected_result
    assert dv.event_logs == [
        {"error": "Validation: invalid data not able to be fixed", "message": error_message, "info_map": info_map}
    ]


def mock_input_string_data_for_fix_data() -> dict[str, str | dict[str, Any]]:
    return {
        "element1": "muu",
        "element2": "muumuu",
        "element3": "",
        "element4": {
            "element5": "muu",
        },
        "element6": "muu",
        "element7": "muumuu",
        "element8": "",
        "element9": {
            "element10": "muu",
        },
    }


@pytest.mark.parametrize(
    "dummy_variable_properties, dummy_element_hierarchy, expected_value, expected_result",
    [
        (
            {
                "type": "str",
                "default": "cow",
                "pattern": r"cow",
                "minimum_length": 1,
                "maximum_length": 5,
            },
            ["element1"],
            "cow",
            True,
        ),
        (
            {
                "type": "str",
                "default": "",
                "minimum_length": 0,
                "maximum_length": 5,
            },
            ["element2"],
            "",
            True,
        ),
        (
            {
                "type": "str",
                "default": "cow",
                "pattern": r"cow",
                "minimum_length": 2,
                "maximum_length": 5,
            },
            ["element3"],
            "cow",
            True,
        ),
        (
            {
                "type": "str",
                "default": "cow",
                "pattern": r"cow",
                "minimum_length": 2,
                "maximum_length": 5,
            },
            ["element4", "element5"],
            "cow",
            True,
        ),
    ],
)
def test_fix_string_type_fixable_data(
    dummy_variable_properties: dict[str, Any],
    dummy_element_hierarchy: list[str | int],
    expected_value: str,
    expected_result: bool,
) -> None:
    """Unit test for fixable string-type data for _fix_data function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = mock_input_array_data_for_fix_data()
    dummy_properties_key = "dummy_variable_properties"
    properties_violation_message = (
        f"Violates properties defined in metadata properties section '{dummy_properties_key}'."
    )
    variable_parent: dict[str | int, Any] | list[Any] = dummy_input_data
    for key in dummy_element_hierarchy[:-1]:
        if isinstance(variable_parent, list):
            variable_parent = variable_parent[int(key)]
        else:
            variable_parent = variable_parent[key]
    element_path = ".".join([str(element) for element in dummy_element_hierarchy])
    if isinstance(variable_parent, list):
        original_invalid_value = variable_parent[int(dummy_element_hierarchy[-1])]
    else:
        original_invalid_value = variable_parent.get(dummy_element_hierarchy[-1])
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._fix_data.__name__,
    }

    dv = DataValidator()

    result = dv._fix_data(
        dummy_variable_properties, dummy_element_hierarchy, dummy_input_data, dummy_properties_key, input_path
    )

    variable_to_check: dict[str | int, Any] | list[Any] = dummy_input_data
    for key in dummy_element_hierarchy:
        if isinstance(variable_to_check, list):
            variable_to_check = variable_to_check[int(key)]
        else:
            variable_to_check = variable_to_check[key]
    assert str(variable_to_check) == expected_value
    assert result == expected_result
    assert dv.event_logs == [
        {
            "warning": "Validation: invalid data found",
            "message": f"Variable: '{element_path}' in '{input_path}' has value:"
            f" {original_invalid_value}. {properties_violation_message}",
            "info_map": info_map,
        },
        {
            "warning": "Validation: data fixed",
            "message": f"Invalid data from '{input_path}' fixed: '{element_path}' value changed from"
            f" {original_invalid_value} to "
            f"{dummy_variable_properties['default']}. Fix enabled by default value specified in "
            f"'{dummy_properties_key}'.",
            "info_map": info_map,
        },
    ]


def test_fix_string_type_csv_data() -> None:
    """Unit test for fixable number-type data from a csv array for _fix_data function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = {"element1": [1, 2, 3, 4, 5]}
    dummy_variable_properties = {"type": "number", "maximum": 4, "default": 3}
    dummy_element_hierarchy: list[str | int] = ["element1", 4]
    dummy_properties_key = "dummy_variable_properties"
    element_path = ".".join([str(element) for element in dummy_element_hierarchy])
    properties_violation_message = (
        f"Violates properties defined in metadata properties section '{dummy_properties_key}'."
    )
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._fix_data.__name__,
    }
    variable_parent: dict[str | int, Any] | list[Any] = dummy_input_data
    for key in dummy_element_hierarchy[:-1]:
        if isinstance(variable_parent, list):
            variable_parent = variable_parent[int(key)]
        else:
            variable_parent = variable_parent[key]
    if isinstance(variable_parent, list):
        original_invalid_value = variable_parent[int(dummy_element_hierarchy[-1])]
    else:
        original_invalid_value = variable_parent[dummy_element_hierarchy[-1]]

    dv: DataValidator = DataValidator()
    result = dv._fix_data(
        dummy_variable_properties, dummy_element_hierarchy, dummy_input_data, dummy_properties_key, input_path
    )

    fixed_variable = dummy_input_data
    for key in dummy_element_hierarchy:
        if isinstance(fixed_variable, list):
            fixed_variable = fixed_variable[int(key)]
        else:
            fixed_variable = fixed_variable[key]

    assert isinstance(fixed_variable, int)
    assert fixed_variable == 3
    assert result
    assert dv.event_logs == [
        {
            "warning": "Validation: invalid data found",
            "message": f"Variable: '{element_path}' in '{input_path}' has value:"
            f" {original_invalid_value}. {properties_violation_message}",
            "info_map": info_map,
        },
        {
            "warning": "Validation: data fixed",
            "message": f"Invalid data from '{input_path}' fixed: '{element_path}' value changed from"
            f" {original_invalid_value} to "
            f"{dummy_variable_properties['default']}. Fix enabled by default value specified in "
            f"'{dummy_properties_key}'.",
            "info_map": info_map,
        },
    ]


@pytest.mark.parametrize(
    "dummy_variable_properties, dummy_element_hierarchy, expected_result",
    [
        (
            {
                "type": "str",
                "pattern": r"cow",
                "minimum_length": 1,
                "maximum_length": 5,
            },
            ["element6"],
            False,
        ),
        (
            {
                "type": "str",
                "pattern": r"cow",
                "minimum_length": 1,
                "maximum_length": 5,
            },
            ["element7"],
            False,
        ),
        (
            {
                "type": "str",
                "pattern": r"cow",
                "minimum_length": 1,
                "maximum_length": 5,
            },
            ["element8"],
            False,
        ),
        (
            {
                "type": "str",
                "pattern": r"cow",
                "minimum_length": 2,
                "maximum_length": 5,
            },
            ["element9", "element10"],
            False,
        ),
    ],
)
def test_fix_string_type_critical_data(
    dummy_variable_properties: dict[str, Any],
    dummy_element_hierarchy: list[str | int],
    expected_result: bool,
) -> None:
    """Unit test for critical string-type data for _fix_data function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    dummy_input_data = mock_input_array_data_for_fix_data()
    dummy_properties_key = "dummy_variable_properties"
    variable_parent = dummy_input_data
    for key in dummy_element_hierarchy[:-1]:
        variable_parent = variable_parent[key] if isinstance(variable_parent, dict) else variable_parent[int(key)]
    properties_violation_message = (
        f"Violates properties defined in metadata properties section '{dummy_properties_key}'."
    )
    invalid_value = (
        variable_parent.get(str(dummy_element_hierarchy[-1]), "missing required value")
        if isinstance(variable_parent, dict)
        else variable_parent[int(dummy_element_hierarchy[-1])]
    )
    error_message = (
        f"Variable: '{dummy_element_hierarchy[-1]}' in '{input_path}' has invalid value: '{invalid_value}'"
        f", and cannot be changed to a default value. {properties_violation_message}"
    )
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._fix_data.__name__,
    }

    dv = DataValidator()

    result = dv._fix_data(
        dummy_variable_properties, dummy_element_hierarchy, dummy_input_data, dummy_properties_key, input_path
    )

    assert result == expected_result
    assert dv.event_logs == [
        {"error": "Validation: invalid data not able to be fixed", "message": error_message, "info_map": info_map}
    ]


def mock_input_number_data_for_fix_data() -> Dict[str, Dict[str, int] | int]:
    return {
        "element1": -1,
        "element2": -1,
        "element3": 0,
        "element4": {
            "element5": 15,
        },
        "element6": -1,
        "element7": -1,
        "element8": 0,
        "element9": {
            "element10": 15,
        },
    }


@pytest.mark.parametrize(
    "dummy_variable_properties, dummy_element_hierarchy, expected_value, expected_result",
    [
        (
            {
                "type": "number",
                "default": 5,
                "minimum": 0,
                "maximum": 10,
            },
            ["element1"],
            5,
            True,
        ),
        (
            {
                "type": "number",
                "default": 0,
                "minimum": 0,
                "maximum": 10,
            },
            ["element2"],
            0,
            True,
        ),
        (
            {
                "type": "number",
                "default": 5,
                "minimum": 1,
                "maximum": 10,
            },
            ["element3"],
            5,
            True,
        ),
        (
            {
                "type": "number",
                "default": 5,
                "minimum": 0,
                "maximum": 10,
            },
            ["element4", "element5"],
            5,
            True,
        ),
    ],
)
def test_fix_number_type_fixable_data(
    dummy_variable_properties: dict[str, Any],
    dummy_element_hierarchy: list[str | int],
    expected_value: int | float | str | bool | None,
    expected_result: bool,
) -> None:
    """Unit test for fixable number-type data for _fix_data function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = mock_input_array_data_for_fix_data()
    dummy_properties_key = "dummy_variable_properties"
    properties_violation_message = (
        f"Violates properties defined in metadata properties section '{dummy_properties_key}'."
    )
    variable_parent: dict[str | int, Any] | list[Any] = dummy_input_data
    for key in dummy_element_hierarchy[:-1]:
        if isinstance(variable_parent, list):
            variable_parent = variable_parent[int(key)]
        else:
            variable_parent = variable_parent[key]
    element_path = ".".join([str(element) for element in dummy_element_hierarchy])
    if isinstance(variable_parent, list):
        original_invalid_value = variable_parent[int(dummy_element_hierarchy[-1])]
    else:
        original_invalid_value = variable_parent[dummy_element_hierarchy[-1]]
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._fix_data.__name__,
    }

    dv = DataValidator()

    result = dv._fix_data(
        dummy_variable_properties, dummy_element_hierarchy, dummy_input_data, dummy_properties_key, input_path
    )

    variable_to_check: Any = dummy_input_data
    for key in dummy_element_hierarchy:
        if isinstance(variable_to_check, list):
            variable_to_check = variable_to_check[int(key)]
        else:
            variable_to_check = variable_to_check[key]
    assert variable_to_check == expected_value
    assert result == expected_result
    assert dv.event_logs == [
        {
            "warning": "Validation: invalid data found",
            "message": f"Variable: '{element_path}' in '{input_path}' has value:"
            f" {original_invalid_value}. {properties_violation_message}",
            "info_map": info_map,
        },
        {
            "warning": "Validation: data fixed",
            "message": f"Invalid data from '{input_path}' fixed: '{element_path}' value changed from"
            f" {original_invalid_value} to "
            f"{dummy_variable_properties['default']}. Fix enabled by default value specified in "
            f"'{dummy_properties_key}'.",
            "info_map": info_map,
        },
    ]


@pytest.mark.parametrize(
    "dummy_variable_properties, dummy_element_hierarchy, expected_result,",
    [
        (
            {
                "type": "number",
                "minimum": 0,
                "maximum": 10,
            },
            ["element6"],
            False,
        ),
        (
            {
                "type": "number",
                "minimum": 0,
                "maximum": 10,
            },
            ["element7"],
            False,
        ),
        (
            {
                "type": "number",
                "minimum": 1,
                "maximum": 10,
            },
            ["element8"],
            False,
        ),
        (
            {
                "type": "number",
                "minimum": 0,
                "maximum": 10,
            },
            ["element9", "element10"],
            False,
        ),
    ],
)
def test_fix_number_type_critical_data(
    dummy_variable_properties: dict[str, Any],
    dummy_element_hierarchy: list[str | int],
    expected_result: bool,
) -> None:
    """Unit test for critical number-type data for _fix_data function in file input_manager.py"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = mock_input_array_data_for_fix_data()
    dummy_properties_key = "dummy_variable_properties"
    variable_parent: dict[str | int, Any] | list[Any] = dummy_input_data
    for key in dummy_element_hierarchy[:-1]:
        if isinstance(variable_parent, list):
            variable_parent = variable_parent[int(key)]
        else:
            variable_parent = variable_parent[key]
    properties_violation_message = (
        f"Violates properties defined in metadata properties section '{dummy_properties_key}'."
    )
    invalid_value = (
        variable_parent.get(dummy_element_hierarchy[-1], "missing required value")
        if isinstance(variable_parent, dict)
        else variable_parent[int(dummy_element_hierarchy[-1])]
    )
    error_message = (
        f"Variable: '{dummy_element_hierarchy[-1]}' in '{input_path}' has invalid value: '{invalid_value}'"
        f", and cannot be changed to a default value. {properties_violation_message}"
    )
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._fix_data.__name__,
    }

    dv = DataValidator()

    result = dv._fix_data(
        dummy_variable_properties, dummy_element_hierarchy, dummy_input_data, dummy_properties_key, input_path
    )

    assert result == expected_result
    assert dv.event_logs == [
        {"error": "Validation: invalid data not able to be fixed", "message": error_message, "info_map": info_map}
    ]


@pytest.mark.parametrize(
    "input_data, variable_path, expected, expected_exception",
    [
        # Success cases
        (
            {
                "animal": {
                    "herd_information": {
                        "calf_num": 8,
                        "heiferI_num": 44,
                        "heiferII_num": 38,
                        "heiferIII_num_springers": 12,
                    }
                }
            },
            ["animal", "herd_information", "calf_num"],
            8,
            None,
        ),
        (
            {
                "manure_management_scenarios": [
                    {"bedding_type": "straw", "manure_handler": "manual scraping"},
                    {"bedding_type": "sawdust", "manure_handler": "flush system"},
                ]
            },
            ["manure_management_scenarios", 0, "bedding_type"],
            "straw",
            None,
        ),
        # Error cases
        (
            {"animal": {"herd_information": {"calf_num": 8}}},
            ["animal", "herd_information", "missing_key"],
            None,
            KeyError,
        ),
        ([{"key": "value"}], [0, "nonexistent_key"], None, KeyError),
    ],
)
def test_extract_value_by_key_list(
    input_data: dict[str | int, Any] | list[Any],
    variable_path: list[Union[str, int]],
    expected: Optional[Any],
    expected_exception: Optional[Type[Exception]],
) -> None:
    """
    Unit test for the _extract_value_by_key_list() method of the InputManager class.
    """
    dv = DataValidator()
    # Act and assert
    if expected_exception:
        with pytest.raises(expected_exception):
            dv.extract_value_by_key_list(input_data, variable_path)
    else:
        result = dv.extract_value_by_key_list(input_data, variable_path)
        assert result == expected


@pytest.mark.parametrize(
    "variable_path, expected",
    [
        (["animal", "herd_information", "calf_num"], "animal.herd_information.calf_num"),
        (["manure_management_scenarios", 0, "bedding_type"], "manure_management_scenarios.[0].bedding_type"),
        ([], ""),
        (["level1", 2, "level3", "4", 5], "level1.[2].level3.[4].[5]"),
        (["single_level"], "single_level"),
        (["multi", "path", "with", "strings"], "multi.path.with.strings"),
        ([0, 1, 2, 3], "[0].[1].[2].[3]"),
    ],
)
def test_convert_variable_path_to_str(variable_path: List[Union[str, int]], expected: str) -> None:
    """
    Unit test for the _convert_variable_path_to_str() method of the InputManager class.
    """
    dv = DataValidator()

    # Act
    result = dv.convert_variable_path_to_str(variable_path)

    # Assert
    assert result == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        (7, True),
        (0, True),
        (-2.5, True),
        (True, False),
        (False, False),
        (None, False),
        ("7", False),
        ([7], False),
        ({"value": 7}, False),
    ],
)
def test_is_number(value: Any, expected: bool) -> None:
    """Tests that DataValidator.is_number accepts integers and floats, and rejects booleans and other types."""
    assert DataValidator.is_number(value) is expected


@pytest.mark.parametrize(
    "variable_path, variable_properties, input_data, eager_termination, properties_blob_key,"
    "expected_result, patch_extract_return, patch_validate_return",
    [
        # Test case with valid object data
        (
            ["data", "object"],
            {"key": {"type": "string"}},
            {"data": {"object": {"key": "value"}}},
            False,
            "blob_key",
            True,
            {"key": "value"},
            True,
        ),
        # Test case with invalid object data
        (
            ["data", "object"],
            {"key": {"type": "string"}},
            {"data": {"object": "not_a_dict"}},
            False,
            "blob_key",
            False,
            "not_a_dict",
            False,
        ),
        (
            ["data", "object", "nested"],
            {"nested": {"type": "object", "properties": {"key": {"type": "string"}}}},
            {"data": {"object": {"nested": {"key": 123}}}},
            False,
            "blob_key",
            False,
            {"nested": {"key": 123}},
            False,
        ),
        (
            ["data", "early_failure"],
            {"description": "a description", "key1": {"type": "string"}, "key2": {"type": "integer"}},
            {"data": {"early_failure": {"key1": "valid", "key2": "not_an_integer"}}},  # key2 fails validation
            True,
            "blob_key",
            False,
            {"key1": "valid", "key2": "not_an_integer"},
            False,
        ),
    ],
)
def test_object_type_validator(
    mocker: MockerFixture,
    variable_path: list[Union[str, int]],
    variable_properties: dict[str, Any],
    input_data: dict[str | int, Any] | list[Any],
    eager_termination: bool,
    properties_blob_key: str,
    expected_result: bool,
    patch_extract_return: Any,
    patch_validate_return: bool,
) -> None:
    """
    Unit test for the _object_type_validator() method of the InputManager class.
    """

    # Arrange
    input_path: Path = Path("path/to/input")
    mocker.patch.object(DataValidator, "_extract_data_by_key_list", return_value=patch_extract_return)
    mocker.patch.object(DataValidator, "validate_data_by_type", return_value=patch_validate_return)
    mock_elements_counter = mocker.MagicMock()
    dv = DataValidator()

    # Act
    result = dv._object_type_validator(
        variable_path,
        variable_properties,
        input_data,
        eager_termination,
        properties_blob_key,
        mock_elements_counter,
        True,
        {"string", "number", "bool"},
        input_path,
    )

    # Assert
    assert result == expected_result


@pytest.mark.parametrize(
    "data,removed_keys",
    [
        ({"key1": {}, "key2": {}}, []),
        ({"key1": {}, "key2": {}, "key3": {}}, ["key3"]),
        ({"k1": {}, "k2": {}, "k3": {}}, ["k1", "k2", "k3"]),
    ],
)
def test_object_type_validator_key_removal(
    mocker: MockerFixture, data: dict[str, Any], removed_keys: list[str]
) -> None:
    """Tests that extraneous keys are properly removed by the _object_type_validator in Input Manager."""
    input_path: Path = Path("path/to/input")
    mocker.patch.object(DataValidator, "_extract_data_by_key_list", return_value=data)
    mocker.patch.object(DataValidator, "validate_data_by_type", return_value=True)
    mocker.patch.object(DataValidator, "convert_variable_path_to_str", return_value="dummy path")

    mock_elements_counter = mocker.MagicMock()
    variable_properties: dict[str, Any] = {"key1": {}, "key2": {}}
    violation_msg = "Violates properties defined in metadata properties section 'properties blob'."
    info_map = {"class": "DataValidator", "function": "_object_type_validator"}
    dv = DataValidator()
    expected_event_log = [
        {
            "warning": "Validation: object contains extraneous data",
            "message": (
                f"Variable: 'dummy path' in '{input_path}' contains data at key '{key}' "
                f"that is not specified in the metadata properties. {violation_msg}"
            ),
            "info_map": info_map,
        }
        for key in removed_keys
    ]

    result = dv._object_type_validator(
        ["path", "to", "var"],
        variable_properties,
        {"dummy": "data"},
        False,
        "properties blob",
        mock_elements_counter,
        True,
        {"string", "number", "bool"},
        input_path,
    )

    assert result
    assert dv.event_logs == expected_event_log


@pytest.mark.parametrize(
    "variable_path, variable_properties, input_data, properties_blob_key," "expected_result, expected_warning",
    [
        # Input data is not a list
        (
            ["data", "array"],
            {"maximum_length": 5, "minimum_length": 1},
            "not_a_list",
            "blob_key",
            False,
            "Validation: array container is not a list",
        ),
        # Input list's length is less than the specified minimum length
        (
            ["data", "array"],
            {"maximum_length": 5, "minimum_length": 2},
            [1],
            "blob_key",
            False,
            "Validation: array length less than minimum",
        ),
        # Input list's length exceeds the specified maximum length
        (
            ["data", "array"],
            {"maximum_length": 3, "minimum_length": 1},
            [1, 2, 3, 4],
            "blob_key",
            False,
            "Validation: array length greater than maximum",
        ),
        # Input list's length is within the specified constraints
        (
            ["data", "array"],
            {"maximum_length": 5, "minimum_length": 1},
            [1, 2, 3],
            "blob_key",
            True,
            None,
        ),
    ],
)
def test_validate_array_container_properties(
    mocker: MockerFixture,
    variable_path: List[Union[str, int]],
    variable_properties: Dict[str, Any],
    input_data: Any,
    properties_blob_key: str,
    expected_result: bool,
    expected_warning: str,
) -> None:
    """
    Unit test for the _validate_array_container_properties() method of the InputManager class.
    """
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator._validate_array_container_properties.__name__,
    }
    dv = DataValidator()
    # Act
    result = dv._validate_array_container_properties(
        variable_path, variable_properties, input_data, properties_blob_key
    )

    # Assert
    assert result == expected_result
    if expected_warning:
        assert dv.event_logs == [{"warning": expected_warning, "message": mocker.ANY, "info_map": info_map}]
    else:
        assert dv.event_logs == []


@pytest.mark.parametrize(
    "variable_path, variable_properties, input_data, eager_termination, properties_blob_key,"
    "patch_extract_return, patch_container_valid, patch_element_valid, expected_result",
    [
        # Array extraction returns a non-list
        (
            ["data", "array"],
            {"properties": {"type": "integer"}},
            {},
            False,
            "blob_key",
            None,
            False,
            True,
            False,
        ),
        # Array container properties are invalid
        (
            ["data", "array"],
            {"properties": {"type": "integer"}},
            {"data": {"array": [1, 2, 3]}},
            False,
            "blob_key",
            [1, 2, 3],
            False,
            True,
            False,
        ),
        # Element validation within the array fails
        (
            ["data", "array"],
            {"properties": {"type": "integer"}},
            {"data": {"array": [1, "two", 3]}},
            False,
            "blob_key",
            [1, "two", 3],
            True,
            False,
            False,
        ),
        # Successful validation of all elements
        (
            ["data", "array"],
            {"properties": {"type": "integer"}},
            {"data": {"array": [1, 2, 3]}},
            False,
            "blob_key",
            [1, 2, 3],
            True,
            True,
            True,
        ),
        # Eager termination on element validation failure
        (
            ["data", "array"],
            {"properties": {"type": "integer"}},
            {"data": {"array": [1, "two", 3]}},
            True,
            "blob_key",
            [1, "two", 3],
            True,
            False,
            False,
        ),
        # Nullable array that is None
        (
            ["data", "array"],
            {"properties": {"type": "integer"}, "nullable": True},
            {"data": {"array": None}},
            False,
            "blob_key",
            None,
            True,
            True,
            True,
        ),
        # Nullable and null data passed
        (
            ["data", "array"],
            {"nullable": True},
            {"data": {"array": None}},
            True,
            "blob_key",
            None,
            False,
            False,
            True,
        ),
        # Not nullable and null data passed
        (
            ["data", "array"],
            {},
            {"data": {"array": None}},
            True,
            "blob_key",
            None,
            False,
            False,
            False,
        ),
    ],
)
def test_array_type_validator(
    mocker: MockerFixture,
    variable_path: list[str | int],
    variable_properties: dict[str, Any],
    input_data: dict[str | int, Any] | list[Any],
    eager_termination: bool,
    properties_blob_key: str,
    patch_extract_return: Any,
    patch_container_valid: bool,
    patch_element_valid: bool,
    expected_result: bool,
) -> None:
    """
    Unit test for the _array_type_validator() method of the InputManager class.
    """

    # Arrange
    input_path: Path = Path("path/to/input")
    mocker.patch.object(DataValidator, "_extract_data_by_key_list", return_value=patch_extract_return)
    mocker.patch.object(DataValidator, "_validate_array_container_properties", return_value=patch_container_valid)
    mocker.patch.object(DataValidator, "validate_data_by_type", return_value=patch_element_valid)
    mock_elements_counter = mocker.MagicMock()

    dv = DataValidator()

    # Act
    result = dv._array_type_validator(
        variable_path,
        variable_properties,
        input_data,
        eager_termination,
        properties_blob_key,
        mock_elements_counter,
        True,
        {"string", "number", "bool"},
        input_path,
    )

    # Assert
    assert result == expected_result


@pytest.mark.parametrize(
    "data_type, input_value, expected_result, validator_return, fixable, fix_attempted, simple_type",
    [
        # Primitive data type: valid string
        ("string", "valid string", True, True, False, False, True),
        # Primitive data type: invalid string, fixable
        ("string", "invalid string", True, False, True, True, True),
        # Primitive data type: invalid string, not fixable
        ("string", "invalid string", False, False, False, True, True),
        # Primitive data type: valid number
        ("number", 123, True, True, False, False, True),
        # Primitive data type: invalid number, fixable
        ("number", "invalid number", True, False, True, True, True),
        # Primitive data type: invalid number, not fixable
        ("number", "invalid number", False, False, False, True, True),
        # Primitive data type: valid bool
        ("bool", True, True, True, False, False, True),
        # Primitive data type: invalid bool, fixable
        ("bool", "invalid bool", True, False, True, True, True),
        # Primitive data type: invalid bool, not fixable
        ("bool", "invalid bool", False, False, False, True, True),
        # Complex data type: object, valid
        ("object", {"key": "value"}, True, True, False, False, False),
        # Complex data type: object, invalid
        ("object", "not a dict", False, False, False, False, False),
        # Complex data type: array, valid
        ("array", [1, 2, 3], True, True, False, False, False),
        # Complex data type: array, invalid
        ("array", "not a list", False, False, False, False, False),
    ],
)
def test_validate_input_by_type(
    mocker: MockerFixture,
    data_type: str,
    input_value: Any,
    expected_result: bool,
    validator_return: bool,
    fixable: bool,
    fix_attempted: bool,
    simple_type: bool,
) -> None:
    """
    Unit test for the _validate_input_by_type method of the InputManager class.
    """

    # Arrange
    input_path: Path = Path("path/to/input")
    variable_properties = {"type": data_type}
    variable_path: List[Union[str, int]] = ["path", "to", "variable"]
    input_data: dict[str | int, Any] | list[Any] = {"path": {"to": {"variable": input_value}}}
    eager_termination = False
    properties_blob_key = "blobKey"
    elements_counter = mocker.MagicMock()

    mocker.patch.object(DataValidator, "extract_value_by_key_list", return_value=input_value)
    mocker.patch.object(DataValidator, "convert_variable_path_to_str", return_value="path.to.variable")
    patch_for_fix_data = mocker.patch.object(DataValidator, "_fix_data", return_value=fixable)

    validator_mock = mocker.patch.object(DataValidator, f"_{data_type}_type_validator", return_value=validator_return)
    dv = DataValidator()
    # Act
    result = dv.validate_data_by_type(
        variable_properties,
        variable_path,
        input_data,
        eager_termination,
        properties_blob_key,
        elements_counter,
        True,
        {"string", "number", "bool"},
        input_path,
    )

    # Assert
    assert result == expected_result
    validator_mock.assert_called_once()

    if fix_attempted:
        patch_for_fix_data.assert_called_once()
    else:
        patch_for_fix_data.assert_not_called()

    if not simple_type:
        elements_counter.increment.assert_not_called()
    elif expected_result and not fix_attempted:
        elements_counter.increment.assert_called_once_with(ElementState.VALID)
    elif fixable:
        elements_counter.increment.assert_called_once_with(ElementState.FIXED)
    else:
        elements_counter.increment.assert_called_once_with(ElementState.INVALID)


def test_validate_input_by_type_key_error() -> None:
    """Tests validate_data_by_type() method in DataValidator."""
    input_path: Path = Path("path/to/input")
    variable_properties = {"a": "b"}
    variable_path: list[Union[str, int]] = ["valid_key"]
    properties_blob_key = "dummy_properties_blob_key"
    input_data: dict[str | int, Any] | list[Any] = {"valid_key": {"another_valid_key": "value"}}
    eager_termination = False
    elements_counter = ElementsCounter()
    dv = DataValidator()

    # Act and Assert
    with pytest.raises(KeyError):
        dv.validate_data_by_type(
            variable_properties,
            variable_path,
            input_data,
            eager_termination,
            properties_blob_key,
            elements_counter,
            True,
            {"string", "number", "bool"},
            input_path,
        )


@pytest.mark.parametrize(
    "does_file_exist, metadata, expected_exception",
    [
        (
            True,
            {"files": {"file1": {"path": "valid/path/to/file1.csv", "type": "csv", "properties": "some properties"}}},
            False,
        ),
        (
            False,
            {"files": {"file1": {"path": "valid/path/to/file1.json", "type": "json", "properties": "some properties"}}},
            True,
        ),
        (
            True,
            {
                "files": {
                    "file1": {
                        "path": "valid/path/to/file1.txt",
                        "type": "invalid_type",
                        "properties": "some properties",
                    }
                }
            },
            True,
        ),
        (True, {"files": {"file1": {"path": "valid/path/to/file1.json", "properties": "some properties"}}}, True),
        (
            True,
            {
                "files": {
                    "file1": {
                        "path": "valid/path/to/file1.json",
                        "type": "json",
                        "properties": "some properties",
                        "extra_key": "extra_value",
                    }
                }
            },
            True,
        ),
        (
            True,
            {
                "files": {
                    "file1": {
                        "paths": ["valid/path/to/file1.json", "valid/path/to/file2.json"],
                        "type": "json",
                        "properties": "some properties",
                    }
                }
            },
            False,
        ),
        (
            True,
            {
                "files": {
                    "file1": {
                        "paths": [],
                        "type": "json",
                        "properties": "some properties",
                    }
                }
            },
            True,
        ),
        (
            True,
            {
                "files": {
                    "file1": {"paths": "valid/path/to/file1.json", "type": "json", "properties": "some properties"}
                }
            },
            True,
        ),
        (
            True,
            {
                "files": {
                    "file1": {
                        "paths": ["valid/path/to/file1.json", None],
                        "type": "json",
                        "properties": "some properties",
                    }
                }
            },
            True,
        ),
        (
            False,
            {
                "files": {
                    "file1": {
                        "paths": ["valid/path/to/file1.json", "valid/path/to/file2.json"],
                        "type": "json",
                        "properties": "some properties",
                    }
                }
            },
            True,
        ),
        (
            True,
            {
                "files": {
                    "file1": {
                        "path": "valid/path/to/file1.json",
                        "type": "json",
                        "properties": "",
                    }
                }
            },
            True,
        ),
        (
            True,
            {"files": {"file1": {"path": "", "type": "json", "properties": "some properties"}}},
            True,
        ),
        (
            True,
            {"files": {"file1": {"path": 123, "type": "json", "properties": "some properties"}}},
            True,
        ),
    ],
)
def test_validate_metadata(
    mocker: MockerFixture,
    does_file_exist: bool,
    metadata: dict[str, Any],
    expected_exception: bool,
) -> None:
    """Tests validate_metadata() function in InputManager. Helpful for testing integration of helper functions."""
    mocker.patch("os.path.isfile", return_value=does_file_exist)
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator.validate_metadata.__name__,
    }
    dv = DataValidator()

    if expected_exception:
        valid, message = dv.validate_metadata(metadata, {"json", "csv"}, "files", Path(""))
        assert not valid
        assert dv.event_logs == [{"error": "Metadata Validation", "message": mocker.ANY, "info_map": info_map}]
    else:
        dv.validate_metadata(metadata, {"json", "csv"}, "files", Path(""))
        assert dv.event_logs == [
            {"log": "Metadata Validation", "message": "Top level metadata is valid.", "info_map": info_map}
        ]


def test_generate_fail_message() -> None:
    """Tests the _generate_fail_message() function in InputManager."""
    dv = DataValidator()
    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator.validate_metadata.__name__,
    }
    status, message = dv._generate_fail_message(
        message="test error",
        info_map=info_map,
    )
    assert message == "test error"
    assert not status
    assert dv.event_logs == [
        {
            "error": "Metadata Validation",
            "message": "test error",
            "info_map": {"class": "DataValidator", "function": "validate_metadata"},
        }
    ]


@pytest.mark.parametrize(
    "data, required_keys, valid_keys, expected_message_substr",
    [
        # Missing required keys
        (
            {"type": "json"},  # missing "properties"
            {"type", "properties"},
            {"type", "properties", "title"},
            "Missing required keys",
        ),
        # Invalid keys present
        (
            {"type": "json", "properties": {}, "bogus": 123},
            {"type", "properties"},
            {"type", "properties", "title"},
            "Invalid keys",
        ),
    ],
)
def test_validate_metadata_keys_failure_calls_generate_fail_message(
    data: dict[str, Any],
    required_keys: set[str],
    valid_keys: set[str],
    expected_message_substr: str,
    mocker: MockerFixture,
) -> None:
    """Tests that _validate_metadata_keys() returns False and calls _generate_fail_message()
    with the expected message when given invalid data."""
    validator = DataValidator()
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_metadata_keys"}
    key = "my_entry"

    fail_msg = f"{expected_message_substr} in '{key}'"
    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message", return_value=(False, fail_msg))

    ok, msg = validator._validate_metadata_keys(
        key=key,
        data=data,
        required_keys=required_keys,
        valid_keys=valid_keys,
        info_map=info_map,
    )

    assert ok is False
    assert expected_message_substr in msg
    generate_fail_spy.assert_called_once()
    called_message, called_info_map = generate_fail_spy.call_args.args
    assert expected_message_substr in called_message
    assert f"'{key}'" in called_message
    assert called_info_map is info_map


def test_validate_metadata_keys_success_does_not_call_generate_fail_message(mocker: MockerFixture) -> None:
    """Tests that _validate_metadata_keys() returns True and does not call _generate_fail_message()
    when given valid data."""
    validator = DataValidator()
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_metadata_keys"}
    key = "my_entry"

    required_keys = {"type", "properties"}
    valid_keys = {"type", "properties", "title", "description", "path", "paths"}

    data = {"type": "json", "properties": {}, "title": "Hello"}

    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message")

    ok, msg = validator._validate_metadata_keys(
        key=key,
        data=data,
        required_keys=required_keys,
        valid_keys=valid_keys,
        info_map=info_map,
    )

    assert ok is True
    assert msg == ""
    generate_fail_spy.assert_not_called()


def test_validate_has_path_or_paths_fails_when_neither_key_present(mocker: MockerFixture) -> None:
    """Tests that _validate_has_path_or_paths() returns False and calls _generate_fail_message()
    with the expected message when neither 'path' nor 'paths' keys are present."""
    validator = DataValidator()
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_has_path_or_paths"}
    key = "my_entry"
    data: dict[str, Any] = {"type": "json", "properties": {}}

    expected_msg = f"'{key}' must define at least one of the keys 'path' or 'paths', but neither was found."
    generate_fail_spy = mocker.patch.object(
        validator,
        "_generate_fail_message",
        return_value=(False, expected_msg),
    )

    ok, msg = validator._validate_has_path_or_paths(key=key, data=data, info_map=info_map)

    assert ok is False
    assert msg == expected_msg
    generate_fail_spy.assert_called_once_with(expected_msg, info_map)


@pytest.mark.parametrize(
    "data",
    [
        ({"path": "a/b/c.json"}),
        ({"paths": ["a/b/c.json", "d/e/f.json"]}),
        ({"path": "a/b/c.json", "paths": ["d/e/f.json"]}),
    ],
)
def test_validate_has_path_or_paths_success_when_either_key_present(
    data: dict[str, Any], mocker: MockerFixture
) -> None:
    """Tests that _validate_has_path_or_paths() returns True and does not call _generate_fail_message()
    when either 'path' or 'paths' key is present."""
    validator = DataValidator()
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_has_path_or_paths"}
    key = "my_entry"

    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message")

    ok, msg = validator._validate_has_path_or_paths(key=key, data=data, info_map=info_map)

    assert ok is True
    assert msg == ""
    generate_fail_spy.assert_not_called()


@pytest.mark.parametrize(
    "properties_value",
    [
        None,
        "",
    ],
)
def test_validate_metadata_properties_failure(
    properties_value: Any,
    mocker: MockerFixture,
) -> None:
    """Tests that invalid properties values trigger a failure."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_metadata_properties"}

    data: dict[str, Any] = {"properties": properties_value}

    expected_message = f"Properties section empty or None in '{key}'"

    generate_fail_spy = mocker.patch.object(
        validator,
        "_generate_fail_message",
        return_value=(False, expected_message),
    )

    ok, msg = validator._validate_metadata_properties(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert ok is False
    assert msg == expected_message
    generate_fail_spy.assert_called_once_with(expected_message, info_map)


def test_validate_metadata_properties_success(mocker: MockerFixture) -> None:
    """Tests valid properties section passes validation."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_metadata_properties"}

    data: dict[str, Any] = {"properties": {"a": 1}}

    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message")

    ok, msg = validator._validate_metadata_properties(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert ok is True
    assert msg == ""
    generate_fail_spy.assert_not_called()


@pytest.mark.parametrize(
    "type_value, valid_data_types",
    [
        ("csv", {"json", "yaml"}),
        ("xml", {"csv", "json"}),
    ],
)
def test_validate_metadata_type_failure(
    type_value: str,
    valid_data_types: set[str],
    mocker: MockerFixture,
) -> None:
    """Tests that invalid type values trigger a failure."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_metadata_type"}

    data: dict[str, Any] = {"type": type_value}

    expected_message = f"Invalid type '{type_value}' in '{key}'. Expected one option from {valid_data_types}"

    generate_fail_spy = mocker.patch.object(
        validator,
        "_generate_fail_message",
        return_value=(False, expected_message),
    )

    ok, msg = validator._validate_metadata_type(
        key=key,
        data=data,
        valid_data_types=valid_data_types,
        info_map=info_map,
    )

    assert ok is False
    assert msg == expected_message
    generate_fail_spy.assert_called_once_with(expected_message, info_map)


@pytest.mark.parametrize(
    "type_value, valid_data_types",
    [
        ("json", {"json", "yaml"}),
        ("csv", {"csv", "json"}),
    ],
)
def test_validate_metadata_type_success(
    type_value: str,
    valid_data_types: set[str],
    mocker: MockerFixture,
) -> None:
    """Tests that valid type value passes validation."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_validate_metadata_type"}

    data: dict[str, Any] = {"type": type_value}

    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message")

    ok, msg = validator._validate_metadata_type(
        key=key,
        data=data,
        valid_data_types=valid_data_types,
        info_map=info_map,
    )

    assert ok is True
    assert msg == ""
    generate_fail_spy.assert_not_called()


@pytest.mark.parametrize(
    "path_value",
    [
        None,
        "",
        123,
    ],
)
def test_get_paths_to_check_invalid_path(
    path_value: Any,
    mocker: MockerFixture,
) -> None:
    """Tests that invalid 'path' value in metadata triggers a failure in _get_paths_to_check()."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_get_paths_to_check"}

    data: dict[str, Any] = {"path": path_value}

    expected_message = f"Invalid path value '{path_value}' in '{key}'"

    generate_fail_spy = mocker.patch.object(
        validator,
        "_generate_fail_message",
        return_value=(False, expected_message),
    )

    paths, msg = validator._get_paths_to_check(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert paths is None
    assert msg == expected_message
    generate_fail_spy.assert_called_once_with(expected_message, info_map)


@pytest.mark.parametrize(
    "paths_value",
    [
        None,
        [],
        "not-a-list",
    ],
)
def test_get_paths_to_check_invalid_paths_container(
    paths_value: Any,
    mocker: MockerFixture,
) -> None:
    """Tests that invalid 'paths' values trigger a failure."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_get_paths_to_check"}

    data: dict[str, Any] = {"paths": paths_value}

    expected_message = f"Invalid paths value '{paths_value}' in '{key}'"

    generate_fail_spy = mocker.patch.object(
        validator,
        "_generate_fail_message",
        return_value=(False, expected_message),
    )

    paths, msg = validator._get_paths_to_check(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert paths is None
    assert msg == expected_message
    generate_fail_spy.assert_called_once_with(expected_message, info_map)


@pytest.mark.parametrize(
    "paths_value",
    [
        [None],
        [""],
        ["valid", None],
    ],
)
def test_get_paths_to_check_invalid_paths_entries(
    paths_value: list[Any],
    mocker: MockerFixture,
) -> None:
    """Tests that invalid entries within the 'paths' list trigger a failure."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_get_paths_to_check"}

    data: dict[str, Any] = {"paths": paths_value}

    expected_message = f"Invalid paths value '{paths_value}' in '{key}'"

    generate_fail_spy = mocker.patch.object(
        validator,
        "_generate_fail_message",
        return_value=(False, expected_message),
    )

    paths, msg = validator._get_paths_to_check(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert paths is None
    assert msg == expected_message
    generate_fail_spy.assert_called_once_with(expected_message, info_map)


def test_get_paths_to_check_success_single_path(mocker: MockerFixture) -> None:
    """Tests that when 'path' contains a single valid entry, _get_paths_to_check() returns the correct list of paths."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_get_paths_to_check"}

    data: dict[str, Any] = {"path": "file.json"}

    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message")

    paths, msg = validator._get_paths_to_check(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert paths == ["file.json"]
    assert msg == ""
    generate_fail_spy.assert_not_called()


def test_get_paths_to_check_success_multiple_paths(mocker: MockerFixture) -> None:
    """Tests that when 'paths' contains multiple valid entries, _get_paths_to_check() returns the correct
    list of paths."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_get_paths_to_check"}

    data: dict[str, Any] = {"paths": ["a.json", "b.json"]}

    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message")

    paths, msg = validator._get_paths_to_check(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert paths == ["a.json", "b.json"]
    assert msg == ""
    generate_fail_spy.assert_not_called()


def test_get_paths_to_check_success_path_and_paths(mocker: MockerFixture) -> None:
    """Tests that when both 'path' and 'paths' are present and valid, _get_paths_to_check() returns a combined list
    of paths."""
    validator = DataValidator()
    key = "test_entry"
    info_map: dict[str, Any] = {"class": "DataValidator", "function": "_get_paths_to_check"}

    data: dict[str, Any] = {"path": "a.json", "paths": ["b.json", "c.json"]}

    generate_fail_spy = mocker.patch.object(validator, "_generate_fail_message")

    paths, msg = validator._get_paths_to_check(
        key=key,
        data=data,
        info_map=info_map,
    )

    assert paths == ["a.json", "b.json", "c.json"]
    assert msg == ""
    generate_fail_spy.assert_not_called()


@pytest.mark.parametrize(
    "metadata, limit, expected_depth, expected_path, should_raise, expected_error, expected_err_msg",
    [
        ({"properties": {"a": {"type": "number"}}}, 2, 1, ["a"], False, [], ""),
        (
            {"properties": {"a": {"b": {"type": "array", "properties": {}}}}},
            3,
            3,
            ["a", "b", "properties"],
            False,
            "None",
            "",
        ),
        (
            {"properties": {"a": {"b": {"c": {"type": "bool"}}}}},
            2,
            3,
            ["a", "b", "c"],
            True,
            "Max metadata depth exceeded.",
            "Metadata depth exceeds maximum allowed depth of 2 at path ['a', 'b', 'c']",
        ),
        ({"properties": {"a": {"b": {"c": {"type": "string"}}}}}, 3, 3, ["a", "b", "c"], False, [], ""),
        (
            {"properties": {"a": {"b": {"type": "invalid_type"}}}},
            3,
            2,
            ["a", "b"],
            True,
            "Properties value type error",
            "Properties 'type' value not in ['number', 'array', 'bool', 'string', 'object']",
        ),
        (
            {"properties": {"a": {"b": {"c": {"type": "object", "unique_key": "yes"}}}}},
            3,
            3,
            ["a", "b", "c"],
            False,
            "None",
            "",
        ),
    ],
)
def test_validate_properties(
    mocker: MockerFixture,
    metadata: Dict[str, Any],
    limit: int,
    expected_depth: int,
    expected_path: List[str],
    should_raise: bool,
    expected_error: str,
    expected_err_msg: str,
) -> None:
    """Tests _validate_properties() function in InputManager."""
    dv = DataValidator()

    info_map = {
        "class": DataValidator.__name__,
        "function": DataValidator.validate_properties.__name__,
    }

    if should_raise:
        valid, exc_info = dv.validate_properties(metadata, limit)
        assert exc_info == expected_err_msg
        assert not valid
        assert dv.event_logs == [{"error": expected_error, "message": mocker.ANY, "info_map": info_map}]
    else:
        valid, exc_info = dv.validate_properties(metadata, limit)
        assert valid
        assert dv.event_logs == [
            {
                "log": "Metadata properties depth",
                "message": f"Max depth of metadata properties is {expected_depth}",
                "info_map": info_map,
            },
            {
                "log": "Metadata properties path",
                "message": f"Deepest path of metadata properties is {expected_path}",
                "info_map": info_map,
            },
        ]


@pytest.mark.parametrize(
    "key_path,value,error_title,error_msg,should_raise",
    [
        (
            ["some_key"],
            {"default": "not_a_number", "minimum": 3, "maximum": 7},
            "Invalid metadata default number value.",
            "Invalid 'default' for '['some_key']': Expected a number but got <class 'str'>.",
            True,
        ),
        (
            ["some_key"],
            {"default": 5, "minimum": "not_a_number", "maximum": 7},
            "Invalid metadata number properties minimum.",
            "Invalid 'minimum' for '['some_key']': Expected a number but got <class 'str'>.",
            True,
        ),
        (
            ["some_key"],
            {"default": 5, "minimum": 3, "maximum": "not_a_number"},
            "Invalid metadata number properties maximum.",
            "Invalid 'maximum' for '['some_key']': Expected a number but got <class 'str'>.",
            True,
        ),
        (
            ["some_key"],
            {"default": 2, "minimum": 3, "maximum": 7},
            "Invalid metadata default.",
            "Invalid 'default' for '['some_key']': 'default' 2 is less than 'minimum' 3",
            True,
        ),
        (
            ["some_key"],
            {"default": 8, "minimum": 3, "maximum": 7},
            "Invalid metadata default.",
            "Invalid 'default' for '['some_key']': 'default' 8 is greater than 'maximum' 7",
            True,
        ),
        (
            ["some_key"],
            {"minimum": 5, "maximum": 3},
            "Invalid range of acceptable numbers.",
            "Invalid 'range' for key '['some_key']': 'minimum' value 5 is greater than 'maximum' value 3",
            True,
        ),
        (["some_key"], {"default": 5, "minimum": 3, "maximum": 8}, "", "", False),
        (
            ["some_key"],
            {"default": None, "minimum": 3, "maximum": 8},
            "Invalid metadata default number value.",
            "Invalid 'default' for '['some_key']': Value is not nullable and default is 'None'.",
            True,
        ),
    ],
)
def test_metadata_number_validator(
    mocker: MockerFixture,
    key_path: List[str],
    value: Dict[str, Any],
    error_title: str,
    error_msg: str,
    should_raise: bool,
) -> None:
    """Tests metadata_number_validator() method in InputManager"""
    mock_validate_properties_keys = mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys", return_value=(True, "")
    )
    dv = DataValidator()
    info_map = {"class": "DataValidator", "function": "_metadata_number_validator"}
    if should_raise:
        valid, msg = dv._metadata_number_validator(key_path, value)
        assert not valid
        assert dv.event_logs == [{"error": error_title, "message": error_msg, "info_map": info_map}]
        mock_validate_properties_keys.assert_called_once()
    else:
        dv._metadata_number_validator(key_path, value)
        mock_validate_properties_keys.assert_called_once()


@pytest.mark.parametrize(
    "key_path,value,error_title,error_msg,should_raise",
    [
        (
            ["some_key"],
            {"default": 123, "pattern": None},
            "Invalid metadata default string value.",
            "Invalid 'default' for '['some_key']': Expected a string but got <class 'int'>",
            True,
        ),
        (
            ["some_key"],
            {"default": "abcdef", "pattern": r"^[0-9]+$"},
            "Invalid metadata default string value.",
            "Invalid 'default' for '['some_key']': 'default' value 'abcdef' does not match pattern ^[0-9]+$",
            True,
        ),
        (
            ["some_key"],
            {"default": None},
            "Invalid metadata default string value.",
            "Invalid 'default' for '['some_key']': Value is not nullable and default is 'None'",
            True,
        ),
        (
            ["some_key"],
            {"default": "abcdef", "pattern": 6789},
            "Invalid metadata string properties pattern.",
            "Invalid 'pattern' for '['some_key']': Expected a string but got <class 'int'>",
            True,
        ),
        (["some_key"], {"default": "12345", "pattern": r"^[0-9]+$"}, "", "", False),
        (["some_key"], {"default": "", "pattern": r"^[0-9]+$"}, "", "", False),
        (
            ["some_key"],
            {"default": "abcdef", "pattern": r"["},
            "Invalid metadata string properties pattern.",
            "Invalid 'pattern' for '['some_key']': 'pattern' value '[' is not a valid regex pattern.",
            True,
        ),
    ],
)
def test_metadata_string_validator(
    mocker: MockerFixture,
    key_path: List[str],
    value: Dict[str, Any],
    error_title: str,
    error_msg: str,
    should_raise: bool,
) -> None:
    """Tests _metadata_string_validator() method in InputManager"""
    mock_validate_properties_keys = mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys", return_value=(True, "")
    )
    dv = DataValidator()
    info_map = {"class": "DataValidator", "function": "_metadata_string_validator"}
    if should_raise:
        valid, msg = dv._metadata_string_validator(key_path, value)
        assert not valid
        assert dv.event_logs == [{"error": error_title, "message": error_msg, "info_map": info_map}]
        mock_validate_properties_keys.assert_called_once()
    else:
        dv._metadata_string_validator(key_path, value)
        mock_validate_properties_keys.assert_called_once()


@pytest.mark.parametrize(
    "key_path,value,error_title,error_msg,should_raise",
    [
        (
            ["some_key"],
            {"default": "not_a_bool"},
            "Invalid metadata default bool value.",
            "Invalid 'default' for '['some_key']': Expected a bool but got <class 'str'>",
            True,
        ),
        (
            ["some_key"],
            {"default": 1},
            "Invalid metadata default bool value.",
            "Invalid 'default' for '['some_key']': Expected a bool but got <class 'int'>",
            True,
        ),
        (["some_key"], {"default": True}, "", "", False),
        (
            ["some_key"],
            {"default": None},
            "Invalid metadata default bool value.",
            "Invalid 'default' for '['some_key']': Value is not nullable and default is 'None'",
            True,
        ),
    ],
)
def test_metadata_bool_validator(
    mocker: MockerFixture,
    key_path: List[str],
    value: Dict[str, Any],
    error_title: str,
    error_msg: str,
    should_raise: bool,
) -> None:
    """Tests _metadata_bool_validator() method in InputManager"""
    mock_validate_properties_keys = mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys", return_value=(True, "")
    )
    dv: DataValidator = DataValidator()
    info_map = {"class": "DataValidator", "function": "_metadata_bool_validator"}
    if should_raise:
        valid, msg = dv._metadata_bool_validator(key_path, value)
        assert not valid
        assert dv.event_logs == [{"error": error_title, "message": error_msg, "info_map": info_map}]
        mock_validate_properties_keys.assert_called_once()
    else:
        dv._metadata_bool_validator(key_path, value)
        mock_validate_properties_keys.assert_called_once()


@pytest.mark.parametrize(
    "key_path,value,error_title,error_msg,should_raise",
    [
        (
            ["some_key"],
            {"minimum_length": 5, "maximum_length": 3},
            "Invalid metadata array length range.",
            "Invalid length 'range' for key '['some_key']': 'minimum_length'"
            " value 5 is greater than 'maximum_length' value 3",
            True,
        ),
        (
            ["some_key"],
            {"minimum_length": "five"},
            "Invalid metadata default array minimum length.",
            "Invalid 'minimum_length' for '['some_key']':" " Expected a number but got <class 'str'>",
            True,
        ),
        (
            ["some_key"],
            {"maximum_length": "three"},
            "Invalid metadata default array maximum length.",
            "Invalid 'maximum_length' for '['some_key']':" " Expected a number but got <class 'str'>",
            True,
        ),
        (["some_key"], {"minimum_length": 1, "maximum_length": 5}, "", "", False),
    ],
)
def test_metadata_array_validator(
    mocker: MockerFixture,
    key_path: List[str],
    value: Dict[str, Any],
    error_title: str,
    error_msg: str,
    should_raise: bool,
) -> None:
    """Tests _metadata_array_validator() method in InputManager"""
    mock_validate_properties_keys = mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys", return_value=(True, "")
    )
    dv = DataValidator()
    info_map = {"class": "DataValidator", "function": "_metadata_array_validator"}
    if should_raise:
        valid, msg = dv._metadata_array_validator(key_path, value)
        assert not valid
        assert dv.event_logs == [{"error": error_title, "message": error_msg, "info_map": info_map}]
        mock_validate_properties_keys.assert_called_once()
    else:
        dv._metadata_array_validator(key_path, value)
        mock_validate_properties_keys.assert_called_once()


def test_metadata_object_validator(
    mocker: MockerFixture,
) -> None:
    """Tests _metadata_object_validator() method in InputManager"""
    mock_validate_properties_keys = mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys", return_value=(True, "")
    )
    key_path = ["path", "cow"]
    value = {"type": "object", "description": "cow", "cow": {"data_about_cow": 17}}
    dv = DataValidator()
    valid, msg = dv._metadata_object_validator(key_path, value)
    assert valid
    mock_validate_properties_keys.assert_called_once()


@pytest.mark.parametrize(
    "required_keys, valid_keys, properties, path, should_raise, expected_message",
    [
        ({"id", "type"}, {"id", "name", "type"}, {"type": "num", "id": 123, "name": "example"}, ["root"], False, ""),
        (
            {"type"},
            {"type"},
            {"type": "num", "id": 123},
            ["root"],
            True,
            "Invalid keys ['id'] in num for ['root']. Valid keys are ['type'].",
        ),
        (
            {"id"},
            set(),
            {"type": "num", "name": "example"},
            ["root"],
            True,
            "Missing required keys ['id'] for ['root']. Required keys are ['id'].",
        ),
        (
            {"id", "type"},
            {"id", "type"},
            {"type": "num", "id": 123, "extra": "data"},
            ["root", "child"],
            True,
            "Invalid keys ['extra'] in num for ['root', 'child']. Valid keys are ['id', 'type'].",
        ),
        (
            {"id", "type"},
            {"id", "type"},
            {"name": "example"},
            ["root"],
            True,
            "Missing required keys ['id', 'type'] for ['root']. Required keys are ['id', 'type'].",
        ),
        (
            {"type"},
            {"type"},
            {"type": "object"},
            ["root"],
            True,
            "No unique keys for ['root']. At least one unique key is expected.",
        ),
    ],
)
def test_validate_metadata_properties_keys(
    mocker: MockerFixture,
    required_keys: set[str],
    valid_keys: set[str],
    properties: dict[str, Any],
    path: list[str],
    should_raise: bool,
    expected_message: str,
) -> None:
    """Test the validation of validate_metadata_properties_keys"""
    dv = DataValidator()

    if should_raise:
        valid, msg = dv._validate_metadata_properties_keys(required_keys, valid_keys, properties, path)
        assert not valid
        assert dv.event_logs == [
            {
                "error": "Metadata Validation",
                "message": expected_message,
                "info_map": {
                    "class": "DataValidator",
                    "function": "_validate_metadata_properties_keys",
                },
            }
        ]
    else:
        valid, msg = dv._validate_metadata_properties_keys(required_keys, valid_keys, properties, path)
        assert valid
        assert dv.event_logs == []


def test_extract_input_data_by_key_list_no_error(mocker: MockerFixture) -> None:
    """Unit tests for making sure data were extracted when no error"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = {"a": 1, "b": 2}
    dummy_var_path: list[str | int] = ["dummy_var_path"]
    dummy_var_properties: dict[str, Any] = {"pattern": r"cow", "minimum_length": 1, "maximum_length": 5}
    dummy_value = 1
    patch_extract = mocker.patch.object(DataValidator, "extract_value_by_key_list", return_value=dummy_value)
    patch_log_missing_data = mocker.patch.object(DataValidator, "_log_missing_data")
    dv = DataValidator()

    result = dv._extract_data_by_key_list(
        data=dummy_input_data,
        variable_path=dummy_var_path,
        variable_properties=dummy_var_properties,
        called_during_initialization=True,
        input_path=input_path,
    )

    assert result == dummy_value
    patch_log_missing_data.assert_not_called()

    result = dv._extract_data_by_key_list(
        data=dummy_input_data,
        variable_path=dummy_var_path,
        variable_properties=dummy_var_properties,
        called_during_initialization=False,
        input_path=input_path,
    )

    assert result == dummy_value
    patch_extract.assert_has_calls(
        [call(dummy_input_data, dummy_var_path, input_path), call(dummy_input_data, dummy_var_path, input_path)]
    )
    patch_log_missing_data.assert_not_called()


@pytest.mark.parametrize(
    "var_path, var_name, called_during_initialization",
    [
        (["a", "b", "c"], "c", True),
        (["a", "b", 1], "b", True),
        (["a", 2, 0], "a", True),
        (["a", 0, "c"], "c", True),
        (["a", 0, "c", 2], "c", True),
        (["a", "b", "c"], "c", False),
        (["a", "b", 1], "b", False),
        (["a", 2, 0], "a", False),
        (["a", 0, "c"], "c", False),
        (["a", 0, "c", 2], "c", False),
    ],
)
def test_extract_input_data_by_key_list_key_error(
    var_path: List[str | int], var_name: str, called_during_initialization: bool, mocker: MockerFixture
) -> None:
    """Unit tests for making sure data were extracted when error occurs"""
    input_path: Path = Path("path/to/input")
    dummy_input_data: dict[str | int, Any] | list[Any] = {"a": 1, "b": 2}
    dummy_var_properties: dict[str, Any] = {"pattern": r"cow", "minimum_length": 1, "maximum_length": 5}
    patch_extract = mocker.patch.object(DataValidator, "extract_value_by_key_list", side_effect=KeyError)
    patch_log_missing_data = mocker.patch.object(DataValidator, "_log_missing_data")
    dv = DataValidator()

    result = dv._extract_data_by_key_list(
        data=dummy_input_data,
        variable_path=var_path,
        variable_properties=dummy_var_properties,
        called_during_initialization=called_during_initialization,
        input_path=input_path,
    )

    assert result is None
    patch_extract.assert_called_once_with(dummy_input_data, var_path, input_path)
    patch_log_missing_data.assert_called_once_with(
        variable_properties=dummy_var_properties,
        var_name=var_name,
        called_during_initialization=called_during_initialization,
        input_path=input_path,
    )


@pytest.fixture
def cv(mocker: MockerFixture) -> CrossValidator:
    """Fixture to create a CrossValidator with mocked methods."""
    cv = CrossValidator.__new__(CrossValidator)
    cv._event_logs = []
    mocker.patch.object(cv, "_target_and_save")
    mocker.patch.object(cv, "_evaluate_condition_clause_array")
    mocker.patch.object(cv, "_evaluate_condition")
    return cv


def test_early_exit_when_apply_when_fails_and_eager_true(mocker: MockerFixture, cv: CrossValidator) -> None:
    """Test that cross_validate_data exits early when apply_when fails and eager_termination is True."""
    cross_validation_block = {"apply_when": [{"foo": "bar"}], "rules": [{"r": 1}, {"r": 2}]}
    mock_target_and_save = mocker.patch.object(cv, "_target_and_save")
    mock_evaluate_condition = mocker.patch.object(cv, "_evaluate_condition")
    mock_evaluate_condition_clause_array = mocker.patch.object(
        cv, "_evaluate_condition_clause_array", return_value=False
    )

    result = cv.cross_validate_data({"x": 1}, cross_validation_block, eager_termination=True)

    assert result is True
    mock_target_and_save.assert_called_once_with({"x": 1})
    mock_evaluate_condition_clause_array.assert_called_once_with([{"foo": "bar"}], True)
    mock_evaluate_condition.assert_not_called()


def test_evaluates_all_rules_when_eager_false_and_fails_on_any_failure(
    mocker: MockerFixture, cv: CrossValidator
) -> None:
    """Test that cross_validate_data evaluates all rules when eager_termination is False and fails if any rule fails."""
    mock_evaluate_condition_clause_array = mocker.patch.object(
        cv, "_evaluate_condition_clause_array", return_value=True
    )
    mock_evaluate_condition = mocker.patch.object(cv, "_evaluate_condition", side_effect=[True, False, True])
    rules = [{"r": 1}, {"r": 2}, {"r": 3}]
    cross_validation_block = {"apply_when": [], "rules": rules}

    result = cv.cross_validate_data({"y": 2}, cross_validation_block, eager_termination=False)

    assert result is False
    assert mock_evaluate_condition.call_count == 3
    mock_evaluate_condition.assert_has_calls(
        [mocker.call(rules[0], False), mocker.call(rules[1], False), mocker.call(rules[2], False)]
    )
    mock_evaluate_condition_clause_array.assert_called_once_with([], False)
    assert [log["error"] for log in cv._event_logs] == ["Rule not satisfied"]


def test_breaks_on_first_failed_rule_when_eager_true(mocker: MockerFixture, cv: CrossValidator) -> None:
    """Test that cross_validate_data breaks on first failed rule when eager_termination is True."""
    mock_evaluate_condition_clause_array = mocker.patch.object(
        cv, "_evaluate_condition_clause_array", return_value=True
    )
    mock_evaluate_condition = mocker.patch.object(cv, "_evaluate_condition", side_effect=[True, False, True])
    rules = [{"r": 1}, {"r": 2}, {"r": 3}]
    cross_validation_block = {"rules": rules}

    result = cv.cross_validate_data({"z": 3}, cross_validation_block, eager_termination=True)

    assert result is False

    assert mock_evaluate_condition.call_count == 2
    mock_evaluate_condition.assert_has_calls([mocker.call(rules[0], True), mocker.call(rules[1], True)])
    mock_evaluate_condition_clause_array.assert_called_once_with([], True)
    assert [log["error"] for log in cv._event_logs] == ["Rule not satisfied"]


def test_cross_validate_data_logs_unsatisfied_rule_with_comparison_description() -> None:
    """An unsatisfied rule is logged with a description naming the compared aliases and their data addresses."""
    cv = CrossValidator()
    block = {
        "aliases": {"variables": {"gest": "animal.avg_gestation_len"}, "constants": {"min": 300}},
        "rules": [
            {
                "left_hand": {"aggregation": {"operation": "no_op", "operands": ["gest"]}},
                "right_hand": {"aggregation": {"operation": "no_op", "operands": ["min"]}},
                "relationship": "greater",
            }
        ],
    }

    result = cv.cross_validate_data({"gest": 280, "min": 300}, block, eager_termination=False)

    assert result is False
    assert cv._event_logs == [
        {
            "error": "Rule not satisfied",
            "message": "Rule not satisfied: 'gest' (animal.avg_gestation_len) greater 'min'.",
            "info_map": {"class": "CrossValidator", "function": "cross_validate_data"},
        }
    ]


@pytest.mark.parametrize(
    "alias_name,value,expected_pool",
    [("test1", 16.4, {"test1": 16.4}), ("test2", 924.6, {"test1": 13, "test2": 924.6})],
)
def test_save_to_alias_pool(alias_name: str, value: Any, expected_pool: dict[str, Any]) -> None:
    """Test the function _save_to_alias_pool()"""
    validator = CrossValidator()
    validator._alias_pool = {"test1": 13}
    validator._save_to_alias_pool(alias_name, value)
    assert validator._alias_pool == expected_pool


@pytest.mark.parametrize(
    "pool,alias,expected",
    [
        ({"a": 1}, "a", 1),
        ({"x": "Y", "z": 3.14}, "x", "Y"),
    ],
)
def test_get_alias_value_returns(pool: dict[str, Any], alias: str, expected: Any) -> None:
    """Test the function _get_alias_value()"""
    v = CrossValidator()
    v._alias_pool = dict(pool)
    assert v._get_alias_value(alias, True, "sum") == expected


@pytest.mark.parametrize("eager_termination", [True, False])
def test_get_alias_value_raises_key_error_when_missing(eager_termination: bool) -> None:
    """Test the function _get_alias_value() when getting unavailable keys names."""
    v = CrossValidator()
    v._alias_pool = {"exists": 10}

    if eager_termination:
        with pytest.raises(ValueError, match=r"Unknown alias name: missing"):
            v._get_alias_value("missing", eager_termination=True, relationship="equal")
        assert len(v._event_logs) == 1
    else:
        result = v._get_alias_value("missing", eager_termination=False, relationship="equal")
        assert result is None
        assert len(v._event_logs) == 1


@pytest.mark.parametrize("relationship", ["is_null", "is_not_null"])
@pytest.mark.parametrize("eager_termination", [True, False])
def test_get_alias_value_allows_null_values_for_null_relationships(relationship: str, eager_termination: bool) -> None:
    """A null alias value is a valid evaluand for null-check relationships, not a missing alias."""
    v = CrossValidator()
    v._alias_pool = {"nullable_input": None}

    result = v._get_alias_value("nullable_input", eager_termination, relationship)

    assert result is None
    assert v._event_logs == []


@pytest.mark.parametrize("eager_termination", [True, False])
def test_cross_validate_data_is_not_null_rule_fails_cleanly_on_null_value(eager_termination: bool) -> None:
    """An is_not_null rule evaluating an actual null fails validation instead of raising 'Unknown alias name'."""
    cv = CrossValidator()
    block = {
        "rules": [
            {
                "left_hand": {"aggregation": {"operation": "no_op", "operands": ["tractor_size"]}},
                "right_hand": {"aggregation": {"operation": "no_op", "operands": ["true_constant"]}},
                "relationship": "is_not_null",
            }
        ]
    }

    result = cv.cross_validate_data({"tractor_size": None, "true_constant": True}, block, eager_termination)

    assert result is False


def test_target_and_save(mocker: MockerFixture) -> None:
    """Test the function target_and_save()"""
    v = CrossValidator()
    mock_save = mocker.patch.object(v, "_save_to_alias_pool")
    v._target_and_save({"a": 1, "b": 1, "c": "value"})

    assert mock_save.call_count == 3


@pytest.mark.parametrize(
    "block",
    [
        ({"variables": {}, "constants": {}}),
        ({"variables": {"x": "A1"}, "constants": {}}),
        ({"variables": {}, "constants": {"k": "K1"}}),
        ({}),
    ],
)
def test_check_target_and_save_block_no_errors(block: dict[str, dict[str, Any]]) -> None:
    """Should not append errors when only allowed keys are present."""
    cv = CrossValidator()
    cv.check_target_and_save_block(block, True)
    assert len(cv._event_logs) == 0


def test_check_target_and_save_block_message_contains_all_invalid_keys() -> None:
    """Sanity check: when multiple invalid keys exist, logs each (not a single aggregated one)."""
    cv = CrossValidator()
    block: dict[str, Any] = {"variables": {}, "constants": {}, "a": {}, "b": {}, "c": {}}

    cv.check_target_and_save_block(block, False)

    assert len(cv._event_logs) == 3
    assert all(any(f"Unsupported keys {k} provided." in e["message"] for e in cv._event_logs) for k in ("a", "b", "c"))


def test_check_target_and_save_block_message_contains_all_invalid_keys_eager_termination() -> None:
    """Sanity check: when multiple invalid keys exist with eager termination."""
    cv = CrossValidator()
    block: dict[str, Any] = {"variables": {}, "constants": {}, "a": {}, "b": {}, "c": {}}

    with pytest.raises(ValueError):
        cv.check_target_and_save_block(block, True)

    assert len(cv._event_logs) == 1


@pytest.mark.parametrize(
    "expression_block, eager_termination",
    [
        (
            {"aggregation": {"operation": "add", "operands": ["alias_0", "alias_1"]}, "save_as": "alias_2"},
            True,
        ),
        (
            {
                "aggregation": {"operation": "subtract", "operands": ["alias_0", "alias_1"]},
                "save_as": "alias_2",
            },
            True,
        ),
        (
            {
                "aggregation": {"operation": "multiply", "operands": ["alias_0", "alias_1"]},
                "save_as": "alias_2",
            },
            True,
        ),
        (
            {"aggregation": {"operation": "add", "operands": ["alias_0", "alias_1"]}, "save_as": "alias_2"},
            False,
        ),
        (
            {
                "aggregation": {"operation": "subtract", "operands": ["alias_0", "alias_1"]},
                "save_as": "alias_2",
            },
            False,
        ),
        (
            {
                "aggregation": {"operation": "multiply", "operands": ["alias_0", "alias_1"]},
                "save_as": "alias_2",
            },
            False,
        ),
    ],
)
def test_validate_expression_block_unknown_function(expression_block: dict[str, Any], eager_termination: bool) -> None:
    """Unknown aggregation function detected by _validate_expression_block."""
    cross_validator = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError):
            cross_validator._validate_expression_block(expression_block, eager_termination)
    else:
        valid = cross_validator._validate_expression_block(expression_block, eager_termination)
        assert valid is False
    assert len(cross_validator._event_logs) == 1


@pytest.mark.parametrize(
    "expression_block, eager_termination",
    [
        ({"aggregation": {"operation": "add"}, "save_as": "alias_2"}, True),
        ({"aggregation": {"operation": "subtract"}, "save_as": "alias_2"}, True),
        ({"aggregation": {"operation": "multiply", "operands": []}, "save_as": "alias_2"}, True),
        ({"aggregation": {"operation": "add"}, "save_as": "alias_2"}, False),
        ({"aggregation": {"operation": "subtract"}, "save_as": "alias_2"}, False),
        ({"aggregation": {"operation": "multiply"}, "save_as": "alias_2"}, False),
    ],
)
def test_validate_expression_block_missing_operands(expression_block: dict[str, Any], eager_termination: bool) -> None:
    """Missing or empty operands detected by _validate_expression_block."""
    cross_validator = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError):
            cross_validator._validate_expression_block(expression_block, eager_termination)
    else:
        valid = cross_validator._validate_expression_block(expression_block, eager_termination)
        assert valid is False
    assert len(cross_validator._event_logs) == 1


@pytest.mark.parametrize(
    "expression_block, selected_variables, eager_termination",
    [
        ({"operation": "sum", "operands": ["alias_0", "alias_1"], "mode": "aggregate"}, [[], []], True),
        ({"operation": "difference", "operands": ["alias_0", "alias_1"], "mode": "aggregate"}, [{}, {}], True),
        (
            {"operation": "average", "operands": ["alias_0", "alias_1"], "mode": "aggregate"},
            [[1, 2, 3], {"a": 1, "b": 2}],
            True,
        ),
        (
            {"operation": "product", "operands": ["alias_0", "alias_1"], "mode": "aggregate"},
            [[4, 5, 6], ["a", "b", "c"]],
            False,
        ),
        (
            {"operation": "division", "operands": ["alias_0", "alias_1"], "mode": "aggregate"},
            [{"a": [], "b": []}, [{}, {}]],
            False,
        ),
        ({"operation": "no_op", "operands": ["alias_0", "alias_1"], "mode": "aggregate"}, [[{}], []], False),
    ],
)
def test_validate_expression_block_with_complex_variable_values_multiple_complex_variable(
    expression_block: dict[str, Any], selected_variables: list[Any], eager_termination: bool
) -> None:
    """
    Unit tests for _validate_expression_block_with_complex_variable_values() in CrossValidator when
    multiple complex variables are selected
    """
    cross_validator = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError):
            cross_validator._validate_expression_block_with_complex_variable_values(
                expression_block, selected_variables, eager_termination
            )
    else:
        result = cross_validator._validate_expression_block_with_complex_variable_values(
            expression_block, selected_variables, eager_termination
        )
        assert result is False


@pytest.mark.parametrize(
    "expression_block, selected_variables, eager_termination",
    [
        ({"operation": "sum", "operands": ["alias_0"]}, [[]], True),
        ({"operation": "difference", "operands": ["alias_0"]}, [{}], True),
        ({"operation": "average", "operands": ["alias_0"]}, [[1, 2, 3]], True),
        ({"operation": "product", "operands": ["alias_0"]}, [{"a": 1, "b": 2, "c": 3}], False),
        ({"operation": "division", "operands": ["alias_0"]}, [{"a": [], "b": []}], False),
        ({"operation": "no_op", "operands": ["alias_0"]}, [[{}]], False),
    ],
)
def test_validate_expression_block_with_complex_variable_values_no_mode(
    expression_block: dict[str, Any], selected_variables: list[Any], eager_termination: bool, mocker: MockerFixture
) -> None:
    """
    Unit tests for _validate_expression_block_with_complex_variable_values() in CrossValidator
    when a complex variable is selected and the `mode` key is missing.
    """
    cross_validator = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError):
            cross_validator._validate_expression_block_with_complex_variable_values(
                expression_block, selected_variables, eager_termination
            )
    else:
        result = cross_validator._validate_expression_block_with_complex_variable_values(
            expression_block, selected_variables, eager_termination
        )
        assert result is False


@pytest.mark.parametrize(
    "aggregation_block, eager_termination",
    [
        ({"operation": "sum", "operands": ["alias_0"], "mode": "unknown"}, True),
        ({"operation": "sum", "operands": ["alias_0"], "mode": "unknown"}, False),
    ],
)
def test_validate_aggregation_block_structure_unknown_mode(
    aggregation_block: dict[str, Any], eager_termination: bool
) -> None:
    """Unknown mode value detected by _validate_aggregation_block_structure."""
    cross_validator = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError):
            cross_validator._validate_aggregation_block_structure(aggregation_block, eager_termination)
    else:
        valid = cross_validator._validate_aggregation_block_structure(aggregation_block, eager_termination)
        assert valid is False
    assert len(cross_validator._event_logs) == 1


@pytest.mark.parametrize(
    "expression_block, selected_variables, expected_result",
    [
        (
            {"aggregation": {"operation": "no_op", "operands": ["alias_0"], "mode": "element_wise"}},
            [[1, 2, 3]],
            [1, 2, 3],
        ),
        ({"aggregation": {"operation": "no_op", "operands": ["alias_0"], "mode": "element_wise"}}, [[]], []),
        (
            {
                "aggregation": {"operation": "no_op", "operands": ["alias_0"], "mode": "element_wise"},
                "save_as": "abc",
            },
            [{"a": 1, "b": 2, "c": 3}],
            [1, 2, 3],
        ),
        ({"aggregation": {"operation": "no_op", "operands": ["alias_0"], "mode": "element_wise"}}, [{}], []),
        (
            {
                "aggregation": {"operation": "no_op", "operands": ["alias_0"], "mode": "element_wise"},
                "save_as": "def",
            },
            [{"a": [], "b": []}],
            [[], []],
        ),
        (
            {"aggregation": {"operation": "no_op", "operands": ["alias_0"], "mode": "element_wise"}},
            [[{}, {}, {}]],
            [{}, {}, {}],
        ),
    ],
)
def test_evaluate_expression_element_wise_mode(
    expression_block: dict[str, Any], selected_variables: list[Any], expected_result: Any, mocker: MockerFixture
) -> None:
    """
    Unit tests for _evaluate_expression() in CrossValidator when a complex variable is selected
    and `mode` is set to `element_wise`
    """
    cross_validator = CrossValidator()
    mock_get_alias_value = mocker.patch.object(cross_validator, "_get_alias_value", side_effect=selected_variables)
    mock_save_to_alias_pool = mocker.patch.object(cross_validator, "_save_to_alias_pool")

    result, status = cross_validator._evaluate_expression(expression_block, False, relationship="equal")
    assert result == expected_result
    assert status is True
    mock_get_alias_value.assert_called_once()
    if "save_as" in expression_block:
        mock_save_to_alias_pool.assert_called_once_with(alias_name=expression_block["save_as"], value=result)
    else:
        mock_save_to_alias_pool.assert_not_called()


@pytest.mark.parametrize(
    "expression_block, selected_variables, expected_result",
    [
        (
            {"aggregation": {"operation": "sum", "operands": ["alias_0"], "mode": "aggregate"}},
            [[1, 2, 3]],
            [6],
        ),
        (
            {"aggregation": {"operation": "difference", "operands": ["alias_0"], "mode": "aggregate"}},
            [[]],
            [None],
        ),
        (
            {
                "aggregation": {"operation": "product", "operands": ["alias_0"], "mode": "aggregate"},
                "save_as": "abc",
            },
            [{"a": 1, "b": 2, "c": 3}],
            [6],
        ),
        (
            {"aggregation": {"operation": "division", "operands": ["alias_0"], "mode": "aggregate"}},
            [{}],
            [None],
        ),
        (
            {"aggregation": {"operation": "no_op", "operands": ["a", "b", "c"]}, "save_as": "def"},
            [2, 5, 8],
            [2, 5, 8],
        ),
        (
            {"aggregation": {"operation": "average", "operands": ["a", "b", "c", "d", "e", "f", "g", "h"]}},
            [8, 7, 6, 5, 4, 3, 2, 1],
            [4.5],
        ),
    ],
)
def test_evaluate_expression_aggregate_mode(
    expression_block: dict[str, Any], selected_variables: list[Any], expected_result: Any, mocker: MockerFixture
) -> None:
    cross_validator = CrossValidator()
    mocker.patch.object(cross_validator, "_get_alias_value", side_effect=selected_variables)
    mock_save_to_alias_pool = mocker.patch.object(cross_validator, "_save_to_alias_pool")

    result, status = cross_validator._evaluate_expression(expression_block, False, relationship="equal")
    assert result == expected_result
    assert status is True
    if "save_as" in expression_block:
        mock_save_to_alias_pool.assert_called_once_with(alias_name=expression_block["save_as"], value=result)
    else:
        mock_save_to_alias_pool.assert_not_called()


@pytest.mark.parametrize(
    "relationship",
    ["equal", "greater", "greater_or_equal_to", "not_equal", "is_of_type", "regex", "is_equal_length"],
)
@pytest.mark.parametrize("eager_termination", [True, False])
def test_validate_relationship_valid_values(relationship: str, eager_termination: bool) -> None:
    """Valid relationship strings should pass with no event logs."""
    cv = CrossValidator()

    result = cv._validate_relationship(relationship, eager_termination)

    assert result is True
    assert len(cv._event_logs) == 0


@pytest.mark.parametrize("eager_termination", [True, False])
def test_validate_relationship_non_string(eager_termination: bool) -> None:
    """Non-string relationship should log error; optionally raise in eager mode."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(
            ValueError, match=r"Cross-validation error: Conditional clause relationship " r"must be a string\."
        ):
            cv._validate_relationship(123, eager_termination=True)
        assert len(cv._event_logs) == 1
    else:
        ok = cv._validate_relationship(123, eager_termination=False)
        assert ok is False
        assert len(cv._event_logs) == 1


@pytest.mark.parametrize("eager_termination", [True, False])
def test_validate_relationship_invalid_value(eager_termination: bool) -> None:
    """Unknown relationship should log error; optionally raise in eager mode."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(
            ValueError, match=r"Cross-validation error: Invalid conditional clause relationship " r"provided\."
        ):
            cv._validate_relationship("something_else", eager_termination=True)
        assert len(cv._event_logs) == 1
    else:
        ok = cv._validate_relationship("something_else", eager_termination=False)
        assert ok is False
        assert len(cv._event_logs) == 1


@pytest.mark.parametrize(
    "a,b,expected",
    [
        (1, 1, True),
        (1, 2, False),
        ("x", "x", True),
        ("x", "y", False),
        (True, True, True),
        (True, False, False),
    ],
)
def test_evaluate_equal_condition(a: Any, b: Any, expected: bool) -> None:
    """_evaluate_equal_condition returns Python == semantics."""
    cv = CrossValidator()
    assert cv._evaluate_equal_condition(a, b) is expected


@pytest.mark.parametrize(
    "a,b,expected",
    [
        (2, 1, True),
        (1, 2, False),
        ("b", "a", True),
        ("a", "b", False),
    ],
)
def test_evaluate_greater_condition(a: Any, b: Any, expected: bool) -> None:
    """_evaluate_greater_condition returns Python > semantics."""
    cv = CrossValidator()
    assert cv._evaluate_greater_condition(a, b) is expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ([None], True),
        ([0], False),
        ([[""]], False),
        ([[]], False),
    ],
)
def test_evaluate_is_null(value: Any, expected: bool) -> None:
    """_evaluate_is_null checks identity to None."""
    cv = CrossValidator()
    assert cv._evaluate_is_null(value) is expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ([None], False),
        ([0], True),
        ([""], True),
        ([1, 2], True),
        ([1, None], False),
    ],
)
def test_evaluate_is_not_null(value: Any, expected: bool) -> None:
    """_evaluate_is_not_null returns True iff every element is non-None."""
    cv = CrossValidator()
    assert cv._evaluate_is_not_null(value) is expected


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_is_not_null_branch(mocker: MockerFixture, eager_termination: bool) -> None:
    """'is_not_null' dispatches to _evaluate_is_not_null with the left-hand value."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[(42, True), ("ignored", True)])
    mock_is_not_null = mocker.patch.object(cv, "_evaluate_is_not_null", return_value=True)

    valid = cv._evaluate_condition(
        {"relationship": "is_not_null", "left_hand": {}, "right_hand": {}}, eager_termination
    )

    assert valid
    mock_is_not_null.assert_called_once_with(42)


@pytest.mark.parametrize(
    "left_hand_value,right_hand_value,expected",
    [
        (["2P"], ["2P", "CP"], True),
        (["CP"], ["2P", "CP"], True),
        (["TAI"], ["ED", "ED-TAI"], False),
        (["ED"], ["ED", "ED-TAI", "TAI"], True),
        (["x", "y"], ["x", "y", "z"], True),
        (["x", "w"], ["x", "y", "z"], False),
        ([], ["a", "b"], True),
    ],
)
def test_evaluate_is_in(left_hand_value: Any, right_hand_value: Any, expected: bool) -> None:
    """_evaluate_is_in returns True iff every left element is in right list."""
    cv = CrossValidator()
    assert cv._evaluate_is_in(left_hand_value, right_hand_value) is expected


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_is_in_branch(mocker: MockerFixture, eager_termination: bool) -> None:
    """'is_in' dispatches to _evaluate_is_in with left and right."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[(["2P"], True), (["2P", "CP"], True)])
    mock_is_in = mocker.patch.object(cv, "_evaluate_is_in", return_value=True)

    valid = cv._evaluate_condition({"relationship": "is_in", "left_hand": {}, "right_hand": {}}, eager_termination)

    assert valid
    mock_is_in.assert_called_once_with(["2P"], ["2P", "CP"])


@pytest.mark.parametrize(
    "data_type,left_value,expected",
    [
        (["string"], ["abc"], True),
        (["string"], [123], False),
        (["integer"], [7], True),
        (["integer"], [True], False),
        (["float"], [1.2], True),
        (["float"], [7], False),
        (["boolean"], [True], True),
        (["boolean"], [0], False),
        (["number"], [7], True),
        (["number"], [1.2], True),
        (["number"], [False], False),
        (["string"], ["ok"], True),
    ],
)
@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_is_type_supported_types(
    data_type: str, left_value: Any, expected: bool, eager_termination: bool
) -> None:
    """Supported types honor bool/int nuances and case-insensitive type strings."""
    cv = CrossValidator()
    assert cv._evaluate_is_type(left_value, data_type, eager_termination) is expected
    assert all(e["error"] != "Invalid data type expectation." for e in cv._event_logs)


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_is_type_data_type_not_str(eager_termination: bool) -> None:
    """Non-string data_type logs and optionally raises."""
    cv = CrossValidator()
    if eager_termination:
        with pytest.raises(ValueError, match=r"Cross-validation error: Invalid type comparison\."):
            cv._evaluate_is_type(["x"], [123], eager_termination=True)
        assert len(cv._event_logs) == 1
    else:
        valid = cv._evaluate_is_type(["x"], [123], eager_termination=False)
        assert not valid
        assert len(cv._event_logs) == 1


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_is_type_unsupported_type_string(eager_termination: bool) -> None:
    """Unsupported type string logs and optionally raises."""
    cv = CrossValidator()
    if eager_termination:
        with pytest.raises(ValueError, match=r"Cross-validation error: Unsupported data type: weird. Supported types:"):
            cv._evaluate_is_type(["x"], ["weird"], eager_termination=True)
        assert len(cv._event_logs) == 1
    else:
        valid = cv._evaluate_is_type(["x"], ["weird"], eager_termination=False)
        assert not valid
        assert len(cv._event_logs) == 1


@pytest.mark.parametrize(
    "text,pattern,expected",
    [
        ("abc", r"a.c", True),
        ("abc", r"^a.*c$", True),
        ("abc", r"^ab$", False),
        ("", r"^$", True),
    ],
)
def test_evaluate_regex_fullmatch(text: str, pattern: str, expected: bool) -> None:
    """
    Per docstring: left_hand_value is the string, right_hand_value is the regex pattern.
    NOTE: If this test fails, check that _evaluate_regex calls re.fullmatch(pattern, text).
    """
    cv = CrossValidator()
    assert cv._evaluate_regex(text, pattern) is expected


@pytest.mark.parametrize(
    "left,right,expected",
    [
        ([1, 2, 3, 4], [3, 2, 1, 4], True),  # longer lists
        ([1, 2, 3, 4], [1, 1, 5], False),  # left longer than right
        ([1, 1, 5], [1, 2, 3, 4], False),  # right longer than left
        ([1], [2], True),
        ([1, 2], [3], False),
        ([], [], True),
    ],
)
@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_equal_data_length_with_lists(
    left: list[Any], right: list[Any], expected: bool, eager_termination: bool
) -> None:
    """List lengths are compared directly with no event log on valid inputs."""
    cv = CrossValidator()

    assert cv._evaluate_equal_data_length(left, right, eager_termination) is expected
    assert cv._event_logs == []


@pytest.mark.parametrize(
    "left,right",
    [
        ("abc", [1, 2, 3]),
        ([1, 2], {"a": 1}),
        (1, 2),
    ],
)
@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_equal_data_length_invalid_types(left: Any, right: Any, eager_termination: bool) -> None:
    """Non-list inputs should log and optionally raise."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError, match=r"Cross-validation error: Invalid type comparison\."):
            cv._evaluate_equal_data_length(left, right, eager_termination=True)
        assert len(cv._event_logs) == 1
    else:
        assert cv._evaluate_equal_data_length(left, right, eager_termination=False) is False
        assert len(cv._event_logs) == 1


def test_evaluate_greater_condition_pairwise_lists() -> None:
    """List comparisons should be elementwise rather than Python's lexicographic list comparison."""
    cv = CrossValidator()

    assert cv._evaluate_greater_condition([3, 5, 7], [1, 4, 6]) is True
    assert cv._evaluate_greater_condition([3, 5, 7], [1, 8, 6]) is False


def test_evaluate_equal_condition_pairwise_lists() -> None:
    """Equal list comparisons should require each paired element to match."""
    cv = CrossValidator()

    assert cv._evaluate_equal_condition([1, 2, 3], [1, 2, 3]) is True
    assert cv._evaluate_equal_condition([1, 2, 3], [1, 4, 3]) is False


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_equal_length_branch(mocker: MockerFixture, eager_termination: bool) -> None:
    """'is_equal_length' should dispatch to _evaluate_equal_data_length with eager flag preserved."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[([1, 2], True), ([3, 4], True)])
    mock_equal_length = mocker.patch.object(cv, "_evaluate_equal_data_length", return_value=True)

    result = cv._evaluate_condition(
        {"relationship": "is_equal_length", "left_hand": {}, "right_hand": {}}, eager_termination
    )

    assert result is True
    mock_equal_length.assert_called_once_with(
        [1, 2], [3, 4], eager_termination, comparison_description="{} is_equal_length {}"
    )


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_short_circuits_when_validation_fails(
    mocker: MockerFixture, eager_termination: bool
) -> None:
    """If _validate_condition_clause returns False, no expressions are evaluated and result is False."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=False)
    mock_eval = mocker.patch.object(cv, "_evaluate_expression")

    valid = cv._evaluate_condition({"relationship": "equal"}, eager_termination)

    assert not valid
    mock_eval.assert_not_called()


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_returns_false_when_side_not_evaluated(
    mocker: MockerFixture, eager_termination: bool
) -> None:
    """If either side doesn't evaluate, the condition returns False."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[("L", False), ("R", True)])

    valid = cv._evaluate_condition({"relationship": "equal", "left_hand": {}, "right_hand": {}}, eager_termination)

    assert not valid


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_equal_path(mocker: MockerFixture, eager_termination: bool) -> None:
    """Dispatch to _evaluate_equal_condition for 'equal'."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[("A", True), ("B", True)])
    mock_eq = mocker.patch.object(cv, "_evaluate_equal_condition", return_value=True)

    valid = cv._evaluate_condition({"relationship": "equal", "left_hand": {}, "right_hand": {}}, eager_termination)

    assert valid
    mock_eq.assert_called_once_with("A", "B", eager_termination, comparison_description="{} equal {}")


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_greater_or_equal_path(mocker: MockerFixture, eager_termination: bool) -> None:
    """Dispatch to the dedicated greater-or-equal evaluator."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[(5, True), (2, True)])
    mock_ge = mocker.patch.object(cv, "_evaluate_greater_or_equal_condition", return_value=True)

    valid = cv._evaluate_condition(
        {"relationship": "greater_or_equal_to", "left_hand": {}, "right_hand": {}}, eager_termination
    )

    assert valid
    mock_ge.assert_called_once_with(5, 2, eager_termination, comparison_description="{} greater_or_equal_to {}")


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_greater_or_equal_condition(eager_termination: bool) -> None:
    """Greater-or-equal should be true for both equal and greater scalar values."""
    cv = CrossValidator()
    assert cv._evaluate_greater_or_equal_condition(2, 2, eager_termination) is True
    assert cv._evaluate_greater_or_equal_condition(3, 2, eager_termination) is True
    assert cv._evaluate_greater_or_equal_condition(1, 2, eager_termination) is False


def test_evaluate_greater_or_equal_condition_pairwise_lists() -> None:
    """Greater-or-equal should compare lists elementwise."""
    cv = CrossValidator()
    assert cv._evaluate_greater_or_equal_condition([3, 5, 7], [3, 4, 7]) is True
    assert cv._evaluate_greater_or_equal_condition([3, 5, 7], [3, 6, 7]) is False


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_not_equal_inverts_equality(mocker: MockerFixture, eager_termination: bool) -> None:
    """'not_equal' returns logical inversion of equality."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[("foo", True), ("bar", True)])
    mock_eq = mocker.patch.object(cv, "_evaluate_equal_condition", return_value=False)

    valid = cv._evaluate_condition({"relationship": "not_equal", "left_hand": {}, "right_hand": {}}, eager_termination)

    assert valid
    mock_eq.assert_called_once_with("foo", "bar", eager_termination, comparison_description="{} not_equal {}")


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_is_of_type_passes_eager(mocker: MockerFixture, eager_termination: bool) -> None:
    """'is_of_type' should pass eager flag to _evaluate_is_type."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[("text", True), ("string", True)])
    mock_is_type = mocker.patch.object(cv, "_evaluate_is_type", return_value=True)

    valid = cv._evaluate_condition({"relationship": "is_of_type", "left_hand": {}, "right_hand": {}}, eager_termination)

    assert valid
    mock_is_type.assert_called_once_with("text", "string", eager_termination, comparison_description="{} is_of_type {}")


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_is_null_branch(mocker: MockerFixture, eager_termination: bool) -> None:
    """'is_null' should evaluate only semantics of left-hand (we still provide right to enter branch)."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[(None, True), ("ignored", True)])
    mock_is_null = mocker.patch.object(cv, "_evaluate_is_null", return_value=True)

    valid = cv._evaluate_condition({"relationship": "is_null", "left_hand": {}, "right_hand": {}}, eager_termination)

    assert valid
    mock_is_null.assert_called_once_with(None)


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_regex_branch(mocker: MockerFixture, eager_termination: bool) -> None:
    """Fallback (else) is regex."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_condition_clause", return_value=True)
    mocker.patch.object(cv, "_evaluate_expression", side_effect=[("abc", True), (r"a.c", True)])
    mock_regex = mocker.patch.object(cv, "_evaluate_regex", return_value=True)

    ok = cv._evaluate_condition({"relationship": "regex", "left_hand": {}, "right_hand": {}}, eager_termination)

    assert ok is True
    mock_regex.assert_called_once_with("abc", r"a.c")


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_condition_clause_array_all_true(mocker: MockerFixture, eager_termination: bool) -> None:
    """Array evaluation returns True when all clauses pass."""
    cv = CrossValidator()
    mock = mocker.patch.object(cv, "_evaluate_condition", side_effect=[True, True, True])

    valid = cv._evaluate_condition_clause_array([{}, {}, {}], eager_termination)

    assert valid
    assert mock.call_count == 3


def test_validate_condition_clause_ok(mocker: MockerFixture) -> None:
    """True when relationship valid, both sides present, and expression blocks pass."""
    v = CrossValidator()
    mocker.patch.object(v, "_validate_relationship", return_value=True)
    mocker.patch.object(v, "_validate_expression_block", return_value=True)
    log = mocker.patch.object(v, "_log_missing_condition_clause_field")
    clause = {"left_hand": {"aggregation": {}}, "right_hand": {"aggregation": {}}, "relationship": "equal"}
    result = v._validate_condition_clause(clause, eager_termination=False)
    assert result is True
    log.assert_not_called()


def test_validate_condition_clause_missing_both_no_eager(mocker: MockerFixture) -> None:
    """False and logs both fields when not eager."""
    v = CrossValidator()
    mocker.patch.object(v, "_validate_relationship", return_value=True)
    log = mocker.patch.object(v, "_log_missing_condition_clause_field")
    clause = {"relationship": "equal"}
    result = v._validate_condition_clause(clause, eager_termination=False)
    assert result is False
    assert log.call_args_list == [call("left hand"), call("right hand")]


def test_validate_condition_clause_missing_left_no_eager(mocker: MockerFixture) -> None:
    """False and logs left when not eager."""
    v = CrossValidator()
    mocker.patch.object(v, "_validate_relationship", return_value=True)
    log = mocker.patch.object(v, "_log_missing_condition_clause_field")
    clause = {"right_hand": 2, "relationship": "equal"}
    result = v._validate_condition_clause(clause, eager_termination=False)
    assert result is False
    assert log.call_args_list == [call("left hand")]


def test_validate_condition_clause_missing_right_no_eager(mocker: MockerFixture) -> None:
    """False and logs right when not eager."""
    v = CrossValidator()
    mocker.patch.object(v, "_validate_relationship", return_value=True)
    log = mocker.patch.object(v, "_log_missing_condition_clause_field")
    clause = {"left_hand": 1, "relationship": "equal"}
    result = v._validate_condition_clause(clause, eager_termination=False)
    assert result is False
    assert log.call_args_list == [call("right hand")]


def test_validate_condition_clause_missing_both_eager_raises(mocker: MockerFixture) -> None:
    """Raises KeyError and logs both when eager."""
    v = CrossValidator()
    mocker.patch.object(v, "_validate_relationship", return_value=True)
    log = mocker.patch.object(v, "_log_missing_condition_clause_field")
    clause = {"relationship": "equal"}
    with pytest.raises(KeyError):
        v._validate_condition_clause(clause, eager_termination=True)
    assert log.call_args_list == [call("left hand"), call("right hand")]


def test_validate_condition_clause_invalid_relationship(mocker: MockerFixture) -> None:
    """False when relationship validation fails."""
    v = CrossValidator()
    mocker.patch.object(v, "_validate_relationship", return_value=False)
    log = mocker.patch.object(v, "_log_missing_condition_clause_field")
    clause = {"left_hand": 1, "right_hand": 2, "relationship": "bogus"}
    result = v._validate_condition_clause(clause, eager_termination=False)
    assert result is False
    log.assert_not_called()


def test_log_missing_condition_clause_field_only() -> None:
    """Appends one correctly shaped entry."""
    v = CrossValidator()
    v._event_logs = []
    v._log_missing_condition_clause_field("left hand")
    assert len(v._event_logs) == 1
    e = v._event_logs[0]
    assert e["error"] == "Missing required condition clause field"
    assert e["message"] == "Missing the left hand field in condition clause."


@pytest.mark.parametrize(
    "iter_block, alias_values, expected_result",
    [
        # mode="filter": keep entries where field == compare_value
        (
            {
                "mode": "filter",
                "in": "items",
                "field": "type",
                "value_to_compare": "target_type",
                "relationship": "equal",
            },
            [
                [{"type": "A", "val": 1}, {"type": "B", "val": 2}, {"type": "A", "val": 3}],
                "A",
            ],
            [{"type": "A", "val": 1}, {"type": "A", "val": 3}],
        ),
        # mode="filter": no entries match
        (
            {
                "mode": "filter",
                "in": "items",
                "field": "type",
                "value_to_compare": "target_type",
                "relationship": "equal",
            },
            [
                [{"type": "X"}, {"type": "Y"}],
                "Z",
            ],
            [],
        ),
        # mode="enforce": all entries satisfy → [True]
        (
            {
                "mode": "enforce",
                "in": "items",
                "field": "status",
                "value_to_compare": "expected_status",
                "relationship": "equal",
            },
            [
                [{"status": "ok"}, {"status": "ok"}],
                "ok",
            ],
            [True],
        ),
        # mode="enforce": not all entries satisfy → [False]
        (
            {
                "mode": "enforce",
                "in": "items",
                "field": "status",
                "value_to_compare": "expected_status",
                "relationship": "equal",
            },
            [
                [{"status": "ok"}, {"status": "fail"}],
                "ok",
            ],
            [False],
        ),
        # mode="filter" + field_to_save: return extracted field values, not full dicts
        (
            {
                "mode": "filter",
                "in": "items",
                "field": "type",
                "value_to_compare": "target_type",
                "relationship": "equal",
                "field_to_save": "val",
            },
            [
                [{"type": "A", "val": 10}, {"type": "B", "val": 20}, {"type": "A", "val": 30}],
                "A",
            ],
            [10, 30],
        ),
        # mode="filter" + field_to_save: no matches → empty list
        (
            {
                "mode": "filter",
                "in": "items",
                "field": "type",
                "value_to_compare": "target_type",
                "relationship": "equal",
                "field_to_save": "val",
            },
            [
                [{"type": "X", "val": 1}],
                "Z",
            ],
            [],
        ),
        # mode="filter" + field_to_save: field missing in some entries → None in result
        (
            {
                "mode": "filter",
                "in": "items",
                "field": "type",
                "value_to_compare": "target_type",
                "relationship": "equal",
                "field_to_save": "val",
            },
            [
                [{"type": "A", "val": 5}, {"type": "A"}],
                "A",
            ],
            [5, None],
        ),
    ],
)
def test_evaluate_for_each_block_success(
    iter_block: dict[str, Any], alias_values: list[Any], expected_result: Any, mocker: MockerFixture
) -> None:
    """_evaluate_iterate_array_of_dicts returns correct filtered/enforced result."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_get_alias_value", side_effect=alias_values)

    result, status = cv._evaluate_for_each_block(iter_block, eager_termination=False, outer_relationship="equal")
    assert status is True
    assert result == expected_result


def test_validate_for_each_block_unknown_operator_no_eager() -> None:
    """Unknown operator returns False and logs error when not eager."""
    cv = CrossValidator()
    for_each_block = {
        "mode": "filter",
        "in": "items",
        "field": "x",
        "value_to_compare": "cmp",
        "relationship": "unknown_rel",
    }
    valid = cv._validate_for_each_block_structure(for_each_block, eager_termination=False)
    assert valid is False
    assert len(cv._event_logs) == 1


def test_validate_for_each_block_unknown_operator_eager() -> None:
    """Unknown operator raises ValueError when eager."""
    cv = CrossValidator()
    for_each_block = {
        "mode": "filter",
        "in": "items",
        "field": "x",
        "value_to_compare": "cmp",
        "relationship": "unknown_rel",
    }
    with pytest.raises(ValueError, match="Invalid relationship"):
        cv._validate_for_each_block_structure(for_each_block, eager_termination=True)


def test_evaluate_expression_with_for_each_block_and_save_as(mocker: MockerFixture) -> None:
    """save_as at the expression_block level is applied when using iterate_array_of_dicts."""
    cv = CrossValidator()
    expression_block = {
        "for_each": {
            "mode": "filter",
            "in": "items",
            "field": "type",
            "value_to_compare": "cmp",
            "relationship": "equal",
        },
        "save_as": "filtered_items",
    }
    array_data = [{"type": "A"}, {"type": "B"}]
    mocker.patch.object(cv, "_get_alias_value", side_effect=[array_data, "A"])
    mock_save = mocker.patch.object(cv, "_save_to_alias_pool")

    result, status = cv._evaluate_expression(expression_block, eager_termination=False, relationship="equal")
    assert status is True
    assert result == [{"type": "A"}]
    mock_save.assert_called_once_with(alias_name="filtered_items", value=[{"type": "A"}])


def test_validate_properties_returns_early_when_type_validator_fails(mocker: MockerFixture) -> None:
    """validate_properties propagates the invalid result from a type-specific validator."""
    dv = DataValidator()
    mocker.patch.object(dv, "_metadata_number_validator", return_value=(False, "bad number property"))
    metadata = {"properties": {"field_a": {"type": "number"}}}

    valid, msg = dv.validate_properties(metadata, metadata_depth_limit=10)

    assert valid is False
    assert msg == "bad number property"


def test_metadata_number_validator_returns_early_on_invalid_keys(mocker: MockerFixture) -> None:
    """_metadata_number_validator returns the invalid result directly when key validation fails."""
    mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys",
        return_value=(False, "bad number keys"),
    )
    dv = DataValidator()

    valid, msg = dv._metadata_number_validator(["some_key"], {"type": "number", "extra_key": 1})

    assert valid is False
    assert msg == "bad number keys"


def test_metadata_string_validator_returns_early_on_invalid_keys(mocker: MockerFixture) -> None:
    """_metadata_string_validator returns the invalid result directly when key validation fails."""
    mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys",
        return_value=(False, "bad string keys"),
    )
    dv = DataValidator()

    valid, msg = dv._metadata_string_validator(["some_key"], {"type": "string", "extra_key": 1})

    assert valid is False
    assert msg == "bad string keys"


def test_metadata_bool_validator_returns_early_on_invalid_keys(mocker: MockerFixture) -> None:
    """_metadata_bool_validator returns the invalid result directly when key validation fails."""
    mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys",
        return_value=(False, "bad bool keys"),
    )
    dv = DataValidator()

    valid, msg = dv._metadata_bool_validator(["some_key"], {"type": "bool", "extra_key": 1})

    assert valid is False
    assert msg == "bad bool keys"


def test_metadata_array_validator_returns_early_on_invalid_keys(mocker: MockerFixture) -> None:
    """_metadata_array_validator returns the invalid result directly when key validation fails."""
    mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys",
        return_value=(False, "bad array keys"),
    )
    dv = DataValidator()

    valid, msg = dv._metadata_array_validator(["some_key"], {"type": "array", "extra_key": 1})

    assert valid is False
    assert msg == "bad array keys"


def test_metadata_object_validator_returns_early_on_invalid_keys(mocker: MockerFixture) -> None:
    """_metadata_object_validator returns the invalid result directly when key validation fails."""
    mocker.patch(
        "RUFAS.data_validator.DataValidator._validate_metadata_properties_keys",
        return_value=(False, "bad object keys"),
    )
    dv = DataValidator()

    valid, msg = dv._metadata_object_validator(["some_key"], {"type": "object", "extra_key": 1})

    assert valid is False
    assert msg == "bad object keys"


def test_validate_metadata_returns_early_when_path_or_paths_missing(mocker: MockerFixture) -> None:
    """validate_metadata propagates the invalid result when neither 'path' nor 'paths' is present."""
    dv = DataValidator()
    mocker.patch.object(dv, "_validate_metadata_keys", return_value=(True, ""))
    mocker.patch.object(dv, "_validate_has_path_or_paths", return_value=(False, "missing path"))

    metadata = {"files": {"file_a": {"type": "json", "properties": {}}}}
    valid, msg = dv.validate_metadata(
        metadata,
        valid_data_types={"json"},
        address_to_data="files",
        input_root=Path("."),
    )

    assert valid is False
    assert msg == "missing path"


def test_validate_data_by_type_raises_for_unsupported_type(mocker: MockerFixture) -> None:
    """validate_data_by_type raises ValueError when the metadata type is not in the supported map."""
    dv = DataValidator()
    mocker.patch.object(dv, "convert_variable_path_to_str", return_value="root.field")
    input_path: Path = Path("path/to/input")

    with pytest.raises(ValueError, match="is not valid"):
        dv.validate_data_by_type(
            variable_path=["root", "field"],
            variable_properties={"type": "unsupported_type"},
            data={"anything": []},
            eager_termination=True,
            properties_blob_key="blob",
            elements_counter=mocker.MagicMock(autospec=ElementsCounter),
            called_during_initialization=True,
            fixable_data_types=set(),
            input_path=input_path,
        )


def test_log_missing_data_raises_when_not_during_initialization() -> None:
    """_log_missing_data raises KeyError immediately when called outside initialization."""
    dv = DataValidator()

    with pytest.raises(KeyError, match="required to update variable during runtime"):
        dv._log_missing_data(
            var_name="my_var",
            variable_properties={},
            called_during_initialization=False,
            input_path=Path("path/to/input"),
        )

    assert any("Missing required data" in str(log) for log in dv.event_logs)


def test_log_missing_data_raises_when_required_during_initialization(mocker: MockerFixture) -> None:
    """_log_missing_data raises KeyError when called during initialization for a required variable."""
    dv = DataValidator()
    mocker.patch.object(dv, "_is_data_required_upon_initialization", return_value=True)

    with pytest.raises(KeyError, match="required for this variable upon program initialization"):
        dv._log_missing_data(
            var_name="my_var",
            variable_properties={"modifiability": "required locked"},
            called_during_initialization=True,
            input_path=Path("path/to/input"),
        )

    assert any("Missing required data" in str(log) for log in dv.event_logs)


def test_log_missing_data_logs_warning_when_not_required_during_initialization(mocker: MockerFixture) -> None:
    """_log_missing_data logs a warning and does not raise when variable is optional at init."""
    dv = DataValidator()
    mocker.patch.object(dv, "_is_data_required_upon_initialization", return_value=False)

    dv._log_missing_data(
        var_name="my_var",
        variable_properties={"modifiability": "unrequired unlocked"},
        called_during_initialization=True,
        input_path=Path("path/to/input"),
    )

    assert any("not required upon initialization" in str(log) for log in dv.event_logs)


@pytest.mark.parametrize(
    "modifiability, expected",
    [
        ("required locked", True),
        ("required unlocked", True),
        ("unrequired unlocked", False),
    ],
)
def test_is_data_required_upon_initialization(modifiability: str, expected: bool) -> None:
    """_is_data_required_upon_initialization returns True only for required modifiability values."""
    dv = DataValidator()

    result = dv._is_data_required_upon_initialization(
        variable_name="my_var",
        variable_properties={"modifiability": modifiability},
    )

    assert result is expected


@pytest.mark.parametrize(
    "modifiability_str, expected",
    [
        ("required locked", Modifiability.REQUIRED_LOCKED),
        ("required unlocked", Modifiability.REQUIRED_UNLOCKED),
        ("unrequired unlocked", Modifiability.UNREQUIRED_UNLOCKED),
        ("REQUIRED LOCKED", Modifiability.REQUIRED_LOCKED),
    ],
)
def test_get_variable_modifiability_valid_values(modifiability_str: str, expected: Modifiability) -> None:
    """_get_variable_modifiability maps valid modifiability strings to the correct enum member."""
    dv = DataValidator()

    result = dv._get_variable_modifiability(
        variable_name="my_var",
        variable_properties={"modifiability": modifiability_str},
    )

    assert result == expected


def test_get_variable_modifiability_invalid_value_falls_back_to_default() -> None:
    """_get_variable_modifiability logs a warning and returns the default for unknown values."""
    dv = DataValidator()

    result = dv._get_variable_modifiability(
        variable_name="my_var",
        variable_properties={"modifiability": "totally invalid value"},
    )

    assert result == Modifiability.UNREQUIRED_UNLOCKED
    assert any("Unknown modifiability entry" in str(log) for log in dv.event_logs)


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_expression_unknown_block_eager(eager_termination: bool) -> None:
    """_evaluate_expression logs an error and raises/returns when block has no known key."""
    cv = CrossValidator()
    unknown_block = {"unknown_key": {"operands": ["a"]}}

    if eager_termination:
        with pytest.raises(ValueError, match="Supported blocks are"):
            cv._evaluate_expression(unknown_block, eager_termination=True, relationship="equal")
    else:
        result, evaluated = cv._evaluate_expression(unknown_block, eager_termination=False, relationship="equal")
        assert result is None
        assert evaluated is False

    assert len(cv._event_logs) == 1


def test_evaluate_aggregation_block_returns_none_false_when_complex_validation_fails(
    mocker: MockerFixture,
) -> None:
    """_evaluate_aggregation_block returns (None, False) when complex variable validation fails."""
    cv = CrossValidator()
    cv._alias_pool = {"alias_a": [1, 2, 3]}
    mocker.patch.object(cv, "_validate_expression_block_with_complex_variable_values", return_value=False)

    aggregation_block = {"operation": "sum", "operands": ["alias_a"], "mode": "aggregate"}
    result, evaluated = cv._evaluate_aggregation_block(aggregation_block, eager_termination=False, relationship="equal")

    assert result is None
    assert evaluated is False


@pytest.mark.parametrize(
    "alias_value, eager_termination",
    [
        (None, False),
        ("not_a_list", False),
        ([1, 2, 3], False),
        (None, True),
    ],
)
def test_resolve_for_each_source_invalid(alias_value: Any, eager_termination: bool, mocker: MockerFixture) -> None:
    """_resolve_for_each_source returns None (or raises) when source is not a list of dicts."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_get_alias_value", return_value=alias_value)

    if eager_termination:
        with pytest.raises(ValueError, match="must resolve to a list of dicts"):
            cv._resolve_for_each_source("src", eager_termination=True, outer_relationship="equal")
    else:
        result = cv._resolve_for_each_source("src", eager_termination=False, outer_relationship="equal")
        assert result is None

    assert len(cv._event_logs) == 1


def test_build_comparand_getter_returns_none_when_alias_unresolved(mocker: MockerFixture) -> None:
    """_build_comparand_getter returns None when compare_value_alias cannot be resolved."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_get_alias_value", return_value=None)

    result = cv._build_comparand_getter(
        value_to_compare_alias="missing_alias",
        field_to_compare=None,
        eager_termination=False,
        outer_relationship="equal",
    )

    assert result is None


def test_build_comparand_getter_returns_callable_for_compare_field() -> None:
    """_build_comparand_getter returns a callable extracting compare_field from each entry."""
    cv = CrossValidator()

    getter = cv._build_comparand_getter(
        value_to_compare_alias=None,
        field_to_compare="score",
        eager_termination=False,
        outer_relationship="equal",
    )

    assert getter is not None
    assert getter({"score": 42, "other": 99}) == [42]
    assert getter({"other": 99}) == [None]


@pytest.mark.parametrize("eager_termination", [False, True])
def test_build_comparand_getter_without_comparison_target(eager_termination: bool) -> None:
    """_build_comparand_getter returns None (or raises) when neither comparison target is given."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError, match="Neither 'value_to_compare' nor 'field_to_compare' has a value"):
            cv._build_comparand_getter(
                value_to_compare_alias=None,
                field_to_compare=None,
                eager_termination=True,
                outer_relationship="equal",
            )
    else:
        result = cv._build_comparand_getter(
            value_to_compare_alias=None,
            field_to_compare=None,
            eager_termination=False,
            outer_relationship="equal",
        )
        assert result is None

    assert len(cv._event_logs) == 1


def test_evaluate_for_each_block_returns_none_false_when_source_fails(mocker: MockerFixture) -> None:
    """_evaluate_for_each_block returns (None, False) when the source alias cannot be resolved."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_resolve_for_each_source", return_value=None)

    iter_block = {"in": "src", "field": "x", "value_to_compare": "cmp", "relationship": "equal", "mode": "filter"}
    result, evaluated = cv._evaluate_for_each_block(iter_block, eager_termination=False, outer_relationship="equal")

    assert result is None
    assert evaluated is False


def test_evaluate_for_each_block_returns_none_false_when_comparand_fails(mocker: MockerFixture) -> None:
    """_evaluate_for_each_block returns (None, False) when the comparand getter cannot be built."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_resolve_for_each_source", return_value=[{"x": 1}])
    mocker.patch.object(cv, "_build_comparand_getter", return_value=None)

    iter_block = {"in": "src", "field": "x", "value_to_compare": "cmp", "relationship": "equal", "mode": "filter"}
    result, evaluated = cv._evaluate_for_each_block(iter_block, eager_termination=False, outer_relationship="equal")

    assert result is None
    assert evaluated is False


@pytest.mark.parametrize(
    "expression_block, eager_termination",
    [
        ({}, False),
        ({"aggregation": {}, "for_each": {}}, False),
        ({}, True),
        ({"aggregation": {}, "for_each": {}}, True),
    ],
)
def test_validate_expression_block_invalid_structure(expression_block: dict[str, Any], eager_termination: bool) -> None:
    """_validate_expression_block logs an error and raises/returns False for invalid structure."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError, match="either an 'aggregation' or a 'for_each'"):
            cv._validate_expression_block(expression_block, eager_termination=True)
    else:
        result = cv._validate_expression_block(expression_block, eager_termination=False)
        assert result is False

    assert len(cv._event_logs) == 1


def test_validate_expression_block_dispatches_to_for_each_validator(mocker: MockerFixture) -> None:
    """_validate_expression_block delegates to _validate_for_each_block_structure for for_each blocks."""
    cv = CrossValidator()
    mock_validate = mocker.patch.object(cv, "_validate_for_each_block_structure", return_value=True)

    result = cv._validate_expression_block({"for_each": {"mode": "filter"}}, eager_termination=False)

    assert result is True
    mock_validate.assert_called_once_with({"mode": "filter"}, False)


@pytest.mark.parametrize(
    "aggregation_block, eager_termination",
    [
        ({"operands": ["a", "b"]}, False),
        ({"operands": ["a", "b"], "operation": "no_op"}, False),
        ({"operands": ["a", "b"]}, True),
        ({"operands": ["a", "b"], "operation": "no_op"}, True),
    ],
)
def test_validate_aggregation_block_structure_multi_operand_no_op(
    aggregation_block: dict[str, Any], eager_termination: bool
) -> None:
    """_validate_aggregation_block_structure accepts multi-operand blocks with no_op or missing operation."""
    cv = CrossValidator()

    result = cv._validate_aggregation_block_structure(aggregation_block, eager_termination=eager_termination)

    assert result is True
    assert len(cv._event_logs) == 0


def test_validate_aggregation_block_structure_returns_true_when_valid() -> None:
    """_validate_aggregation_block_structure returns True for a well-formed aggregation block."""
    cv = CrossValidator()

    result = cv._validate_aggregation_block_structure(
        {"operands": ["a", "b"], "operation": "sum"}, eager_termination=False
    )

    assert result is True
    assert len(cv._event_logs) == 0


@pytest.mark.parametrize(
    "for_each_block, eager_termination",
    [
        ({"mode": "invalid"}, False),
        ({"mode": None}, False),
        ({}, False),
        ({"mode": "invalid"}, True),
    ],
)
def test_validate_for_each_block_structure_invalid_mode(
    for_each_block: dict[str, Any], eager_termination: bool
) -> None:
    """_validate_for_each_block_structure rejects blocks with an invalid or missing mode."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError, match="'mode' must be"):
            cv._validate_for_each_block_structure(for_each_block, eager_termination=True)
    else:
        result = cv._validate_for_each_block_structure(for_each_block, eager_termination=False)
        assert result is False

    assert len(cv._event_logs) == 1


@pytest.mark.parametrize(
    "for_each_block, eager_termination",
    [
        ({"mode": "filter", "value_to_compare": "cmp", "relationship": "equal"}, False),
        ({"mode": "filter", "in": "src", "value_to_compare": "cmp", "relationship": "equal"}, False),
        ({"mode": "filter", "value_to_compare": "cmp", "relationship": "equal"}, True),
    ],
)
def test_validate_for_each_block_structure_missing_required_keys(
    for_each_block: dict[str, Any], eager_termination: bool
) -> None:
    """_validate_for_each_block_structure rejects blocks missing 'in' or 'field'."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError, match="Missing required key"):
            cv._validate_for_each_block_structure(for_each_block, eager_termination=True)
    else:
        result = cv._validate_for_each_block_structure(for_each_block, eager_termination=False)
        assert result is False

    assert len(cv._event_logs) == 1


@pytest.mark.parametrize(
    "for_each_block, eager_termination",
    [
        ({"mode": "filter", "in": "src", "field": "x", "relationship": "equal"}, False),
        (
            {
                "mode": "filter",
                "in": "src",
                "field": "x",
                "value_to_compare": "cmp",
                "field_to_compare": "y",
                "relationship": "equal",
            },
            False,
        ),
        ({"mode": "filter", "in": "src", "field": "x", "relationship": "equal"}, True),
    ],
)
def test_validate_for_each_block_structure_invalid_comparison_target(
    for_each_block: dict[str, Any], eager_termination: bool
) -> None:
    """_validate_for_each_block_structure rejects blocks with both or neither comparison keys."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError, match="Exactly one of"):
            cv._validate_for_each_block_structure(for_each_block, eager_termination=True)
    else:
        result = cv._validate_for_each_block_structure(for_each_block, eager_termination=False)
        assert result is False

    assert len(cv._event_logs) == 1


def test_validate_for_each_block_structure_returns_true_when_valid() -> None:
    """_validate_for_each_block_structure returns True for a well-formed for_each block."""
    cv = CrossValidator()

    result = cv._validate_for_each_block_structure(
        {
            "mode": "filter",
            "in": "src",
            "field": "x",
            "value_to_compare": "cmp",
            "relationship": "equal",
        },
        eager_termination=False,
    )

    assert result is True
    assert len(cv._event_logs) == 0


def test_validate_condition_clause_sets_valid_false_when_expression_block_invalid(
    mocker: MockerFixture,
) -> None:
    """_validate_condition_clause returns False when an expression block is structurally invalid."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_validate_relationship", return_value=True)
    mocker.patch.object(cv, "_validate_expression_block", return_value=False)

    condition_clause = {
        "relationship": "equal",
        "left_hand": {"aggregation": {"operands": ["a"]}},
        "right_hand": {"aggregation": {"operands": ["b"]}},
    }
    result = cv._validate_condition_clause(condition_clause, eager_termination=False)

    assert result is False


@pytest.mark.parametrize("eager_termination", [True, False])
def test_evaluate_pairwise_condition_unequal_list_lengths(eager_termination: bool) -> None:
    """_evaluate_pairwise_condition logs an error and raises/returns False for unequal length lists."""
    cv = CrossValidator()

    if eager_termination:
        with pytest.raises(ValueError, match="equal length"):
            cv._evaluate_pairwise_condition([1, 2, 3], [1, 2], lambda a, b: a == b, eager_termination=True)
    else:
        result = cv._evaluate_pairwise_condition([1, 2, 3], [1, 2], lambda a, b: a == b, eager_termination=False)
        assert result is False

    assert len(cv._event_logs) == 1


def test_evaluate_condition_clause_array_returns_false_on_unsatisfied_clause(
    mocker: MockerFixture,
) -> None:
    """_evaluate_condition_clause_array logs and returns False when a clause is not satisfied."""
    cv = CrossValidator()
    mocker.patch.object(cv, "_evaluate_condition", side_effect=[True, False, True])

    clauses = [{"relationship": "equal"}, {"relationship": "equal"}, {"relationship": "equal"}]
    result = cv._evaluate_condition_clause_array(clauses, eager_termination=False)

    assert result is False
    assert any("Unsatisfied condition clause" in str(log) for log in cv._event_logs)


def test_flush_event_logs_returns_and_clears_logs() -> None:
    """flush_event_logs returns accumulated logs and leaves the pool empty."""
    cv = CrossValidator()
    cv._log_cross_validation_error("err", "msg", "func")

    flushed = cv.flush_event_logs()

    assert len(flushed) == 1
    assert flushed[0]["error"] == "err"
    assert cv._event_logs == []


@pytest.mark.parametrize(
    "alias_addresses,alias,expected",
    [
        (
            {"p1": "animal.herd_information.parity_fractions.1"},
            "p1",
            "'p1' (animal.herd_information.parity_fractions.1)",
        ),
        ({}, "one", "'one'"),
        ({"p1": "a.b"}, 3, "'3'"),
    ],
)
def test_describe_alias(alias_addresses: dict[str, str], alias: Any, expected: str) -> None:
    """_describe_alias includes the data address only for variable aliases."""
    cv = CrossValidator()
    cv._alias_addresses = alias_addresses

    assert cv._describe_alias(alias) == expected


@pytest.mark.parametrize(
    "expression_block,expected",
    [
        ({"aggregation": {"operation": "no_op", "operands": ["a"]}}, "'a' (x.a)"),
        ({"aggregation": {"operands": ["a"]}}, "'a' (x.a)"),
        ({"aggregation": {"operation": "sum", "operands": ["a", "c"]}}, "sum('a' (x.a), 'c')"),
        (
            {
                "for_each": {
                    "in": "pens",
                    "field": "stalls",
                    "value_to_compare": "a",
                    "relationship": "greater",
                    "mode": "enforce",
                }
            },
            "[for each entry in 'pens' (x.pens) (enforce): field 'stalls' greater 'a' (x.a)]",
        ),
        (
            {
                "for_each": {
                    "in": "pens",
                    "field": "age",
                    "field_to_compare": "min_age",
                    "relationship": "equal",
                    "mode": "filter",
                }
            },
            "[for each entry in 'pens' (x.pens) (filter): field 'age' equal field 'min_age']",
        ),
        ({}, "{}"),
        ("not a block", "not a block"),
    ],
)
def test_describe_expression(expression_block: Any, expected: str) -> None:
    """_describe_expression names the aliases and data addresses used by an expression."""
    cv = CrossValidator()
    cv._alias_addresses = {"a": "x.a", "pens": "x.pens"}

    assert cv._describe_expression(expression_block) == expected


def test_describe_condition_clause() -> None:
    """_describe_condition_clause joins the left-hand, relationship and right-hand descriptions."""
    cv = CrossValidator()
    cv._alias_addresses = {"dry": "animal.days_in_preg_when_dry", "gest": "animal.avg_gestation_len"}
    clause = {
        "left_hand": {"aggregation": {"operation": "no_op", "operands": ["gest"]}},
        "right_hand": {"aggregation": {"operation": "no_op", "operands": ["dry"]}},
        "relationship": "greater",
    }

    assert (
        cv._describe_condition_clause(clause)
        == "'gest' (animal.avg_gestation_len) greater 'dry' (animal.days_in_preg_when_dry)"
    )


def test_cross_validate_data_does_not_log_rule_failure_for_apply_when() -> None:
    """An unsatisfied apply_when clause skips the block without logging a rule failure error."""
    cv = CrossValidator()
    block = {
        "title": "guarded",
        "aliases": {"variables": {"kind": "animal.kind"}, "constants": {"calf": "CALF"}},
        "apply_when": [
            {
                "left_hand": {"aggregation": {"operation": "no_op", "operands": ["kind"]}},
                "right_hand": {"aggregation": {"operation": "no_op", "operands": ["calf"]}},
                "relationship": "equal",
            }
        ],
        "rules": [],
    }

    result = cv.cross_validate_data({"kind": "COW", "calf": "CALF"}, block, eager_termination=True)

    assert result is True
    assert not any("error" in log for log in cv._event_logs)
    assert any("'kind' (animal.kind) equal 'calf'" in str(log["message"]) for log in cv._event_logs)


def test_evaluate_pairwise_condition_message_includes_comparison() -> None:
    """Pairwise length mismatch errors include the lengths and the comparison description."""
    cv = CrossValidator()

    cv._evaluate_pairwise_condition(
        [1, 2, 3], [1, 2], lambda a, b: a == b, False, comparison_description="'a' (x.a) equal 'b'"
    )

    message = str(cv._event_logs[0]["message"])
    assert "got lengths 3 and 2." in message
    assert message.endswith("Comparison: 'a' (x.a) equal 'b'.")


def test_evaluate_equal_data_length_message_includes_comparison() -> None:
    """Invalid length validation errors include the comparison description."""
    cv = CrossValidator()

    cv._evaluate_equal_data_length(1, [1], False, comparison_description="'a' is_equal_length 'b'")

    assert str(cv._event_logs[0]["message"]).endswith("Comparison: 'a' is_equal_length 'b'.")


@pytest.mark.parametrize("data_type", [[123], ["weird"]])
def test_evaluate_is_type_message_includes_comparison(data_type: list[Any]) -> None:
    """Type validation errors include the comparison description."""
    cv = CrossValidator()

    cv._evaluate_is_type(["x"], data_type, False, comparison_description="'a' is_of_type 'b'")

    assert str(cv._event_logs[0]["message"]).endswith("Comparison: 'a' is_of_type 'b'.")


def test_evaluate_for_each_block_passes_comparison_to_relationship(mocker: MockerFixture) -> None:
    """for_each comparisons pass a description of the iterated field to the relationship function."""
    cv = CrossValidator()
    cv._alias_pool = {"pens": [{"stalls": 3}], "min": 1}
    cv._alias_addresses = {"pens": "animal.pen_information"}
    mock_greater = mocker.patch.object(cv, "_evaluate_greater_condition", return_value=True)
    iter_block = {
        "in": "pens",
        "field": "stalls",
        "value_to_compare": "min",
        "relationship": "greater",
        "mode": "enforce",
    }

    cv._evaluate_for_each_block(iter_block, False, "equal")

    mock_greater.assert_called_once_with(
        [3],
        [1],
        False,
        comparison_description=(
            "for each entry in 'pens' (animal.pen_information) (enforce): field 'stalls' greater 'min'"
        ),
    )
