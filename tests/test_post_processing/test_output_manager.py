import csv
import json
import logging
from collections import Counter
from copy import deepcopy
from io import StringIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, call

import numpy as np
import pytest
from pytest import CaptureFixture
from pytest_mock import MockerFixture

from RUFAS.post_processing.file_manager import DISCLAIMER_MESSAGE, FileManager
from RUFAS.post_processing.output_config_validator import OutputConfigValidator
from RUFAS.post_processing.output_manager import OutputManager
from RUFAS.post_processing.pool_manager import PoolManager
from RUFAS.post_processing.report_generator import ReportGenerator
from RUFAS.post_processing.rufas_logger import RufasContextFilter, RufasLogFormatter, get_log_level, get_logger
from RUFAS.post_processing.shared_data_types import POOL_ELEMENT_TYPE, LogVerbosity
from RUFAS.rufas_time import RufasTime
from RUFAS.units import MeasurementUnits
from RUFAS.util import Utility

MODULE = "RUFAS.post_processing.output_manager"

STANDARD_FILTER_PREFIXES = {"csv": "csv_", "graph": "graph_", "json": "json_", "report": "report_"}
E2E_FILTER_PREFIXES = {"json": "e2e_json_", "comparison": "e2e_comparison_"}

FILTERS_DIR = Path("dummy/filters")
REPORT_DIR = Path("dummy/reports")
GRAPHICS_DIR = Path("dummy/graphics")
CSV_DIR = Path("dummy/CSVs")
JSON_DIR = Path("dummy/JSONs")

STARTUP_ARGUMENTS: dict[str, Any] = {
    "verbosity": LogVerbosity.LOGS,
    "exclude_info_maps": True,
    "output_directory": Path("dummy/output"),
    "clear_output_directory": False,
    "chunkification": False,
    "max_memory_usage_percent": 80,
    "max_memory_usage": 1024,
    "save_chunk_threshold_call_count": 500,
    "variables_file_path": Path("dummy/variables.json"),
    "output_prefix": "dummy_prefix",
    "task_id": "dummy_task",
    "is_end_to_end_testing_run": False,
}


@pytest.fixture
def output_manager(monkeypatch: pytest.MonkeyPatch) -> OutputManager:
    """Returns a new OutputManager for each test, so that tests do not share the state of the singleton."""
    monkeypatch.delattr(OutputManager, "instance", raising=False)
    monkeypatch.setattr(OutputManager, "_OutputManager__instance", None)
    return OutputManager()


@pytest.fixture
def mock_logger(mocker: MockerFixture) -> MagicMock:
    """Mocks the module-level logger."""
    logger: MagicMock = mocker.patch(f"{MODULE}.logger")
    return logger


@pytest.fixture
def mock_file_manager(output_manager: OutputManager, mocker: MockerFixture) -> MagicMock:
    """Replaces the FileManager of the OutputManager with a mock that checks the signature of every call."""
    file_manager: MagicMock = mocker.patch.object(output_manager, "file_manager", autospec=True)
    return file_manager


@pytest.fixture
def mock_pool_manager(output_manager: OutputManager, mocker: MockerFixture) -> MagicMock:
    """Replaces the PoolManager of the OutputManager with a mock that checks the signature of every call."""
    pool_manager: MagicMock = mocker.patch.object(output_manager, "pool_manager", autospec=True)
    pool_manager.chunkification = False
    return pool_manager


@pytest.fixture
def mock_report_generator(mocker: MockerFixture) -> MagicMock:
    """Mocks a ReportGenerator that checks the signature of every call and holds one report."""
    report_generator: MagicMock = mocker.create_autospec(ReportGenerator, instance=True)
    report_generator.reports = {"dummy_report": {"values": [1, 2]}}
    return report_generator


@pytest.fixture
def variables_pool() -> dict[str, POOL_ELEMENT_TYPE]:
    """A variables pool with a variable that has info maps, a variable holding dictionaries, and a plain variable."""
    return {
        "Animal.milk": {
            "info_maps": [{"simulation_day": 0}, {"simulation_day": 1}, {"simulation_day": 2}],
            "values": [10.0, 20.0, 30.0],
            "is_daily_variable": True,
        },
        "Animal.herd": {"values": [{"cows": 1, "heifers": 4}, {"cows": 2, "heifers": 5}, {"cows": 3, "heifers": 6}]},
        "Manure.volume": {"values": [0.5, 1.5, 2.5]},
    }


def expected_info_map(function_name: str, **extra: Any) -> dict[str, Any]:
    """Returns the info map that an OutputManager without a metadata prefix attaches to a log of the given function."""
    return {"class": "OutputManager", "function": function_name, "metadata_prefix": ""} | extra


def assert_logged(mock_logger: MagicMock, expected_logs: list[tuple[int, str, str, dict[str, Any]]]) -> None:
    """
    Checks that an OutputManager without a metadata prefix sent exactly the given logs to the logger, in order.

    Each expected log is a tuple of the logging level, log name, message, and info map.
    """
    assert mock_logger.mock_calls == [
        call.log(
            level,
            message,
            extra={"rufas_log_name": name, "rufas_info_map": info_map, "rufas_metadata_prefix": ""},
        )
        for level, name, message, info_map in expected_logs
    ]


def test_output_manager_singleton(output_manager: OutputManager) -> None:
    """Tests that OutputManager() returns the existing instance without initializing it again."""
    output_manager.set_metadata_prefix("dummy_prefix")

    second_output_manager = OutputManager()

    assert second_output_manager is output_manager
    assert second_output_manager.file_manager.metadata_prefix == "dummy_prefix"


def test_output_manager_init(output_manager: OutputManager) -> None:
    """Tests the state of a newly created OutputManager."""
    assert output_manager.is_end_to_end_testing_run is False
    assert output_manager.is_first_post_processing is True
    assert output_manager._exclude_info_maps_flag is False
    assert output_manager.time is None
    assert isinstance(output_manager.file_manager, FileManager)
    assert output_manager.file_manager.metadata_prefix == ""
    assert output_manager.file_manager.supported_filter_types_prefixes == STANDARD_FILTER_PREFIXES
    assert isinstance(output_manager.pool_manager, PoolManager)
    assert output_manager.pool_manager.file_manager is output_manager.file_manager
    assert output_manager.pool_manager.time is None
    assert output_manager.pool_manager.exclude_info_maps is False
    assert isinstance(output_manager.output_config_validator, OutputConfigValidator)


def test_pool_manager_reads_time_from_output_manager(output_manager: OutputManager, mocker: MockerFixture) -> None:
    """Tests that the PoolManager sees the time object that is assigned to the OutputManager after it was created."""
    mock_time = mocker.MagicMock(spec=RufasTime)

    output_manager.time = mock_time

    assert output_manager.pool_manager.time is mock_time


@pytest.mark.parametrize(
    "is_end_to_end_testing_run, expected_prefixes",
    [(True, E2E_FILTER_PREFIXES), (False, STANDARD_FILTER_PREFIXES)],
)
def test_filter_prefixes(
    output_manager: OutputManager, is_end_to_end_testing_run: bool, expected_prefixes: dict[str, str]
) -> None:
    """Tests that _filter_prefixes returns the filter prefixes supported by the current type of run."""
    output_manager.is_end_to_end_testing_run = is_end_to_end_testing_run

    assert output_manager._filter_prefixes == expected_prefixes


def test_info_map(output_manager: OutputManager) -> None:
    """Tests that _info_map returns the class, function, and current metadata prefix, plus any extra context."""
    output_manager.set_metadata_prefix("dummy_prefix")

    assert output_manager._info_map("dummy_function") == {
        "class": "OutputManager",
        "function": "dummy_function",
        "metadata_prefix": "dummy_prefix",
    }
    assert output_manager._info_map("dummy_function", filter_file="csv_file.json", filter_by_exclusion=True) == {
        "class": "OutputManager",
        "function": "dummy_function",
        "metadata_prefix": "dummy_prefix",
        "filter_file": "csv_file.json",
        "filter_by_exclusion": True,
    }


@pytest.mark.parametrize(
    "clear_output_directory, chunkification, is_end_to_end_testing_run, expected_prefixes",
    [
        (False, False, False, STANDARD_FILTER_PREFIXES),
        (True, False, False, STANDARD_FILTER_PREFIXES),
        (False, True, False, STANDARD_FILTER_PREFIXES),
        (False, False, True, E2E_FILTER_PREFIXES),
        (True, True, True, E2E_FILTER_PREFIXES),
    ],
)
def test_run_startup_sequence(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_pool_manager: MagicMock,
    mocker: MockerFixture,
    clear_output_directory: bool,
    chunkification: bool,
    is_end_to_end_testing_run: bool,
    expected_prefixes: dict[str, str],
) -> None:
    """Tests that run_startup_sequence sets up the OutputManager, its FileManager and PoolManager, and the logger."""
    mock_configure_logging = mocker.patch(f"{MODULE}.configure_logging", autospec=True)
    arguments: dict[str, Any] = {
        **STARTUP_ARGUMENTS,
        "clear_output_directory": clear_output_directory,
        "chunkification": chunkification,
        "is_end_to_end_testing_run": is_end_to_end_testing_run,
    }
    output_directory = arguments["output_directory"]

    output_manager.run_startup_sequence(**arguments)

    assert output_manager._info_map("dummy_function")["metadata_prefix"] == "dummy_prefix"
    assert output_manager._exclude_info_maps_flag is True
    assert output_manager.is_end_to_end_testing_run is is_end_to_end_testing_run
    assert mock_file_manager.supported_filter_types_prefixes == expected_prefixes
    mock_file_manager.create_directory.assert_called_once_with(output_directory)
    mock_configure_logging.assert_called_once_with(
        log_directory=output_directory,
        log_level=get_log_level(LogVerbosity.LOGS),
        output_prefix="dummy_prefix",
        metadata_prefix="dummy_prefix",
    )
    mock_pool_manager.flush_pools.assert_called_once_with()
    if clear_output_directory:
        mock_file_manager.clear_output_dir.assert_called_once_with(arguments["variables_file_path"], output_directory)
    else:
        mock_file_manager.clear_output_dir.assert_not_called()
    if chunkification:
        mock_pool_manager.setup_pool_overflow_control.assert_called_once_with(output_directory, 80, 1024, 500)
    else:
        mock_pool_manager.setup_pool_overflow_control.assert_not_called()


