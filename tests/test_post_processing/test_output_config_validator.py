from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, call

import pytest
from pytest_mock import MockerFixture

from RUFAS.post_processing.file_manager import FileManager
from RUFAS.post_processing.output_config_validator import OutputConfigValidator
from RUFAS.user_constants import UserConstants

MODULE = "RUFAS.post_processing.output_config_validator"
FILTER_NAME = "report_test.json"


@pytest.fixture
def mock_file_manager(mocker: MockerFixture) -> MagicMock:
    file_manager: MagicMock = mocker.MagicMock(spec=FileManager)
    return file_manager


@pytest.fixture
def mock_lister(mocker: MockerFixture) -> MagicMock:
    lister: MagicMock = mocker.MagicMock(return_value=[])
    return lister


@pytest.fixture
def validator(mock_file_manager: MagicMock, mock_lister: MagicMock) -> OutputConfigValidator:
    return OutputConfigValidator(mock_file_manager, filter_files_lister=mock_lister)


@pytest.fixture
def mock_logger(mocker: MockerFixture) -> MagicMock:
    mocked: MagicMock = mocker.patch(f"{MODULE}.logger")
    return mocked


def error_names(mock_logger: MagicMock) -> list[str]:
    """Returns the ``rufas_log_name`` of every error logged."""
    return [c.kwargs["extra"]["rufas_log_name"] for c in mock_logger.error.call_args_list]


def test_init(mock_file_manager: MagicMock, mock_lister: MagicMock) -> None:
    """Unit test for the __init__ method of OutputConfigValidator."""
    validator = OutputConfigValidator(mock_file_manager, filter_files_lister=mock_lister)

    assert validator.file_manager is mock_file_manager
    assert validator._filter_files_lister is mock_lister


# --- validate_filter_content ---


def test_validate_filter_content_routes_by_prefix(
    validator: OutputConfigValidator,
    mock_file_manager: MagicMock,
    mock_lister: MagicMock,
    mock_logger: MagicMock,
    mocker: MockerFixture,
) -> None:
    """Each filter file is dispatched to the validator matching its prefix; txt files are skipped."""
    mock_lister.return_value = [
        "graph_a.json",
        "csv_b.json",
        "json_c.json",
        "report_d.json",
        "report_e.txt",
    ]
    contents = {
        "graph_a.json": [{"g": 1}],
        "csv_b.json": [{"c": 1}],
        "json_c.json": [{"j": 1}],
        "report_d.json": [{"r": 1}, {"r": 2}],
    }
    mock_file_manager.load_filter_file_content.side_effect = lambda path: (contents[path.name], None)
    graph = mocker.patch.object(validator, "validate_graph_details")
    csv = mocker.patch.object(validator, "validate_csv_filters")
    json_ = mocker.patch.object(validator, "validate_json_filters")
    report = mocker.patch.object(validator, "validate_report_filters")
    dir_path = Path("filters")

    validator.validate_filter_content(dir_path)

    mock_lister.assert_called_once_with(dir_path)
    assert [c.args[0] for c in mock_file_manager.load_filter_file_content.call_args_list] == [
        dir_path / name for name in contents
    ]
    graph.assert_called_once_with({"g": 1}, "graph_report", "graph_a.json")
    csv.assert_called_once_with({"c": 1}, "csv_b.json")
    json_.assert_called_once_with({"j": 1}, "json_c.json")
    assert report.call_args_list == [call({"r": 1}, "report_d.json"), call({"r": 2}, "report_d.json")]
    mock_logger.info.assert_called_once()
    assert mock_logger.info.call_args.kwargs["extra"]["rufas_log_name"] == "Filter validations skipped"


def test_validate_filter_content_end_to_end(tmp_path: Path, mock_logger: MagicMock) -> None:
    """Validates real filter files on disk using a real FileManager."""
    (tmp_path / "report_ok.json").write_text('{"name": "r", "filters": ["a.*"], "vertical_aggregation": "sum"}')
    (tmp_path / "csv_bad.json").write_text('{"filters": ["a"], "direction": "sideways"}')
    file_manager = FileManager(metadata_prefix_getter=lambda: "", supported_prefixes={})
    validator = OutputConfigValidator(
        file_manager, filter_files_lister=lambda path: sorted(p.name for p in path.iterdir())
    )

    validator.validate_filter_content(tmp_path)

    assert error_names(mock_logger) == ["Invalid report direction"]


# --- validate_json_filters ---


