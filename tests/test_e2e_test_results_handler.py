import json
import math
from pathlib import Path
import re
from typing import Any
from unittest.mock import MagicMock

import pandas as pd
from RUFAS.output_manager import OutputManager
import pytest
from pytest_mock import MockerFixture

from RUFAS.e2e_test_results_handler import (
    ACCEPTED_RANGES_KEY,
    E2ETestResultsHandler,
    MUST_CHANGE_VARIABLES_KEY,
    ResultPathType,
    TOLERANCE_KEY,
    TOLERANCE_TYPE_KEY,
    ToleranceType,
    VARIABLE_TOLERANCES_KEY,
)


def write_json_file(path: Path, contents: Any) -> None:
    """Writes JSON, or the raw text of a string, to the given path."""
    with open(path, "w", encoding="utf-8") as file:
        if isinstance(contents, str):
            file.write(contents)
        else:
            json.dump(contents, file)


@pytest.mark.parametrize(
    "diff,successful, convert_variable_name",
    [
        ({}, True, None),
        ({"diff": "diff"}, False, None),
        ({}, True, "dummy_path.csv"),
        ({"diff": "diff"}, False, "dummy_path.csv"),
    ],
)
def test_compare_simulation_outputs_to_expected_outputs(
    mocker: MockerFixture, diff: dict[str, str], successful: bool, convert_variable_name: str
) -> None:
    """Tests _compare_simulation_outputs_to_expected_outputs in TaskManager."""
    json_dir_path: Path = Path("json_dir")
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    results_path = ResultPathType("test_domain", "expected_results", "actual_results", "tolerance")
    get_result_paths = mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=[results_path])
    mocker.patch(
        "pathlib.Path.iterdir",
        return_value=[
            Path("not/the/path"),
            Path("json_dir/actual_results.json"),
            Path("not/the/path/either"),
        ],
    )
    mocked_open = mocker.patch("builtins.open", mocker.mock_open(read_data="file contents"))
    mocked_load = mocker.patch("json.load", side_effect=[{"a": 1}, {"expected_results": {"a": 1}}])
    mocked_deepdiff = mocker.patch("RUFAS.e2e_test_results_handler.DeepDiff", return_value=diff)
    add_log = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_log")
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    add_var = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_variable")
    mock_convert_variable_name = mocker.patch(
        "RUFAS.e2e_test_results_handler.E2ETestResultsHandler._convert_expected_result_variable_names"
    )

    E2ETestResultsHandler.compare_actual_and_expected_test_results(
        json_dir_path, convert_variable_name if convert_variable_name else None, "dummy_prefix", set(), {}, {}
    )

    get_result_paths.assert_called_once()
    assert mocked_open.call_count == 2
    assert mocked_load.call_count == 2
    mocked_deepdiff.assert_called_once()
    if successful:
        assert add_log.call_count == 2
        assert add_error.call_count == 0
        assert add_var.call_count == 1
    else:
        assert add_log.call_count == 1
        assert add_error.call_count == 1
        assert add_var.call_count == 2

    if convert_variable_name:
        mock_convert_variable_name.assert_called_once()
    else:
        mock_convert_variable_name.assert_not_called()