@pytest.mark.parametrize(
    "verbosity, expected_output",
    [
        (LogVerbosity.NONE, ""),
        (LogVerbosity.CREDITS, "Starting task: dummy_task (dummy_prefix)\n"),
        (LogVerbosity.ERRORS, "Starting task: dummy_task (dummy_prefix)\n"),
        (LogVerbosity.WARNINGS, "Starting task: dummy_task (dummy_prefix)\n"),
        (LogVerbosity.LOGS, "Starting task: dummy_task (dummy_prefix)\n"),
    ],
)
def test_run_startup_sequence_verbosity(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_pool_manager: MagicMock,
    mocker: MockerFixture,
    capsys: CaptureFixture[str],
    verbosity: LogVerbosity,
    expected_output: str,
) -> None:
    """Tests that run_startup_sequence prints the task unless the verbosity is NONE, and sets the console log level."""
    mock_configure_logging = mocker.patch(f"{MODULE}.configure_logging", autospec=True)

    arguments: dict[str, Any] = {**STARTUP_ARGUMENTS, "verbosity": verbosity}

    output_manager.run_startup_sequence(**arguments)

    assert capsys.readouterr().out == expected_output
    mock_configure_logging.assert_called_once_with(
        log_directory=STARTUP_ARGUMENTS["output_directory"],
        log_level=get_log_level(verbosity),
        output_prefix="dummy_prefix",
        metadata_prefix="dummy_prefix",
    )


def test_set_metadata_prefix(output_manager: OutputManager) -> None:
    """Tests that set_metadata_prefix changes the prefix used by the OutputManager and read by its FileManager."""
    assert output_manager._info_map("dummy_function")["metadata_prefix"] == ""
    assert output_manager.file_manager.metadata_prefix == ""

    output_manager.set_metadata_prefix("dummy_prefix")

    assert output_manager._info_map("dummy_function")["metadata_prefix"] == "dummy_prefix"
    assert output_manager.file_manager.metadata_prefix == "dummy_prefix"


def test_set_exclude_info_maps_flag(output_manager: OutputManager) -> None:
    """Tests that set_exclude_info_maps_flag changes the flag of the OutputManager that its PoolManager reads."""
    output_manager.set_exclude_info_maps_flag(True)

    assert output_manager._exclude_info_maps_flag is True
    assert output_manager.pool_manager.exclude_info_maps is True

    output_manager.set_exclude_info_maps_flag(False)

    assert output_manager._exclude_info_maps_flag is False
    assert output_manager.pool_manager.exclude_info_maps is False


@pytest.mark.parametrize("exclude_info_maps", [True, False])
def test_save_results_routes_filtered_pools(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_logger: MagicMock,
    mocker: MockerFixture,
    exclude_info_maps: bool,
) -> None:
    """Tests that save_results filters the pool for each filter of each filter file and routes it to be saved."""
    first_filter = {"name": "first", "filters": ["A.*"]}
    second_filter = {"name": "second", "filters": ["B.*"]}
    third_filter = {"filters": ["C.*"]}
    filter_files: dict[str, tuple[list[dict[str, Any]], str | None]] = {
        "csv_file.json": ([first_filter, second_filter], "landscape"),
        "json_file.txt": ([third_filter], None),
    }
    mock_list_filter_files_in_dir = mocker.patch.object(
        output_manager, "_list_filter_files_in_dir", autospec=True, return_value=list(filter_files)
    )
    mock_file_manager.load_filter_file_content.side_effect = lambda path: filter_files[path.name]
    filtered_pool = {"A.x": {"info_maps": [{"units": "kg"}], "values": [1]}}
    mock_filter_variables_pool = mocker.patch.object(
        output_manager, "filter_variables_pool", autospec=True, return_value=filtered_pool
    )
    mock_route_save_functions = mocker.patch.object(output_manager, "_route_save_functions", autospec=True)
    expected_pool = {"A.x": {"values": [1]}} if exclude_info_maps else filtered_pool

    output_manager.save_results(FILTERS_DIR, exclude_info_maps, True, REPORT_DIR, GRAPHICS_DIR, CSV_DIR, JSON_DIR)

    mock_list_filter_files_in_dir.assert_called_once_with(FILTERS_DIR)
    assert mock_file_manager.mock_calls == [
        call.load_filter_file_content(FILTERS_DIR / "csv_file.json"),
        call.load_filter_file_content(FILTERS_DIR / "json_file.txt"),
    ]
    assert mock_filter_variables_pool.call_args_list == [call(first_filter), call(second_filter), call(third_filter)]
    assert mock_route_save_functions.call_args_list == [
        call("csv_file.json", expected_pool, True, first_filter, JSON_DIR, GRAPHICS_DIR, CSV_DIR, "landscape"),
        call("csv_file.json", expected_pool, True, second_filter, JSON_DIR, GRAPHICS_DIR, CSV_DIR, "landscape"),
        call("json_file.txt", expected_pool, True, third_filter, JSON_DIR, GRAPHICS_DIR, CSV_DIR, None),
    ]
    assert_logged(
        mock_logger,
        [
            (
                logging.INFO,
                "Exclude info-maps flag set",
                f"exclude_info_maps flag set to {exclude_info_maps}",
                expected_info_map("save_results"),
            )
        ],
    )


def test_save_results_skips_invalid_filters(
    output_manager: OutputManager, mock_file_manager: MagicMock, mock_logger: MagicMock, mocker: MockerFixture
) -> None:
    """Tests that save_results logs an error for a filter it cannot parse and still processes the other filters."""
    invalid_filter = {"name": "invalid", "title": "dummy_title"}
    cross_reference_filter = {"name": "derived", "cross_references": ["dummy_report.*"]}
    valid_filter = {"name": "valid", "filters": ["A.*"]}
    mocker.patch.object(output_manager, "_list_filter_files_in_dir", autospec=True, return_value=["csv_file.json"])
    mock_file_manager.load_filter_file_content.return_value = (
        [invalid_filter, "not a filter", cross_reference_filter, valid_filter],
        None,
    )
    filtered_pool = {"A.x": {"values": [1]}}
    mock_filter_variables_pool = mocker.patch.object(
        output_manager, "filter_variables_pool", autospec=True, return_value=filtered_pool
    )
    mock_route_save_functions = mocker.patch.object(output_manager, "_route_save_functions", autospec=True)
    parsing_error_message = (
        "Could not parse filter_name={filter_name} in filter_file='csv_file.json', it has to have JSON blobs and have "
        "`filters` entry. The `filters` can only be skipped if `cross_references` entry is present and the purpose is "
        "to generate a derived report."
    )

    output_manager.save_results(FILTERS_DIR, False, False, REPORT_DIR, GRAPHICS_DIR, CSV_DIR, JSON_DIR)

    mock_filter_variables_pool.assert_called_once_with(valid_filter)
    assert mock_route_save_functions.call_args_list == [
        call("csv_file.json", {}, False, cross_reference_filter, JSON_DIR, GRAPHICS_DIR, CSV_DIR, None),
        call("csv_file.json", filtered_pool, False, valid_filter, JSON_DIR, GRAPHICS_DIR, CSV_DIR, None),
    ]
    assert_logged(
        mock_logger,
        [
            (
                logging.INFO,
                "Exclude info-maps flag set",
                "exclude_info_maps flag set to False",
                expected_info_map("save_results"),
            ),
            (
                logging.ERROR,
                "Filter parsing error",
                parsing_error_message.format(filter_name="'invalid'"),
                expected_info_map("_is_valid_filter_content", filter_file="csv_file.json"),
            ),
            (
                logging.ERROR,
                "Filter parsing error",
                parsing_error_message.format(filter_name="None"),
                expected_info_map("_is_valid_filter_content", filter_file="csv_file.json"),
            ),
        ],
    )


@pytest.mark.parametrize("chunkification", [True, False])
def test_save_results_loads_saved_pool_chunks(
    output_manager: OutputManager, mock_pool_manager: MagicMock, mocker: MockerFixture, chunkification: bool
) -> None:
    """Tests that save_results saves the last pool chunk and loads all saved chunks when chunkification is on."""
    mock_pool_manager.chunkification = chunkification
    mocker.patch.object(output_manager, "_list_filter_files_in_dir", autospec=True, return_value=[])

    output_manager.save_results(FILTERS_DIR, False, False, REPORT_DIR, GRAPHICS_DIR, CSV_DIR, JSON_DIR)

    expected_calls = [call.save_current_variable_pool(), call.load_saved_pools()] if chunkification else []
    assert mock_pool_manager.mock_calls == expected_calls