def test_validate_json_filters_valid(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_json_filters({"name": "x", "filters": ["a"], "variables": ["b"]}, FILTER_NAME)

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("content", [["not", "dict"], {"name": "missing filters"}])
def test_validate_json_filters_unparsable(
    validator: OutputConfigValidator, mock_logger: MagicMock, content: Any
) -> None:
    validator.validate_json_filters(content, FILTER_NAME)

    assert error_names(mock_logger) == ["JSON filter parsing error"]


def test_validate_json_filters_unknown_and_bad_values(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_json_filters({"name": 1, "filters": "a", "direction": "portrait"}, FILTER_NAME)

    assert sorted(error_names(mock_logger)) == [
        "Invalid report filter data type",
        "Invalid report filter data type",
        "Unknown key in JSON filter",
    ]


# --- validate_csv_filters ---


def test_validate_csv_filters_valid(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_csv_filters({"name": "x", "filters": ["a"], "direction": "landscape"}, "csv_x.json")

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("content", ["not a dict", {"direction": "portrait"}])
def test_validate_csv_filters_unparsable(
    validator: OutputConfigValidator, mock_logger: MagicMock, content: Any
) -> None:
    validator.validate_csv_filters(content, "csv_x.json")

    assert error_names(mock_logger) == ["CSV parsing error"]


def test_validate_csv_filters_unknown_key(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_csv_filters({"filters": ["a"], "variables": ["b"]}, "csv_x.json")

    assert error_names(mock_logger) == ["Unknown key in CSV filter"]


# --- validate_report_filters ---


def test_validate_report_filters_valid_full(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    content = {
        "name": "report",
        "filters": ["a.*"],
        "variables": ["a"],
        "filter_by_exclusion": False,
        "constants": {"X": 1.5},
        "vertical_aggregation": "sum",
        "horizontal_aggregation": "average",
        "horizontal_first": True,
        "horizontal_order": ["a"],
        "slice_start": 0,
        "slice_end": 10,
        "graph_and_report": True,
        "graph_details": {"type": "plot", "filters": ["a"]},
        "expand_data": True,
        "use_fill_value_in_gaps": True,
        "use_fill_value_at_end": True,
        "display_units": True,
        "simplify_units": False,
        "data_significant_digits": 3,
        "direction": "portrait",
        "use_name": True,
        "use_verbose_report_name": False,
        "expand_data_to_observed_range": True,
        "use_fill_value_before_start": False,
        "omit_none_values": False,
        "fill_value": None,
    }

    validator.validate_report_filters(content, FILTER_NAME)

    mock_logger.error.assert_not_called()


def test_validate_report_filters_cross_references_only(
    validator: OutputConfigValidator, mock_logger: MagicMock
) -> None:
    validator.validate_report_filters({"name": "derived", "cross_references": ["r1", "r2"]}, FILTER_NAME)

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("content", [{"name": "neither"}, ["list"], None])
def test_validate_report_filters_unparsable(
    validator: OutputConfigValidator, mock_logger: MagicMock, content: Any
) -> None:
    validator.validate_report_filters(content, FILTER_NAME)

    assert error_names(mock_logger) == ["Report filter parsing error"]


def test_validate_report_filters_unknown_key(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_report_filters({"filters": ["a"], "bogus": 1}, FILTER_NAME)

    assert error_names(mock_logger) == ["Unknown key in report filter"]


def test_validate_report_filters_dispatches_validators(validator: OutputConfigValidator, mocker: MockerFixture) -> None:
    """Values are forwarded to the right validator with the key and filter name."""
    list_validator = mocker.patch.object(validator, "validate_list_of_strings")
    direction_validator = mocker.patch.object(validator, "validate_direction")

    validator.validate_report_filters({"filters": ["a"], "direction": "portrait"}, FILTER_NAME)

    list_validator.assert_called_once_with(["a"], "filters", FILTER_NAME)
    direction_validator.assert_called_once_with("portrait", "direction", FILTER_NAME)


@pytest.mark.parametrize(
    "content",
    [
        {"filters": ["a"], "omit_none_values": True},
        {"filters": ["a"], "omit_none_values": True, "vertical_aggregation": "sum", "horizontal_aggregation": "sum"},
        {"filters": ["a"], "omit_none_values": True, "horizontal_aggregation": "sum"},
    ],
)
def test_validate_report_filters_omit_none_values_invalid(
    validator: OutputConfigValidator, mock_logger: MagicMock, content: dict[str, Any]
) -> None:
    with pytest.raises(ValueError, match="omit_none_values"):
        validator.validate_report_filters(content, FILTER_NAME)

    assert "Invalid report filter configuration" in error_names(mock_logger)


def test_validate_report_filters_omit_none_values_valid(
    validator: OutputConfigValidator, mock_logger: MagicMock
) -> None:
    validator.validate_report_filters(
        {"filters": ["a"], "omit_none_values": True, "vertical_aggregation": "sum"}, FILTER_NAME
    )

    mock_logger.error.assert_not_called()


# --- validate_filter_constant_content ---


def test_validate_filter_constant_content(
    validator: OutputConfigValidator,
    mock_file_manager: MagicMock,
    mock_lister: MagicMock,
    mock_logger: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Changed constants are overwritten with a warning; unchanged and unknown constants are left alone."""
    monkeypatch.setattr(UserConstants, "TEST_CONSTANT_A", 1, raising=False)
    monkeypatch.setattr(UserConstants, "TEST_CONSTANT_B", 2, raising=False)
    mock_lister.return_value = ["report_a.json", "report_b.txt"]
    mock_file_manager.load_filter_file_content.side_effect = [
        ([{"constants": {"TEST_CONSTANT_A": 5, "TEST_CONSTANT_B": 2, "NOT_A_USER_CONSTANT": 3}}], None),
        ([{"filters": ["a"]}], None),
    ]

    validator.validate_filter_constant_content(Path("filters"))

    assert UserConstants.TEST_CONSTANT_A == 5  # type: ignore[attr-defined]
    assert UserConstants.TEST_CONSTANT_B == 2  # type: ignore[attr-defined]
    assert not hasattr(UserConstants, "NOT_A_USER_CONSTANT")
    mock_logger.warning.assert_called_once()
    assert mock_logger.warning.call_args.kwargs["extra"]["rufas_log_name"] == "UserConstants overwritten"
    assert mock_file_manager.load_filter_file_content.call_count == 2


# --- validate_direction ---


@pytest.mark.parametrize("value", ["portrait", "landscape"])
def test_validate_direction_valid(validator: OutputConfigValidator, mock_logger: MagicMock, value: str) -> None:
    validator.validate_direction(value, "direction", FILTER_NAME)

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("value", ["sideways", "Portrait", None, ["portrait"]])
def test_validate_direction_invalid(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    validator.validate_direction(value, "direction", FILTER_NAME)

    assert error_names(mock_logger) == ["Invalid report direction"]


# --- validate_graph_details ---


def test_validate_graph_details_valid(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    details = {
        "type": "plot",
        "filters": ["a"],
        "variables": ["a"],
        "filter_by_exclusion": False,
        "customization_details": {"title": "t", "grid": True},
        "legend": ["A"],
        "display_units": True,
        "omit_legend_prefix": True,
        "omit_legend_suffix": False,
        "expand_data": True,
        "use_fill_value_in_gaps": True,
        "use_fill_value_before_start": True,
        "use_fill_value_at_end": True,
        "mask_values": False,
        "use_calendar_dates": True,
        "data_significant_digits": 2,
        "title": "Graph",
        "slice_start": 1,
        "slice_end": 5,
        "date_format": "%Y-%m-%d",
        "fill_value": 0,
    }

    validator.validate_graph_details(details, "graph_details", FILTER_NAME)

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("value", ["plot", ["plot"], None])
def test_validate_graph_details_not_dict(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    validator.validate_graph_details(value, "graph_details", FILTER_NAME)

    assert error_names(mock_logger) == ["Incorrect graph filter format"]


def test_validate_graph_details_missing_required_keys(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_graph_details({"title": "T"}, "graph_details", FILTER_NAME)

    assert error_names(mock_logger) == ["Can't plot T data set", "Can't plot T data set"]
    messages = [c.args[0] for c in mock_logger.error.call_args_list]
    assert "'type'" in messages[0] and "'filters'" in messages[1]


def test_validate_graph_details_unknown_key(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_graph_details({"type": "plot", "filters": ["a"], "colour": "red"}, "graph_details", FILTER_NAME)

    assert error_names(mock_logger) == ["Unknown key in graph details"]


@pytest.mark.parametrize("date_format", ["no directives", 5])
def test_validate_graph_details_invalid_date_format(
    validator: OutputConfigValidator, mock_logger: MagicMock, date_format: Any
) -> None:
    validator.validate_graph_details(
        {"type": "plot", "filters": ["a"], "date_format": date_format}, "graph_details", FILTER_NAME
    )

    assert error_names(mock_logger) == ["Invalid date format in graph details"]


def test_validate_graph_details_dispatches_validators(validator: OutputConfigValidator, mocker: MockerFixture) -> None:
    graph_type = mocker.patch.object(validator, "validate_graph_type")
    customization = mocker.patch.object(validator, "validate_customization_details")

    validator.validate_graph_details(
        {"type": "pie", "filters": ["a"], "customization_details": {"dpi": 100}}, "graph_details", FILTER_NAME
    )

    graph_type.assert_called_once_with("pie", "type", FILTER_NAME)
    customization.assert_called_once_with({"dpi": 100}, "customization_details", FILTER_NAME)


# --- validate_type ---


@pytest.mark.parametrize(
    "value, expected",
    [("s", str), (1, int), (True, bool), (1.0, (int, float)), (True, (bool, int))],
)
def test_validate_type_match(
    validator: OutputConfigValidator, mock_logger: MagicMock, value: Any, expected: type | tuple[type, ...]
) -> None:
    validator.validate_type(value, "key", FILTER_NAME, expected=expected, type_label="label")

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize(
    "value, expected",
    [(1, str), ("1", int), (True, int), (False, (int, float)), (1, bool), (None, str)],
)
def test_validate_type_mismatch(
    validator: OutputConfigValidator, mock_logger: MagicMock, value: Any, expected: type | tuple[type, ...]
) -> None:
    validator.validate_type(value, "key", FILTER_NAME, expected=expected, type_label="label")

    assert error_names(mock_logger) == ["Invalid report filter data type"]
    message = mock_logger.error.call_args.args[0]
    assert "'key'" in message and FILTER_NAME in message and "label" in message and str(type(value)) in message


# --- validate_aggregator ---


@pytest.mark.parametrize("value", sorted(OutputConfigValidator.SUPPORTED_AGGREGATORS))
def test_validate_aggregator_valid(validator: OutputConfigValidator, mock_logger: MagicMock, value: str) -> None:
    validator.validate_aggregator(value, "vertical_aggregation", FILTER_NAME)

    mock_logger.error.assert_not_called()


def test_validate_aggregator_unsupported(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    with pytest.raises(ValueError, match="must be one of"):
        validator.validate_aggregator("median", "vertical_aggregation", FILTER_NAME)

    assert error_names(mock_logger) == ["Unsupported aggregator in report filter content"]


@pytest.mark.parametrize("value", [1, ["sum"], None])
def test_validate_aggregator_wrong_type(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    with pytest.raises(ValueError, match="must be one of"):
        validator.validate_aggregator(value, "vertical_aggregation", FILTER_NAME)

    assert error_names(mock_logger) == [
        "Invalid report filter data type",
        "Unsupported aggregator in report filter content",
    ]


# --- validate_list_of_strings ---


@pytest.mark.parametrize("value", [[], ["a"], ["a", "b.*"]])
def test_validate_list_of_strings_valid(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    validator.validate_list_of_strings(value, "filters", FILTER_NAME)

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("value", ["a", ("a",), ["a", 1], None])
def test_validate_list_of_strings_invalid(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    validator.validate_list_of_strings(value, "filters", FILTER_NAME)

    assert error_names(mock_logger) == ["Invalid report filter data type"]


# --- validate_dict_of_numbers ---


@pytest.mark.parametrize("value", [{}, {"a": 1}, {"a": 1.5, "b": -2}])
def test_validate_dict_of_numbers_valid(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    validator.validate_dict_of_numbers(value, "constants", FILTER_NAME)

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("value", [[1], {"a": "1"}, {1: 1}, {"a": True}, {"a": None}])
def test_validate_dict_of_numbers_invalid(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    validator.validate_dict_of_numbers(value, "constants", FILTER_NAME)

    assert error_names(mock_logger) == ["Invalid report filter data type"]


# --- validate_graph_type ---


@pytest.mark.parametrize("value", sorted(OutputConfigValidator.SUPPORTED_GRAPH_TYPES))
def test_validate_graph_type_valid(validator: OutputConfigValidator, mock_logger: MagicMock, value: str) -> None:
    validator.validate_graph_type(value, "type", FILTER_NAME)

    mock_logger.error.assert_not_called()


def test_validate_graph_type_unsupported(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_graph_type("bar3d", "type", FILTER_NAME)

    assert error_names(mock_logger) == ["Unsupported graph type"]


@pytest.mark.parametrize("value", [1, ["plot"], None])
def test_validate_graph_type_wrong_type(validator: OutputConfigValidator, mock_logger: MagicMock, value: Any) -> None:
    validator.validate_graph_type(value, "type", FILTER_NAME)

    assert error_names(mock_logger) == ["Invalid report filter data type"]


# --- validate_customization_details ---


def test_validate_customization_details_valid(validator: OutputConfigValidator, mock_logger: MagicMock) -> None:
    validator.validate_customization_details(
        {option: None for option in OutputConfigValidator.SUPPORTED_CUSTOMIZATION_OPTIONS},
        "customization_details",
        FILTER_NAME,
    )

    mock_logger.error.assert_not_called()


@pytest.mark.parametrize("value", [["title"], "title", None])
def test_validate_customization_details_not_dict(
    validator: OutputConfigValidator, mock_logger: MagicMock, value: Any
) -> None:
    validator.validate_customization_details(value, "customization_details", FILTER_NAME)

    assert error_names(mock_logger) == ["Unsupported customization option type"]


def test_validate_customization_details_unknown_options(
    validator: OutputConfigValidator, mock_logger: MagicMock
) -> None:
    validator.validate_customization_details(
        {"title": "ok", "colour": "red", "font": "x"}, "customization_details", FILTER_NAME
    )

    assert error_names(mock_logger) == ["Unsupported customization option", "Unsupported customization option"]