def test_process_test_result_averaging(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests process_test_result_averaging in E2ETestResultsHandler."""
    e2e_group = "test_e2e_group"
    e2e_runs = [
        {
            "output_prefix": "run_1",
            "e2e_group": e2e_group,
            "json_output_directory": str(tmp_path),
        },
        {
            "output_prefix": "run_2",
            "e2e_group": e2e_group,
            "json_output_directory": str(tmp_path),
        },
    ]

    path_set_1 = mocker.Mock(actual_results_path="test_e2e_group_animal_results.json")
    path_set_2 = mocker.Mock(actual_results_path="test_e2e_group_field_results.json")

    result_paths_1 = [
        tmp_path / "run_1_animal_results.json",
        tmp_path / "run_2_animal_results.json",
    ]
    result_paths_2 = [
        tmp_path / "run_1_field_results.json",
        tmp_path / "run_2_field_results.json",
    ]

    averaged_results_1 = {"animal_output": {"values": [1.0, 2.0]}}
    averaged_results_2 = {"field_output": {"values": [3.0, 4.0]}}

    mocker.patch.object(
        E2ETestResultsHandler,
        "_get_test_result_paths",
        return_value=[path_set_1, path_set_2],
    )
    extract_results_paths = mocker.patch.object(
        E2ETestResultsHandler,
        "_extract_results_paths",
        side_effect=[result_paths_1, result_paths_2],
    )
    average_test_results = mocker.patch.object(
        E2ETestResultsHandler,
        "_average_test_results",
        side_effect=[averaged_results_1, averaged_results_2],
    )

    result = E2ETestResultsHandler.process_test_result_averaging(
        e2e_group,
        e2e_runs,
    )

    expected_directory = tmp_path / "averaged" / e2e_group

    assert result == expected_directory
    assert expected_directory.exists()

    assert extract_results_paths.call_args_list == [
        mocker.call(
            e2e_runs=e2e_runs,
            json_output_directory=tmp_path,
            actual_results_path=Path(path_set_1.actual_results_path),
        ),
        mocker.call(
            e2e_runs=e2e_runs,
            json_output_directory=tmp_path,
            actual_results_path=Path(path_set_2.actual_results_path),
        ),
    ]

    assert average_test_results.call_args_list == [
        mocker.call(result_paths_1),
        mocker.call(result_paths_2),
    ]

    with open(
        expected_directory / "test_e2e_group_animal_results.json_averaged.json",
        "r",
        encoding="utf-8",
    ) as averaged_file:
        assert json.load(averaged_file) == averaged_results_1

    with open(
        expected_directory / "test_e2e_group_field_results.json_averaged.json",
        "r",
        encoding="utf-8",
    ) as averaged_file:
        assert json.load(averaged_file) == averaged_results_2


def test_process_test_result_averaging_raises_error_when_no_runs_are_provided(
    mocker: MockerFixture,
) -> None:
    e2e_group = "test_e2e_group"
    add_error = mocker.patch.object(OutputManager, "add_error")

    with pytest.raises(
        ValueError,
        match=f"Cannot average E2E results for '{e2e_group}' because no runs were provided",
    ):
        E2ETestResultsHandler.process_test_result_averaging(
            e2e_group,
            [],
        )

    add_error.assert_called_once_with(
        "E2E results averaging error",
        "No E2E runs data sent to 'process_test_result_averaging()' function.",
        info_map={
            "class": E2ETestResultsHandler.__class__.__name__,
            "function": E2ETestResultsHandler.process_test_result_averaging.__name__,
        },
    )


@pytest.mark.parametrize(
    "test_results, validate_values_return, expected_result, expected_warning",
    [
        (
            [
                {"DISCLAIMER": "Test disclaimer"},
                {"DISCLAIMER": "Different disclaimer"},
            ],
            True,
            {"DISCLAIMER": "Test disclaimer"},
            None,
        ),
        (
            [
                {"test_output": {"metadata": "test"}},
                {"test_output": {"metadata": "test"}},
            ],
            True,
            {"test_output": {"metadata": "test"}},
            None,
        ),
        (
            [
                {"test_output": {"metadata": "first"}},
                {"test_output": {"metadata": "second"}},
            ],
            True,
            {},
            "Non-matching data in reference output for test_output",
        ),
        (
            [
                {"test_output": {"values": [1.0]}},
                {"test_output": {"values": [2.0]}},
            ],
            False,
            {},
            None,
        ),
    ],
)
def test_average_test_results_special_cases(
    mocker: MockerFixture,
    test_results: list[dict[str, Any]],
    validate_values_return: bool,
    expected_result: dict[str, Any],
    expected_warning: str | None,
) -> None:
    results_paths = [
        Path("run_1.json"),
        Path("run_2.json"),
    ]

    mocker.patch.object(
        E2ETestResultsHandler,
        "_load_results",
        return_value=test_results,
    )
    mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_results",
    )
    mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_values",
        return_value=validate_values_return,
    )
    average_output_values = mocker.patch.object(
        E2ETestResultsHandler,
        "_average_output_values",
    )
    add_warning = mocker.patch.object(OutputManager, "add_warning")

    actual = E2ETestResultsHandler._average_test_results(results_paths)

    assert actual == expected_result
    average_output_values.assert_not_called()

    if expected_warning is None:
        add_warning.assert_not_called()
    else:
        add_warning.assert_called_once_with(
            "E2E results averaging warning",
            expected_warning,
            info_map={
                "class": E2ETestResultsHandler.__class__.__name__,
                "function": E2ETestResultsHandler._average_test_results.__name__,
            },
        )


def test_average_test_results_averages_valid_output_values(mocker: MockerFixture) -> None:
    results_paths = [
        Path("run_1.json"),
        Path("run_2.json"),
    ]
    test_results = [
        {
            "test_output": {
                "values": [1.0, 2.0],
                "units": "kg",
            },
        },
        {
            "test_output": {
                "values": [3.0, 4.0],
                "units": "kg",
            },
        },
    ]
    averaged_values = [2.0, 3.0]

    mocker.patch.object(
        E2ETestResultsHandler,
        "_load_results",
        return_value=test_results,
    )
    mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_results",
    )
    validate_values = mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_values",
        return_value=True,
    )
    average_output_values = mocker.patch.object(
        E2ETestResultsHandler,
        "_average_output_values",
        return_value=averaged_values,
    )

    actual = E2ETestResultsHandler._average_test_results(results_paths)

    assert actual == {
        "test_output": {
            "values": averaged_values,
            "units": "kg",
        },
    }

    validate_values.assert_called_once_with(
        results_paths,
        "test_output",
        [test_results[0]["test_output"], test_results[1]["test_output"]],
        [1.0, 2.0],
    )
    average_output_values.assert_called_once_with(
        "test_output",
        [1.0, 2.0],
        [test_results[0]["test_output"], test_results[1]["test_output"]],
    )


@pytest.mark.parametrize(
    "reference_values, matching_values, expected_values, expected_warning",
    [
        (
            ["test"],
            ["test", "test"],
            ["test"],
            None,
        ),
        (
            ["test"],
            ["test", "different"],
            ["test"],
            "Non-numeric values differ for 'test_output' at index 0.",
        ),
        (
            [1.0],
            [1.0, "invalid"],
            [1.0],
            (
                "Inconsistent numeric value types for 'test_output' at index 0. "
                "Values: [1.0, 'invalid']. "
                "Types: ['float', 'str']."
            ),
        ),
        (
            [1],
            [1, 1],
            [1],
            None,
        ),
        (
            [1.0],
            [1.0, 3.0],
            [2.0],
            None,
        ),
        (
            [float("nan")],
            [float("nan"), float("nan")],
            [float("nan")],
            None,
        ),
    ],
)
def test_average_output_values(
    mocker: MockerFixture,
    reference_values: list[Any],
    matching_values: list[Any],
    expected_values: list[Any],
    expected_warning: str | None,
) -> None:
    output_name = "test_output"
    matching_outputs = [{"values": [value]} for value in matching_values]

    add_warning = mocker.patch.object(OutputManager, "add_warning")

    actual = E2ETestResultsHandler._average_output_values(
        output_name,
        reference_values,
        matching_outputs,
    )

    if all(isinstance(value, float) and math.isnan(value) for value in expected_values):
        assert len(actual) == 1
        assert math.isnan(actual[0])
    else:
        assert actual == expected_values

    if expected_warning is None:
        add_warning.assert_not_called()
    else:
        add_warning.assert_called_once_with(
            "E2E results averaging warning",
            expected_warning,
            info_map={
                "class": E2ETestResultsHandler.__class__.__name__,
                "function": E2ETestResultsHandler._average_output_values.__name__,
            },
        )


@pytest.mark.parametrize(
    "matching_output, expected_result, expected_error, expected_warning",
    [
        (
            {"values": [1.0, 2.0]},
            True,
            None,
            None,
        ),
        (
            {},
            False,
            "E2E output 'test_output' in 'run_1.json' does not contain a 'values' list.",
            None,
        ),
        (
            "invalid_output",
            False,
            "E2E output 'test_output' in 'run_1.json' does not contain a 'values' list.",
            None,
        ),
        (
            {"values": [1.0]},
            False,
            None,
            "E2E output 'test_output' has 1 values in 'run_1.json', but 2 were expected.",
        ),
    ],
)
def test_validate_values(
    mocker: MockerFixture,
    matching_output: Any,
    expected_result: bool,
    expected_error: str | None,
    expected_warning: str | None,
) -> None:
    result_paths = [Path("run_1.json")]
    output_name = "test_output"
    reference_values = [1.0, 2.0]
    matching_outputs = [matching_output]

    add_error = mocker.patch.object(OutputManager, "add_error")
    add_warning = mocker.patch.object(OutputManager, "add_warning")

    actual = E2ETestResultsHandler._validate_values(
        result_paths,
        output_name,
        matching_outputs,
        reference_values,
    )

    assert actual is expected_result

    info_map = {
        "class": E2ETestResultsHandler.__class__.__name__,
        "function": E2ETestResultsHandler._validate_values.__name__,
    }

    if expected_error is None:
        add_error.assert_not_called()
    else:
        add_error.assert_called_once_with(
            "E2E results averaging error",
            expected_error,
            info_map=info_map,
        )

    if expected_warning is None:
        add_warning.assert_not_called()
    else:
        add_warning.assert_called_once_with(
            "E2E results averaging warning",
            expected_warning,
            info_map=info_map,
        )


@pytest.mark.parametrize(
    "test_results, expected_warnings",
    [
        (
            [
                {"output_1": {}, "output_2": {}},
                {"output_1": {}, "output_2": {}},
            ],
            [],
        ),
        (
            [
                {"output_1": {}, "output_2": {}},
                {"output_1": {}},
            ],
            [
                (
                    Path("run_2.json"),
                    ["output_2"],
                    [],
                ),
            ],
        ),
        (
            [
                {"output_1": {}, "output_2": {}},
                {"output_1": {}, "output_2": {}, "output_3": {}},
            ],
            [
                (
                    Path("run_2.json"),
                    [],
                    ["output_3"],
                ),
            ],
        ),
        (
            [
                {"output_1": {}, "output_2": {}},
                {"output_1": {}, "output_3": {}},
            ],
            [
                (
                    Path("run_2.json"),
                    ["output_2"],
                    ["output_3"],
                ),
            ],
        ),
        (
            [
                {"output_1": {}, "output_2": {}},
                {"output_1": {}},
                {"output_2": {}, "output_3": {}},
            ],
            [
                (
                    Path("run_2.json"),
                    ["output_2"],
                    [],
                ),
                (
                    Path("run_3.json"),
                    ["output_1"],
                    ["output_3"],
                ),
            ],
        ),
    ],
)
def test_validate_results(
    mocker: MockerFixture,
    test_results: list[dict[str, Any]],
    expected_warnings: list[tuple[Path, list[str], list[str]]],
) -> None:
    result_paths = [Path(f"run_{index}.json") for index in range(1, len(test_results) + 1)]
    reference_keys = {"output_1", "output_2"}

    add_warning = mocker.patch.object(OutputManager, "add_warning")

    E2ETestResultsHandler._validate_results(
        result_paths,
        test_results,
        reference_keys,
    )

    expected_calls = [
        mocker.call(
            "E2E results averaging warning",
            (
                f"E2E result structure differs for '{result_path}'. "
                f"Missing keys: {missing_keys}. "
                f"Unexpected keys: {unexpected_keys}."
            ),
            info_map={
                "class": E2ETestResultsHandler.__class__.__name__,
                "function": E2ETestResultsHandler._validate_results.__name__,
            },
        )
        for result_path, missing_keys, unexpected_keys in expected_warnings
    ]

    assert add_warning.call_args_list == expected_calls


def test_load_results(tmp_path: Path) -> None:
    result_1 = {
        "output_1": {"values": [1.0, 2.0]},
        "DISCLAIMER": "First result",
    }
    result_2 = {
        "output_2": {"values": [3.0, 4.0]},
        "DISCLAIMER": "Second result",
    }

    result_path_1 = tmp_path / "run_1.json"
    result_path_2 = tmp_path / "run_2.json"

    result_path_1.write_text(json.dumps(result_1), encoding="utf-8")
    result_path_2.write_text(json.dumps(result_2), encoding="utf-8")

    actual = E2ETestResultsHandler._load_results(
        [result_path_1, result_path_2],
    )

    assert actual == [
        result_1,
        result_2,
    ]


def test_extract_results_paths(tmp_path: Path) -> None:
    e2e_runs = [
        {
            "output_prefix": "run_1",
            "e2e_group": "animals_e2e",
        },
        {
            "output_prefix": "run_2",
            "e2e_group": "animals_e2e",
        },
    ]
    actual_results_path = Path("animals_e2e_animal_results.json")

    result_path_1 = tmp_path / "run_1_animal_results.json"
    result_path_2 = tmp_path / "run_2_animal_results.json"
    unrelated_path = tmp_path / "unrelated_results.json"

    result_path_1.touch()
    result_path_2.touch()
    unrelated_path.touch()

    actual = E2ETestResultsHandler._extract_results_paths(
        e2e_runs,
        tmp_path,
        actual_results_path,
    )

    assert actual == [
        result_path_1,
        result_path_2,
    ]


@pytest.mark.parametrize(
    "matching_filenames, expected_match_count",
    [
        ([], 0),
        (
            [
                "run_1_animal_results.json",
                "run_1_animal_results.json_extra",
            ],
            2,
        ),
    ],
)
def test_extract_results_paths_raises_error_for_invalid_number_of_matches(
    mocker: MockerFixture,
    tmp_path: Path,
    matching_filenames: list[str],
    expected_match_count: int,
) -> None:
    e2e_runs = [
        {
            "output_prefix": "run_1",
            "e2e_group": "animals_e2e",
        },
    ]
    actual_results_path = Path("animals_e2e_animal_results.json")

    for filename in matching_filenames:
        (tmp_path / filename).touch()

    add_error = mocker.patch.object(OutputManager, "add_error")

    expected_message = (
        "Expected exactly one E2E result file for "
        "'run_1' matching "
        "'animal_results.json', but found "
        f"{expected_match_count}."
    )

    with pytest.raises(
        ValueError,
        match=re.escape(expected_message),
    ):
        E2ETestResultsHandler._extract_results_paths(
            e2e_runs,
            tmp_path,
            actual_results_path,
        )

    add_error.assert_called_once_with(
        "E2E results averaging error",
        expected_message,
        info_map={
            "class": E2ETestResultsHandler.__class__.__name__,
            "function": E2ETestResultsHandler._extract_results_paths.__name__,
        },
    )


@pytest.mark.parametrize(
    "test_results, expected_result, expected_warning",
    [
        (
            [
                {"DISCLAIMER": "Test disclaimer"},
                {"DISCLAIMER": "Different disclaimer"},
            ],
            {"DISCLAIMER": "Test disclaimer"},
            None,
        ),
        (
            [
                {"test_output": {"metadata": "test"}},
                {"test_output": {"metadata": "test"}},
            ],
            {"test_output": {"metadata": "test"}},
            None,
        ),
        (
            [
                {"test_output": {"metadata": "first"}},
                {"test_output": {"metadata": "second"}},
            ],
            {},
            "Non-matching data in reference output for test_output",
        ),
    ],
)
def test_average_test_results_handles_non_averaged_outputs(
    mocker: MockerFixture,
    test_results: list[dict[str, Any]],
    expected_result: dict[str, Any],
    expected_warning: str | None,
) -> None:
    results_paths = [
        Path("run_1.json"),
        Path("run_2.json"),
    ]

    mocker.patch.object(
        E2ETestResultsHandler,
        "_load_results",
        return_value=test_results,
    )
    mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_results",
    )
    validate_values = mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_values",
    )
    average_output_values = mocker.patch.object(
        E2ETestResultsHandler,
        "_average_output_values",
    )
    add_warning = mocker.patch.object(OutputManager, "add_warning")

    actual = E2ETestResultsHandler._average_test_results(results_paths)

    assert actual == expected_result
    validate_values.assert_not_called()
    average_output_values.assert_not_called()

    if expected_warning is None:
        add_warning.assert_not_called()
    else:
        add_warning.assert_called_once_with(
            "E2E results averaging warning",
            expected_warning,
            info_map={
                "class": E2ETestResultsHandler.__class__.__name__,
                "function": E2ETestResultsHandler._average_test_results.__name__,
            },
        )


def test_average_test_results_excludes_output_missing_from_run(mocker: MockerFixture) -> None:
    results_paths = [
        Path("run_1.json"),
        Path("run_2.json"),
        Path("run_3.json"),
    ]
    test_results = [
        {"test_output": {"values": [1.0]}},
        {},
        {"test_output": {"values": [3.0]}},
    ]

    mocker.patch.object(
        E2ETestResultsHandler,
        "_load_results",
        return_value=test_results,
    )
    mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_results",
    )
    add_warning = mocker.patch.object(OutputManager, "add_warning")
    validate_values = mocker.patch.object(
        E2ETestResultsHandler,
        "_validate_values",
    )
    average_output_values = mocker.patch.object(
        E2ETestResultsHandler,
        "_average_output_values",
    )

    actual = E2ETestResultsHandler._average_test_results(results_paths)

    assert actual == {}

    add_warning.assert_called_once_with(
        "E2E results averaging warning",
        (
            "E2E output 'test_output' is missing from 1 of 3 runs "
            "and will be excluded from the averaged results. "
            f"Missing from: [{results_paths[1]!r}]."
        ),
        info_map={
            "class": E2ETestResultsHandler.__class__.__name__,
            "function": E2ETestResultsHandler._average_test_results.__name__,
        },
    )

    validate_values.assert_not_called()
    average_output_values.assert_not_called()


@pytest.mark.parametrize(
    "original, convert_variable_name_table, duplicate_exists, expected",
    [
        ({}, pd.DataFrame({"Original": ["a", "b"], "New": ["c", "d"]}), False, {}),
        (
            {"a": 1, "b": 2, "e": 3, "f": 4},
            pd.DataFrame({"Original": ["a", "b"], "New": ["c", "d"]}),
            False,
            {"c": 1, "d": 2, "e": 3, "f": 4},
        ),
        (
            {"a": 1, "b": 2, "e": 3, "f": 4},
            pd.DataFrame({"Original": ["a", "b"], "News": ["c", "d"]}),
            False,
            KeyError("The conversion table CSV should have both 'Original' and 'New' columns."),
        ),
        (
            {"a": 1, "b": 2, "e": 3, "f": 4},
            pd.DataFrame({"Original": ["a", "b"], "New": ["c", "d"]}),
            True,
            ValueError("Duplicate Mapping Error: The conversion table CSV should not contain duplicate mappings."),
        ),
    ],
)
def test_convert_expected_result_variable_names(
    mocker: MockerFixture,
    original: dict[str, Any],
    convert_variable_name_table: pd.DataFrame,
    duplicate_exists: bool,
    expected: dict[str, Any] | KeyError | ValueError,
) -> None:
    """Tests _convert_expected_result_variable_names in TaskManager."""
    mock_read_csv = mocker.patch("RUFAS.e2e_test_results_handler.pd.read_csv", return_value=convert_variable_name_table)
    mock_duplicate_mappings_exist = mocker.patch(
        "RUFAS.e2e_test_results_handler.E2ETestResultsHandler._duplicate_mappings_exist",
        return_value=duplicate_exists,
    )

    if isinstance(expected, KeyError):
        with pytest.raises(KeyError):
            E2ETestResultsHandler._convert_expected_result_variable_names(original, Path(""))
    elif isinstance(expected, ValueError):
        with pytest.raises(ValueError):
            E2ETestResultsHandler._convert_expected_result_variable_names(original, Path(""))
            mock_duplicate_mappings_exist.assert_called_once_with(convert_variable_name_table)
    else:
        actual = E2ETestResultsHandler._convert_expected_result_variable_names(original, Path(""))
        assert actual == expected
        mock_duplicate_mappings_exist.assert_called_once_with(convert_variable_name_table)

    mock_read_csv.assert_called_once()


@pytest.mark.parametrize(
    "dataframe, expected_duplicate_mappings",
    [
        # No duplicates
        (pd.DataFrame({"group": ["A", "B", "C"], "value": ["X", "Y", "Z"]}), {}),
        # Single duplicate group
        (
            pd.DataFrame({"group": ["A", "A", "B", "C", "C"], "value": ["X", "Y", "Z", "W", "V"]}),
            {"A": ["X", "Y"], "C": ["W", "V"]},
        ),
        # Multiple duplicate groups
        (
            pd.DataFrame({"group": ["A", "A", "B", "B", "C", "C", "D"], "value": ["X", "Y", "Z", "W", "V", "U", "T"]}),
            {"A": ["X", "Y"], "B": ["Z", "W"], "C": ["V", "U"]},
        ),
        # Group with identical values (should not be considered a duplicate)
        (
            pd.DataFrame({"group": ["A", "A", "B", "B", "C"], "value": ["X", "X", "Y", "Z", "W"]}),
            {"A": ["X", "X"], "B": ["Y", "Z"]},
        ),
        # Empty DataFrame
        (pd.DataFrame(columns=["group", "value"]), {}),
        # Single row DataFrame
        (pd.DataFrame({"group": ["A"], "value": ["X"]}), {}),
    ],
)
def test_find_duplicate_mappings(
    dataframe: pd.DataFrame,
    expected_duplicate_mappings: dict[str, list[str]],
) -> None:
    """Tests for E2ETestResultsHandler._find_duplicate_mappings()."""
    result = E2ETestResultsHandler._find_duplicate_mappings(dataframe, "group", "value")
    assert result == expected_duplicate_mappings


@pytest.mark.parametrize(
    "duplicate_original, duplicate_new, expected_result",
    [
        ({}, {}, False),
        ({"A": ["X", "Y"]}, {"X": ["A", "B"]}, True),
        ({"A": ["X", "Y"], "B": ["Z", "W"]}, {}, True),  # Multiple original duplicates, no new column duplicates
        ({}, {"X": ["A", "B"], "Y": ["C", "D"]}, True),  # No original duplicates, multiple new column duplicates
        ({"A": ["X", "Y"]}, {"X": ["A", "B"], "Y": ["C"]}, True),  # Unequal duplicates
        ({"A": ["X"]}, {"X": ["A"]}, True),  # Identical mapping
        ({"a": ["X", "Y"], "A": ["Z"]}, {"x": ["A", "B"], "X": ["C"]}, True),  # Case sensitivity test
        ({"$Var!": ["X", "Y"], "@Var": ["Z", "W"]}, {"X": ["$Var!"], "Z": ["@Var"]}, True),  # Special character test
    ],
)
def test_duplicate_mappings_exist(
    duplicate_original: dict[str, list[str]],
    duplicate_new: dict[str, list[str]],
    expected_result: bool,
    mocker: MockerFixture,
) -> None:
    """Tests for E2ETestResultsHandler._duplicate_mappings_exist()."""
    mock_om_init = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    mock_find_duplicate_mappings = mocker.patch(
        "RUFAS.e2e_test_results_handler.E2ETestResultsHandler._find_duplicate_mappings",
        side_effect=[duplicate_original, duplicate_new],
    )
    mock_add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")

    info_map: dict[str, str] = {
        "class": E2ETestResultsHandler.__name__,
        "function": E2ETestResultsHandler._duplicate_mappings_exist.__name__,
    }
    dummy_df = pd.DataFrame({"Original": [], "New": []})

    result = E2ETestResultsHandler._duplicate_mappings_exist(dummy_df)

    assert result == expected_result
    mock_om_init.assert_called_once_with()
    assert mock_find_duplicate_mappings.call_args_list == [
        mocker.call(dummy_df, group_column_name="Original", list_column_name="New"),
        mocker.call(dummy_df, group_column_name="New", list_column_name="Original"),
    ]
    for original_name, new_names in duplicate_original.items():
        assert (
            mocker.call(
                "Duplicate mapping error",
                f"Original variable name: '{original_name}' is mapping to multiple new variable names: {new_names}",
                info_map,
            )
            in mock_add_error.call_args_list
        )

    for new_name, original_names in duplicate_new.items():
        assert (
            mocker.call(
                "Duplicate mapping error",
                f"New variable name: '{new_name}' is mapped from multiple original variable names: {original_names}",
                info_map,
            )
            in mock_add_error.call_args_list
        )

    assert mock_add_error.call_count == len(duplicate_original) + len(duplicate_new)


def test_get_test_results_paths(mocker: MockerFixture) -> None:
    """Tests that paths for gathering end-to-end test results are processed correctly."""
    get_data = mocker.patch(
        "RUFAS.e2e_test_results_handler.InputManager.get_data",
        return_value=[
            {
                "domain": "one",
                "expected_results_path": "expected_1",
                "actual_results_path": "actual_1",
                "tolerance": 0.01,
                "tolerance_type": "percent",
            },
            {
                "domain": "two",
                "expected_results_path": "expected_2",
                "actual_results_path": "actual_2",
                "tolerance": 0.01,
                "must_change_variables_path": "must_change_2",
                "accepted_ranges_path": "ranges_2",
                "tolerance_type": "absolute",
                "variable_tolerances_path": "tolerances_2",
            },
        ],
    )
    expected = [
        ResultPathType("one", "expected_1", "actual_1", 0.01, "", "", ToleranceType.PERCENT, ""),
        ResultPathType(
            "two", "expected_2", "actual_2", 0.01, "must_change_2", "ranges_2", ToleranceType.ABSOLUTE, "tolerances_2"
        ),
    ]

    actual = E2ETestResultsHandler._get_test_result_paths("dummy_prefix")

    assert actual == expected
    get_data.assert_called_once_with("end_to_end_testing_result_paths.end_to_end_test_result_paths.dummy_prefix")


def mock_diff_result() -> dict[str, dict[str, dict[str, float]]]:
    """Return a mock DeepDiff result for testing."""
    return {
        "values_changed": {
            "key1": {"old_value": 100.0, "new_value": 100.0001},
            "key2": {"old_value": 50.0, "new_value": 51.0},
            "nested_key": {
                "nested": {
                    "key3": {"old_value": 200.0, "new_value": 200.0000001},
                    "key4": {"old_value": 30.0, "new_value": 40.0},
                }
            },
        }
    }


@pytest.mark.parametrize(
    "diff_result, tolerance, expected_keys",
    [
        # Case 1: Basic functionality
        (
            {
                "values_changed": {
                    "key1": {"old_value": 100.0, "new_value": 100.0001},
                    "key2": {"old_value": 50.0, "new_value": 51.0},
                }
            },
            1e-1,
            {"key2"},
        ),
        # Case 2: Nested dictionary
        (
            {
                "values_changed": {
                    "nested_key": {
                        "nested": {
                            "key3": {"old_value": 200.0, "new_value": 200.0000001},
                            "key4": {"old_value": 30.0, "new_value": 40.0},
                        }
                    }
                }
            },
            1e-5,
            {"nested_key"},
        ),
        # Case 3: Empty nested dictionary
        (
            {
                "values_changed": {
                    "nested_key": {
                        "nested": {
                            "key1": {"old_value": 10.0, "new_value": 10.000001},
                            "key2": {"old_value": 20.0, "new_value": 20.000001},
                        }
                    }
                }
            },
            1e-3,
            set(),
        ),
        # Case 4: Boundary tolerance
        (
            {
                "values_changed": {
                    "key1": {"old_value": 10.0, "new_value": 10.000001},
                    "key2": {"old_value": 10.0, "new_value": 10.00001},
                    "key3": {"old_value": 10.0, "new_value": 10.0001},
                    "key4": {"old_value": 10.0, "new_value": 10.001},
                }
            },
            1e-3,
            {"key4"},
        ),
        # Case 5: Non-numeric and missing keys
        (
            {
                "values_changed": {
                    "key1": {"old_value": "a", "new_value": "b"},
                    "key2": {"old_value": 10.0},
                    "key3": {"new_value": 20.0},
                    "key4": {},
                }
            },
            1e-1,
            {"key1", "key2", "key3"},
        ),
    ],
)
def test_filter_insignificant_changes(
    diff_result: dict[str, dict[str, dict[str, float | str]]], tolerance: float, expected_keys: set[str]
) -> None:
    """Integration test for filter_insignificant_changes and associated helper functions."""
    filtered_result = E2ETestResultsHandler.filter_insignificant_changes(diff_result, tolerance)
    remaining_keys = set(filtered_result["values_changed"].keys()) if "values_changed" in filtered_result else set()

    # Assert
    assert remaining_keys == expected_keys


@pytest.mark.parametrize(
    ("changes", "tolerance", "expected"),
    [
        # Significant numeric change
        ({"old_value": 10.0, "new_value": 10.2}, 0.01, True),
        # Insignificant numeric change
        ({"old_value": 10.0, "new_value": 10.001}, 0.01, False),
        # Non-numeric values are treated as significant
        ({"old_value": "a", "new_value": "b"}, 0.01, True),
        # Nested dict with only insignificant changes
        (
            {
                "old_value": {
                    "a": 100.0,
                    "b": 200.0,
                },
                "new_value": {
                    "a": 100.0001,
                    "b": 200.0001,
                },
            },
            0.01,
            False,
        ),
        # Nested dict with one significant change
        (
            {
                "old_value": {
                    "a": 100.0,
                    "b": 200.0,
                },
                "new_value": {
                    "a": 100.0001,
                    "b": 250.0,
                },
            },
            0.01,
            True,
        ),
        # Missing key in new_value
        (
            {
                "old_value": {
                    "a": 100.0,
                    "b": 200.0,
                },
                "new_value": {
                    "a": 100.0,
                },
            },
            0.01,
            True,
        ),
        # Missing key in old_value
        (
            {
                "old_value": {
                    "a": 100.0,
                },
                "new_value": {
                    "a": 100.0,
                    "b": 200.0,
                },
            },
            0.01,
            True,
        ),
        # Deep recursive nested dict with insignificant changes
        (
            {
                "old_value": {
                    "outer": {
                        "inner": 50.0,
                    }
                },
                "new_value": {
                    "outer": {
                        "inner": 50.00001,
                    }
                },
            },
            0.01,
            False,
        ),
        # Deep recursive nested dict with significant changes
        (
            {
                "old_value": {
                    "outer": {
                        "inner": 50.0,
                    }
                },
                "new_value": {
                    "outer": {
                        "inner": 60.0,
                    }
                },
            },
            0.01,
            True,
        ),
        # Nested dict with non-numeric change
        (
            {
                "old_value": {
                    "status": "active",
                },
                "new_value": {
                    "status": "inactive",
                },
            },
            0.01,
            True,
        ),
    ],
)
def test_is_significant(
    changes: dict[str, object],
    tolerance: float,
    expected: bool,
) -> None:
    """Unit test for is_significant()."""
    assert E2ETestResultsHandler.is_significant(changes, tolerance) is expected


def test_filter_nested() -> None:
    """Unit test for filter_nested()."""
    diff: dict[str, dict[str, float | str]] = {
        "key1": {"old_value": 100.0, "new_value": 100.0001},
        "key2": {"old_value": 50.0, "new_value": 51.0},
    }
    E2ETestResultsHandler.filter_nested(diff, 0.001)
    assert "key1" not in diff
    assert "key2" in diff


@pytest.mark.parametrize(
    "diff, matching_path, raise_exception",
    [
        ({}, "output_dir/actual_results.json", None),
        ({"diff": "some_differences"}, "output_dir/actual_results.json", None),
        ({}, None, None),
        ({}, "output_dir/actual_results.json", IOError("File read error")),
        ({}, "output_dir/actual_results.json", json.JSONDecodeError("Invalid JSON", doc="", pos=0)),
    ],
)
def test_update_expected_test_results(
    mocker: MockerFixture,
    diff: dict[str, str],
    matching_path: str | None,
    raise_exception: Exception | None,
) -> None:
    """Tests update_expected_test_results in E2ETestResultsHandler."""
    # Arrange
    output_dir = Path("output_dir")
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_log = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_log")
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")

    results_path = mocker.MagicMock()
    results_path.domain = "test_domain"
    results_path.actual_results_path = "actual_results.json"
    results_path.expected_results_path = "expected_results.json"

    get_result_paths = mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=[results_path])

    mocker.patch.object(E2ETestResultsHandler, "_get_matching_path", return_value=matching_path)

    if matching_path:
        mock_open = mocker.patch("builtins.open", mocker.mock_open(read_data='{"expected_results": {}}'))
        if isinstance(raise_exception, json.JSONDecodeError):
            mocker.patch("json.load", side_effect=raise_exception)
        elif raise_exception:
            mock_open.side_effect = raise_exception

        if not raise_exception:
            mocker.patch("json.load", side_effect=[{"a": 1}, {"expected_results": {"b": 2}}])

        mocker.patch("RUFAS.e2e_test_results_handler.DeepDiff", return_value=diff)
        mocker.patch("RUFAS.e2e_test_results_handler.Utility.get_timestamp", return_value="2025-01-29T12:00:00")
        mocker.patch("RUFAS.e2e_test_results_handler.Utility.make_serializable", side_effect=lambda x, **kwargs: x)
        mocker.patch("shutil.copy")
        mock_move = mocker.patch("shutil.move")
        mocker.patch("pathlib.Path.exists", return_value=True)
        mocker.patch("pathlib.Path.unlink")
        mock_write_json = mocker.patch.object(E2ETestResultsHandler, "_write_formatted_json")

    # Act
    if raise_exception:
        with pytest.raises(type(raise_exception)):
            E2ETestResultsHandler.update_expected_test_results(output_dir, "dummy_prefix", [1])
    else:
        E2ETestResultsHandler.update_expected_test_results(output_dir, "dummy_prefix", [1])

    # Assert
    get_result_paths.assert_called_once()

    if matching_path:
        if raise_exception:
            add_error.assert_called_once()
            expected_backup_path = str(results_path.expected_results_path) + ".bak"
            mock_move.assert_called_once_with(Path(expected_backup_path), results_path.expected_results_path)
        else:
            assert add_error.call_count == 0
            assert add_log.call_count == 1
            mock_write_json.assert_called_once()
    else:
        assert add_error.call_count == 1
        assert add_log.call_count == 1


@pytest.mark.parametrize(
    "dir_contents, expected_match",
    [
        (["actual_results.json", "other_file.txt"], "actual_results.json"),
        (["random_file.json", "another_file.txt"], None),
        (["actual_results_2025.json", "actual_results.json", "another.json"], "actual_results.json"),
        ([], None),
    ],
)
def test_get_matching_path(mocker: MockerFixture, dir_contents: list[str], expected_match: str | None) -> None:
    """Tests _get_matching_path in E2ETestResultsHandler."""

    # Arrange
    dir_path = mocker.MagicMock()
    dir_path.iterdir.return_value = [Path(f"test_dir/{file_name}") for file_name in dir_contents]

    path_set = mocker.MagicMock()
    path_set.actual_results_path = "actual_results.json"

    # Act
    result = E2ETestResultsHandler._get_matching_path(dir_path, path_set)

    # Assert
    if expected_match:
        assert result == Path(f"test_dir/{expected_match}")
    else:
        assert result is None


@pytest.mark.parametrize(
    "data, should_raise",
    [
        (
            {
                "name": "Test",
                "filters": {"type": "some_filter"},
                "expected_results_last_updated": "2025-01-29T12:00:00",
                "expected_results": {"key": "value"},
            },
            False,
        ),
        (
            {
                "name": "Test",
                "filters": {"type": "some_filter"},
                "expected_results_last_updated": "2025-01-29T12:00:00",
            },
            True,
        ),
        (
            {
                "name": "Test",
                "expected_results": {"key": "value"},
            },
            True,
        ),
    ],
)
def test_write_formatted_json(data: dict[str, Any], should_raise: bool, mocker: MockerFixture) -> None:
    """Tests _write_formatted_json in E2ETestResultsHandler."""

    # Arrange
    file_path = Path("test_output.json")
    mock_open = mocker.patch("builtins.open", mocker.mock_open())

    if should_raise:
        mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
        mock_add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
        with pytest.raises(ValueError):
            E2ETestResultsHandler._write_formatted_json(file_path, data, [1])
        mock_add_error.assert_called_once()
    else:
        # Act
        E2ETestResultsHandler._write_formatted_json(file_path, data, [1])

        # Assert
        mock_open.assert_called_once_with(file_path, "w")

        written_data = "".join(call.args[0] for call in mock_open().write.call_args_list)
        lines = written_data.split("\n", 1)
        if lines[0].startswith("// WARNING:"):
            written_data = lines[1]
        parsed_json = json.loads(written_data)

        assert "expected_results" in parsed_json
        assert "name" in parsed_json
        assert "filters" in parsed_json
        assert "expected_results_last_updated" in parsed_json
        expected_results_str = json.dumps(data["expected_results"], separators=(",", ":"))
        assert written_data.count(expected_results_str) == 1


def make_result_path_set(
    must_change_variables_path: str = "", accepted_ranges_path: str = "", variable_tolerances_path: str = ""
) -> ResultPathType:
    """Returns a ResultPathType with dummy paths and the given must-change, accepted ranges, and tolerances paths."""
    return ResultPathType(
        "domain",
        "expected",
        "actual_",
        0.1,
        must_change_variables_path,
        accepted_ranges_path,
        ToleranceType.PERCENT,
        variable_tolerances_path,
    )


def test_load_must_change_variables(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that _load_must_change_variables unions the files referenced by the path sets."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    file_one = tmp_path / "must_change_one.json"
    file_two = tmp_path / "must_change_two.json"
    write_json_file(file_one, {"description": "ignored", MUST_CHANGE_VARIABLES_KEY: ["A.x", "A.y"]})
    write_json_file(file_two, {MUST_CHANGE_VARIABLES_KEY: ["A.y", "B.z"]})
    path_sets = [
        make_result_path_set(str(file_one)),
        make_result_path_set(str(file_one)),
        make_result_path_set(str(file_two)),
        make_result_path_set(""),
    ]

    result = E2ETestResultsHandler._load_must_change_variables(path_sets)

    assert result == {"A.x", "A.y", "B.z"}
    add_error.assert_not_called()


def test_load_must_change_variables_without_configured_paths(mocker: MockerFixture) -> None:
    """Tests that _load_must_change_variables returns an empty set when no paths are configured."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)

    assert E2ETestResultsHandler._load_must_change_variables([make_result_path_set("")]) == set()


def test_load_must_change_variables_missing_file(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that _load_must_change_variables raises when a referenced file does not exist."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    path_sets = [make_result_path_set(str(tmp_path / "no_such_file.json"))]

    with pytest.raises(FileNotFoundError):
        E2ETestResultsHandler._load_must_change_variables(path_sets)
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "file_contents",
    [
        "{not valid json",
        ["A.x"],
        {"wrong_key": ["A.x"]},
        {MUST_CHANGE_VARIABLES_KEY: "A.x"},
        {MUST_CHANGE_VARIABLES_KEY: ["A.x", 3]},
    ],
)
def test_load_must_change_variables_invalid_contents(mocker: MockerFixture, tmp_path: Path, file_contents: Any) -> None:
    """Tests that _load_must_change_variables raises for unparsable or malformed files."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    file_path = tmp_path / "must_change.json"
    write_json_file(file_path, file_contents)

    with pytest.raises(ValueError):
        E2ETestResultsHandler._load_must_change_variables([make_result_path_set(str(file_path))])
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "expected_value, actual_value, tolerance, expect_satisfied",
    [
        # Change well beyond the tolerance
        ({"values": [1.0]}, {"values": [5.0]}, 0.1, True),
        # Identical values
        ({"values": [1.0]}, {"values": [1.0]}, 0.1, False),
        # Change within the tolerance counts as no change
        ({"values": [100.0]}, {"values": [100.5]}, 1.0, False),
        # Non-numerical change
        ({"values": [["Holstein"]]}, {"values": [["Jersey"]]}, 0.1, True),
        # Structural change
        (
            {"values": [{"field_name": "field_1"}]},
            {"values": [{"field_name": "field_1"}, {"field_name": "f2"}]},
            0.1,
            True,
        ),
    ],
)
def test_evaluate_must_change_variables(
    expected_value: dict[str, Any], actual_value: dict[str, Any], tolerance: float, expect_satisfied: bool
) -> None:
    """Tests _evaluate_must_change_variables against real DeepDiff comparisons."""
    expected_results = {"A.x": expected_value, "A.y": {"values": [2.0]}}
    actual_results = {"A.x": actual_value, "A.y": {"values": [2.0]}}

    satisfied, violations = E2ETestResultsHandler._evaluate_must_change_variables(
        expected_results, actual_results, ["A.x"], tolerance
    )

    if expect_satisfied:
        assert satisfied == ["A.x"]
        assert violations == {}
    else:
        assert satisfied == []
        assert list(violations.keys()) == ["A.x"]


def test_evaluate_must_change_variables_missing_from_actual() -> None:
    """Tests that a must-change variable missing from the actual results is reported as a violation."""
    satisfied, violations = E2ETestResultsHandler._evaluate_must_change_variables(
        {"A.x": {"values": [1.0]}}, {}, ["A.x"], 0.1
    )

    assert satisfied == []
    assert list(violations.keys()) == ["A.x"]
    assert "missing" in violations["A.x"]


@pytest.mark.parametrize(
    "diff_result, expected_names",
    [
        ({}, []),
        (
            {
                "values_changed": {
                    "root['A.x']['values'][0]": {"old_value": 1.0, "new_value": 2.0},
                    "root['A.y']['values'][3]": {"old_value": 1.0, "new_value": 2.0},
                    "root['A.x']['values'][7]": {"old_value": 3.0, "new_value": 4.0},
                }
            },
            ["A.x", "A.y"],
        ),
        (
            {
                "dictionary_item_added": {"root['B.z']": {"values": [1.0]}},
                "dictionary_item_removed": ["root['C.w']", "root"],
            },
            ["B.z", "C.w"],
        ),
        # DeepDiff double-quotes a key containing a single quote
        (
            {
                "values_changed": {
                    "root[\"harvest_yield.field='field_1'\"]['values'][0]": {"old_value": 1, "new_value": 2}
                }
            },
            ["harvest_yield.field='field_1'"],
        ),
        ({"end_to_end_testing_passing": True}, []),
    ],
)
def test_extract_changed_variable_names(diff_result: dict[str, Any], expected_names: list[str]) -> None:
    """Tests _extract_changed_variable_names across DeepDiff change categories."""
    assert E2ETestResultsHandler._extract_changed_variable_names(diff_result) == expected_names


@pytest.mark.parametrize(
    "actual_results, must_change_names, expect_passing, expect_error_count, expect_changed, expect_satisfied,"
    " expect_violations",
    [
        # Must-change variable changed, everything else matches: the run passes.
        ({"A.x": {"values": [5.0]}, "A.y": {"values": [2.0]}}, ["A.x"], True, 0, None, ["A.x"], set()),
        # Must-change variable did not change: the run fails.
        ({"A.x": {"values": [1.0]}, "A.y": {"values": [2.0]}}, ["A.x"], False, 1, None, [], {"A.x"}),
        # Must-change variable missing from the actual results: the run fails.
        ({"A.y": {"values": [2.0]}}, ["A.x"], False, 1, None, [], {"A.x"}),
        # Unflagged variable changed: the run fails and the variable is compiled into changed_variables.
        ({"A.x": {"values": [1.0]}, "A.y": {"values": [9.0]}}, [], False, 1, ["A.y"], None, None),
        # Flagged variable does not exist in the expected results: ignored by the comparison, which relies on
        # validate_comparison_configuration having rejected it before the simulation.
        ({"A.x": {"values": [1.0]}, "A.y": {"values": [2.0]}}, ["A.z"], True, 0, None, None, None),
    ],
)
def test_compare_actual_and_expected_results_with_must_change(
    mocker: MockerFixture,
    tmp_path: Path,
    actual_results: dict[str, Any],
    must_change_names: list[str],
    expect_passing: bool,
    expect_error_count: int,
    expect_changed: list[str] | None,
    expect_satisfied: list[str] | None,
    expect_violations: set[str] | None,
) -> None:
    """End-to-end tests of compare_actual_and_expected_test_results with must-change variables, on real files."""
    expected_results = {"A.x": {"values": [1.0]}, "A.y": {"values": [2.0]}}
    json_output_path = tmp_path / "output"
    json_output_path.mkdir()
    with open(json_output_path / "actual_prefix_results.json", "w", encoding="utf-8") as file:
        json.dump(actual_results, file)
    expected_results_path = tmp_path / "e2e_json_test_filter.json"
    with open(expected_results_path, "w", encoding="utf-8") as file:
        json.dump({"name": "test", "filters": ["A.*"], "expected_results": expected_results}, file)
    path_set = ResultPathType("Animal", str(expected_results_path), "actual_prefix_", 0.1)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=[path_set])
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_log")
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    add_variable = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_variable")

    E2ETestResultsHandler.compare_actual_and_expected_test_results(
        json_output_path, None, "dummy_prefix", set(must_change_names), {}, {}
    )

    reported = {call.args[0]: call.args[1] for call in add_variable.call_args_list}
    assert reported["end_to_end_testing_passing"] is expect_passing
    assert add_error.call_count == expect_error_count
    if expect_changed is None:
        assert "changed_variables" not in reported
    else:
        assert reported["changed_variables"] == expect_changed
    if expect_satisfied is None:
        assert "must_change_satisfied" not in reported
    else:
        assert reported["must_change_satisfied"] == expect_satisfied
    if expect_violations is None:
        assert "must_change_violations" not in reported
    else:
        assert set(reported["must_change_violations"].keys()) == expect_violations


VALIDATION_OUTPUT_PREFIX = "dummy_prefix"


def patch_output_manager(mocker: MockerFixture) -> tuple[MagicMock, MagicMock]:
    """Stubs the OutputManager used by the handler and returns its add_log and add_error mocks."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_log = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_log")
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    return add_log, add_error