def test_save_results_generates_and_saves_reports(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_report_generator: MagicMock,
    mock_logger: MagicMock,
    mocker: MockerFixture,
) -> None:
    """Tests that save_results generates a report for each filter of a report file and saves the reports per file."""
    rounded_filter = {"filters": ["A.*"], "data_significant_digits": 2}
    derived_filter = {"name": "derived", "cross_references": ["dummy_report.*"]}
    plain_filter = {"name": "plain", "filters": ["B.*"]}
    filter_files: dict[str, tuple[list[dict[str, Any]], str | None]] = {
        "report_first.json": ([rounded_filter, derived_filter], "portrait"),
        "report_second.txt": ([plain_filter], None),
    }
    mocker.patch.object(output_manager, "_list_filter_files_in_dir", autospec=True, return_value=list(filter_files))
    mock_file_manager.load_filter_file_content.side_effect = lambda path: filter_files[path.name]
    filtered_pool = {"A.x": {"info_maps": [{"units": "kg"}], "values": [1]}}
    mocker.patch.object(output_manager, "filter_variables_pool", autospec=True, return_value=filtered_pool)
    mock_report_generator_class = mocker.patch(
        f"{MODULE}.ReportGenerator", autospec=True, return_value=mock_report_generator
    )
    mock_generate_report = mocker.patch.object(output_manager, "_generate_report", autospec=True)
    mock_save_reports = mocker.patch.object(output_manager, "_save_reports", autospec=True)
    mock_route_save_functions = mocker.patch.object(output_manager, "_route_save_functions", autospec=True)
    output_manager.time = mocker.MagicMock(spec=RufasTime)

    output_manager.save_results(FILTERS_DIR, True, True, REPORT_DIR, GRAPHICS_DIR, CSV_DIR, JSON_DIR)

    mock_report_generator_class.assert_called_once_with(time=output_manager.time)
    assert mock_generate_report.call_args_list == [
        call(mock_report_generator, rounded_filter, {"A.x": {"values": [1]}}, GRAPHICS_DIR, True),
        call(mock_report_generator, derived_filter, {}, GRAPHICS_DIR, True),
        call(mock_report_generator, plain_filter, {"A.x": {"values": [1]}}, GRAPHICS_DIR, True),
    ]
    assert mock_save_reports.call_args_list == [
        call(mock_report_generator, REPORT_DIR, "report_first.json", "portrait", ["derived"], ["report_first"]),
        call(mock_report_generator, REPORT_DIR, "report_second.txt", None, [], []),
    ]
    mock_route_save_functions.assert_not_called()
    assert_logged(
        mock_logger,
        [
            (
                logging.INFO,
                "Exclude info-maps flag set",
                "exclude_info_maps flag set to True",
                expected_info_map("save_results"),
            ),
            (
                logging.INFO,
                "Init report generation",
                "Generating report for file: report_first.json",
                expected_info_map("save_results", **{"filter file": "report_first.json"}),
            ),
            (
                logging.INFO,
                "Init report generation",
                "Generating report for file: report_second.txt",
                expected_info_map("save_results", **{"filter file": "report_second.txt"}),
            ),
        ],
    )


def test_save_results_without_generated_reports(
    output_manager: OutputManager, mock_file_manager: MagicMock, mock_report_generator: MagicMock, mocker: MockerFixture
) -> None:
    """Tests that save_results does not save reports for a report file that produced no reports."""
    mock_report_generator.reports = {}
    mocker.patch(f"{MODULE}.ReportGenerator", autospec=True, return_value=mock_report_generator)
    mocker.patch.object(output_manager, "_list_filter_files_in_dir", autospec=True, return_value=["report_file.json"])
    mock_file_manager.load_filter_file_content.return_value = ([{"name": "invalid"}], "portrait")
    mock_generate_report = mocker.patch.object(output_manager, "_generate_report", autospec=True)
    mock_save_reports = mocker.patch.object(output_manager, "_save_reports", autospec=True)

    output_manager.save_results(FILTERS_DIR, False, False, REPORT_DIR, GRAPHICS_DIR, CSV_DIR, JSON_DIR)

    mock_generate_report.assert_not_called()
    mock_save_reports.assert_not_called()


@pytest.mark.parametrize(
    "filter_content",
    [
        {"filters": ["A.*"]},
        {"cross_references": ["dummy_report.*"]},
        {"name": "dummy_name", "filters": [], "cross_references": []},
    ],
)
def test_is_valid_filter_content(
    output_manager: OutputManager, mock_logger: MagicMock, filter_content: dict[str, Any]
) -> None:
    """Tests that _is_valid_filter_content accepts a dictionary with a filters or cross_references entry."""
    assert output_manager._is_valid_filter_content(filter_content, "csv_file.json") is True
    assert_logged(mock_logger, [])


@pytest.mark.parametrize(
    "filter_content, expected_filter_name",
    [
        ({"name": "dummy_name", "title": "dummy_title"}, "'dummy_name'"),
        ({}, "None"),
        ("A.*", "None"),
        (["A.*"], "None"),
        (None, "None"),
    ],
)
def test_is_valid_filter_content_invalid(
    output_manager: OutputManager, mock_logger: MagicMock, filter_content: Any, expected_filter_name: str
) -> None:
    """Tests that _is_valid_filter_content rejects any other filter content and logs an error naming the filter."""
    assert output_manager._is_valid_filter_content(filter_content, "csv_file.json") is False
    assert_logged(
        mock_logger,
        [
            (
                logging.ERROR,
                "Filter parsing error",
                f"Could not parse filter_name={expected_filter_name} in filter_file='csv_file.json', it has to have "
                "JSON blobs and have `filters` entry. The `filters` can only be skipped if `cross_references` entry "
                "is present and the purpose is to generate a derived report.",
                expected_info_map("_is_valid_filter_content", filter_file="csv_file.json"),
            )
        ],
    )


@pytest.mark.parametrize(
    "filter_content",
    [
        {"name": "dummy_report", "filters": ["A.*"]},
        {"name": "dummy_report", "filters": ["A.*"], "graph_details": {}},
        {"name": "dummy_report", "filters": ["A.*"], "graph_details": None},
    ],
)
def test_generate_report(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_report_generator: MagicMock,
    filter_content: dict[str, Any],
) -> None:
    """Tests that _generate_report passes a filter without graph details to the report generator as it is."""
    filtered_pool = {"A.x": {"values": [1]}}

    output_manager._generate_report(mock_report_generator, filter_content, filtered_pool, GRAPHICS_DIR, True)

    mock_report_generator.generate_report.assert_called_once_with(filter_content, filtered_pool)
    assert mock_report_generator.generate_report.call_args.args[0] is filter_content
    mock_file_manager.create_directory.assert_not_called()


@pytest.mark.parametrize("produce_graphics", [True, False])
def test_generate_report_with_graph_details(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_report_generator: MagicMock,
    produce_graphics: bool,
) -> None:
    """Tests that _generate_report adds the graphics settings of the run to a copy of the filter's graph details."""
    output_manager.set_metadata_prefix("dummy_prefix")
    filter_content = {"name": "dummy_report", "filters": ["A.*"], "graph_details": {"type": "plot"}}
    original_filter_content = deepcopy(filter_content)
    filtered_pool = {"A.x": {"values": [1]}}

    output_manager._generate_report(
        mock_report_generator, filter_content, filtered_pool, GRAPHICS_DIR, produce_graphics
    )

    mock_report_generator.generate_report.assert_called_once_with(
        {
            "name": "dummy_report",
            "filters": ["A.*"],
            "graph_details": {
                "type": "plot",
                "graphics_dir": GRAPHICS_DIR,
                "produce_graphics": produce_graphics,
                "metadata_prefix": "dummy_prefix",
            },
        },
        filtered_pool,
    )
    assert filter_content == original_filter_content
    mock_file_manager.create_directory.assert_called_once_with(GRAPHICS_DIR)


def test_get_report_names_with_option(output_manager: OutputManager) -> None:
    """Tests that _get_report_names_with_option names the reports with the option, in the order they were given."""
    report_contents: list[dict[str, Any]] = [
        {"name": "first", "cross_references": ["dummy_report.*"]},
        {"name": "second", "filters": ["A.*"]},
        {"cross_references": ["dummy_report.*"], "data_significant_digits": 2},
        {"name": 4, "cross_references": []},
    ]

    assert output_manager._get_report_names_with_option(report_contents, "cross_references", "default_name") == [
        "first",
        "default_name",
        "4",
    ]
    assert output_manager._get_report_names_with_option(report_contents, "data_significant_digits", "default_name") == [
        "default_name"
    ]
    assert output_manager._get_report_names_with_option(report_contents, "graph_details", "default_name") == []
    assert output_manager._get_report_names_with_option([], "cross_references", "default_name") == []


@pytest.mark.parametrize(
    "cross_ref_reports, limited_significant_digits_reports, expected_warning",
    [
        ([], [], None),
        (["first"], [], None),
        ([], ["second"], None),
        (
            ["first", "second"],
            ["second", "third"],
            "Reports generated have both cross references and data significant digits. Significant digits were "
            "limited for the following reports: 'second', 'third'. Results may be affected for the following "
            "cross-referenced reports: 'first', 'second'.",
        ),
    ],
)
def test_save_reports(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_report_generator: MagicMock,
    mock_logger: MagicMock,
    cross_ref_reports: list[str],
    limited_significant_digits_reports: list[str],
    expected_warning: str | None,
) -> None:
    """Tests that _save_reports saves the reports of a filter file to one CSV file and clears them afterwards."""
    reports = mock_report_generator.reports
    mock_file_manager.generate_file_name.return_value = "dummy_file_name.csv"

    output_manager._save_reports(
        mock_report_generator,
        REPORT_DIR,
        "report_file.json",
        "landscape",
        cross_ref_reports,
        limited_significant_digits_reports,
    )

    assert mock_file_manager.mock_calls == [
        call.create_directory(REPORT_DIR),
        call.generate_file_name("report_file.json", "csv"),
        call.dict_to_file_csv(reports, REPORT_DIR / "dummy_file_name.csv", "landscape"),
    ]
    mock_report_generator.clear_reports.assert_called_once_with()
    expected_logs = (
        []
        if expected_warning is None
        else [
            (
                logging.WARNING,
                "Report generation warning",
                expected_warning,
                expected_info_map("_save_reports", filter_file="report_file.json"),
            )
        ]
    )
    assert_logged(mock_logger, expected_logs)


@pytest.mark.parametrize(
    "filter_file, is_end_to_end_testing_run, is_first_post_processing, expected_route",
    [
        # Filter files of a regular run
        ("json_file.json", False, True, "json"),
        ("json_file.json", False, False, None),
        ("csv_file.json", False, True, "csv"),
        ("csv_file.txt", False, False, "csv"),
        ("graph_file.json", False, True, "graph"),
        ("graph_file.json", False, False, "graph"),
        ("report_file.json", False, True, None),
        ("e2e_json_file.json", False, True, None),
        ("e2e_comparison_file.json", False, False, None),
        # Filter files of an end-to-end testing run
        ("e2e_json_file.json", True, True, "json"),
        ("e2e_json_file.json", True, False, None),
        ("e2e_comparison_file.json", True, True, None),
        ("e2e_comparison_file.json", True, False, "json"),
        ("json_file.json", True, True, None),
        ("csv_file.json", True, True, None),
        ("graph_file.json", True, False, None),
    ],
)
def test_route_save_functions(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mocker: MockerFixture,
    filter_file: str,
    is_end_to_end_testing_run: bool,
    is_first_post_processing: bool,
    expected_route: str | None,
) -> None:
    """Tests that _route_save_functions saves the filtered pool in the format given by the filter file's prefix."""
    output_manager.is_end_to_end_testing_run = is_end_to_end_testing_run
    output_manager.is_first_post_processing = is_first_post_processing
    mock_generate_graph = mocker.patch.object(output_manager, "_generate_graph", autospec=True)
    mock_file_manager.generate_file_name.return_value = "dummy_file_name.csv"
    filtered_pool = {"A.x": {"values": [1.5]}}
    filter_content = {"name": "dummy_filter", "filters": ["A.*"]}
    expected_file_manager_calls = {
        "json": [
            call.create_directory(JSON_DIR),
            call.save_to_json(filter_file, JSON_DIR, filtered_pool, filter_content),
        ],
        "csv": [
            call.create_directory(CSV_DIR),
            call.generate_file_name(f"saved_variables_{filter_file}", "csv"),
            call.dict_to_file_csv(filtered_pool, CSV_DIR / "dummy_file_name.csv", "landscape"),
        ],
        "graph": [call.create_directory(GRAPHICS_DIR)],
        None: [],
    }

    output_manager._route_save_functions(
        filter_file, filtered_pool, True, filter_content, JSON_DIR, GRAPHICS_DIR, CSV_DIR, "landscape"
    )

    assert mock_file_manager.mock_calls == expected_file_manager_calls[expected_route]
    if expected_route == "graph":
        mock_generate_graph.assert_called_once_with(filter_file, filtered_pool, filter_content, GRAPHICS_DIR, True)
    else:
        mock_generate_graph.assert_not_called()


@pytest.mark.parametrize("data_significant_digits", [2, "2"])
def test_route_save_functions_rounds_values(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_logger: MagicMock,
    data_significant_digits: int | str,
) -> None:
    """Tests that _route_save_functions rounds the numeric values of a copy of the pool when the filter asks for it."""
    filtered_pool: dict[str, Any] = {
        "A.x": {"info_maps": [{"units": "kg"}], "values": [1.23456, 2.0]},
        "A.name": {"values": ["dummy_name"]},
        "A.not_a_pool_element": 1.23456,
    }
    original_filtered_pool = deepcopy(filtered_pool)
    filter_content = {"filters": ["A.*"], "data_significant_digits": data_significant_digits}

    output_manager._route_save_functions(
        "json_file.json", filtered_pool, True, filter_content, JSON_DIR, GRAPHICS_DIR, CSV_DIR, None
    )

    mock_file_manager.save_to_json.assert_called_once_with(
        "json_file.json",
        JSON_DIR,
        {
            "A.x": {"info_maps": [{"units": "kg"}], "values": [1.23, 2.0]},
            "A.name": {"values": ["dummy_name"]},
            "A.not_a_pool_element": 1.23456,
        },
        filter_content,
    )
    assert filtered_pool == original_filtered_pool
    assert_logged(
        mock_logger,
        [
            (
                logging.INFO,
                "Rounding values",
                "Rounded values to 2 significant digits",
                expected_info_map("_route_save_functions", filter_file="json_file.json"),
            )
        ],
    )


def test_generate_graph(output_manager: OutputManager, mock_logger: MagicMock, mocker: MockerFixture) -> None:
    """Tests that _generate_graph generates the graph with a GraphGenerator set up for the current run."""
    mock_graph_generator_class = mocker.patch(f"{MODULE}.GraphGenerator", autospec=True)
    output_manager.time = mocker.MagicMock(spec=RufasTime)
    output_manager.set_metadata_prefix("dummy_prefix")
    filtered_pool = {"A.x": {"values": [1, 2]}}
    filter_content = {"filters": ["A.*"], "type": "plot"}

    output_manager._generate_graph("graph_file.json", filtered_pool, filter_content, GRAPHICS_DIR, True)

    mock_graph_generator_class.assert_called_once_with(output_manager.time, "dummy_prefix")
    mock_graph_generator_class.return_value.generate_graph.assert_called_once_with(
        filtered_pool, filter_content, "graph_file.json", GRAPHICS_DIR, True
    )
    mock_logger.log.assert_not_called()


def test_generate_graph_graphics_disabled(
    output_manager: OutputManager, mock_logger: MagicMock, mocker: MockerFixture
) -> None:
    """Tests that _generate_graph logs a warning instead of generating a graph when graphics are disabled."""
    mock_graph_generator_class = mocker.patch(f"{MODULE}.GraphGenerator", autospec=True)

    output_manager._generate_graph(
        "graph_file.json", {"A.x": {"values": [1, 2]}}, {"filters": ["A.*"]}, GRAPHICS_DIR, False
    )

    mock_graph_generator_class.assert_not_called()
    assert_logged(
        mock_logger,
        [
            (
                logging.WARNING,
                "No graphics warning",
                "Graphic generation is disabled, skipping filter_file='graph_file.json'",
                expected_info_map("_generate_graph", filter_file="graph_file.json"),
            )
        ],
    )


def test_generate_graph_logs_exception(
    output_manager: OutputManager, mock_logger: MagicMock, mocker: MockerFixture
) -> None:
    """Tests that _generate_graph logs an error instead of raising when the graph cannot be generated."""
    mock_graph_generator_class = mocker.patch(f"{MODULE}.GraphGenerator", autospec=True)
    mock_graph_generator_class.return_value.generate_graph.side_effect = ValueError("dummy error")

    output_manager._generate_graph(
        "graph_file.json", {"A.x": {"values": [1, 2]}}, {"filters": ["A.*"]}, GRAPHICS_DIR, True
    )

    assert_logged(
        mock_logger,
        [
            (
                logging.ERROR,
                "Graph generation exception",
                "dummy error",
                expected_info_map("_generate_graph", filter_file="graph_file.json"),
            )
        ],
    )


@pytest.mark.parametrize(
    "is_end_to_end_testing_run, filter_file, filter_type, expected",
    [
        (False, "json_file.json", "json", True),
        (False, "csv_file.json", "json", False),
        (False, "file_json_.json", "json", False),
        (False, "e2e_json_file.json", "json", False),
        (False, "e2e_comparison_file.json", "comparison", False),
        (False, "unknown_file.json", "unknown", False),
        (True, "e2e_json_file.json", "json", True),
        (True, "json_file.json", "json", False),
        (True, "e2e_comparison_file.json", "comparison", True),
        (True, "report_file.json", "report", False),
    ],
)
def test_has_filter_prefix(
    output_manager: OutputManager, is_end_to_end_testing_run: bool, filter_file: str, filter_type: str, expected: bool
) -> None:
    """Tests that _has_filter_prefix only accepts the prefix of a filter type supported by the current type of run."""
    output_manager.is_end_to_end_testing_run = is_end_to_end_testing_run

    assert output_manager._has_filter_prefix(filter_file, filter_type) is expected


@pytest.mark.parametrize("exclude_info_maps, format_option", [(False, "verbose"), (True, "basic")])
def test_dump_all_nondata_pools(
    output_manager: OutputManager,
    mock_file_manager: MagicMock,
    mock_pool_manager: MagicMock,
    exclude_info_maps: bool,
    format_option: str,
) -> None:
    """Tests that dump_all_nondata_pools dumps the variable names and their usage counts to the given directory."""
    path = Path("dummy/path")

    output_manager.dump_all_nondata_pools(path, exclude_info_maps, format_option)

    assert mock_file_manager.mock_calls == [call.create_directory(path)]
    assert mock_pool_manager.mock_calls == [
        call.dump_variable_names_and_contexts(path, exclude_info_maps, format_option),
        call.report_variables_usage_counts(path),
    ]