def write_expected_results_file(
    path: Path, expected_results: dict[str, Any], random_seeds: list[int] | None = None
) -> None:
    """Writes a valid expected results file, named after the file stem, for the configuration validation tests."""
    write_json_file(
        path,
        {
            "name": path.stem,
            "filters": ["A.*"],
            "expected_results_last_updated": "2026-09-11T00:00:00",
            "random_seeds": [42] if random_seeds is None else random_seeds,
            "expected_results": expected_results,
        },
    )


def make_validation_path_sets(
    tmp_path: Path,
    must_change_names: list[str] | None = None,
    accepted_ranges: dict[str, dict[str, Any]] | None = None,
    variable_tolerances: dict[str, dict[str, Any]] | None = None,
) -> list[ResultPathType]:
    """Writes valid expected results, must-change, accepted ranges, and variable tolerances files under tmp_path."""
    animal_path = tmp_path / "e2e_json_animal_filter.json"
    feed_path = tmp_path / "e2e_json_feed_filter.json"
    must_change_path = tmp_path / "must_change_variables.json"
    accepted_ranges_path = tmp_path / "accepted_ranges.json"
    variable_tolerances_path = tmp_path / "variable_tolerances.json"
    write_expected_results_file(animal_path, {"A.x": {"values": [1.0]}, "A.y": {"values": [2.0]}})
    write_expected_results_file(feed_path, {"F.z": {"values": [3.0]}})
    write_json_file(must_change_path, {MUST_CHANGE_VARIABLES_KEY: must_change_names or []})
    write_json_file(accepted_ranges_path, {ACCEPTED_RANGES_KEY: accepted_ranges or {}})
    write_json_file(variable_tolerances_path, {VARIABLE_TOLERANCES_KEY: variable_tolerances or {}})
    return [
        ResultPathType(
            "Animal",
            str(animal_path),
            f"{VALIDATION_OUTPUT_PREFIX}_saved_variables_{animal_path.stem}_",
            0.1,
            str(must_change_path),
            str(accepted_ranges_path),
            ToleranceType.PERCENT,
            str(variable_tolerances_path),
        ),
        ResultPathType(
            "Feed",
            str(feed_path),
            f"{VALIDATION_OUTPUT_PREFIX}_saved_variables_{feed_path.stem}_",
            0.1,
            str(must_change_path),
            str(accepted_ranges_path),
            ToleranceType.PERCENT,
            str(variable_tolerances_path),
        ),
    ]


@pytest.mark.parametrize("use_conversion_table", [False, True])
def test_validate_comparison_configuration(mocker: MockerFixture, tmp_path: Path, use_conversion_table: bool) -> None:
    """Tests that a valid configuration passes, matching must-change names after any variable name conversion."""
    _, add_error = patch_output_manager(mocker)
    conversion_csv_path: str | None = None
    flagged_feed_name = "F.z"
    if use_conversion_table:
        conversion_csv_path = str(tmp_path / "conversion.csv")
        pd.DataFrame({"Original": ["F.z"], "New": ["F.renamed"]}).to_csv(conversion_csv_path, index=False)
        flagged_feed_name = "F.renamed"
    path_sets = make_validation_path_sets(tmp_path, ["A.y", flagged_feed_name])
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    must_change_variables, accepted_ranges, variable_tolerances, random_seeds = (
        E2ETestResultsHandler.validate_comparison_configuration(
            VALIDATION_OUTPUT_PREFIX, conversion_csv_path, tmp_path, True
        )
    )

    assert must_change_variables == {"A.y", flagged_feed_name}
    assert accepted_ranges == {}
    assert variable_tolerances == {}
    assert random_seeds == {"Animal": [42], "Feed": [42]}
    add_error.assert_not_called()


def test_validate_comparison_configuration_unknown_must_change_variable(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that a must-change name absent from every domain's expected results fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path, ["A.y", "A.typo"])
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match=r"\['A\.typo'\]"):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()
    assert "A.typo" in add_error.call_args.args[1]
    assert "A.y" not in add_error.call_args.args[1]