def test_load_saved_output_pools(
    output_manager: OutputManager, mock_pool_manager: MagicMock, mock_logger: MagicMock
) -> None:
    """Tests that load_saved_output_pools replaces the variables pool with the saved pools and sets the prefix."""
    saved_pools: list[tuple[str | None, Path] | dict[str, Any]] = [
        ("first", Path("dummy/first.json")),
        {"prefix": "second", "path": "dummy/second.json"},
    ]

    output_manager.load_saved_output_pools(saved_pools)

    assert mock_pool_manager.mock_calls == [
        call.flush_pools(),
        call.load_multiple_variables_pools_from_files(saved_pools),
    ]
    assert output_manager.file_manager.metadata_prefix == "reload"
    assert_logged(mock_logger, [])


def test_load_saved_output_pools_without_saved_pools(
    output_manager: OutputManager, mock_pool_manager: MagicMock, mock_logger: MagicMock
) -> None:
    """Tests that load_saved_output_pools only logs a warning when no saved pools are given."""
    output_manager.load_saved_output_pools([])

    assert mock_pool_manager.mock_calls == []
    assert output_manager.file_manager.metadata_prefix == ""
    assert_logged(
        mock_logger,
        [
            (
                logging.WARNING,
                "No saved pools provided",
                "load_saved_output_pools was enabled, but no saved_output_pools were supplied.",
                expected_info_map("load_saved_output_pools"),
            )
        ],
    )


def test_save_variables_pool_to_directory(
    output_manager: OutputManager, mock_file_manager: MagicMock, mock_pool_manager: MagicMock
) -> None:
    """Tests that save_variables_pool_to_directory saves the pool to a saved_pool JSON file and returns its path."""
    mock_file_manager.generate_file_name.return_value = "dummy_file_name.json"
    directory = Path("dummy/saved_pools")

    saved_pool_file_path = output_manager.save_variables_pool_to_directory(directory)

    assert saved_pool_file_path == directory / "dummy_file_name.json"
    assert mock_file_manager.mock_calls == [
        call.create_directory(directory),
        call.generate_file_name("saved_pool", "json"),
    ]
    assert mock_pool_manager.mock_calls == [call.save_variable_pool_to_file(directory / "dummy_file_name.json")]


@pytest.mark.parametrize(
    "failed_e2e_groups, expected_failed_e2e_groups, expected_open_lot_result",
    [
        (None, [], "n/a"),
        ([], [], "n/a"),
        (["open_lot"], ["open_lot"], "not run (task failed)"),
    ],
)
def test_summarize_e2e_test_results(
    output_manager: OutputManager,
    mocker: MockerFixture,
    failed_e2e_groups: list[str] | None,
    expected_failed_e2e_groups: list[str],
    expected_open_lot_result: str,
) -> None:
    """Tests that summarize_e2e_test_results gathers the result of each module from the comparison files of a task."""
    mock_read_e2e_comparison_files = mocker.patch.object(
        output_manager.file_manager,
        "read_e2e_comparison_files",
        autospec=True,
        return_value={
            "freestall": [
                {
                    "DISCLAIMER": "dummy disclaimer",
                    "Animal.comparison": {"values": [True]},
                    "crop_and_soil.comparison": {"values": [False]},
                },
                {"manure.comparison": {"values": [True, False]}},
            ],
        },
    )
    mock_print_e2e_results_summary = mocker.patch.object(output_manager, "_print_e2e_results_summary", autospec=True)
    json_output_directory = Path("dummy/JSONs")
    output_prefixes = ["freestall", "open_lot"]
    e2e_random_seeds = {"freestall": [42, 51], "open_lot": [42]}

    output_manager.summarize_e2e_test_results(
        json_output_directory, output_prefixes, e2e_random_seeds, failed_e2e_groups
    )

    mock_read_e2e_comparison_files.assert_called_once_with(
        json_output_directory, output_prefixes, expected_failed_e2e_groups
    )
    mock_print_e2e_results_summary.assert_called_once_with(
        {
            "freestall": {"Animal": True, "CropAndSoil": False, "Manure": True, "Feed": "n/a"},
            "open_lot": {
                "Animal": expected_open_lot_result,
                "CropAndSoil": expected_open_lot_result,
                "Manure": expected_open_lot_result,
                "Feed": expected_open_lot_result,
            },
        },
        e2e_random_seeds,
    )


def test_print_e2e_results_summary(output_manager: OutputManager, capsys: CaptureFixture[str]) -> None:
    """Tests that _print_e2e_results_summary prints the result of each module and the random seeds of each task."""
    e2e_results_summary: dict[str, dict[str, bool | str]] = {
        "freestall": {"Animal": True, "CropAndSoil": False, "Manure": "n/a"},
        "open_lot": {"Animal": "not run (task failed)"},
        "tie_stall": {"Feed": True},
    }
    e2e_random_seeds: dict[str, list[int]] = {"freestall": [42, 51], "tie_stall": []}

    output_manager._print_e2e_results_summary(e2e_results_summary, e2e_random_seeds)

    assert capsys.readouterr().out == (
        "\nSummary of e2e results:\n\n"
        "freestall results:\n"
        "  Results averaged across random seeds: 42, 51\n"
        "  Animal: Passing\n"
        "  CropAndSoil: Failing\n"
        "  Manure: n/a\n"
        "\n"
        "open_lot results:\n"
        "  Animal: not run (task failed)\n"
        "\n"
        "tie_stall results:\n"
        "  Feed: Passing\n"
        "\n"
    )


def test_exclude_info_maps(output_manager: OutputManager) -> None:
    """Tests that _exclude_info_maps returns a copy of the pool without info maps and leaves the pool unchanged."""
    pool: dict[str, Any] = {
        "A.x": {"info_maps": [{"units": "kg"}], "values": [1], "is_daily_variable": True},
        "A.y": {"values": [2]},
        "A.not_a_pool_element": 3,
    }
    original_pool = deepcopy(pool)

    assert output_manager._exclude_info_maps(pool) == {
        "A.x": {"values": [1], "is_daily_variable": True},
        "A.y": {"values": [2]},
        "A.not_a_pool_element": 3,
    }
    assert pool == original_pool
    assert output_manager._exclude_info_maps({}) == {}


@pytest.mark.parametrize(
    "filter_content, expected",
    [
        # Without filter patterns, filtering by inclusion selects nothing and filtering by exclusion selects everything
        ({}, {}),
        ({"filters": []}, {}),
        (
            {"filters": [], "filter_by_exclusion": True},
            {
                "Animal.milk": {
                    "info_maps": [{"simulation_day": 0}, {"simulation_day": 1}, {"simulation_day": 2}],
                    "values": [10.0, 20.0, 30.0],
                },
                "Animal.herd": {
                    "values": [{"cows": 1, "heifers": 4}, {"cows": 2, "heifers": 5}, {"cows": 3, "heifers": 6}]
                },
                "Manure.volume": {"values": [0.5, 1.5, 2.5]},
            },
        ),
        # Filter patterns are regular expressions that are searched for in the variable names
        ({"filters": ["no_match"]}, {}),
        ({"filters": ["volume", "volume$"]}, {"Manure.volume": {"values": [0.5, 1.5, 2.5]}}),
        ({"filters": ["^Animal"], "filter_by_exclusion": True}, {"Manure.volume": {"values": [0.5, 1.5, 2.5]}}),
        # Variables holding dictionaries are unpacked when `variables` is given
        ({"filters": ["herd"], "variables": ["cows"]}, {"Animal.herd.cows": {"values": [1, 2, 3]}}),
        (
            {"filters": ["milk", "volume"], "variables": ["cows"], "filter_by_exclusion": True},
            {"Animal.herd.heifers": {"values": [4, 5, 6]}},
        ),
        # Values and info maps are sliced
        (
            {"filters": ["milk"], "slice_start": 1},
            {"Animal.milk": {"info_maps": [{"simulation_day": 1}, {"simulation_day": 2}], "values": [20.0, 30.0]}},
        ),
        (
            {"filters": ["milk"], "slice_end": 2},
            {"Animal.milk": {"info_maps": [{"simulation_day": 0}, {"simulation_day": 1}], "values": [10.0, 20.0]}},
        ),
        (
            {"filters": ["milk", "volume"], "slice_start": 1, "slice_end": 2},
            {
                "Animal.milk": {"info_maps": [{"simulation_day": 1}], "values": [20.0]},
                "Manure.volume": {"values": [1.5]},
            },
        ),
        ({"filters": ["volume"], "slice_start": -1}, {"Manure.volume": {"values": [2.5]}}),
    ],
)
def test_filter_variables_pool(
    output_manager: OutputManager,
    variables_pool: dict[str, POOL_ELEMENT_TYPE],
    filter_content: dict[str, Any],
    expected: dict[str, POOL_ELEMENT_TYPE],
) -> None:
    """Tests that filter_variables_pool selects, unpacks, and slices variables without changing the variables pool."""
    output_manager.pool_manager.variables_pool = variables_pool
    original_variables_pool = deepcopy(variables_pool)

    assert output_manager.filter_variables_pool(filter_content) == expected
    assert output_manager.pool_manager.variables_pool == original_variables_pool


def test_filter_variables_pool_with_multiple_loaded_pools(output_manager: OutputManager) -> None:
    """Tests that filter_variables_pool filters variables by their name prefixed with the name of their loaded pool."""
    output_manager.pool_manager.variables_pool = {
        "first": {"Animal.milk": {"values": [10.0]}, "Manure.volume": {"values": [0.5]}},
        "second": {"Animal.milk": {"values": [20.0]}},
    }

    assert output_manager.filter_variables_pool({"filters": ["milk"]}) == {
        "first.Animal.milk": {"values": [10.0]},
        "second.Animal.milk": {"values": [20.0]},
    }
    assert output_manager.filter_variables_pool({"filters": ["^second"], "filter_by_exclusion": True}) == {
        "first.Animal.milk": {"values": [10.0]},
        "first.Manure.volume": {"values": [0.5]},
    }