def test_validate_comparison_configuration_missing_must_change_file(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that a missing must-change variables file fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    (tmp_path / "must_change_variables.json").unlink()
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match="Must-change variables file not found"):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()


def test_validate_comparison_configuration_missing_expected_results_file(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that a missing expected results file fails the validation even when no variable is flagged."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    (tmp_path / "e2e_json_feed_filter.json").unlink()
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match="could not be loaded"):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "file_contents",
    [
        '// WARNING: This is an autogenerated file. Remove this line for valid JSON.\n{"expected_results": {}}',
        ["A.x"],
        {"name": "e2e_json_feed_filter", "filters": ["A.*"], "expected_results_last_updated": ""},
    ],
)
def test_validate_comparison_configuration_invalid_expected_results_file(
    mocker: MockerFixture, tmp_path: Path, file_contents: Any
) -> None:
    """Tests that an unparsable or malformed expected results file fails the validation without flagged variables."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    write_json_file(tmp_path / "e2e_json_feed_filter.json", file_contents)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match="could not be loaded"):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()


def test_validate_comparison_configuration_expected_results_outside_filters_directory(
    mocker: MockerFixture, tmp_path: Path
) -> None:
    """Tests that expected results files outside the task's filters directory fail the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    filters_directory = tmp_path / "filters"
    filters_directory.mkdir()
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match="filters directory") as error:
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, filters_directory, True)
    assert "e2e_json_animal_filter.json" in str(error.value)
    assert "e2e_json_feed_filter.json" in str(error.value)
    assert add_error.call_count == 2


@pytest.mark.parametrize(
    "actual_results_path",
    [
        "",
        f"{VALIDATION_OUTPUT_PREFIX}_saved_variables_e2e_json_feeed_filter_",
        "other_prefix_saved_variables_e2e_json_feed_filter_",
    ],
)
def test_validate_comparison_configuration_actual_results_path_mismatch(
    mocker: MockerFixture, tmp_path: Path, actual_results_path: str
) -> None:
    """Tests that an actual_results_path the run's output file names will not start with fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    path_sets[1] = path_sets[1]._replace(actual_results_path=actual_results_path)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match="actual_results_path"):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()
    assert "Feed" in add_error.call_args.args[0]


@pytest.mark.parametrize(
    "conversion_table",
    [None, pd.DataFrame({"Original": ["F.z"], "Renamed": ["F.renamed"]})],
)
def test_validate_comparison_configuration_invalid_conversion_table(
    mocker: MockerFixture, tmp_path: Path, conversion_table: pd.DataFrame | None
) -> None:
    """Tests that a missing or malformed conversion table fails the validation."""
    patch_output_manager(mocker)
    conversion_csv_path = tmp_path / "conversion.csv"
    if conversion_table is not None:
        conversion_table.to_csv(conversion_csv_path, index=False)
    path_sets = make_validation_path_sets(tmp_path)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match="could not be loaded"):
        E2ETestResultsHandler.validate_comparison_configuration(
            VALIDATION_OUTPUT_PREFIX, str(conversion_csv_path), tmp_path, True
        )


def test_validate_comparison_configuration_reports_every_problem(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that one validation reports bad must-change, accepted ranges, expected and actual results paths."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path, ["A.y", "F.z"])
    path_sets[1] = ResultPathType("Feed", "gloop", "glop", 0.1, "gleep", "glorp")
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError) as error:
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)

    message = str(error.value)
    assert "Must-change variables file not found: gleep" in message
    assert "Accepted ranges file not found: glorp" in message
    assert "Expected results file gloop for Feed could not be loaded" in message
    assert "actual_results_path 'glop' for Feed" in message
    # "F.z" is flagged and only exists in the file that could not be loaded, so it must not be reported as unknown.
    assert "not found in the expected results" not in message
    assert add_error.call_count == 4


def test_validate_update_configuration(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that a valid update configuration passes without reading the must-change variables files."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    (tmp_path / "must_change_variables.json").unlink()
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    E2ETestResultsHandler.validate_update_configuration(VALIDATION_OUTPUT_PREFIX, tmp_path)

    add_error.assert_not_called()


def test_validate_update_configuration_missing_random_seeds(
    mocker: MockerFixture,
    tmp_path: Path,
) -> None:
    """Tests that expected results files missing random_seeds fail validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)

    for path_set in path_sets:
        expected_results_path = Path(path_set.expected_results_path)
        file_content = json.loads(expected_results_path.read_text())
        file_content.pop("random_seeds", None)
        expected_results_path.write_text(json.dumps(file_content))

    mocker.patch.object(
        E2ETestResultsHandler,
        "_get_test_result_paths",
        return_value=path_sets,
    )

    with pytest.raises(ValueError, match="Missing required keys.*random_seeds"):
        E2ETestResultsHandler.validate_update_configuration(
            VALIDATION_OUTPUT_PREFIX,
            tmp_path,
        )

    assert add_error.call_count == 2


@pytest.mark.parametrize(
    "mistake, expected_message",
    [
        ("missing_expected_results_file", "could not be loaded"),
        ("expected_results_file_missing_keys", "Missing required keys"),
        ("actual_results_path_mismatch", "actual_results_path"),
    ],
)
def test_validate_update_configuration_failures(
    mocker: MockerFixture, tmp_path: Path, mistake: str, expected_message: str
) -> None:
    """Tests that a result path set that the update could not resolve after the simulation fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    feed_path = tmp_path / "e2e_json_feed_filter.json"
    if mistake == "missing_expected_results_file":
        feed_path.unlink()
    elif mistake == "expected_results_file_missing_keys":
        write_json_file(feed_path, {"name": feed_path.stem, "expected_results": {}})
    else:
        path_sets[1] = path_sets[1]._replace(actual_results_path="freestall_e2e_saved_variables_e2e_feed_")
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match=expected_message):
        E2ETestResultsHandler.validate_update_configuration(VALIDATION_OUTPUT_PREFIX, tmp_path)
    add_error.assert_called_once()


def test_validate_update_configuration_reports_every_problem(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that one update validation reports the problems of every result path set."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    (tmp_path / "e2e_json_animal_filter.json").unlink()
    path_sets[1] = path_sets[1]._replace(actual_results_path="glop")
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError) as error:
        E2ETestResultsHandler.validate_update_configuration(VALIDATION_OUTPUT_PREFIX, tmp_path)

    message = str(error.value)
    assert "e2e_json_animal_filter.json for Animal could not be loaded" in message
    assert "actual_results_path 'glop' for Feed" in message
    assert add_error.call_count == 2


def test_load_accepted_ranges(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that _load_accepted_ranges merges the files referenced by the path sets and keeps extra range keys."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    file_one = tmp_path / "accepted_ranges_one.json"
    file_two = tmp_path / "accepted_ranges_two.json"
    write_json_file(
        file_one,
        {
            "description": "ignored",
            ACCEPTED_RANGES_KEY: {
                "A.x": {"min": 0, "max": 10, "reference": "NRC 2001"},
                "A.y": {"min": 1.5, "max": 1.5},
            },
        },
    )
    write_json_file(file_two, {ACCEPTED_RANGES_KEY: {"B.z": {"min": -5, "max": 5}}})
    path_sets = [
        make_result_path_set(accepted_ranges_path=str(file_one)),
        make_result_path_set(accepted_ranges_path=str(file_one)),
        make_result_path_set(accepted_ranges_path=str(file_two)),
        make_result_path_set(),
    ]

    result = E2ETestResultsHandler._load_accepted_ranges(path_sets)

    assert result == {
        "A.x": {"min": 0, "max": 10, "reference": "NRC 2001"},
        "A.y": {"min": 1.5, "max": 1.5},
        "B.z": {"min": -5, "max": 5},
    }
    add_error.assert_not_called()


def test_load_accepted_ranges_without_configured_paths(mocker: MockerFixture) -> None:
    """Tests that _load_accepted_ranges returns an empty dictionary when no paths are configured."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)

    assert E2ETestResultsHandler._load_accepted_ranges([make_result_path_set()]) == {}