@pytest.mark.parametrize(
    "filter_content, expected_filter_name, expected_mode, expected_matches",
    [
        ({"filters": ["milk"]}, "NO NAME FOUND", "inclusion", 1),
        ({"name": "dummy_filter", "filters": ["milk"], "filter_by_exclusion": True}, "dummy_filter", "exclusion", 2),
    ],
)
def test_filter_variables_pool_logs(
    output_manager: OutputManager,
    variables_pool: dict[str, POOL_ELEMENT_TYPE],
    mock_logger: MagicMock,
    filter_content: dict[str, Any],
    expected_filter_name: str,
    expected_mode: str,
    expected_matches: int,
) -> None:
    """Tests that filter_variables_pool logs how it filters and how many variables matched the filter patterns."""
    output_manager.pool_manager.variables_pool = variables_pool
    info_map = expected_info_map(
        "filter_variables_pool",
        filter_name=expected_filter_name,
        filter_by_exclusion=expected_mode == "exclusion",
    )

    output_manager.filter_variables_pool(filter_content)

    assert_logged(
        mock_logger,
        [
            (
                logging.INFO,
                "Filtering variables pool",
                f"Performing filtering by {expected_mode} per filter's contents. filter_name='{expected_filter_name}'",
                info_map,
            ),
            (
                logging.INFO,
                "Num filter pattern matches",
                f"There were {expected_matches} matches for filter pattern(s) in filter_name='{expected_filter_name}'.",
                info_map,
            ),
        ],
    )


def test_filter_variables_pool_records_variables_usage(
    output_manager: OutputManager, variables_pool: dict[str, POOL_ELEMENT_TYPE]
) -> None:
    """Tests that filter_variables_pool counts how often each variable was selected by a filter."""
    output_manager.pool_manager.variables_pool = variables_pool

    output_manager.filter_variables_pool({"filters": ["Animal"]})
    output_manager.filter_variables_pool({"filters": ["milk", "herd"], "variables": ["cows"]})

    assert output_manager.pool_manager._variables_usage_counter == Counter(
        {"Animal.milk": 2, "Animal.herd": 1, "Animal.herd.cows": 1}
    )


def test_filter_variables_pool_expands_data(output_manager: OutputManager, mocker: MockerFixture) -> None:
    """Tests that filter_variables_pool pads the filtered data over the simulation before slicing it."""
    output_manager.pool_manager.variables_pool = {
        "Animal.milk": {
            "info_maps": [{"units": "kg", "simulation_day": 1}, {"units": "kg", "simulation_day": 3}],
            "values": [10.0, 30.0],
        }
    }
    output_manager.time = mocker.MagicMock(spec=RufasTime, simulation_length_days=5)
    filter_content = {"filters": ["milk"], "expand_data": True, "fill_value": 0.0, "slice_start": 1}

    assert output_manager.filter_variables_pool(filter_content) == {
        "Animal.milk": {
            "info_maps": [
                {"units": "kg", "simulation_day": 1},
                {"units": "kg", "simulation_day": 2},
                {"units": "kg", "simulation_day": 3},
                {"units": "kg", "simulation_day": 4},
            ],
            "values": [10.0, 0.0, 30.0, 0.0],
        }
    }


def test_filter_variables_pool_expand_data_without_time(
    output_manager: OutputManager, variables_pool: dict[str, POOL_ELEMENT_TYPE]
) -> None:
    """Tests that filter_variables_pool raises an error when data should be expanded but the time is not set."""
    output_manager.pool_manager.variables_pool = variables_pool

    with pytest.raises(RuntimeError, match="Cannot expand data because OutputManager's 'time' attribute is not"):
        output_manager.filter_variables_pool({"filters": ["milk"], "expand_data": True})


@pytest.mark.parametrize(
    "filter_content",
    [
        {},
        {"fill_value": 0},
        {"use_fill_value_before_start": False},
        {"use_fill_value_in_gaps": False},
        {"use_fill_value_at_end": False},
        {"expand_data_to_observed_range": True},
        {
            "fill_value": 0,
            "use_fill_value_before_start": False,
            "use_fill_value_in_gaps": False,
            "use_fill_value_at_end": False,
            "expand_data_to_observed_range": True,
        },
    ],
)
def test_expand_filtered_data(
    output_manager: OutputManager, mock_logger: MagicMock, mocker: MockerFixture, filter_content: dict[str, Any]
) -> None:
    """Tests that _expand_filtered_data expands the data with the options of the filter and logs the events."""
    default_options = {
        "fill_value": np.nan,
        "use_fill_value_before_start": True,
        "use_fill_value_in_gaps": True,
        "use_fill_value_at_end": True,
        "expand_data_to_observed_range": False,
    }
    expected_options = default_options | filter_content
    results = {"A.x": {"info_maps": [{"units": "kg", "simulation_day": 1}], "values": [1]}}
    expanded_results = {"A.x": {"info_maps": [{"units": "kg", "simulation_day": 0}], "values": [0]}}
    event_info_map = {"class": "Utility", "function": "expand_data_temporally"}
    expansion_events = [{"warning": "dummy_warning", "message": "dummy message", "info_map": event_info_map}]
    mock_expand_data_temporally = mocker.patch.object(
        Utility, "expand_data_temporally", autospec=True, return_value=(expanded_results, expansion_events)
    )
    output_manager.time = mocker.MagicMock(spec=RufasTime, simulation_length_days=5)

    assert output_manager._expand_filtered_data(results, filter_content, "dummy_filter") is expanded_results

    mock_expand_data_temporally.assert_called_once_with(results, simulation_length=5, **expected_options)
    assert_logged(mock_logger, [(logging.WARNING, "dummy_warning", "dummy message", event_info_map)])


def test_expand_filtered_data_without_time(output_manager: OutputManager) -> None:
    """Tests that _expand_filtered_data raises an error when the time of the OutputManager is not set."""
    with pytest.raises(
        RuntimeError, match="Cannot expand data because OutputManager's 'time' attribute is not initialized."
    ):
        output_manager._expand_filtered_data({"A.x": {"values": [1]}}, {}, "dummy_filter")


@pytest.mark.parametrize(
    "results, expected_error",
    [
        ({}, "Data Expansion error: Cannot fill empty dataset."),
        ({"A.x": {"values": [1]}}, "Data Expansion error: Variable 'A.x' has no info maps."),
    ],
)
def test_expand_filtered_data_logs_expansion_error(
    output_manager: OutputManager,
    mock_logger: MagicMock,
    mocker: MockerFixture,
    results: dict[str, POOL_ELEMENT_TYPE],
    expected_error: str,
) -> None:
    """Tests that _expand_filtered_data logs an error and returns the data as it is when it cannot be expanded."""
    output_manager.time = mocker.MagicMock(spec=RufasTime, simulation_length_days=5)

    assert output_manager._expand_filtered_data(results, {}, "dummy_filter") is results

    assert_logged(
        mock_logger,
        [
            (
                logging.ERROR,
                f"Error {expected_error} raised when padding data",
                "Unable to pad data for variables gathered for filter_name='dummy_filter'.",
                expected_info_map("_expand_filtered_data", filter_name="dummy_filter"),
            )
        ],
    )


def test_log_event_pool(output_manager: OutputManager, mock_logger: MagicMock) -> None:
    """Tests that _log_event_pool logs each event at the level given by its event key."""
    info_map = {"class": "Utility", "function": "expand_data_temporally"}
    event_pool: list[dict[str, Any]] = [
        {"log": "dummy_log", "message": "dummy log message", "info_map": info_map},
        {"warning": "dummy_warning", "message": "dummy warning message", "info_map": info_map},
        {"error": "dummy_error", "message": "dummy error message", "info_map": info_map},
        {"log": "event without message and info map"},
        {"warning": 1, "message": 2, "info_map": None},
        {"log": "dummy_log", "error": "dummy_error", "message": "an error takes priority over a log"},
    ]

    output_manager._log_event_pool(event_pool)

    assert_logged(
        mock_logger,
        [
            (logging.INFO, "dummy_log", "dummy log message", info_map),
            (logging.WARNING, "dummy_warning", "dummy warning message", info_map),
            (logging.ERROR, "dummy_error", "dummy error message", info_map),
            (logging.INFO, "event without message and info map", "", {}),
            (logging.WARNING, "1", "2", {}),
            (logging.ERROR, "dummy_error", "an error takes priority over a log", {}),
        ],
    )


def test_log_event_pool_unsupported_event(output_manager: OutputManager, mock_logger: MagicMock) -> None:
    """Tests that _log_event_pool logs a warning for an event without a supported key and keeps logging."""
    event_pool = [
        {"debug": "dummy_debug", "message": "dummy debug message"},
        {"log": "dummy_log", "message": "dummy log message"},
    ]

    output_manager._log_event_pool(event_pool)

    assert_logged(
        mock_logger,
        [
            (
                logging.WARNING,
                "Unsupported event key for output manager",
                "Valid event keys are ['error', 'warning', 'log']. "
                "Given event contains the keys ['debug', 'message']",
                expected_info_map("_log_event_pool"),
            ),
            (logging.INFO, "dummy_log", "dummy log message", {}),
        ],
    )