def test_load_accepted_ranges_missing_file(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that _load_accepted_ranges raises when a referenced file does not exist."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    path_sets = [make_result_path_set(accepted_ranges_path=str(tmp_path / "no_such_file.json"))]

    with pytest.raises(FileNotFoundError):
        E2ETestResultsHandler._load_accepted_ranges(path_sets)
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "file_contents",
    [
        "{not valid json",
        [{"A.x": {"min": 0, "max": 1}}],
        {"wrong_key": {"A.x": {"min": 0, "max": 1}}},
        {ACCEPTED_RANGES_KEY: [{"min": 0, "max": 1}]},
        {ACCEPTED_RANGES_KEY: {"A.x": [0, 1]}},
        {ACCEPTED_RANGES_KEY: {"A.x": {"min": 0}}},
        {ACCEPTED_RANGES_KEY: {"A.x": {"min": "0", "max": 1}}},
        {ACCEPTED_RANGES_KEY: {"A.x": {"min": False, "max": 1}}},
        {ACCEPTED_RANGES_KEY: {"A.x": {"min": 0, "max": None}}},
        {ACCEPTED_RANGES_KEY: {"A.x": {"min": 2, "max": 1}}},
        {ACCEPTED_RANGES_KEY: {"A.x": {"min": 0, "max": 1}, "A.y": {"min": 2, "max": 1}}},
    ],
)
def test_load_accepted_ranges_invalid_contents(mocker: MockerFixture, tmp_path: Path, file_contents: Any) -> None:
    """Tests that _load_accepted_ranges raises for unparsable or malformed files."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    file_path = tmp_path / "accepted_ranges.json"
    write_json_file(file_path, file_contents)

    with pytest.raises(ValueError):
        E2ETestResultsHandler._load_accepted_ranges([make_result_path_set(accepted_ranges_path=str(file_path))])
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "value, expected_numbers",
    [
        ({"values": [1.0, 2, 3.5]}, [1.0, 2, 3.5]),
        # None entries of a daily series are skipped
        ({"values": [None, -2.75, None, 3.5]}, [-2.75, 3.5]),
        # Booleans are not numbers
        ({"values": [True, False, 1]}, [1]),
        ({"values": [["Holstein"]]}, []),
        ({"values": ["BARE", "CROP"]}, []),
        # Numbers nested inside records
        ({"values": [{"202": 1.5, "dry_matter_intake_total": 3.0, "name": "x"}, {"202": 2.5}]}, [1.5, 3.0, 2.5]),
        ({"values": []}, []),
        (7, [7]),
        (None, []),
    ],
)
def test_collect_numerical_values(value: Any, expected_numbers: list[int | float]) -> None:
    """Tests that _collect_numerical_values finds numbers at any depth and skips booleans, strings, and None."""
    assert E2ETestResultsHandler._collect_numerical_values(value) == expected_numbers


@pytest.mark.parametrize(
    "actual_value, accepted_range, expected_observed, expected_reason_fragment",
    [
        # Every value within the range
        ({"values": [1.0, 5.0, 9.5]}, {"min": 0, "max": 10}, {"observed_min": 1.0, "observed_max": 9.5}, None),
        # The bounds are inclusive
        ({"values": [0, 10]}, {"min": 0, "max": 10}, {"observed_min": 0, "observed_max": 10}, None),
        # None values are skipped and extra range keys are echoed
        (
            {"values": [None, 3.0]},
            {"min": 0, "max": 10, "reference": "NRC 2001"},
            {"observed_min": 3.0, "observed_max": 3.0},
            None,
        ),
        # A value above the range
        ({"values": [1.0, 12.0]}, {"min": 0, "max": 10}, {"observed_min": 1.0, "observed_max": 12.0}, "1 of 2 values"),
        # A value below the range
        ({"values": [-0.5, 1.0]}, {"min": 0, "max": 10}, {"observed_min": -0.5, "observed_max": 1.0}, "1 of 2 values"),
        # Numbers nested inside records
        (
            {"values": [{"amount": 13.5}, {"amount": 25.0}]},
            {"min": 0, "max": 20},
            {"observed_min": 13.5, "observed_max": 25.0},
            "1 of 2 values",
        ),
        # No numerical values to check
        ({"values": ["Calf", "Cow"]}, {"min": 0, "max": 10}, {}, "no numerical values"),
    ],
)
def test_evaluate_accepted_ranges(
    actual_value: dict[str, Any],
    accepted_range: dict[str, Any],
    expected_observed: dict[str, float],
    expected_reason_fragment: str | None,
) -> None:
    """Tests _evaluate_accepted_ranges on satisfied and violated ranges."""
    actual_results = {"A.x": actual_value, "A.y": {"values": [2.0]}}

    satisfied, violations = E2ETestResultsHandler._evaluate_accepted_ranges(actual_results, {"A.x": accepted_range})

    if expected_reason_fragment is None:
        assert violations == {}
        assert satisfied == {"A.x": {**accepted_range, **expected_observed}}
    else:
        assert satisfied == {}
        assert list(violations.keys()) == ["A.x"]
        reason = violations["A.x"].pop("reason")
        assert expected_reason_fragment in reason
        assert violations["A.x"] == {**accepted_range, **expected_observed}


def test_evaluate_accepted_ranges_missing_from_actual() -> None:
    """Tests that a ranged variable missing from the actual results is reported as a violation."""
    satisfied, violations = E2ETestResultsHandler._evaluate_accepted_ranges({}, {"A.x": {"min": 0, "max": 1}})

    assert satisfied == {}
    assert list(violations.keys()) == ["A.x"]
    assert violations["A.x"]["min"] == 0
    assert violations["A.x"]["max"] == 1
    assert "missing" in violations["A.x"]["reason"]


@pytest.mark.parametrize(
    "actual_results, accepted_ranges, must_change_names, expect_passing, expect_error_count, expect_changed,"
    " expect_satisfied, expect_violations",
    [
        # Ranged variable changed but stayed within its range: the run passes.
        (
            {"A.x": {"values": [5.0]}, "A.y": {"values": [2.0]}},
            {"A.x": {"min": 0, "max": 10}},
            [],
            True,
            0,
            None,
            ["A.x"],
            set(),
        ),
        # Ranged variable outside its range: the run fails.
        (
            {"A.x": {"values": [50.0]}, "A.y": {"values": [2.0]}},
            {"A.x": {"min": 0, "max": 10}},
            [],
            False,
            1,
            None,
            [],
            {"A.x"},
        ),
        # Ranged variable missing from the actual results: the run fails.
        ({"A.y": {"values": [2.0]}}, {"A.x": {"min": 0, "max": 10}}, [], False, 1, None, [], {"A.x"}),
        # No accepted ranges (e.g. the task setting is off): the change is graded by the regular comparison.
        ({"A.x": {"values": [5.0]}, "A.y": {"values": [2.0]}}, {}, [], False, 1, ["A.x"], None, None),
        # Ranged variable does not exist in the expected results: ignored by the comparison, which relies on
        # validate_comparison_configuration having rejected it before the simulation.
        (
            {"A.x": {"values": [1.0]}, "A.y": {"values": [2.0]}},
            {"A.z": {"min": 0, "max": 10}},
            [],
            True,
            0,
            None,
            None,
            None,
        ),
        # Variable both flagged as must change and ranged: it must change and stay within its range.
        (
            {"A.x": {"values": [5.0]}, "A.y": {"values": [2.0]}},
            {"A.x": {"min": 0, "max": 10}},
            ["A.x"],
            True,
            0,
            None,
            ["A.x"],
            set(),
        ),
    ],
)
def test_compare_actual_and_expected_results_with_accepted_ranges(
    mocker: MockerFixture,
    tmp_path: Path,
    actual_results: dict[str, Any],
    accepted_ranges: dict[str, dict[str, Any]],
    must_change_names: list[str],
    expect_passing: bool,
    expect_error_count: int,
    expect_changed: list[str] | None,
    expect_satisfied: list[str] | None,
    expect_violations: set[str] | None,
) -> None:
    """End-to-end tests of compare_actual_and_expected_test_results with accepted ranges, on real files."""
    expected_results = {"A.x": {"values": [1.0]}, "A.y": {"values": [2.0]}}
    json_output_path = tmp_path / "output"
    json_output_path.mkdir()
    with open(json_output_path / "actual_prefix_results.json", "w", encoding="utf-8") as file:
        json.dump(actual_results, file)
    expected_results_path = tmp_path / "e2e_json_test_filter.json"
    with open(expected_results_path, "w", encoding="utf-8") as file:
        json.dump({"name": "test", "filters": ["A.*"], "expected_results": expected_results}, file)
    path_set = ResultPathType("Animal", str(expected_results_path), "actual_prefix_", 0.1)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=[path_set])
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_log")
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    add_variable = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_variable")

    E2ETestResultsHandler.compare_actual_and_expected_test_results(
        json_output_path, None, "dummy_prefix", set(must_change_names), accepted_ranges, {}
    )

    reported = {call.args[0]: call.args[1] for call in add_variable.call_args_list}
    assert list(reported.keys())[-1] == "end_to_end_testing_passing"
    assert reported["end_to_end_testing_passing"] is expect_passing
    assert add_error.call_count == expect_error_count
    if expect_changed is None:
        assert "changed_variables" not in reported
    else:
        assert reported["changed_variables"] == expect_changed
    if expect_satisfied is None:
        assert "accepted_range_satisfied" not in reported
    else:
        assert list(reported["accepted_range_satisfied"].keys()) == expect_satisfied
        for name in expect_satisfied:
            assert reported["accepted_range_satisfied"][name] == {
                **accepted_ranges[name],
                "observed_min": 5.0,
                "observed_max": 5.0,
            }
    if expect_violations is None:
        assert "accepted_range_violations" not in reported
    else:
        assert set(reported["accepted_range_violations"].keys()) == expect_violations
    if must_change_names:
        assert reported["must_change_satisfied"] == must_change_names


def test_validate_comparison_configuration_with_accepted_ranges(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that the accepted ranges of a valid configuration are loaded and returned with the must-change names."""
    _, add_error = patch_output_manager(mocker)
    accepted_ranges: dict[str, dict[str, Any]] = {
        "A.y": {"min": 0, "max": 5},
        "F.z": {"min": 0, "max": 5, "reference": "NRC 2001"},
    }
    path_sets = make_validation_path_sets(tmp_path, ["A.x"], accepted_ranges)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    result = E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)

    assert result == ({"A.x"}, accepted_ranges, {}, {"Animal": [42], "Feed": [42]})
    add_error.assert_not_called()


def test_validate_comparison_configuration_without_accepted_ranges(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that the accepted ranges files are not read when accepted ranges are not used."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path, ["A.x"], {"A.y": {"min": 0, "max": 5}})
    (tmp_path / "accepted_ranges.json").unlink()
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    result = E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, False)

    assert result == ({"A.x"}, {}, {}, {"Animal": [42], "Feed": [42]})
    add_error.assert_not_called()


def test_validate_comparison_configuration_unknown_ranged_variable(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that a ranged variable absent from every domain's expected results fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path, None, {"A.y": {"min": 0, "max": 5}, "A.typo": {"min": 0, "max": 5}})
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match=r"accepted range not found in the expected results.*\['A\.typo'\]"):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()
    assert "A.typo" in add_error.call_args.args[1]
    assert "A.y" not in add_error.call_args.args[1]


@pytest.mark.parametrize(
    "mistake, expected_message",
    [
        ("missing_file", "Accepted ranges file not found"),
        ("reversed_bounds", "invalid ranges"),
    ],
)
def test_validate_comparison_configuration_invalid_accepted_ranges_file(
    mocker: MockerFixture, tmp_path: Path, mistake: str, expected_message: str
) -> None:
    """Tests that a missing or malformed accepted ranges file fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    accepted_ranges_path = tmp_path / "accepted_ranges.json"
    if mistake == "missing_file":
        accepted_ranges_path.unlink()
    else:
        write_json_file(accepted_ranges_path, {ACCEPTED_RANGES_KEY: {"A.y": {"min": 5, "max": 0}}})
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match=expected_message):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "value, significant_digits, expected",
    [
        (1234.5678, 2, 1200.0),
        (1234.5678, 4, 1235.0),
        (0.00123456, 3, 0.00123),
        (-98765, 1, -100000),
        (0.0, 3, 0.0),
        (float("inf"), 3, float("inf")),
    ],
)
def test_round_to_significant_digits(value: float, significant_digits: int, expected: float) -> None:
    """Tests that _round_to_significant_digits keeps the requested number of leading digits."""
    assert E2ETestResultsHandler._round_to_significant_digits(value, significant_digits) == expected


def test_round_to_significant_digits_nan() -> None:
    """Tests that _round_to_significant_digits returns NaN unchanged."""
    assert math.isnan(E2ETestResultsHandler._round_to_significant_digits(float("nan"), 3))


@pytest.mark.parametrize(
    "tolerance, tolerance_type, expected",
    [
        (0.1, ToleranceType.PERCENT, True),
        (0, ToleranceType.PERCENT, True),
        (2.5, ToleranceType.ABSOLUTE, True),
        (3, ToleranceType.SIGNIFICANT_DIGITS, True),
        (3.0, ToleranceType.SIGNIFICANT_DIGITS, True),
        (-0.1, ToleranceType.PERCENT, False),
        (-1, ToleranceType.ABSOLUTE, False),
        (0, ToleranceType.SIGNIFICANT_DIGITS, False),
        (2.5, ToleranceType.SIGNIFICANT_DIGITS, False),
        ("0.1", ToleranceType.PERCENT, False),
        (True, ToleranceType.PERCENT, False),
        (None, ToleranceType.PERCENT, False),
    ],
)
def test_is_valid_tolerance(tolerance: Any, tolerance_type: ToleranceType, expected: bool) -> None:
    """Tests _is_valid_tolerance for each tolerance type and for malformed inputs."""
    assert E2ETestResultsHandler._is_valid_tolerance(tolerance, tolerance_type) is expected


@pytest.mark.parametrize(
    "old_value, new_value, tolerance, tolerance_type, expected",
    [
        # Percent: 1 percent of 100 is the boundary
        (100.0, 101.0, 1, ToleranceType.PERCENT, False),
        (100.0, 101.5, 1, ToleranceType.PERCENT, True),
        # Percent falls back to a reference of 1 when the expected value is 0
        (0.0, 0.005, 1, ToleranceType.PERCENT, False),
        (0.0, 0.02, 1, ToleranceType.PERCENT, True),
        # Absolute
        (100.0, 100.5, 0.5, ToleranceType.ABSOLUTE, False),
        (100.0, 100.51, 0.5, ToleranceType.ABSOLUTE, True),
        (0.0, -0.3, 0.5, ToleranceType.ABSOLUTE, False),
        # Significant digits
        (1234.5, 1234.9, 3, ToleranceType.SIGNIFICANT_DIGITS, False),
        (1234.5, 1236.0, 3, ToleranceType.SIGNIFICANT_DIGITS, True),
        (1234.5, 1236.0, 2, ToleranceType.SIGNIFICANT_DIGITS, False),
        (0.0012341, 0.0012344, 4, ToleranceType.SIGNIFICANT_DIGITS, False),
        (0.0, 0.0001, 3, ToleranceType.SIGNIFICANT_DIGITS, True),
        (12, 12.4, 2, ToleranceType.SIGNIFICANT_DIGITS, False),
    ],
)
def test_exceeds_tolerance(
    old_value: float, new_value: float, tolerance: float, tolerance_type: ToleranceType, expected: bool
) -> None:
    """Tests _exceeds_tolerance for each tolerance type, including the boundaries."""
    assert E2ETestResultsHandler._exceeds_tolerance(old_value, new_value, tolerance, tolerance_type) is expected


@pytest.mark.parametrize(
    "changes, tolerance, tolerance_type, expected",
    [
        ({"old_value": 10.0, "new_value": 10.4}, 0.5, ToleranceType.ABSOLUTE, False),
        ({"old_value": 10.0, "new_value": 10.6}, 0.5, ToleranceType.ABSOLUTE, True),
        ({"old_value": 10.04, "new_value": 10.0}, 3, ToleranceType.SIGNIFICANT_DIGITS, False),
        ({"old_value": 10.04, "new_value": 10.0}, 4, ToleranceType.SIGNIFICANT_DIGITS, True),
        # The tolerance type is passed down to nested values
        ({"old_value": {"a": 10.0}, "new_value": {"a": 10.4}}, 0.5, ToleranceType.ABSOLUTE, False),
        ({"old_value": {"a": 10.0}, "new_value": {"a": 10.6}}, 0.5, ToleranceType.ABSOLUTE, True),
        # Non-numerical changes stay significant for every tolerance type
        ({"old_value": "a", "new_value": "b"}, 3, ToleranceType.SIGNIFICANT_DIGITS, True),
    ],
)
def test_is_significant_tolerance_types(
    changes: dict[str, Any], tolerance: float, tolerance_type: ToleranceType, expected: bool
) -> None:
    """Tests is_significant with the absolute and significant digits tolerance types."""
    assert E2ETestResultsHandler.is_significant(changes, tolerance, tolerance_type) is expected


@pytest.mark.parametrize(
    "changed_path, expected_name",
    [
        ("root['A.x']['values'][0]", "A.x"),
        ("root[\"harvest_yield.field='field_1'\"]['values'][0]", "harvest_yield.field='field_1'"),
        ("root['A.x']", "A.x"),
        ("root", None),
        ("root[0]", None),
    ],
)
def test_get_top_level_variable_name(changed_path: str, expected_name: str | None) -> None:
    """Tests that _get_top_level_variable_name reads both DeepDiff quoting styles."""
    assert E2ETestResultsHandler._get_top_level_variable_name(changed_path) == expected_name


def test_filter_insignificant_changes_with_variable_tolerances() -> None:
    """Tests that a variable's tolerance override replaces the domain tolerance for its changes only."""
    diff_result: dict[str, dict[str, dict[str, float | str]]] = {
        "values_changed": {
            "root['A.x']['values'][0]": {"old_value": 100.0, "new_value": 104.0},
            "root['A.y']['values'][0]": {"old_value": 100.0, "new_value": 104.0},
            "root['A.z']['values'][0]": {"old_value": 100.0, "new_value": 100.004},
            "root[\"A'w\"]['values'][0]": {"old_value": 100.0, "new_value": 104.0},
        }
    }
    variable_tolerances = {
        # Looser than the domain tolerance
        "A.x": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT},
        # Tighter than the domain tolerance
        "A.z": {TOLERANCE_KEY: 0.001, TOLERANCE_TYPE_KEY: ToleranceType.ABSOLUTE},
        # Double-quoted DeepDiff path
        "A'w": {TOLERANCE_KEY: 2, TOLERANCE_TYPE_KEY: ToleranceType.SIGNIFICANT_DIGITS},
    }

    filtered_result = E2ETestResultsHandler.filter_insignificant_changes(
        diff_result, 1, ToleranceType.PERCENT, variable_tolerances
    )

    assert set(filtered_result["values_changed"]) == {"root['A.y']['values'][0]", "root['A.z']['values'][0]"}


def test_filter_nested_passes_variable_tolerance_to_nested_sections() -> None:
    """Tests that a nested values_changed section is graded with the tolerance resolved for its top-level path."""
    values_changed: dict[str, Any] = {
        "root['A.x']": {"nested": {"old_value": 100.0, "new_value": 104.0}},
        "root['A.y']": {"nested": {"old_value": 100.0, "new_value": 104.0}},
    }
    variable_tolerances = {"A.x": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT}}

    E2ETestResultsHandler.filter_nested(values_changed, 1, ToleranceType.PERCENT, variable_tolerances)

    assert list(values_changed) == ["root['A.y']"]


def test_load_variable_tolerances(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that _load_variable_tolerances reads the overrides, converts their type, and keeps extra keys."""
    _, add_error = patch_output_manager(mocker)
    file_path = tmp_path / "variable_tolerances.json"
    write_json_file(
        file_path,
        {
            "description": "ignored",
            VARIABLE_TOLERANCES_KEY: {
                "A.x": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: "percent", "reason": "noisy"},
                "A.y": {TOLERANCE_KEY: 2, TOLERANCE_TYPE_KEY: "significant_digits"},
            },
        },
    )

    result = E2ETestResultsHandler._load_variable_tolerances(file_path)

    assert result == {
        "A.x": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT, "reason": "noisy"},
        "A.y": {TOLERANCE_KEY: 2, TOLERANCE_TYPE_KEY: ToleranceType.SIGNIFICANT_DIGITS},
    }
    add_error.assert_not_called()


def test_load_variable_tolerances_missing_file(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that _load_variable_tolerances raises when the file does not exist."""
    _, add_error = patch_output_manager(mocker)

    with pytest.raises(FileNotFoundError):
        E2ETestResultsHandler._load_variable_tolerances(tmp_path / "no_such_file.json")
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "second_tolerance, expected_errors",
    [
        # The same override in both files is not a conflict, whatever the extra keys say
        ({TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: "percent", "reason": "noisy"}, 0),
        # A different tolerance
        ({TOLERANCE_KEY: 50, TOLERANCE_TYPE_KEY: "percent"}, 1),
        # A different tolerance type
        ({TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: "absolute"}, 1),
    ],
)
def test_collect_variable_tolerances(
    mocker: MockerFixture, tmp_path: Path, second_tolerance: dict[str, Any], expected_errors: int
) -> None:
    """Tests that files are merged and that a variable with different overrides in two files is reported."""
    _, add_error = patch_output_manager(mocker)
    file_one = tmp_path / "variable_tolerances_one.json"
    file_two = tmp_path / "variable_tolerances_two.json"
    write_json_file(file_one, {VARIABLE_TOLERANCES_KEY: {"A.x": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: "percent"}}})
    write_json_file(
        file_two,
        {VARIABLE_TOLERANCES_KEY: {"A.x": second_tolerance, "B.z": {TOLERANCE_KEY: 1, TOLERANCE_TYPE_KEY: "absolute"}}},
    )
    path_sets = [
        make_result_path_set(variable_tolerances_path=str(file_one)),
        make_result_path_set(variable_tolerances_path=str(file_one)),
        make_result_path_set(variable_tolerances_path=str(file_two)),
        make_result_path_set(),
    ]
    errors: list[str] = []

    result = E2ETestResultsHandler._collect_variable_tolerances(path_sets, errors)

    assert result == {
        "A.x": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT},
        "B.z": {TOLERANCE_KEY: 1, TOLERANCE_TYPE_KEY: ToleranceType.ABSOLUTE},
    }
    assert len(errors) == expected_errors
    assert add_error.call_count == expected_errors
    for error in errors:
        assert "['A.x']" in error
        assert str(file_one) in error and str(file_two) in error