@pytest.mark.parametrize(
    "selected_variables, filter_by_exclusion, expected, expected_usage",
    [
        # Without selected variables, dictionaries are not unpacked
        (
            None,
            False,
            {
                "A.plain": {"info_maps": [{"units": "kg"}], "values": [1.0, 2.0]},
                "A.mixed": {"values": [{"a": 1}, 2]},
                "A.dicts": {"info_maps": [{"units": {"a": "kg", "b": "g"}}], "values": [{"a": 1, "b": 2}, {"a": 3}]},
            },
            {"A.plain": 1, "A.mixed": 1, "A.dicts": 1},
        ),
        # Selected variables are regular expressions searched for in the keys of the dictionaries
        (
            ["a"],
            False,
            {
                "A.plain": {"info_maps": [{"units": "kg"}], "values": [1.0, 2.0]},
                "A.mixed": {"values": [{"a": 1}, 2]},
                "A.dicts.a": {"info_maps": [{"units": {"a": "kg", "b": "g"}}], "values": [1, 3]},
            },
            {"A.plain": 1, "A.mixed": 1, "A.dicts.a": 1},
        ),
        (
            ["a"],
            True,
            {
                "A.plain": {"info_maps": [{"units": "kg"}], "values": [1.0, 2.0]},
                "A.mixed": {"values": [{"a": 1}, 2]},
                "A.dicts.b": {"info_maps": [{"units": {"a": "kg", "b": "g"}}], "values": [2]},
            },
            {"A.plain": 1, "A.mixed": 1, "A.dicts.b": 1},
        ),
        (
            ["^(a|b)$"],
            False,
            {
                "A.plain": {"info_maps": [{"units": "kg"}], "values": [1.0, 2.0]},
                "A.mixed": {"values": [{"a": 1}, 2]},
                "A.dicts.a": {"info_maps": [{"units": {"a": "kg", "b": "g"}}], "values": [1, 3]},
                "A.dicts.b": {"info_maps": [{"units": {"a": "kg", "b": "g"}}], "values": [2]},
            },
            {"A.plain": 1, "A.mixed": 1, "A.dicts.a": 1, "A.dicts.b": 1},
        ),
        (
            [],
            False,
            {
                "A.plain": {"info_maps": [{"units": "kg"}], "values": [1.0, 2.0]},
                "A.mixed": {"values": [{"a": 1}, 2]},
            },
            {"A.plain": 1, "A.mixed": 1},
        ),
    ],
)
def test_parse_filtered_variables(
    output_manager: OutputManager,
    mock_logger: MagicMock,
    selected_variables: list[str] | None,
    filter_by_exclusion: bool,
    expected: dict[str, POOL_ELEMENT_TYPE],
    expected_usage: dict[str, int],
) -> None:
    """Tests that _parse_filtered_variables unpacks the selected keys of variables that only hold dictionaries."""
    filtered_pool: dict[str, POOL_ELEMENT_TYPE] = {
        "A.plain": {"info_maps": [{"units": "kg"}], "values": [1.0, 2.0], "is_daily_variable": True},
        "A.mixed": {"info_maps": [], "values": [{"a": 1}, 2]},
        "A.dicts": {"info_maps": [{"units": {"a": "kg", "b": "g"}}], "values": [{"a": 1, "b": 2}, {"a": 3}]},
    }
    original_filtered_pool = deepcopy(filtered_pool)

    result = output_manager._parse_filtered_variables(
        filtered_pool, selected_variables, "dummy_filter", filter_by_exclusion
    )

    assert result == expected
    assert filtered_pool == original_filtered_pool
    assert output_manager.pool_manager._variables_usage_counter == Counter(expected_usage)
    assert_logged(mock_logger, [])


def test_parse_filtered_variables_merges_variables_with_the_same_name(output_manager: OutputManager) -> None:
    """Tests that _parse_filtered_variables merges unpacked variables that end up with the same name."""
    filtered_pool: dict[str, POOL_ELEMENT_TYPE] = {
        "A.b": {"info_maps": [{"units": {"c": "kg"}}], "values": [{"c": 1}, {"c": 2}]},
        "A": {"info_maps": [{"units": {"b.c": "g"}}], "values": [{"b.c": 3}]},
    }
    original_filtered_pool = deepcopy(filtered_pool)

    result = output_manager._parse_filtered_variables(filtered_pool, ["c"], "dummy_filter", False)

    assert result == {
        "A.b.c": {"info_maps": [{"units": {"c": "kg"}}, {"units": {"b.c": "g"}}], "values": [1, 2, 3]},
    }
    assert filtered_pool == original_filtered_pool
    assert output_manager.pool_manager._variables_usage_counter == Counter({"A.b.c": 2})


@pytest.mark.parametrize("selected_variables", ["a", {"a": True}, ("a",)])
def test_parse_filtered_variables_invalid_selected_variables(
    output_manager: OutputManager, mock_logger: MagicMock, selected_variables: Any
) -> None:
    """Tests that _parse_filtered_variables logs an error and leaves out a variable that it cannot unpack."""
    filtered_pool: dict[str, POOL_ELEMENT_TYPE] = {
        "A.dicts": {"values": [{"a": 1}]},
        "A.plain": {"values": [1.0]},
    }

    result = output_manager._parse_filtered_variables(filtered_pool, selected_variables, "dummy_filter", False)

    assert result == {"A.plain": {"values": [1.0]}}
    assert output_manager.pool_manager._variables_usage_counter == Counter({"A.plain": 1})
    assert_logged(
        mock_logger,
        [
            (
                logging.ERROR,
                "Unpacking pool error",
                "Unable to unpack key='A.dicts' in the data pool, need a valid `variables` entry for this entry."
                f"is_data_in_dict=True, selected_variables={selected_variables!r}, see Wiki for proper setup details.",
                expected_info_map("_parse_filtered_variables", filter_name="dummy_filter", filter_by_exclusion=False),
            )
        ],
    )


def test_list_filter_files_in_dir(output_manager: OutputManager, mock_logger: MagicMock, tmp_path: Path) -> None:
    """Tests that _list_filter_files_in_dir lists the txt and JSON files with a supported filter prefix."""
    supported_filter_files = ["csv_file.txt", "graph_file.json", "json_file.json", "report_file.txt"]
    ignored_files = ["csv_file.csv", "notes.md", "json_file"]
    for file_name in [*supported_filter_files, *ignored_files, "e2e_json_file.json"]:
        (tmp_path / file_name).write_text("dummy content")

    filter_files = output_manager._list_filter_files_in_dir(tmp_path)

    assert sorted(filter_files) == supported_filter_files
    info_map = expected_info_map("_list_filter_files_in_dir")
    assert_logged(
        mock_logger,
        [
            (logging.INFO, "Search path for filenames attempt", f"Attempting to search in {tmp_path}.", info_map),
            (
                logging.WARNING,
                "Invalid filter file prefix",
                "e2e_json_file.json prefix is not in ['csv_', 'graph_', 'json_', 'report_']",
                info_map,
            ),
            (
                logging.INFO,
                "Search path for filenames success",
                f"Successfully searched in {tmp_path} and found 4 filter files.",
                info_map,
            ),
        ],
    )


def test_list_filter_files_in_dir_end_to_end_testing_run(
    output_manager: OutputManager, mock_logger: MagicMock, tmp_path: Path
) -> None:
    """Tests that _list_filter_files_in_dir only lists end-to-end testing filter files in an end-to-end testing run."""
    output_manager.is_end_to_end_testing_run = True
    for file_name in ["e2e_json_file.json", "e2e_comparison_file.json", "json_file.json"]:
        (tmp_path / file_name).write_text("dummy content")

    filter_files = output_manager._list_filter_files_in_dir(tmp_path)

    assert sorted(filter_files) == ["e2e_comparison_file.json", "e2e_json_file.json"]
    info_map = expected_info_map("_list_filter_files_in_dir")
    assert_logged(
        mock_logger,
        [
            (logging.INFO, "Search path for filenames attempt", f"Attempting to search in {tmp_path}.", info_map),
            (
                logging.WARNING,
                "Invalid filter file prefix",
                "json_file.json prefix is not in ['e2e_json_', 'e2e_comparison_']",
                info_map,
            ),
            (
                logging.INFO,
                "Search path for filenames success",
                f"Successfully searched in {tmp_path} and found 2 filter files.",
                info_map,
            ),
        ],
    )


def test_list_filter_files_in_dir_skips_e2e_configuration_files(
    output_manager: OutputManager, mock_logger: MagicMock, tmp_path: Path
) -> None:
    """Tests that _list_filter_files_in_dir skips must-change and accepted ranges files without a warning."""
    for file_name in ["json_file.json", "freestall_must_change_variables.json", "freestall_accepted_ranges.json"]:
        (tmp_path / file_name).write_text("{}")

    filter_files = output_manager._list_filter_files_in_dir(tmp_path)

    assert filter_files == ["json_file.json"]
    mock_logger.log.assert_called_with(
        logging.INFO,
        f"Successfully searched in {tmp_path} and found 1 filter files.",
        extra={
            "rufas_log_name": "Search path for filenames success",
            "rufas_info_map": expected_info_map("_list_filter_files_in_dir"),
            "rufas_metadata_prefix": "",
        },
    )
    assert mock_logger.log.call_count == 2


def test_list_filter_files_in_dir_not_a_directory(
    output_manager: OutputManager, mock_logger: MagicMock, tmp_path: Path
) -> None:
    """Tests that _list_filter_files_in_dir raises an error when the path is not an existing directory."""
    file_path = tmp_path / "json_file.json"
    file_path.write_text("{}")

    for path in [tmp_path / "missing_directory", file_path]:
        with pytest.raises(NotADirectoryError, match=f"The specified path {path} must be a valid directory"):
            output_manager._list_filter_files_in_dir(path)