@pytest.mark.parametrize(
    "file_contents",
    [
        "{not valid json",
        [{"A.x": {TOLERANCE_KEY: 1}}],
        {"wrong_key": {"A.x": {TOLERANCE_KEY: 1}}},
        {VARIABLE_TOLERANCES_KEY: [{TOLERANCE_KEY: 1}]},
        {VARIABLE_TOLERANCES_KEY: {"A.x": 1}},
        {VARIABLE_TOLERANCES_KEY: {"A.x": {}}},
        # The tolerance type is required
        {VARIABLE_TOLERANCES_KEY: {"A.x": {TOLERANCE_KEY: 1}}},
        {VARIABLE_TOLERANCES_KEY: {"A.x": {TOLERANCE_TYPE_KEY: "percent"}}},
        {VARIABLE_TOLERANCES_KEY: {"A.x": {TOLERANCE_KEY: "1", TOLERANCE_TYPE_KEY: "percent"}}},
        {VARIABLE_TOLERANCES_KEY: {"A.x": {TOLERANCE_KEY: -1, TOLERANCE_TYPE_KEY: "percent"}}},
        {VARIABLE_TOLERANCES_KEY: {"A.x": {TOLERANCE_KEY: 1, TOLERANCE_TYPE_KEY: "percentage"}}},
        {VARIABLE_TOLERANCES_KEY: {"A.x": {TOLERANCE_KEY: 2.5, TOLERANCE_TYPE_KEY: "significant_digits"}}},
        {
            VARIABLE_TOLERANCES_KEY: {
                "A.x": {TOLERANCE_KEY: 1, TOLERANCE_TYPE_KEY: "percent"},
                "A.y": {TOLERANCE_KEY: 0, TOLERANCE_TYPE_KEY: "significant_digits"},
            }
        },
    ],
)
def test_load_variable_tolerances_invalid_contents(mocker: MockerFixture, tmp_path: Path, file_contents: Any) -> None:
    """Tests that _load_variable_tolerances raises for unparsable or malformed files."""
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    file_path = tmp_path / "variable_tolerances.json"
    write_json_file(file_path, file_contents)

    with pytest.raises(ValueError):
        E2ETestResultsHandler._load_variable_tolerances(file_path)
    add_error.assert_called_once()


@pytest.mark.parametrize(
    "variable_tolerance, expect_satisfied",
    [
        # The domain tolerance of 0.1 percent counts a 1 percent change as a change
        (None, True),
        # A looser override on the flagged variable makes the same change count as no change
        ({TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT}, False),
        ({TOLERANCE_KEY: 2, TOLERANCE_TYPE_KEY: ToleranceType.SIGNIFICANT_DIGITS}, False),
        ({TOLERANCE_KEY: 0.5, TOLERANCE_TYPE_KEY: ToleranceType.ABSOLUTE}, True),
    ],
)
def test_evaluate_must_change_variables_with_variable_tolerance(
    variable_tolerance: dict[str, Any] | None, expect_satisfied: bool
) -> None:
    """Tests that a must-change variable is graded with its tolerance override."""
    expected_results = {"A.x": {"values": [100.0]}}
    actual_results = {"A.x": {"values": [101.0]}}
    variable_tolerances = {} if variable_tolerance is None else {"A.x": variable_tolerance}

    satisfied, violations = E2ETestResultsHandler._evaluate_must_change_variables(
        expected_results, actual_results, ["A.x"], 0.1, ToleranceType.PERCENT, variable_tolerances
    )

    if expect_satisfied:
        assert satisfied == ["A.x"]
        assert violations == {}
    else:
        assert satisfied == []
        assert "within the tolerance" in violations["A.x"]


@pytest.mark.parametrize(
    "actual_value, variable_tolerances, expect_passing, expect_changed",
    [
        # Within the domain tolerance of 0.1 percent
        (1.0008, {}, True, None),
        # Beyond the domain tolerance: the run fails
        (1.04, {}, False, ["A.x"]),
        # A looser percent override on the variable makes the run pass
        (1.04, {"A.x": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT}}, True, None),
        # Significant digits overrides
        (1.04, {"A.x": {TOLERANCE_KEY: 1, TOLERANCE_TYPE_KEY: ToleranceType.SIGNIFICANT_DIGITS}}, True, None),
        (1.04, {"A.x": {TOLERANCE_KEY: 3, TOLERANCE_TYPE_KEY: ToleranceType.SIGNIFICANT_DIGITS}}, False, ["A.x"]),
        # An absolute override tighter than the domain tolerance fails a change the domain tolerance accepts
        (1.0008, {"A.x": {TOLERANCE_KEY: 0.0001, TOLERANCE_TYPE_KEY: ToleranceType.ABSOLUTE}}, False, ["A.x"]),
        # An override on another variable does not affect this one
        (1.04, {"A.y": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT}}, False, ["A.x"]),
        # An override on a variable that does not exist in the expected results is ignored by the comparison, which
        # relies on validate_comparison_configuration having rejected it before the simulation
        (1.04, {"A.z": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT}}, False, ["A.x"]),
    ],
)
def test_compare_actual_and_expected_results_with_variable_tolerances(
    mocker: MockerFixture,
    tmp_path: Path,
    actual_value: float,
    variable_tolerances: dict[str, dict[str, Any]],
    expect_passing: bool,
    expect_changed: list[str] | None,
) -> None:
    """End-to-end tests of compare_actual_and_expected_test_results with tolerance overrides, on real files."""
    expected_results = {"A.x": {"values": [1.0]}, "A.y": {"values": [2.0]}}
    actual_results = {"A.x": {"values": [actual_value]}, "A.y": {"values": [2.0]}}
    json_output_path = tmp_path / "output"
    json_output_path.mkdir()
    with open(json_output_path / "actual_prefix_results.json", "w", encoding="utf-8") as file:
        json.dump(actual_results, file)
    expected_results_path = tmp_path / "e2e_json_test_filter.json"
    with open(expected_results_path, "w", encoding="utf-8") as file:
        json.dump({"name": "test", "filters": ["A.*"], "expected_results": expected_results}, file)
    path_set = ResultPathType("Animal", str(expected_results_path), "actual_prefix_", 0.1)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=[path_set])
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_log")
    add_error = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    add_variable = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_variable")

    E2ETestResultsHandler.compare_actual_and_expected_test_results(
        json_output_path, None, "dummy_prefix", set(), {}, variable_tolerances
    )

    reported = {call.args[0]: call.args[1] for call in add_variable.call_args_list}
    assert reported["end_to_end_testing_passing"] is expect_passing
    assert add_error.call_count == (0 if expect_passing else 1)
    if expect_changed is None:
        assert "changed_variables" not in reported
    else:
        assert reported["changed_variables"] == expect_changed


@pytest.mark.parametrize(
    "tolerance, tolerance_type, expect_passing",
    [
        (0.1, ToleranceType.PERCENT, False),
        (0.05, ToleranceType.ABSOLUTE, True),
        (0.03, ToleranceType.ABSOLUTE, False),
        (2, ToleranceType.SIGNIFICANT_DIGITS, True),
        (3, ToleranceType.SIGNIFICANT_DIGITS, False),
    ],
)
def test_compare_actual_and_expected_results_with_domain_tolerance_type(
    mocker: MockerFixture, tmp_path: Path, tolerance: float, tolerance_type: ToleranceType, expect_passing: bool
) -> None:
    """Tests that a domain's tolerance type is applied to the regular comparison."""
    json_output_path = tmp_path / "output"
    json_output_path.mkdir()
    with open(json_output_path / "actual_prefix_results.json", "w", encoding="utf-8") as file:
        json.dump({"A.x": {"values": [1.04]}}, file)
    expected_results_path = tmp_path / "e2e_json_test_filter.json"
    with open(expected_results_path, "w", encoding="utf-8") as file:
        json.dump({"name": "test", "filters": ["A.*"], "expected_results": {"A.x": {"values": [1.0]}}}, file)
    path_set = ResultPathType("Animal", str(expected_results_path), "actual_prefix_", tolerance, "", "", tolerance_type)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=[path_set])
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.__init__", return_value=None)
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_log")
    mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_error")
    add_variable = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_variable")

    E2ETestResultsHandler.compare_actual_and_expected_test_results(
        json_output_path, None, "dummy_prefix", set(), {}, {}
    )

    reported = {call.args[0]: call.args[1] for call in add_variable.call_args_list}
    assert reported["end_to_end_testing_passing"] is expect_passing


def test_validate_comparison_configuration_with_variable_tolerances(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that the tolerance overrides of a valid configuration are loaded and returned."""
    _, add_error = patch_output_manager(mocker)
    variable_tolerances: dict[str, dict[str, Any]] = {
        "A.y": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: "percent"},
        "F.z": {TOLERANCE_KEY: 2, TOLERANCE_TYPE_KEY: "significant_digits", "reason": "noisy"},
    }
    path_sets = make_validation_path_sets(tmp_path, ["A.x"], None, variable_tolerances)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    result = E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)

    assert result == (
        {"A.x"},
        {},
        {
            "A.y": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: ToleranceType.PERCENT},
            "F.z": {TOLERANCE_KEY: 2, TOLERANCE_TYPE_KEY: ToleranceType.SIGNIFICANT_DIGITS, "reason": "noisy"},
        },
        {"Animal": [42], "Feed": [42]},
    )
    add_error.assert_not_called()


def test_validate_comparison_configuration_unknown_overridden_variable(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that an overridden variable absent from every domain's expected results fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(
        tmp_path,
        None,
        None,
        {
            "A.y": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: "percent"},
            "A.typo": {TOLERANCE_KEY: 5, TOLERANCE_TYPE_KEY: "percent"},
        },
    )
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match=r"tolerance override not found in the expected results.*\['A\.typo'\]"):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()
    assert "A.typo" in add_error.call_args.args[1]
    assert "A.y" not in add_error.call_args.args[1]


@pytest.mark.parametrize(
    "mistake, expected_message",
    [
        ("missing_file", "Variable tolerances file not found"),
        ("negative_tolerance", "invalid tolerance overrides"),
    ],
)
def test_validate_comparison_configuration_invalid_variable_tolerances_file(
    mocker: MockerFixture, tmp_path: Path, mistake: str, expected_message: str
) -> None:
    """Tests that a missing or malformed variable tolerances file fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    variable_tolerances_path = tmp_path / "variable_tolerances.json"
    if mistake == "missing_file":
        variable_tolerances_path.unlink()
    else:
        write_json_file(variable_tolerances_path, {VARIABLE_TOLERANCES_KEY: {"A.y": {TOLERANCE_KEY: -1}}})
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match=expected_message):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()


def test_validate_comparison_configuration_invalid_domain_tolerance(mocker: MockerFixture, tmp_path: Path) -> None:
    """Tests that a domain tolerance that is not valid for its tolerance type fails the validation."""
    _, add_error = patch_output_manager(mocker)
    path_sets = make_validation_path_sets(tmp_path)
    path_sets[0] = path_sets[0]._replace(tolerance=2.5, tolerance_type=ToleranceType.SIGNIFICANT_DIGITS)
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(
        ValueError, match=r"tolerance '2.5' with tolerance_type 'significant_digits' for Animal is not valid"
    ):
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)
    add_error.assert_called_once()


def test_validate_comparison_configuration_reports_skipped_variable_names(
    mocker: MockerFixture, tmp_path: Path
) -> None:
    """Tests that a warning says the variable names were not checked when an expected results file cannot be loaded."""
    patch_output_manager(mocker)
    add_warning = mocker.patch("RUFAS.e2e_test_results_handler.OutputManager.add_warning")
    path_sets = make_validation_path_sets(tmp_path, ["A.typo"])
    (tmp_path / "e2e_json_feed_filter.json").unlink()
    mocker.patch.object(E2ETestResultsHandler, "_get_test_result_paths", return_value=path_sets)

    with pytest.raises(ValueError, match="could not be loaded") as error:
        E2ETestResultsHandler.validate_comparison_configuration(VALIDATION_OUTPUT_PREFIX, None, tmp_path, True)

    assert "A.typo" not in str(error.value)
    add_warning.assert_called_once()
    assert "were not checked" in add_warning.call_args.args[1]