@pytest.mark.parametrize(
    "method_name, expected_level",
    [("add_log", logging.INFO), ("add_warning", logging.WARNING), ("add_error", logging.ERROR)],
)
def test_add_log_warning_and_error(
    output_manager: OutputManager, mock_logger: MagicMock, method_name: str, expected_level: int
) -> None:
    """Tests that add_log, add_warning, and add_error send the message to the logger at their own level."""
    output_manager.set_metadata_prefix("dummy_prefix")
    info_map = {"class": "DummyClass", "function": "dummy_function"}

    getattr(output_manager, method_name)("dummy_name", "dummy message", info_map)

    assert mock_logger.mock_calls == [
        call.log(
            expected_level,
            "dummy message",
            extra={
                "rufas_log_name": "dummy_name",
                "rufas_info_map": info_map,
                "rufas_metadata_prefix": "dummy_prefix",
            },
        )
    ]


@pytest.mark.parametrize(
    "info_map, expected_logged_info_map",
    [(None, {}), ({}, {}), ({"class": "DummyClass"}, {"class": "DummyClass"})],
)
def test_log(
    output_manager: OutputManager,
    mock_logger: MagicMock,
    info_map: dict[str, Any] | None,
    expected_logged_info_map: dict[str, Any],
) -> None:
    """Tests that _log sends the log name, info map, and metadata prefix along with the message."""
    output_manager._log(logging.WARNING, "dummy_name", "dummy message", info_map)

    assert_logged(mock_logger, [(logging.WARNING, "dummy_name", "dummy message", expected_logged_info_map)])


def test_log_is_formatted_by_rufas_logger(output_manager: OutputManager) -> None:
    """Tests that a log of the OutputManager passes the RuFaS log filter and is formatted by the RuFaS formatter."""
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RufasContextFilter())
    handler.setFormatter(RufasLogFormatter())
    module_logger = get_logger(MODULE)
    module_logger.addHandler(handler)
    output_manager.set_metadata_prefix("dummy_prefix")

    try:
        output_manager.add_error("dummy_name", "dummy message", {})
    finally:
        module_logger.removeHandler(handler)

    assert stream.getvalue().endswith("[ERROR][dummy_prefix] dummy_name: dummy message\n")


def test_save_results_writes_requested_files(
    output_manager: OutputManager, tmp_path: Path, mocker: MockerFixture
) -> None:
    """Tests save_results with a real FileManager, PoolManager, and ReportGenerator writing to a directory."""
    mocker.patch.object(Utility, "get_timestamp", autospec=True, return_value="timestamp")
    output_manager.set_metadata_prefix("prefix")
    output_manager.pool_manager.variables_pool = {
        "Animal.milk": {"info_maps": [{"units": "kg"}] * 3, "values": [10.126, 20.251, 30.376]},
        "Animal.herd": {
            "info_maps": [{"units": {"cows": "animals", "heifers": "animals"}}] * 3,
            "values": [{"cows": 1, "heifers": 4}, {"cows": 2, "heifers": 5}, {"cows": 3, "heifers": 6}],
        },
    }
    filters_dir = tmp_path / "filters"
    filters_dir.mkdir()
    filters = {
        "json_milk.json": {"name": "milk", "filters": ["milk"], "data_significant_digits": 1},
        "csv_herd.json": {"filters": ["herd"], "variables": ["cows"]},
        "report_milk.json": {"name": "milk_report", "filters": ["milk"]},
        "graph_milk.json": {"name": "milk_graph", "filters": ["milk"], "type": "plot"},
    }
    for file_name, filter_content in filters.items():
        (filters_dir / file_name).write_text(json.dumps(filter_content))
    output_dir = tmp_path / "output"

    output_manager.save_results(
        filters_dir,
        True,
        False,
        output_dir / "reports",
        output_dir / "graphics",
        output_dir / "CSVs",
        output_dir / "JSONs",
    )

    assert sorted(path.relative_to(output_dir) for path in output_dir.rglob("*") if path.is_file()) == [
        Path("CSVs/prefix_saved_variables_csv_herd.json_timestamp.csv"),
        Path("JSONs/prefix_saved_variables_milk_timestamp.json"),
        Path("reports/prefix_report_milk.json_timestamp.csv"),
    ]
    saved_json = json.loads((output_dir / "JSONs/prefix_saved_variables_milk_timestamp.json").read_text())
    assert saved_json == {"DISCLAIMER": DISCLAIMER_MESSAGE, "Animal.milk": {"values": [10.1, 20.3, 30.4]}}
    with open(output_dir / "CSVs/prefix_saved_variables_csv_herd.json_timestamp.csv", newline="") as csv_file:
        assert [row["Animal.herd.cows"] for row in csv.DictReader(csv_file)] == ["1", "2", "3"]
    with open(output_dir / "reports/prefix_report_milk.json_timestamp.csv", newline="") as report_file:
        report_columns = list(zip(*csv.reader(report_file)))
    assert ("10.126", "20.251", "30.376") in [column[1:] for column in report_columns]
    assert output_manager.pool_manager._variables_usage_counter == Counter({"Animal.milk": 3, "Animal.herd.cows": 1})


def test_save_results_restores_chunked_pool(
    output_manager: OutputManager, tmp_path: Path, mocker: MockerFixture
) -> None:
    """Tests that save_results filters all the variables of a run whose pool was saved to chunk files."""
    mocker.patch(f"{MODULE}.configure_logging", autospec=True)
    mocker.patch.object(Utility, "get_timestamp", autospec=True, return_value="timestamp")
    output_dir = tmp_path / "output"
    arguments: dict[str, Any] = {
        **STARTUP_ARGUMENTS,
        "verbosity": LogVerbosity.NONE,
        "exclude_info_maps": False,
        "output_directory": output_dir,
        "chunkification": True,
        "save_chunk_threshold_call_count": 2,
        "variables_file_path": tmp_path / "variables.json",
        "output_prefix": "prefix",
    }
    output_manager.run_startup_sequence(**arguments)
    info_map = {"class": "Animal", "function": "report", "units": MeasurementUnits.KILOGRAMS}
    for simulation_day in range(5):
        output_manager.pool_manager.add_variable(
            "milk", simulation_day * 10.0, info_map | {"simulation_day": simulation_day}
        )
    filters_dir = tmp_path / "filters"
    filters_dir.mkdir()
    (filters_dir / "json_milk.json").write_text(json.dumps({"name": "milk", "filters": ["milk"]}))

    output_manager.save_results(
        filters_dir,
        False,
        False,
        output_dir / "reports",
        output_dir / "graphics",
        output_dir / "CSVs",
        output_dir / "JSONs",
    )

    assert len(list((output_dir / "saved_pool/prefix_timestamp").iterdir())) == 3
    saved_json = json.loads((output_dir / "JSONs/prefix_saved_variables_milk_timestamp.json").read_text())
    assert saved_json["Animal.report.milk"] == {
        "info_maps": [{"units": "kg", "simulation_day": simulation_day} for simulation_day in range(5)],
        "values": [0.0, 10.0, 20.0, 30.0, 40.0],
    }


def test_saved_variables_pool_can_be_loaded_again(output_manager: OutputManager, tmp_path: Path) -> None:
    """Tests that a pool saved by save_variables_pool_to_directory can be loaded by load_saved_output_pools."""
    variables_pool = {
        "Animal.milk": {"info_maps": [{"units": "kg"}], "values": [10.0], "is_daily_variable": True},
        "Manure.volume": {"info_maps": [{"units": "L"}], "values": [0.5], "is_daily_variable": False},
    }
    output_manager.pool_manager.variables_pool = deepcopy(variables_pool)

    saved_pool_file_path = output_manager.save_variables_pool_to_directory(tmp_path / "saved_pools")
    output_manager.load_saved_output_pools(
        [("first", saved_pool_file_path), {"prefix": "second", "path": str(saved_pool_file_path)}]
    )

    assert saved_pool_file_path.parent == tmp_path / "saved_pools"
    assert output_manager.pool_manager.variables_pool == {"first": variables_pool, "second": variables_pool}
    assert output_manager.filter_variables_pool({"filters": ["^second.*milk"]}) == {
        "second.Animal.milk": {"info_maps": [{"units": "kg"}], "values": [10.0]}
    }


def test_summarize_e2e_test_results_prints_summary_of_comparison_files(
    output_manager: OutputManager, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    """Tests that summarize_e2e_test_results prints the results read from the comparison files of a directory."""
    (tmp_path / "freestall_comparison_animal.json").write_text(
        json.dumps({"DISCLAIMER": DISCLAIMER_MESSAGE, "Animal.comparison": {"values": [True]}})
    )
    (tmp_path / "freestall_comparison_manure.json").write_text(json.dumps({"manure.comparison": {"values": [False]}}))
    (tmp_path / "open_lot_comparison_animal.json").write_text(json.dumps({"Animal.comparison": {"values": [True]}}))

    output_manager.summarize_e2e_test_results(
        tmp_path, ["freestall", "open_lot"], {"freestall": [42, 51]}, ["open_lot"]
    )

    assert capsys.readouterr().out == (
        "\nSummary of e2e results:\n\n"
        "freestall results:\n"
        "  Results averaged across random seeds: 42, 51\n"
        "  Animal: Passing\n"
        "  CropAndSoil: n/a\n"
        "  Manure: Failing\n"
        "  Feed: n/a\n"
        "\n"
        "open_lot results:\n"
        "  Animal: not run (task failed)\n"
        "  CropAndSoil: not run (task failed)\n"
        "  Manure: not run (task failed)\n"
        "  Feed: not run (task failed)\n"
        "\n"
    )
