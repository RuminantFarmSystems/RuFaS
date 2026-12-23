from importlib.metadata import PackageNotFoundError
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Generator, Type
from unittest.mock import MagicMock, call, patch

from RUFAS.simulation_engine import SimulationType
import pytest
from pytest_mock import MockerFixture
from packaging.version import Version

from RUFAS.data_structures.setup_status_tracker import (
    SetupCheckResult,
    SetupCheckStatus,
)
from RUFAS.input_manager import InputManager
from RUFAS.output_manager import LogVerbosity, OutputManager
from RUFAS.task_manager import (
    EXCLUSIVE_TASK_TYPES,
    MINIMUM_PYTHON_VERSION,
    EnvironmentValidationError,
    TaskManager,
    TaskType,
)
from RUFAS.units import MeasurementUnits
from RUFAS.util import Utility
from RUFAS.e2e_test_results_handler import E2ETestResultsHandler


@pytest.fixture
def mock_output_manager() -> Generator[Any, Any, Any]:
    with patch("RUFAS.task_manager.OutputManager") as mock:
        yield mock


@pytest.fixture
def task_manager(mock_output_manager: MagicMock) -> TaskManager:
    tm = TaskManager()
    tm.output_manager = mock_output_manager
    return tm


@pytest.fixture
def e2e_comparison_args() -> dict[str, Any]:
    """Provide arguments for processing an E2E result group."""
    return {
        "e2e_group": "freestall_e2e",
        "task_id": "E2E comparison 1/1",
        "e2e_runs": [
            {
                "output_prefix": "freestall_e2e_run_1",
                "log_verbosity": LogVerbosity.ERRORS.value,
                "exclude_info_maps": False,
                "chunkification": False,
                "maximum_memory_usage_percent": 80,
                "maximum_memory_usage": 1000,
                "save_chunk_threshold_call_count": 100,
                "convert_variable_table_path": Path("/fake/conversion.json"),
                "filters_directory": Path("/fake/filters"),
                "use_accepted_ranges": False,
                "logs_directory": Path("/fake/logs"),
            }
        ],
    }


@pytest.mark.parametrize(
    "input_str, expected",
    [
        ("Herd Initialization", TaskType.HERD_INITIALIZATION),
        ("simulation single run", TaskType.SIMULATION_SINGLE_RUN),
        ("simulation multi RUN", TaskType.SIMULATION_MULTI_RUN),
        ("sensitivity analysis", TaskType.SENSITIVITY_ANALYSIS),
        ("input data Audit", TaskType.INPUT_DATA_AUDIT),
        ("end to END testing", TaskType.END_TO_END_TESTING),
        ("post_processing", TaskType.POST_PROCESSING),
        ("Compare metadata properties", TaskType.COMPARE_METADATA_PROPERTIES),
        ("data collection app update", TaskType.DATA_COLLECTION_APP_UPDATE),
        ("update e2e test results", TaskType.UPDATE_E2E_TEST_RESULTS),
        ("rufas setup", TaskType.RUFAS_SETUP),
        ("RUFAS_SETUP", TaskType.RUFAS_SETUP),
        ("  RuFaS Setup  ", TaskType.RUFAS_SETUP),
    ],
)
def test_task_type_from_string(input_str: str, expected: TaskType) -> None:
    """Unit test for TaskType.from_string() with valid task types."""
    assert TaskType.from_string(input_str) == expected


def test_invalid_task_type_from_string() -> None:
    """Unit test for TaskType.from_string() with invalid task type"""
    with pytest.raises(ValueError):
        TaskType.from_string("non existing task type")


def test_task_manager_init(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
) -> None:
    """Unit test for TaskManager.__init__()"""
    assert task_manager.output_manager is mock_output_manager


@pytest.mark.parametrize(
    "verbosity, exclude_info_maps, clear_output_directory, produce_graphics, suppress_log_files, "
    "metadata_depth_limit, workers, is_end_to_end_test_task, is_update_end_to_end_test_task, "
    "use_dedicated_e2e_output_directory",
    [
        (LogVerbosity.LOGS, True, True, True, True, 8, 1, False, False, True),
        (LogVerbosity.CREDITS, True, True, True, True, 8, 2, False, False, True),
        (LogVerbosity.ERRORS, True, True, True, True, 8, 3, False, False, True),
        (LogVerbosity.WARNINGS, True, True, True, True, 8, 4, False, False, True),
        (LogVerbosity.NONE, True, True, True, True, 8, 5, False, False, True),
        (LogVerbosity.LOGS, False, True, True, True, 8, 6, False, False, True),
        (LogVerbosity.CREDITS, False, True, True, True, 8, 7, False, False, True),
        (LogVerbosity.ERRORS, False, True, True, True, 8, 8, False, False, True),
        (LogVerbosity.WARNINGS, False, True, True, True, 8, 9, False, False, True),
        (LogVerbosity.NONE, False, True, True, True, 8, 10, False, False, True),
        (LogVerbosity.ERRORS, False, True, True, True, 8, 8, True, False, True),
        (LogVerbosity.LOGS, False, True, True, True, 8, 1, False, True, True),
        (LogVerbosity.ERRORS, False, False, True, True, 8, 8, True, False, False),
        (LogVerbosity.LOGS, False, False, True, True, 8, 1, False, True, False),
    ],
)
def test_task_manager_start(  # noqa: C901
    verbosity: LogVerbosity,
    exclude_info_maps: bool,
    clear_output_directory: bool,
    produce_graphics: bool,
    suppress_log_files: bool,
    metadata_depth_limit: int,
    workers: int,
    mocker: MockerFixture,
    mock_output_manager: OutputManager,
    is_end_to_end_test_task: bool,
    is_update_end_to_end_test_task: bool,
    use_dedicated_e2e_output_directory: bool,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Tests task execution, E2E processing, and dedicated E2E output directory handling."""
    tm = TaskManager()
    tm.output_manager = mock_output_manager

    metadata_path = Path("metadata/path")
    output_directory = Path("output/directory")
    logs_directory = Path("logs/directory")
    json_output_directory = Path("output/JSONs")
    e2e_output_subdirectory = "end_to_end_testing"
    e2e_output_directory = output_directory / e2e_output_subdirectory

    is_e2e_execution = is_end_to_end_test_task or is_update_end_to_end_test_task
    should_prepare_e2e_directory = is_e2e_execution and use_dedicated_e2e_output_directory

    mock_im = mocker.MagicMock(spec=InputManager)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_im)

    mock_start_data = mocker.patch.object(
        mock_im,
        "start_data_processing",
        return_value=True,
    )
    mock_get_data = mocker.patch.object(
        mock_im,
        "get_data",
        return_value={
            "parallel_workers": workers,
            "input_data_csv_export_path": "",
            "input_data_csv_import_path": "",
            "export_input_data_to_csv": False,
            "use_dedicated_e2e_output_directory": use_dedicated_e2e_output_directory,
            "e2e_output_subdirectory": e2e_output_subdirectory,
        },
    )

    mock_handle_post_processing = mocker.patch.object(
        TaskManager,
        "handle_post_processing",
    )
    mock_run_startup_sequence = mocker.patch.object(
        mock_output_manager,
        "run_startup_sequence",
    )
    mock_print_credits = mocker.patch.object(
        mock_output_manager,
        "print_credits",
    )
    mock_add_log = mocker.patch.object(
        mock_output_manager,
        "add_log",
    )
    mock_handle_rufas_setup = mocker.patch.object(
        tm,
        "_handle_rufas_setup",
    )

    mocker.patch.object(tm, "get_rufas_version", return_value="1.0.0")
    mock_check_dependencies = mocker.patch.object(tm, "check_dependencies")
    mock_check_python_version = mocker.patch.object(tm, "check_python_version")

    mock_pool = mocker.patch("RUFAS.task_manager.multiprocessing.Pool")

    mock_prepare_e2e_output_directory = mocker.patch.object(
        tm,
        "_prepare_e2e_output_directory",
        return_value=e2e_output_directory,
    )

    parsed_single_run_args: list[dict[str, Any]] = []
    parsed_multi_run_args: list[dict[str, Any]] = []

    if is_end_to_end_test_task:
        parsed_multi_run_args = [
            {
                "task_type": TaskType.END_TO_END_TESTING,
                "output_prefix": "test_group",
                "random_seeds": [42],
                "json_output_directory": json_output_directory,
            }
        ]

    elif is_update_end_to_end_test_task:
        parsed_multi_run_args = [
            {
                "task_type": TaskType.UPDATE_E2E_TEST_RESULTS,
                "output_prefix": "update_prefix",
                "random_seeds": [42],
                "json_output_directory": json_output_directory,
            }
        ]

    else:
        parsed_single_run_args = [
            {
                "task_type": TaskType.SIMULATION_SINGLE_RUN,
                "output_prefix": "single_run",
                "random_seed": 42,
                "json_output_directory": json_output_directory,
            }
        ]
        parsed_multi_run_args = [
            {
                "task_type": TaskType.SIMULATION_MULTI_RUN,
                "output_prefix": "multi_run",
                "multi_run_counts": 1,
                "json_output_directory": json_output_directory,
            }
        ]

    mock_parse_input_tasks = mocker.patch.object(
        tm,
        "_parse_input_tasks",
        return_value=(parsed_single_run_args, parsed_multi_run_args),
    )

    def expand_multi_runs(
        multi_run_args: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Expands mocked tasks while preserving their configured output paths."""
        expanded_args: list[dict[str, Any]] = []

        for task_args in multi_run_args:
            expanded_task = task_args.copy()

            if task_args["task_type"] in (
                TaskType.END_TO_END_TESTING,
                TaskType.UPDATE_E2E_TEST_RESULTS,
            ):
                expanded_task["e2e_group"] = task_args["output_prefix"]
                expanded_task["random_seed"] = 42
                expanded_task["output_prefix"] = f"{task_args['output_prefix']}_run_1"
                expanded_task.pop("random_seeds")
            else:
                expanded_task["task_type"] = TaskType.SIMULATION_SINGLE_RUN
                expanded_task["random_seed"] = 42

            expanded_args.append(expanded_task)

        return expanded_args

    mock_expand_multi_runs_to_single_runs = mocker.patch.object(
        tm,
        "_expand_multi_runs_to_single_runs",
        side_effect=expand_multi_runs,
    )

    mock_run_tasks = mocker.patch.object(
        tm,
        "_run_tasks",
        return_value=[],
    )

    expected_results_random_seeds = (
        {
            "test_group": {
                "Animal": [42, 51],
                "CropAndSoil": [42, 51],
                "Manure": [42, 51],
                "Feed": [42, 51],
            },
        }
        if is_end_to_end_test_task
        else {}
    )

    mock_process_e2e_results = mocker.patch.object(
        tm,
        "_process_e2e_results",
        return_value=(True, expected_results_random_seeds),
    )
    mock_summarize = mocker.patch.object(
        mock_output_manager,
        "summarize_e2e_test_results",
    )

    tm.start(
        metadata_path=metadata_path,
        verbosity=verbosity,
        exclude_info_maps=exclude_info_maps,
        output_directory=output_directory,
        logs_directory=logs_directory,
        clear_output_directory=clear_output_directory,
        produce_graphics=produce_graphics,
        suppress_log_files=suppress_log_files,
        metadata_depth_limit=metadata_depth_limit,
    )

    mock_run_startup_sequence.assert_called_once_with(
        verbosity=verbosity,
        exclude_info_maps=exclude_info_maps,
        output_directory=output_directory,
        clear_output_directory=clear_output_directory,
        chunkification=False,
        max_memory_usage_percent=0,
        max_memory_usage=0,
        save_chunk_threshold_call_count=0,
        variables_file_path=Path(""),
        output_prefix="Task Manager",
        task_id="TASK MANAGER",
        is_end_to_end_testing_run=False,
    )

    mock_handle_rufas_setup.assert_not_called()

    info_map = {
        "class": TaskManager.__name__,
        "function": TaskManager.start.__name__,
    }

    parsed_len = 1 if is_e2e_execution else 2
    expanded_len = 1 if is_e2e_execution else 2

    expected_add_log_calls = [
        call(
            "TaskManager start",
            "TaskManager started.",
            info_map,
        ),
        call(
            "TaskManager parsed tasks",
            f"Parsed {parsed_len} tasks args.",
            info_map,
        ),
        call(
            "TaskManager workers",
            f"TaskManager is going to run {workers} in parallel.",
            info_map,
        ),
        call(
            "TaskManager expanded tasks",
            f"Expanded task args to {expanded_len}. Starting the tasks...",
            info_map,
        ),
    ]

    mock_add_log.assert_has_calls(expected_add_log_calls)
    mock_check_python_version.assert_called_once_with()
    mock_check_dependencies.assert_called_once_with()
    mock_print_credits.assert_called_once_with("1.0.0")

    mock_start_data.assert_called_once_with(
        metadata_path=metadata_path,
        input_root=Path(""),
        task_id="TASK MANAGER",
        cross_validation_file_paths=None,
    )
    mock_get_data.assert_called_once_with("tasks")
    mock_parse_input_tasks.assert_called_once_with()
    mock_expand_multi_runs_to_single_runs.assert_called_once_with(parsed_multi_run_args)

    if workers > 1:
        mock_pool.assert_called_once_with(workers, maxtasksperchild=1)
        assert tm.pool is mock_pool.return_value
    else:
        mock_pool.assert_not_called()
        assert tm.pool is None

    if should_prepare_e2e_directory:
        mock_prepare_e2e_output_directory.assert_called_once_with(
            output_directory=output_directory,
            e2e_output_subdirectory=e2e_output_subdirectory,
        )
        expected_json_output_directory = e2e_output_directory
    else:
        mock_prepare_e2e_output_directory.assert_not_called()
        expected_json_output_directory = json_output_directory

    for task_args in parsed_multi_run_args:
        assert task_args["json_output_directory"] == expected_json_output_directory

    runnable_args = mock_run_tasks.call_args.args[0]

    mock_run_tasks.assert_called_once_with(
        runnable_args,
        produce_graphics,
        metadata_depth_limit,
        workers,
        metadata_path,
        output_directory,
        verbosity,
    )

    expected_task_count = 1 if is_e2e_execution else 2
    assert len(runnable_args) == expected_task_count

    for index, task_args in enumerate(runnable_args, start=1):
        assert task_args["task_id"] == f"{index}/{len(runnable_args)}"
        assert task_args["json_output_directory"] == expected_json_output_directory

    if is_e2e_execution:
        e2e_group = "test_group" if is_end_to_end_test_task else "update_prefix"

        mock_process_e2e_results.assert_called_once_with(
            comparison_args=[
                {
                    "e2e_group": e2e_group,
                    "e2e_runs": runnable_args,
                    "task_id": "E2E comparison 1/1",
                }
            ],
            produce_graphics=produce_graphics,
            metadata_depth_limit=metadata_depth_limit,
            workers=workers,
            output_directory=output_directory,
            verbosity=verbosity,
        )
    else:
        assert all(task_args["task_type"] == TaskType.SIMULATION_SINGLE_RUN for task_args in runnable_args)
        assert [task_args["output_prefix"] for task_args in runnable_args] == [
            "single_run",
            "multi_run",
        ]
        mock_process_e2e_results.assert_not_called()

    if is_end_to_end_test_task:
        mock_summarize.assert_called_once_with(
            json_output_directory=expected_json_output_directory,
            output_prefixes=["test_group"],
            e2e_random_seeds={"test_group": [42]},
            failed_e2e_groups=[],
            expected_results_random_seeds=expected_results_random_seeds,
        )
    else:
        mock_summarize.assert_not_called()

    captured = capsys.readouterr()

    if is_update_end_to_end_test_task:
        assert "Reminder: remove the autogenerated // WARNING line" in captured.out
    else:
        assert "Reminder: remove the autogenerated // WARNING line" not in captured.out

    mock_handle_post_processing.assert_called_once_with(
        args={
            "exclude_info_maps": exclude_info_maps,
            "variable_name_style": "verbose",
            "logs_directory": logs_directory,
            "suppress_log_files": suppress_log_files,
            "input_data_csv_export_path": Path(""),
            "input_data_csv_import_path": Path(""),
            "output_prefix": "task_manager",
        },
        input_manager=mock_im,
        output_manager=mock_output_manager,
        task_id="TASK_MANAGER",
        should_flush_im_pool=False,
        export_input_data_to_csv=False,
    )


def test_task_manager_start_invalid_data(
    mocker: MockerFixture,
    mock_output_manager: OutputManager,
) -> None:
    """Test TaskManager.start() with invalid input data."""
    mock_task_manager = TaskManager()

    mock_check_python_version = mocker.patch.object(
        mock_task_manager,
        "check_python_version",
    )
    mock_check_dependencies = mocker.patch.object(
        mock_task_manager,
        "check_dependencies",
    )

    mock_input_manager = mocker.MagicMock(auto_spec=InputManager)
    mock_start_data_processing = mocker.patch.object(
        mock_input_manager,
        "start_data_processing",
        return_value=False,
    )
    mocker.patch(
        "RUFAS.task_manager.InputManager",
        return_value=mock_input_manager,
    )

    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")
    mock_task_manager.output_manager = mock_output_manager

    mock_handle_post_processing = mocker.patch.object(
        TaskManager,
        "handle_post_processing",
    )

    with pytest.raises(
        Exception,
        match="Task Manager's input data is invalid.",
    ):
        mock_task_manager.start(
            Path("metadata/path"),
            LogVerbosity.NONE,
            False,
            Path("output/directory"),
            Path("logs/directory"),
            False,
            False,
            False,
            8,
        )

    mock_add_log.assert_called_once_with(
        "TaskManager start",
        "TaskManager started.",
        {
            "class": "TaskManager",
            "function": "start",
        },
    )

    mock_start_data_processing.assert_called_once_with(
        metadata_path=Path("metadata/path"),
        input_root=Path(""),
        task_id="TASK MANAGER",
        cross_validation_file_paths=None,
    )

    mock_handle_post_processing.assert_called_once_with(
        args={
            "exclude_info_maps": False,
            "variable_name_style": "verbose",
            "logs_directory": Path("logs/directory"),
            "suppress_log_files": False,
            "output_prefix": "task_manager",
        },
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id="TASK_MANAGER",
        should_flush_im_pool=True,
    )

    mock_check_dependencies.assert_called_once()
    mock_check_python_version.assert_called_once()


def test_set_random_seed(mock_output_manager: OutputManager, mocker: MockerFixture) -> None:
    """Unit test for TaskManager.set_random_seed() with no specified random seed."""
    mock_task_manager = TaskManager()
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")
    mock_task_manager.output_manager = mock_output_manager
    mock_task_manager.set_random_seed(1234, mock_output_manager)
    mock_add_log.assert_called_with(
        "Random seed used",
        "Seeded libaries with random_seed=1234",
        {"class": "TaskManager", "function": "set_random_seed", "units": MeasurementUnits.UNITLESS},
    )


def test_set_random_seed_zero(mock_output_manager: OutputManager, mocker: MockerFixture) -> None:
    """Unit test for TaskManager.set_random_seed() when 0 is passed as random seed."""
    mock_task_manager = TaskManager()
    mock_randint = mocker.patch("RUFAS.task_manager.random.randint", return_value=4321)
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")
    mock_task_manager.output_manager = mock_output_manager
    mock_task_manager.set_random_seed(0, mock_output_manager)
    mock_randint.assert_called_once_with(0, 2**32 - 1)
    mock_add_log.assert_called_with(
        "Random seed used",
        "Seeded libaries with random_seed=4321",
        {"class": "TaskManager", "function": "set_random_seed", "units": MeasurementUnits.UNITLESS},
    )


@pytest.mark.parametrize("seed, expected", [(12345, 12345), (0, 4321)])
def test_set_random_seed_with_parameters(
    seed: int, expected: int, mock_output_manager: OutputManager, mocker: MockerFixture
) -> None:
    """Unit test for TaskManager.set_random_seed() with specified random seed."""
    mock_task_manager = TaskManager()
    mock_randint = mocker.patch("RUFAS.task_manager.random.randint", return_value=4321)
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")
    mock_task_manager.output_manager = mock_output_manager
    mock_task_manager.set_random_seed(seed, mock_output_manager)
    if seed == 0:
        mock_randint.assert_called_once_with(0, 2**32 - 1)
    mock_add_log.assert_called_with(
        "Random seed used",
        f"Seeded libaries with random_seed={expected}",
        {"class": "TaskManager", "function": "set_random_seed", "units": MeasurementUnits.UNITLESS},
    )


@pytest.fixture
def sample_task() -> dict[str, Any]:
    """Create a valid task configuration for testing."""
    return {
        "task_type": "SIMULATION_SINGLE_RUN",
        "output_prefix": "sample_task",
        "metadata_file_path": "/path/to/sim",
        "output_directory": "/output",
        "filters_directory": "/output/filters",
        "csv_output_directory": "/output/CSV",
        "json_output_directory": "/output/JSON",
        "report_directory": "/output/reports",
        "graphics_directory": "/output/graphics",
        "output_pool_path": "/output",
        "save_animals_directory": "/output/herd",
        "logs_directory": "/output/logs",
        "suppress_log_files": False,
        "properties_file_path": "path/to/properties",
        "comparison_properties_file_path": "path/to/comparison/properties",
        "convert_variable_table_path": "dummy.csv",
    }


@pytest.fixture
def sample_task_config(sample_task: dict[str, Any]) -> dict[str, Any]:
    """Create a valid TaskManager task input configuration."""
    return {
        "export_input_data_to_csv": False,
        "input_data_csv_export_path": "",
        "input_data_csv_import_path": "",
        "tasks": [sample_task],
    }


@pytest.fixture
def mock_task_input_manager(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mocker: MockerFixture,
) -> MagicMock:
    """Configure a mocked InputManager for task parsing tests."""
    mock_input_manager: MagicMock = mocker.MagicMock(spec=InputManager)
    mock_input_manager.get_data.return_value = sample_task_config
    mock_input_manager.get_metadata.return_value = {"test_property": "test_value"}

    task_manager.input_manager = mock_input_manager
    return mock_input_manager


def test_rufas_setup_task_type() -> None:
    """Verify that RuFaS setup is an exclusive single-run task."""
    assert TaskType.RUFAS_SETUP in EXCLUSIVE_TASK_TYPES
    assert not TaskType.RUFAS_SETUP.is_multi_run()


def test_parse_input_tasks_rufas_setup(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
) -> None:
    """Verify that a RuFaS setup task is parsed as a single-run task."""
    sample_task_config["tasks"][0]["task_type"] = "RUFAS_SETUP"

    single_run_args, multi_run_args = task_manager._parse_input_tasks()

    assert len(single_run_args) == 1
    assert multi_run_args == []
    assert single_run_args[0]["task_type"] == TaskType.RUFAS_SETUP

    mock_task_input_manager.get_data.assert_called_once_with("tasks")
    mock_task_input_manager.get_metadata.assert_called_once_with("properties")


@pytest.mark.parametrize("suppress_log_files", [True, False])
@pytest.mark.parametrize("exclude_info_maps", [True, False])
def test_task_manager_start_rufas_setup(
    task_manager: TaskManager,
    mocker: MockerFixture,
    suppress_log_files: bool,
    exclude_info_maps: bool,
) -> None:
    """Verify that setup is dispatched without executing simulation tasks."""
    metadata_path = Path("metadata/path")
    output_directory = Path("output/directory")
    logs_directory = Path("logs/directory")

    mock_im = mocker.MagicMock(spec=InputManager)
    mock_im.start_data_processing.return_value = True
    mock_im.get_data.return_value = {"parallel_workers": 4}

    mock_input_manager = mocker.patch(
        "RUFAS.task_manager.InputManager",
        return_value=mock_im,
    )

    mock_check_python_version = mocker.patch.object(
        task_manager,
        "check_python_version",
        return_value=None,
    )
    mock_check_dependencies = mocker.patch.object(
        task_manager,
        "check_dependencies",
        return_value=None,
    )
    mocker.patch.object(
        task_manager,
        "get_rufas_version",
        return_value="1.0.0",
    )

    mock_parse_input_tasks = mocker.patch.object(
        task_manager,
        "_parse_input_tasks",
        return_value=([{"task_type": TaskType.RUFAS_SETUP}], []),
    )

    mock_handle_setup = mocker.patch.object(
        task_manager,
        "_handle_rufas_setup",
    )
    mock_pool = mocker.patch("RUFAS.task_manager.multiprocessing.Pool")
    mock_prepare_e2e_directory = mocker.patch.object(
        task_manager,
        "_prepare_e2e_output_directory",
    )
    mock_expand_tasks = mocker.patch.object(
        task_manager,
        "_expand_multi_runs_to_single_runs",
    )
    mock_run_tasks = mocker.patch.object(task_manager, "_run_tasks")
    mock_post_processing = mocker.patch.object(
        TaskManager,
        "handle_post_processing",
    )
    mock_input_audit = mocker.patch.object(
        TaskManager,
        "handle_input_data_audit",
    )

    task_manager.start(
        metadata_path=metadata_path,
        verbosity=LogVerbosity.LOGS,
        exclude_info_maps=exclude_info_maps,
        output_directory=output_directory,
        logs_directory=logs_directory,
        clear_output_directory=False,
        produce_graphics=True,
        suppress_log_files=suppress_log_files,
        metadata_depth_limit=8,
    )

    mock_input_manager.assert_called_once_with(8)
    mock_check_python_version.assert_called_once_with()
    mock_check_dependencies.assert_called_once_with()

    mock_im.start_data_processing.assert_called_once_with(
        metadata_path=metadata_path,
        input_root=Path(""),
        task_id="TASK MANAGER",
        cross_validation_file_paths=None,
    )

    mock_parse_input_tasks.assert_called_once_with()

    expected_startup_results = [
        SetupCheckResult(
            name="Python version compatibility",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="Required dependency versions",
            status=SetupCheckStatus.PASSED,
        ),
    ]

    mock_handle_setup.assert_called_once_with(
        output_directory=output_directory,
        logs_directory=logs_directory,
        rufas_version="1.0.0",
        suppress_log_files=suppress_log_files,
        exclude_info_maps=exclude_info_maps,
        startup_results=expected_startup_results,
    )

    mock_pool.assert_not_called()
    mock_prepare_e2e_directory.assert_not_called()
    mock_expand_tasks.assert_not_called()
    mock_run_tasks.assert_not_called()
    mock_post_processing.assert_not_called()
    mock_input_audit.assert_not_called()


@pytest.mark.parametrize(
    "python_check_fails, dependency_check_fails",
    [
        (True, False),
        (False, True),
        (True, True),
    ],
)
@pytest.mark.parametrize("suppress_log_files", [True, False])
def test_task_manager_start_environment_validation_failure(
    task_manager: TaskManager,
    mocker: MockerFixture,
    python_check_fails: bool,
    dependency_check_fails: bool,
    suppress_log_files: bool,
) -> None:
    """Verify that failed startup checks raise an environment validation error."""
    mock_im = mocker.MagicMock(spec=InputManager)

    mocker.patch(
        "RUFAS.task_manager.InputManager",
        return_value=mock_im,
    )

    mock_check_python_version = mocker.patch.object(
        task_manager,
        "check_python_version",
        return_value=None,
        side_effect=(RuntimeError("Unsupported Python version.") if python_check_fails else None),
    )

    mock_check_dependencies = mocker.patch.object(
        task_manager,
        "check_dependencies",
        return_value=None,
        side_effect=(RuntimeError("Missing required dependency.") if dependency_check_fails else None),
    )

    mocker.patch.object(
        task_manager,
        "get_rufas_version",
        return_value="1.0.0",
    )

    mock_print_summary = mocker.patch.object(
        task_manager,
        "_print_setup_summary",
    )
    mock_save_setup_logs = mocker.patch.object(
        task_manager,
        "_save_setup_logs",
    )
    mock_parse_tasks = mocker.patch.object(
        task_manager,
        "_parse_input_tasks",
    )
    mock_handle_setup = mocker.patch.object(
        task_manager,
        "_handle_rufas_setup",
    )
    mock_run_tasks = mocker.patch.object(task_manager, "_run_tasks")
    mock_pool = mocker.patch("RUFAS.task_manager.multiprocessing.Pool")
    mock_post_processing = mocker.patch.object(
        TaskManager,
        "handle_post_processing",
    )

    with pytest.raises(
        EnvironmentValidationError,
        match=r"RuFaS environment validation failed\.",
    ):
        task_manager.start(
            metadata_path=Path("metadata/path"),
            verbosity=LogVerbosity.LOGS,
            exclude_info_maps=False,
            output_directory=Path("output/directory"),
            logs_directory=Path("logs/directory"),
            clear_output_directory=False,
            produce_graphics=False,
            suppress_log_files=suppress_log_files,
            metadata_depth_limit=8,
        )

    mock_check_python_version.assert_called_once_with()
    mock_check_dependencies.assert_called_once_with()

    mock_print_summary.assert_called_once()
    version, results = mock_print_summary.call_args.args

    assert version == "1.0.0"
    assert len(results) == 2

    assert results[0].name == "Python version compatibility"
    assert results[0].status == (SetupCheckStatus.FAILED if python_check_fails else SetupCheckStatus.PASSED)

    assert results[1].name == "Required dependency versions"
    assert results[1].status == (SetupCheckStatus.FAILED if dependency_check_fails else SetupCheckStatus.PASSED)

    if suppress_log_files:
        mock_save_setup_logs.assert_not_called()
    else:
        mock_save_setup_logs.assert_called_once_with(
            input_manager=mock_im,
            logs_directory=Path("logs/directory"),
            exclude_info_maps=False,
        )

    mock_im.start_data_processing.assert_not_called()
    mock_parse_tasks.assert_not_called()
    mock_handle_setup.assert_not_called()
    mock_run_tasks.assert_not_called()
    mock_pool.assert_not_called()
    mock_post_processing.assert_not_called()


@pytest.mark.parametrize(
    "dependency, expected_version_check",
    [
        ("example-package>=1.0", True),
        ("example-package>=1.0; python_version >= '3.0'", True),
        ("example-package>=1.0; python_version < '3.0'", False),
    ],
)
def test_check_dependencies_environment_markers(
    task_manager: TaskManager,
    mocker: MockerFixture,
    dependency: str,
    expected_version_check: bool,
) -> None:
    """Verify that only applicable dependencies are checked."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={"project": {"dependencies": [dependency]}},
    )

    mock_get_installed_version = mocker.patch(
        "RUFAS.task_manager.get_installed_version",
        return_value="1.0.0",
    )
    mock_add_error = mocker.patch.object(
        task_manager.output_manager,
        "add_error",
    )

    task_manager.check_dependencies()

    if expected_version_check:
        mock_get_installed_version.assert_called_once_with("example-package")
    else:
        mock_get_installed_version.assert_not_called()

    mock_add_error.assert_not_called()


def test_check_dependencies_mutually_exclusive_requirements(
    task_manager: TaskManager,
    mocker: MockerFixture,
) -> None:
    """Verify that incompatible requirements for other environments are ignored."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={
            "project": {
                "dependencies": [
                    "numpy==2.2.0; python_version >= '3.0'",
                    "numpy==1.0.0; python_version < '3.0'",
                ],
            },
        },
    )

    mock_get_installed_version = mocker.patch(
        "RUFAS.task_manager.get_installed_version",
        return_value="2.2.0",
    )

    task_manager.check_dependencies()

    mock_get_installed_version.assert_called_once_with("numpy")


def test_check_dependency_imports_success(
    mocker: MockerFixture,
) -> None:
    """Verify successful imports and distribution name normalization."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={
            "project": {
                "dependencies": [
                    "numpy>=2.2.0",
                    "Scikit_Learn>=1.0",
                    "Pillow>=10.0",
                    "SALib>=1.0",
                ],
            },
        },
    )

    mocker.patch(
        "RUFAS.task_manager.packages_distributions",
        return_value={
            "numpy": ["numpy"],
            "sklearn": ["scikit-learn"],
            "PIL": ["pillow"],
            "SALib": ["salib"],
            "unrelated_module": ["unrelated-package"],
        },
    )

    mock_import_module = mocker.patch(
        "RUFAS.task_manager.import_module",
    )

    results = TaskManager.check_dependency_imports()

    assert results == [
        SetupCheckResult(
            name="numpy (numpy) import",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="Scikit_Learn (sklearn) import",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="Pillow (PIL) import",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="SALib (SALib) import",
            status=SetupCheckStatus.PASSED,
        ),
    ]

    assert mock_import_module.call_args_list == [
        call("numpy"),
        call("sklearn"),
        call("PIL"),
        call("SALib"),
    ]


def test_check_dependency_imports_failure(
    mocker: MockerFixture,
) -> None:
    """Verify that an import failure does not prevent subsequent checks."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={
            "project": {
                "dependencies": ["numpy", "SALib", "pandas"],
            },
        },
    )

    mocker.patch(
        "RUFAS.task_manager.packages_distributions",
        return_value={
            "numpy": ["numpy"],
            "SALib": ["SALib"],
            "pandas": ["pandas"],
        },
    )

    mock_import_module = mocker.patch(
        "RUFAS.task_manager.import_module",
        side_effect=[
            MagicMock(),
            ImportError("Incompatible compiled dependency."),
            MagicMock(),
        ],
    )

    results = TaskManager.check_dependency_imports()

    assert results == [
        SetupCheckResult(
            name="numpy (numpy) import",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="SALib (SALib) import",
            status=SetupCheckStatus.FAILED,
            message="ImportError: Incompatible compiled dependency.",
        ),
        SetupCheckResult(
            name="pandas (pandas) import",
            status=SetupCheckStatus.PASSED,
        ),
    ]

    assert mock_import_module.call_args_list == [
        call("numpy"),
        call("SALib"),
        call("pandas"),
    ]


def test_check_dependency_imports_missing_module_mapping(
    mocker: MockerFixture,
) -> None:
    """Verify that an unidentified importable module produces a warning."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={
            "project": {
                "dependencies": ["example-package"],
            },
        },
    )

    mocker.patch(
        "RUFAS.task_manager.packages_distributions",
        return_value={},
    )
    mock_import_module = mocker.patch(
        "RUFAS.task_manager.import_module",
    )

    results = TaskManager.check_dependency_imports()

    assert results == [
        SetupCheckResult(
            name="example-package import",
            status=SetupCheckStatus.WARNING,
            message="Unable to identify an importable module for this dependency.",
        ),
    ]

    mock_import_module.assert_not_called()


def test_check_dependency_imports_multiple_modules(
    mocker: MockerFixture,
) -> None:
    """Verify sorted, unique module imports and exclusion of bytecode caches."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={
            "project": {
                "dependencies": ["matplotlib", "typing_extensions"],
            },
        },
    )

    mocker.patch(
        "RUFAS.task_manager.packages_distributions",
        return_value={
            "pylab": ["matplotlib"],
            "__pycache__": ["matplotlib", "typing_extensions"],
            "mpl_toolkits": ["matplotlib"],
            "matplotlib": ["matplotlib", "matplotlib"],
            "typing_extensions": ["typing_extensions"],
        },
    )

    mock_import_module = mocker.patch(
        "RUFAS.task_manager.import_module",
    )

    results = TaskManager.check_dependency_imports()

    assert results == [
        SetupCheckResult(
            name="matplotlib (matplotlib) import",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="matplotlib (mpl_toolkits) import",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="matplotlib (pylab) import",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="typing_extensions (typing_extensions) import",
            status=SetupCheckStatus.PASSED,
        ),
    ]

    assert mock_import_module.call_args_list == [
        call("matplotlib"),
        call("mpl_toolkits"),
        call("pylab"),
        call("typing_extensions"),
    ]


@pytest.mark.parametrize(
    "dependency, should_import",
    [
        ("example-package", True),
        ("example-package; python_version >= '3.0'", True),
        ("example-package; python_version < '3.0'", False),
    ],
)
def test_check_dependency_imports_environment_markers(
    mocker: MockerFixture,
    dependency: str,
    should_import: bool,
) -> None:
    """Verify that non-applicable dependencies are not imported."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={"project": {"dependencies": [dependency]}},
    )

    mocker.patch(
        "RUFAS.task_manager.packages_distributions",
        return_value={"example_module": ["example-package"]},
    )

    mock_import_module = mocker.patch(
        "RUFAS.task_manager.import_module",
    )

    results = TaskManager.check_dependency_imports()

    if should_import:
        assert results == [
            SetupCheckResult(
                name="example-package (example_module) import",
                status=SetupCheckStatus.PASSED,
            ),
        ]
        mock_import_module.assert_called_once_with("example_module")
    else:
        assert results == []
        mock_import_module.assert_not_called()


def test_check_dependency_imports_no_dependencies(
    mocker: MockerFixture,
) -> None:
    """Verify that an empty dependency list produces no import results."""
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mocker.patch(
        "tomllib.load",
        return_value={"project": {"dependencies": []}},
    )
    mocker.patch(
        "RUFAS.task_manager.packages_distributions",
        return_value={},
    )
    mock_import_module = mocker.patch(
        "RUFAS.task_manager.import_module",
    )

    assert TaskManager.check_dependency_imports() == []

    mock_import_module.assert_not_called()


@pytest.mark.parametrize(
    "return_value, expected_status, expected_message",
    [
        (None, SetupCheckStatus.PASSED, ""),
        (True, SetupCheckStatus.PASSED, ""),
        (False, SetupCheckStatus.FAILED, "Validation returned False."),
        (0, SetupCheckStatus.PASSED, ""),
        ("", SetupCheckStatus.PASSED, ""),
        ([], SetupCheckStatus.PASSED, ""),
    ],
)
def test_run_setup_check_return_values(
    mocker: MockerFixture,
    return_value: Any,
    expected_status: SetupCheckStatus,
    expected_message: str,
) -> None:
    """Verify that only an explicit False return value causes failure."""
    mock_check = mocker.MagicMock(return_value=return_value)

    result = TaskManager._run_setup_check("Example check", mock_check)

    assert result == SetupCheckResult(
        name="Example check",
        status=expected_status,
        message=expected_message,
    )

    mock_check.assert_called_once_with()


@pytest.mark.parametrize(
    "error, expected_message",
    [
        (
            RuntimeError("Verification failed."),
            "RuntimeError: Verification failed.",
        ),
        (
            ImportError("Unable to import dependency."),
            "ImportError: Unable to import dependency.",
        ),
        (
            PermissionError("Permission denied."),
            "PermissionError: Permission denied.",
        ),
        (
            ValueError("Invalid configuration."),
            "ValueError: Invalid configuration.",
        ),
    ],
)
def test_run_setup_check_exception(
    mocker: MockerFixture,
    error: Exception,
    expected_message: str,
) -> None:
    """Verify that exceptions are converted into failed setup results."""
    mock_check = mocker.MagicMock(side_effect=error)

    result = TaskManager._run_setup_check("Example check", mock_check)

    assert result == SetupCheckResult(
        name="Example check",
        status=SetupCheckStatus.FAILED,
        message=expected_message,
    )

    mock_check.assert_called_once_with()


@pytest.mark.parametrize(
    "error",
    [KeyboardInterrupt(), SystemExit(1)],
)
def test_run_setup_check_base_exception(
    mocker: MockerFixture,
    error: BaseException,
) -> None:
    """Verify that process termination and user interruptions propagate."""
    mock_check = mocker.MagicMock(side_effect=error)

    with pytest.raises(type(error)):
        TaskManager._run_setup_check("Example check", mock_check)


@pytest.mark.parametrize("suppress_log_files", [True, False])
@pytest.mark.parametrize("exclude_info_maps", [True, False])
@pytest.mark.parametrize(
    "import_status",
    [SetupCheckStatus.PASSED, SetupCheckStatus.WARNING],
)
def test_handle_rufas_setup_success(
    task_manager: TaskManager,
    mocker: MockerFixture,
    suppress_log_files: bool,
    exclude_info_maps: bool,
    import_status: SetupCheckStatus,
) -> None:
    """Verify successful setup, including warnings and suppressed logs."""
    output_directory = Path("output/directory")
    logs_directory = Path("logs/directory")

    mock_im = mocker.MagicMock(spec=InputManager)
    task_manager.input_manager = mock_im

    startup_results = [
        SetupCheckResult(
            name="Python version compatibility",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="Required dependency versions",
            status=SetupCheckStatus.PASSED,
        ),
    ]

    original_startup_results = startup_results.copy()

    import_results = [
        SetupCheckResult(
            name="Example dependency import",
            status=import_status,
        ),
    ]

    mock_check_imports = mocker.patch.object(
        task_manager,
        "check_dependency_imports",
        return_value=import_results,
    )
    mock_check_directory = mocker.patch.object(
        task_manager,
        "_check_directory_writable",
        return_value=None,
    )
    mock_save_logs = mocker.patch.object(
        task_manager,
        "_save_setup_logs",
        return_value=None,
    )
    mock_print_summary = mocker.patch.object(
        task_manager,
        "_print_setup_summary",
    )
    mock_add_log = mocker.patch.object(
        task_manager.output_manager,
        "add_log",
    )
    mock_add_error = mocker.patch.object(
        task_manager.output_manager,
        "add_error",
    )
    mock_input_audit = mocker.patch.object(
        TaskManager,
        "handle_input_data_audit",
    )
    mock_post_processing = mocker.patch.object(
        TaskManager,
        "handle_post_processing",
    )

    task_manager._handle_rufas_setup(
        output_directory=output_directory,
        logs_directory=logs_directory,
        rufas_version="1.0.0",
        suppress_log_files=suppress_log_files,
        exclude_info_maps=exclude_info_maps,
        startup_results=startup_results,
    )

    mock_check_imports.assert_called_once_with()

    expected_results = [
        *original_startup_results,
        *import_results,
        SetupCheckResult(
            name="Output directory permissions",
            status=SetupCheckStatus.PASSED,
        ),
    ]

    if suppress_log_files:
        mock_check_directory.assert_called_once_with(output_directory)
        mock_save_logs.assert_not_called()

        expected_results.extend(
            [
                SetupCheckResult(
                    name="Log directory permissions",
                    status=SetupCheckStatus.SKIPPED,
                    message="Log files disabled by configuration.",
                ),
                SetupCheckResult(
                    name="Diagnostic log export",
                    status=SetupCheckStatus.SKIPPED,
                    message="Log files disabled by configuration.",
                ),
            ]
        )
    else:
        assert mock_check_directory.call_args_list == [
            call(output_directory),
            call(logs_directory),
        ]

        mock_save_logs.assert_called_once_with(
            mock_im,
            logs_directory,
            exclude_info_maps,
        )

        expected_results.extend(
            [
                SetupCheckResult(
                    name="Log directory permissions",
                    status=SetupCheckStatus.PASSED,
                ),
                SetupCheckResult(
                    name="Diagnostic log export",
                    status=SetupCheckStatus.PASSED,
                ),
            ]
        )

    mock_print_summary.assert_called_once_with(
        "1.0.0",
        expected_results,
    )

    assert startup_results == original_startup_results

    info_map = {
        "class": TaskManager.__name__,
        "function": "_handle_rufas_setup",
    }

    assert mock_add_log.call_args_list == [
        call(
            "RuFaS setup",
            "Starting RuFaS setup verification.",
            info_map,
        ),
        call(
            "RuFaS setup complete",
            "RuFaS setup verification checks passed.",
            info_map,
        ),
    ]

    mock_add_error.assert_not_called()
    mock_input_audit.assert_not_called()
    mock_post_processing.assert_not_called()
    mock_im.start_data_processing.assert_not_called()


@pytest.mark.parametrize(
    "failed_check",
    [
        "Dependency import",
        "Output directory permissions",
        "Log directory permissions",
        "Diagnostic log export",
    ],
)
def test_handle_rufas_setup_failure(
    task_manager: TaskManager,
    mocker: MockerFixture,
    failed_check: str,
) -> None:
    """Verify that failed setup checks are reported before termination."""
    output_directory = Path("output/directory")
    logs_directory = Path("logs/directory")

    mock_im = mocker.MagicMock(spec=InputManager)
    task_manager.input_manager = mock_im

    startup_results = [
        SetupCheckResult(
            name="Python version compatibility",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="Required dependency versions",
            status=SetupCheckStatus.PASSED,
        ),
    ]

    import_result = SetupCheckResult(
        name="Dependency import",
        status=(SetupCheckStatus.FAILED if failed_check == "Dependency import" else SetupCheckStatus.PASSED),
        message=("Unable to import dependency." if failed_check == "Dependency import" else ""),
    )

    mocker.patch.object(
        task_manager,
        "check_dependency_imports",
        return_value=[import_result],
    )

    def check_directory(directory: Path) -> None:
        """Simulate failure for the selected directory."""
        if directory == output_directory and failed_check == "Output directory permissions":
            raise RuntimeError("Output directory is not writable.")

        if directory == logs_directory and failed_check == "Log directory permissions":
            raise RuntimeError("Log directory is not writable.")

    mock_check_directory = mocker.patch.object(
        task_manager,
        "_check_directory_writable",
        side_effect=check_directory,
    )

    mock_save_logs = mocker.patch.object(
        task_manager,
        "_save_setup_logs",
        return_value=None,
        side_effect=(
            RuntimeError("Unable to export diagnostic logs.") if failed_check == "Diagnostic log export" else None
        ),
    )

    mock_print_summary = mocker.patch.object(
        task_manager,
        "_print_setup_summary",
    )
    mock_add_error = mocker.patch.object(
        task_manager.output_manager,
        "add_error",
    )
    mock_add_log = mocker.patch.object(
        task_manager.output_manager,
        "add_log",
    )

    with pytest.raises(
        RuntimeError,
        match="RuFaS setup verification failed.",
    ):
        task_manager._handle_rufas_setup(
            output_directory=output_directory,
            logs_directory=logs_directory,
            rufas_version="1.0.0",
            suppress_log_files=False,
            exclude_info_maps=False,
            startup_results=startup_results,
        )

    mock_print_summary.assert_called_once()

    version, results = mock_print_summary.call_args.args

    assert version == "1.0.0"
    assert len(results) == 6
    assert results[:2] == startup_results

    failed_results = [result for result in results if result.status == SetupCheckStatus.FAILED]

    assert len(failed_results) == 1
    assert failed_results[0].name == failed_check
    assert failed_results[0].message

    assert mock_check_directory.call_args_list == [
        call(output_directory),
        call(logs_directory),
    ]

    mock_save_logs.assert_called_once_with(
        mock_im,
        logs_directory,
        False,
    )

    info_map = {
        "class": TaskManager.__name__,
        "function": "_handle_rufas_setup",
    }

    if failed_check == "Diagnostic log export":
        mock_add_error.assert_not_called()

        assert mock_add_log.call_args_list == [
            call(
                "RuFaS setup",
                "Starting RuFaS setup verification.",
                info_map,
            ),
            call(
                "RuFaS setup complete",
                "RuFaS setup verification checks passed.",
                info_map,
            ),
        ]
    else:
        mock_add_error.assert_called_once_with(
            "RuFaS setup failed",
            "One or more RuFaS setup verification checks failed.",
            info_map,
        )

        mock_add_log.assert_called_once_with(
            "RuFaS setup",
            "Starting RuFaS setup verification.",
            info_map,
        )


@pytest.mark.parametrize("exclude_info_maps", [True, False])
def test_save_setup_logs(
    task_manager: TaskManager,
    mocker: MockerFixture,
    exclude_info_maps: bool,
) -> None:
    """Verify that setup diagnostic logs are exported correctly."""
    logs_directory = Path("logs/directory")
    mock_im = mocker.MagicMock(spec=InputManager)

    mock_dump_nondata_pools = mocker.patch.object(
        task_manager.output_manager,
        "dump_all_nondata_pools",
    )

    task_manager._save_setup_logs(
        input_manager=mock_im,
        logs_directory=logs_directory,
        exclude_info_maps=exclude_info_maps,
    )

    mock_im.dump_get_data_logs.assert_called_once_with(logs_directory)
    mock_im.dump_delete_data_logs.assert_called_once_with(logs_directory)

    mock_dump_nondata_pools.assert_called_once_with(
        logs_directory,
        exclude_info_maps,
        "verbose",
    )


@pytest.mark.parametrize("directory_exists", [True, False])
def test_check_directory_writable(
    tmp_path: Path,
    directory_exists: bool,
) -> None:
    """Verify writable existing and newly created directories."""
    directory = tmp_path / "nested" / "output"

    if directory_exists:
        directory.mkdir(parents=True)

    TaskManager._check_directory_writable(directory)

    assert directory.is_dir()
    assert list(directory.iterdir()) == []


def test_check_directory_writable_mkdir_failure(
    tmp_path: Path,
    mocker: MockerFixture,
) -> None:
    """Verify that directory creation errors are converted to RuntimeError."""
    directory = tmp_path / "output"

    mock_mkdir = mocker.patch.object(
        Path,
        "mkdir",
        side_effect=PermissionError("Permission denied."),
    )
    mock_temporary_file = mocker.patch(
        "RUFAS.task_manager.TemporaryFile",
    )

    with pytest.raises(RuntimeError, match="Permission denied"):
        TaskManager._check_directory_writable(directory)

    mock_mkdir.assert_called_once_with(
        parents=True,
        exist_ok=True,
    )
    mock_temporary_file.assert_not_called()


@pytest.mark.parametrize(
    "status, expected_color",
    [
        (SetupCheckStatus.PASSED, "\033[32m"),
        (SetupCheckStatus.FAILED, "\033[31m"),
        (SetupCheckStatus.WARNING, "\033[33m"),
        (SetupCheckStatus.SKIPPED, "\033[90m"),
    ],
)
@pytest.mark.parametrize("is_tty", [True, False])
@pytest.mark.parametrize("no_color", [True, False])
def test_format_setup_status(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    status: SetupCheckStatus,
    expected_color: str,
    is_tty: bool,
    no_color: bool,
) -> None:
    """Verify status formatting with and without terminal colors."""
    mocker.patch(
        "RUFAS.task_manager.sys.stdout.isatty",
        return_value=is_tty,
    )

    if no_color:
        monkeypatch.setenv("NO_COLOR", "")
    else:
        monkeypatch.delenv("NO_COLOR", raising=False)

    result = TaskManager._format_setup_status(status)

    plain_status = f"[{status.value}]"

    if is_tty and not no_color:
        assert result == f"{expected_color}{plain_status}\033[0m"
    else:
        assert result == plain_status


@pytest.mark.parametrize("has_failure", [True, False])
def test_print_setup_summary(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    has_failure: bool,
) -> None:
    """Verify setup summary content, counts, and overall status."""
    monkeypatch.setenv("NO_COLOR", "1")

    mocker.patch(
        "RUFAS.task_manager.platform.python_version",
        return_value="3.13.16",
    )
    mocker.patch(
        "RUFAS.task_manager.platform.system",
        return_value="Darwin",
    )
    mocker.patch(
        "RUFAS.task_manager.platform.machine",
        return_value="arm64",
    )
    mocker.patch(
        "RUFAS.task_manager.sys.executable",
        "/example/venv/bin/python",
    )

    results = [
        SetupCheckResult(
            name="Python version compatibility",
            status=SetupCheckStatus.PASSED,
        ),
        SetupCheckResult(
            name="Dependency import",
            status=SetupCheckStatus.WARNING,
            message="Unable to identify an importable module.",
        ),
        SetupCheckResult(
            name="Diagnostic log export",
            status=SetupCheckStatus.SKIPPED,
            message="Log files disabled by configuration.",
        ),
        SetupCheckResult(
            name="Output directory permissions",
            status=(SetupCheckStatus.FAILED if has_failure else SetupCheckStatus.PASSED),
            message="Permission denied." if has_failure else "",
        ),
    ]

    TaskManager._print_setup_summary("1.0.6", results)

    captured = capsys.readouterr()
    output = captured.out

    assert "RuFaS Setup Verification" in output
    assert "RuFaS version:     1.0.6" in output
    assert "Python version:    3.13.16" in output
    assert "Platform:          Darwin (arm64)" in output
    assert "Python executable: /example/venv/bin/python" in output

    for result in results:
        assert any(
            line.startswith(result.name) and line.endswith(f"[{result.status.value}]") for line in output.splitlines()
        )

        if result.message:
            assert f"    {result.message}" in output

    if has_failure:
        assert "Passed: 1 | Failed: 1 | Warnings: 1 | Skipped: 1" in output
        assert "RuFaS setup verification FAILED." in output
        assert "RuFaS setup verification PASSED." not in output
    else:
        assert "Passed: 2 | Failed: 0 | Warnings: 1 | Skipped: 1" in output
        assert "RuFaS setup verification PASSED." in output
        assert "RuFaS setup verification FAILED." not in output

    assert "No simulation was executed." in output
    assert "No simulation-related post-processing was performed." in output
    assert "\033[" not in output
    assert captured.err == ""


def test_parse_input_tasks(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
) -> None:
    """Test successful parsing and normalization of single-run and multi-run tasks."""
    single_task = sample_task_config["tasks"][0]
    single_task["task_type"] = "Herd Initialization"

    multi_task = {
        **single_task,
        "output_prefix": "multi_task",
        "task_type": "SIMULATION_MULTI_RUN",
        "random_seeds": [1, 2, 3],
        "saved_output_pools": [{"name": "previous_pool", "path": "/output/previous_pool.json"}],
    }
    sample_task_config["tasks"].append(multi_task)

    single, multi = task_manager._parse_input_tasks()

    assert len(single) == 1
    assert len(multi) == 1

    assert single[0]["task_type"] == TaskType.HERD_INITIALIZATION
    assert multi[0]["task_type"] == TaskType.SIMULATION_MULTI_RUN

    # Single-run tasks use one random seed.
    assert single[0]["random_seed"] == 0
    assert "random_seeds" not in single[0]

    # Multi-run tasks retain the random seed list.
    assert multi[0]["random_seeds"] == [1, 2, 3]
    assert "random_seed" not in multi[0]

    # Verify shared configuration.
    for task in single + multi:
        assert task["input_patch"] is None
        assert task["export_input_data_to_csv"] is False
        assert task["input_data_csv_export_path"] == Path("")
        assert task["input_data_csv_import_path"] == Path("")
        assert task["task_manager_metadata_properties"] == {"test_property": "test_value"}

        assert task["metadata_file_path"] == Path("/path/to/sim")
        assert task["properties_file_path"] == Path("path/to/properties")
        assert task["comparison_properties_file_path"] == Path("path/to/comparison/properties")
        assert task["convert_variable_table_path"] == Path("dummy.csv")
        assert task["logs_directory"] == Path("/output/logs")
        assert task["save_animals_directory"] == Path("/output/herd")
        assert task["filters_directory"] == Path("/output/filters")
        assert task["csv_output_directory"] == Path("/output/CSV")
        assert task["json_output_directory"] == Path("/output/JSON")
        assert task["report_directory"] == Path("/output/reports")
        assert task["graphics_directory"] == Path("/output/graphics")
        assert task["output_pool_path"] == Path("/output")
        assert task["suppress_log_files"] is False

    assert single[0]["saved_output_pools"] == []
    assert multi[0]["saved_output_pools"] == [{"name": "previous_pool", "path": Path("/output/previous_pool.json")}]

    mock_task_input_manager.get_data.assert_called_once_with("tasks")
    mock_task_input_manager.get_metadata.assert_called_once_with("properties")


@pytest.mark.parametrize(
    "tasks",
    [None, []],
)
def test_parse_input_tasks_no_tasks(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
    mocker: MockerFixture,
    tasks: list[dict[str, Any]] | None,
) -> None:
    """Test that missing or empty task lists raise and log a ValueError."""
    if tasks is None:
        sample_task_config.pop("tasks")
    else:
        sample_task_config["tasks"] = tasks

    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    with pytest.raises(ValueError, match="No tasks found in task input config."):
        task_manager._parse_input_tasks()

    mock_add_error.assert_called_once_with(
        "TaskManager task config error",
        "No tasks found in task input config.",
        info_map={
            "class": TaskManager.__name__,
            "function": "_parse_input_tasks",
        },
    )

    mock_task_input_manager.get_metadata.assert_not_called()


@pytest.mark.parametrize(
    "task_types",
    [
        ["END_TO_END_TESTING", "SIMULATION_SINGLE_RUN"],
        ["UPDATE_E2E_TEST_RESULTS", "SIMULATION_MULTI_RUN"],
        ["END_TO_END_TESTING", "UPDATE_E2E_TEST_RESULTS"],
        [
            "END_TO_END_TESTING",
            "SIMULATION_SINGLE_RUN",
            "SIMULATION_MULTI_RUN",
        ],
        ["RUFAS_SETUP", "SIMULATION_SINGLE_RUN"],
        ["RUFAS_SETUP", "SIMULATION_MULTI_RUN"],
        ["RUFAS_SETUP", "INPUT_DATA_AUDIT"],
        ["RUFAS_SETUP", "END_TO_END_TESTING"],
        ["RUFAS_SETUP", "UPDATE_E2E_TEST_RESULTS"],
    ],
)
def test_parse_input_tasks_exclusive_task_conflict(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
    mocker: MockerFixture,
    task_types: list[str],
) -> None:
    """Test that exclusive task types cannot be mixed with other task types."""
    base_task = sample_task_config["tasks"][0]

    sample_task_config["tasks"] = [{**base_task, "task_type": task_type} for task_type in task_types]

    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    with pytest.raises(ValueError) as exc_info:
        task_manager._parse_input_tasks()

    error_message = str(exc_info.value)

    assert "tasks cannot be run with other task types" in error_message
    assert "Conflicting task types:" in error_message

    # At least one exclusive type must be identified as the rejected task.
    exclusive_names = {task_type.name for task_type in EXCLUSIVE_TASK_TYPES}
    reported_exclusive = next(
        name for name in exclusive_names if error_message.startswith(f"{name} tasks cannot be run")
    )

    expected_conflicts = sorted(
        TaskType.from_string(task_type).name
        for task_type in task_types
        if TaskType.from_string(task_type).name != reported_exclusive
    )

    assert f"Conflicting task types: {', '.join(expected_conflicts)}." in error_message

    mock_add_error.assert_called_once_with(
        "TaskType conflict",
        error_message,
        info_map={
            "class": TaskManager.__name__,
            "function": "_parse_input_tasks",
        },
    )

    mock_task_input_manager.get_metadata.assert_not_called()


@pytest.mark.parametrize(
    "task_type",
    [
        "END_TO_END_TESTING",
        "UPDATE_E2E_TEST_RESULTS",
    ],
)
def test_parse_input_tasks_exclusive_task_alone(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
    mocker: MockerFixture,
    task_type: str,
) -> None:
    """Test that an exclusive task type is accepted when used alone."""
    sample_task_config["tasks"][0]["task_type"] = task_type

    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    single, multi = task_manager._parse_input_tasks()

    parsed_tasks = single + multi

    assert len(parsed_tasks) == 1
    assert parsed_tasks[0]["task_type"] == TaskType.from_string(task_type)
    mock_add_error.assert_not_called()


def test_parse_input_tasks_duplicate_output_prefix(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
    mocker: MockerFixture,
) -> None:
    """Test that tasks sharing an output prefix are rejected."""
    base_task = sample_task_config["tasks"][0]
    sample_task_config["tasks"] = [
        {**base_task, "task_type": "SIMULATION_SINGLE_RUN", "output_prefix": "dup"},
        {**base_task, "task_type": "SIMULATION_MULTI_RUN", "output_prefix": "dup"},
        {**base_task, "task_type": "SIMULATION_SINGLE_RUN", "output_prefix": "unique"},
    ]

    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    with pytest.raises(ValueError, match="Duplicated output prefixes: dup."):
        task_manager._parse_input_tasks()

    mock_add_error.assert_called_once()
    assert mock_add_error.call_args.args[0] == "Duplicate output prefixes"
    mock_task_input_manager.get_metadata.assert_not_called()


def test_parse_input_tasks_unique_output_prefixes(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
    mocker: MockerFixture,
) -> None:
    """Test that tasks with distinct output prefixes are accepted."""
    base_task = sample_task_config["tasks"][0]
    sample_task_config["tasks"] = [{**base_task, "output_prefix": f"prefix_{i}"} for i in range(3)]
    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    single, multi = task_manager._parse_input_tasks()

    assert len(single) + len(multi) == 3
    mock_add_error.assert_not_called()


@pytest.mark.parametrize(
    "random_seeds",
    [
        [],
        None,
        42,
        "42",
        (1, 2),
    ],
)
def test_parse_input_tasks_invalid_random_seeds(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
    mocker: MockerFixture,
    random_seeds: Any,
) -> None:
    """Test that random seeds must be provided as a non-empty list."""
    sample_task_config["tasks"][0]["random_seeds"] = random_seeds

    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    with pytest.raises(ValueError, match="Random seeds must be a non-empty list."):
        task_manager._parse_input_tasks()

    mock_add_error.assert_called_once_with(
        "Invalid random seeds",
        "Random seeds must be provided as a non-empty list, or omitted to use the default seed [0].",
        info_map={
            "class": TaskManager.__name__,
            "function": "_parse_input_tasks",
        },
    )


@pytest.mark.parametrize(
    "random_seeds",
    [
        [1, 2],
        [1, 2, 3],
    ],
)
def test_parse_input_tasks_single_run_multiple_seeds(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
    mocker: MockerFixture,
    random_seeds: list[int],
) -> None:
    """Test that single-run simulations reject multiple random seeds."""
    sample_task_config["tasks"][0]["task_type"] = "SIMULATION_SINGLE_RUN"
    sample_task_config["tasks"][0]["random_seeds"] = random_seeds

    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    with pytest.raises(
        ValueError,
        match="SIMULATION_SINGLE_RUN task type selected but multiple random seeds specified",
    ):
        task_manager._parse_input_tasks()

    mock_add_error.assert_called_once_with(
        "Single run random seed error",
        "SIMULATION_SINGLE_RUN task type requires exactly one random seed, but the specified "
        f"random seeds list contains {len(random_seeds)} seeds. Check task input specifications "
        "and confirm the task type and random seeds selected.",
        info_map={
            "class": TaskManager.__name__,
            "function": "_parse_input_tasks",
        },
    )


def test_parse_input_tasks_optional_fields(
    task_manager: TaskManager,
    sample_task_config: dict[str, Any],
    mock_task_input_manager: MagicMock,
) -> None:
    """Test optional paths, saved pools, and shared configuration propagation."""
    task = sample_task_config["tasks"][0]

    task.pop("convert_variable_table_path")
    task["saved_output_pools"] = [
        {"name": "pool_1", "path": "/output/pool_1.json"},
        {"name": "pool_2", "path": "/output/pool_2.json"},
    ]
    task["random_seeds"] = [42]

    sample_task_config["export_input_data_to_csv"] = True
    sample_task_config["input_data_csv_export_path"] = "/export"
    sample_task_config["input_data_csv_import_path"] = "/import"

    single, multi = task_manager._parse_input_tasks()

    assert len(single) == 1
    assert multi == []

    parsed_task = single[0]

    assert parsed_task["convert_variable_table_path"] is None
    assert parsed_task["random_seed"] == 42

    assert parsed_task["saved_output_pools"] == [
        {"name": "pool_1", "path": Path("/output/pool_1.json")},
        {"name": "pool_2", "path": Path("/output/pool_2.json")},
    ]

    assert parsed_task["export_input_data_to_csv"] is True
    assert parsed_task["input_data_csv_export_path"] == Path("/export")
    assert parsed_task["input_data_csv_import_path"] == Path("/import")


def test_expand_multi_runs_to_single_runs(task_manager: TaskManager) -> None:
    """Unit test for TaskManager._expand_multi_runs_to_single_runs()"""
    multi_run_args = [{"task_type": TaskType.SIMULATION_MULTI_RUN, "multi_run_counts": 3, "output_prefix": "sim"}]
    results = task_manager._expand_multi_runs_to_single_runs(multi_run_args)
    assert len(results) == 3
    assert all(arg["task_type"] == TaskType.SIMULATION_SINGLE_RUN for arg in results)


@pytest.mark.parametrize("directory_exists", [True, False])
@pytest.mark.parametrize(
    "e2e_output_subdirectory",
    ["end_to_end_testing", "custom_e2e_results"],
)
def test_prepare_e2e_output_directory(
    directory_exists: bool,
    e2e_output_subdirectory: str,
    tmp_path: Path,
    mocker: MockerFixture,
    mock_output_manager: OutputManager,
) -> None:
    """Tests E2E directory preparation without removing unrelated outputs."""
    tm = TaskManager()
    tm.output_manager = mock_output_manager

    output_directory = tmp_path / "output"
    output_directory.mkdir()

    json_output_directory = output_directory / "JSONs"
    json_output_directory.mkdir()

    regular_output_file = json_output_directory / "simulation_results.json"
    regular_output_file.write_text('{"result": 42}')

    logs_directory = output_directory / "logs"
    logs_directory.mkdir()

    regular_log_file = logs_directory / "simulation.log"
    regular_log_file.write_text("Simulation completed.")

    e2e_output_directory = output_directory / e2e_output_subdirectory

    if directory_exists:
        e2e_output_directory.mkdir()

        old_results_file = e2e_output_directory / "old_results.json"
        old_results_file.write_text('{"result": 10}')

        old_averaged_results_file = e2e_output_directory / "old_averaged_results.json"
        old_averaged_results_file.write_text('{"result": 20}')

        old_comparison_file = e2e_output_directory / "old_comparison.json"
        old_comparison_file.write_text('{"passing": true}')

        nested_directory = e2e_output_directory / "nested"
        nested_directory.mkdir()
        (nested_directory / "old_results.json").write_text("{}")

    mock_empty_dir = mocker.spy(Utility, "empty_dir")
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")

    result = tm._prepare_e2e_output_directory(
        output_directory=output_directory,
        e2e_output_subdirectory=e2e_output_subdirectory,
    )

    assert result == e2e_output_directory
    assert result.is_dir()
    assert list(result.iterdir()) == []

    assert regular_output_file.read_text() == '{"result": 42}'
    assert regular_log_file.read_text() == "Simulation completed."

    mock_empty_dir.assert_called_once_with(e2e_output_directory)

    mock_add_log.assert_called_once_with(
        "End-to-end testing output directory creation",
        f"Prepared clean directory for end-to-end testing results: {e2e_output_directory}.",
        {
            "class": TaskManager.__name__,
            "function": TaskManager._prepare_e2e_output_directory.__name__,
        },
    )


@pytest.mark.parametrize(
    "e2e_output_subdirectory",
    [
        "",
        ".",
        "..",
        "../end_to_end_testing",
        "nested/end_to_end_testing",
        "end_to_end_testing/",
        "/end_to_end_testing",
    ],
)
def test_prepare_e2e_output_directory_invalid_subdirectory(
    e2e_output_subdirectory: str,
    tmp_path: Path,
    mocker: MockerFixture,
    mock_output_manager: OutputManager,
) -> None:
    """Tests that invalid E2E subdirectory names are rejected before cleanup."""
    tm = TaskManager()
    tm.output_manager = mock_output_manager

    output_directory = tmp_path / "output"
    output_directory.mkdir()

    mock_empty_dir = mocker.patch.object(Utility, "empty_dir")
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")

    with pytest.raises(
        ValueError,
        match="Invalid end-to-end testing output subdirectory",
    ):
        tm._prepare_e2e_output_directory(
            output_directory=output_directory,
            e2e_output_subdirectory=e2e_output_subdirectory,
        )

    mock_empty_dir.assert_not_called()
    mock_add_log.assert_not_called()

    assert list(output_directory.iterdir()) == []


def test_prepare_e2e_output_directory_symbolic_link(
    tmp_path: Path,
    mocker: MockerFixture,
    mock_output_manager: OutputManager,
) -> None:
    """Tests that symbolic links are rejected without removing their target contents."""
    tm = TaskManager()
    tm.output_manager = mock_output_manager

    output_directory = tmp_path / "output"
    output_directory.mkdir()

    external_directory = tmp_path / "external"
    external_directory.mkdir()

    external_file = external_directory / "important_results.json"
    external_file.write_text('{"result": 42}')

    e2e_output_directory = output_directory / "end_to_end_testing"
    e2e_output_directory.symlink_to(external_directory, target_is_directory=True)

    mock_empty_dir = mocker.patch.object(Utility, "empty_dir")
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")

    with pytest.raises(
        ValueError,
        match="Invalid end-to-end testing output directory",
    ):
        tm._prepare_e2e_output_directory(
            output_directory=output_directory,
            e2e_output_subdirectory="end_to_end_testing",
        )

    mock_empty_dir.assert_not_called()
    mock_add_log.assert_not_called()

    assert e2e_output_directory.is_symlink()
    assert external_file.read_text() == '{"result": 42}'


def test_prepare_e2e_output_directory_cleanup_failure(
    tmp_path: Path,
    mocker: MockerFixture,
    mock_output_manager: OutputManager,
) -> None:
    """Tests that directory cleanup failures propagate to the caller."""
    tm = TaskManager()
    tm.output_manager = mock_output_manager

    output_directory = tmp_path / "output"
    e2e_output_directory = output_directory / "end_to_end_testing"

    e2e_output_directory.mkdir(parents=True)

    old_results_file = e2e_output_directory / "old_results.json"
    old_results_file.write_text("{}")

    mock_empty_dir = mocker.patch.object(
        Utility,
        "empty_dir",
        side_effect=PermissionError("Unable to remove existing results."),
    )
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")

    with pytest.raises(
        PermissionError,
        match="Unable to remove existing results",
    ):
        tm._prepare_e2e_output_directory(
            output_directory=output_directory,
            e2e_output_subdirectory="end_to_end_testing",
        )

    mock_empty_dir.assert_called_once_with(e2e_output_directory)
    mock_add_log.assert_not_called()

    assert old_results_file.exists()


@pytest.mark.parametrize("suppress_logs", [True, False])
def test_handle_post_processing(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    suppress_logs: bool,
    mocker: MockerFixture,
) -> None:
    """Unit test for TaskManager.handle_post_processing()"""
    args = {
        "filters_directory": Path("/fake/filters"),
        "exclude_info_maps": False,
        "variable_name_style": "verbose",
        "graphics_directory": Path("/fake/graphics"),
        "csv_output_directory": Path("/fake/CSV"),
        "json_output_directory": Path("/fake/JSON"),
        "report_directory": Path("/fake/reports"),
        "output_pool_path": Path("/fake/pool"),
        "logs_directory": Path("/fake/logs"),
        "suppress_log_files": suppress_logs,
        "output_prefix": "output_prefix",
    }
    mock_input_manager = mocker.MagicMock(auto_spec=InputManager)
    mock_flush_pool = mocker.patch.object(mock_input_manager, "flush_pool", return_value=None)
    mock_dump_data_logs = mocker.patch.object(mock_input_manager, "dump_get_data_logs", return_value=None)
    mock_dump_all_nondata_pools = mocker.patch.object(mock_output_manager, "dump_all_nondata_pools", return_value=None)
    task_manager.handle_post_processing(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id="1/1",
        should_flush_im_pool=True,
    )
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)

    mocker.patch.object(mock_output_manager, "dict_to_file_json", return_value=None)
    if not suppress_logs:
        mock_dump_data_logs.call_count == 1
        mock_dump_all_nondata_pools.assert_called_with(args["logs_directory"], args["exclude_info_maps"], "verbose")
    else:
        mock_dump_data_logs.assert_not_called()
        mock_dump_all_nondata_pools.assert_not_called()

    mock_flush_pool.assert_called_once()


def test_handle_post_processing_export_input_tocsv(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    mocker: MockerFixture,
) -> None:
    """Unit test for TaskManager.handle_post_processing() when load_pool_from_file is set to True."""
    mock_input_manager = mocker.MagicMock(auto_spec=InputManager)
    mocker.patch.object(mock_input_manager, "dump_get_data_logs", return_value=None)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)

    mock_combine_saved_input_csv = mocker.patch.object(Utility, "combine_saved_input_csv", return_value=None)

    args = {
        "filters_directory": Path("/fake/filters"),
        "exclude_info_maps": False,
        "variable_name_style": "verbose",
        "graphics_directory": Path("/fake/graphics"),
        "csv_output_directory": Path("/fake/CSV"),
        "json_output_directory": Path("/fake/JSON"),
        "report_directory": Path("/fake/reports"),
        "output_pool_path": Path("/fake/pool"),
        "logs_directory": Path("/fake/logs"),
        "suppress_log_files": True,
        "input_data_csv_export_path": Path("/fake/saved_input"),
        "input_data_csv_import_path": Path("/fake/saved_input"),
        "output_prefix": "output_prefix",
    }
    task_manager.handle_post_processing(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id="1/1",
        should_flush_im_pool=False,
        export_input_data_to_csv=True,
    )

    mock_combine_saved_input_csv.assert_called_once_with(
        TaskManager.INPUT_DATA_CSV_WORKING_FOLDER,
        args["input_data_csv_export_path"],
        args["input_data_csv_import_path"],
    )


def test_run_e2e_simulation(
    mock_output_manager: OutputManager, task_manager: TaskManager, mocker: MockerFixture
) -> None:
    """Test that end-to-end testing is executed correctly."""
    sim_engine_run_tasks = mocker.patch.object(TaskManager, "_handle_simulation_engine_run_tasks")
    args = {
        "json_output_directory": "json_path",
        "convert_variable_table_path": "compare_path",
        "output_prefix": "dummy_prefix",
        "filters_directory": Path("filters"),
        "use_accepted_ranges": True,
    }
    mock_input_manager = mocker.MagicMock()
    add_log = mocker.patch.object(mock_output_manager, "add_log")
    call_order = mocker.MagicMock()
    call_order.attach_mock(sim_engine_run_tasks, "sim_engine_run_tasks")

    task_manager._run_e2e_simulation(args, mock_input_manager, mock_output_manager, "test_task", True, True)

    assert [name for name, _, _ in call_order.mock_calls] == ["sim_engine_run_tasks"]
    sim_engine_run_tasks.assert_called_once_with(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id="test_task",
        produce_graphics=True,
        should_flush_im_pool=True,
    )

    assert add_log.call_count == 2


def test_handle_update_e2e_test_results(
    mock_output_manager: OutputManager, task_manager: TaskManager, mocker: MockerFixture
) -> None:
    """Test that updating end-to-end expected test results executes correctly."""

    # Arrange
    sim_engine_run_tasks = mocker.patch.object(TaskManager, "_handle_simulation_engine_run_tasks")
    add_log = mocker.patch.object(mock_output_manager, "add_log")
    call_order = mocker.MagicMock()
    call_order.attach_mock(sim_engine_run_tasks, "sim_engine_run_tasks")

    mock_input_manager = MagicMock()
    args = {"json_output_directory": "json_path", "output_prefix": "dummy_prefix", "filters_directory": Path("filters")}

    # Act
    task_manager._run_e2e_simulation(args, mock_input_manager, mock_output_manager, "test_task", True, True)

    # Assert
    assert [name for name, _, _ in call_order.mock_calls] == ["sim_engine_run_tasks"]
    sim_engine_run_tasks.assert_called_once_with(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id="test_task",
        produce_graphics=True,
        should_flush_im_pool=True,
    )

    assert add_log.call_count == 2


@pytest.mark.parametrize(
    "task_type",
    [
        TaskType.END_TO_END_TESTING,
        TaskType.UPDATE_E2E_TEST_RESULTS,
    ],
)
def test_process_e2e_group_results(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    mocker: MockerFixture,
    task_type: TaskType,
) -> None:
    """Test successful E2E result comparison and expected-results update processing."""
    e2e_group = "freestall_e2e"
    averaged_results_path = Path("/fake/averaged/results.json")
    output_directory = Path("/fake/output")

    e2e_runs = [
        {
            "output_prefix": "freestall_e2e_run_1",
            "random_seed": 42,
            "log_verbosity": LogVerbosity.ERRORS.value,
            "exclude_info_maps": False,
            "chunkification": False,
            "maximum_memory_usage_percent": 80,
            "maximum_memory_usage": 1000,
            "save_chunk_threshold_call_count": 100,
            "convert_variable_table_path": Path("/fake/conversion.json"),
            "filters_directory": Path("/fake/filters"),
            "use_accepted_ranges": False,
            "logs_directory": Path("/fake/logs"),
            "task_type": task_type,
        }
    ]
    comparison_args = {
        "e2e_group": e2e_group,
        "e2e_runs": e2e_runs,
        "task_id": "E2E comparison 1/1",
    }

    mock_input_manager = mocker.Mock(spec=InputManager)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)
    mocker.patch("RUFAS.task_manager.OutputManager", return_value=mock_output_manager)

    mock_input_audit = mocker.patch.object(TaskManager, "handle_input_data_audit", return_value=True)
    mock_averaging = mocker.patch.object(
        E2ETestResultsHandler,
        "process_test_result_averaging",
        return_value=averaged_results_path,
    )
    expected_results_random_seeds = {
        "Animal": [42, 51],
        "CropAndSoil": [42, 51],
        "Manure": [42, 51],
        "Feed": [42, 51],
    }

    mock_validate_comparison = mocker.patch.object(
        E2ETestResultsHandler,
        "validate_comparison_configuration",
        return_value=(
            False,
            {},
            {},
            expected_results_random_seeds,
        ),
    )
    mock_compare = mocker.patch.object(
        E2ETestResultsHandler,
        "compare_actual_and_expected_test_results",
    )
    mock_update = mocker.patch.object(
        E2ETestResultsHandler,
        "update_expected_test_results",
    )
    mock_post_processing = mocker.patch.object(TaskManager, "handle_post_processing")
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")

    result = task_manager._process_e2e_group_results(
        comparison_args=comparison_args,
        produce_graphics=False,
        metadata_depth_limit=10,
        workers=2,
        output_directory=output_directory,
        verbosity=LogVerbosity.ERRORS,
    )

    if task_type == TaskType.END_TO_END_TESTING:
        assert result == (None, expected_results_random_seeds)
    else:
        assert result == (None, None)

    mock_input_audit.assert_called_once_with(
        e2e_runs[0],
        mock_input_manager,
        mock_output_manager,
        True,
    )
    mock_averaging.assert_called_once_with(
        e2e_group=e2e_group,
        e2e_runs=e2e_runs,
    )
    assert mock_output_manager.is_first_post_processing is False

    if task_type == TaskType.END_TO_END_TESTING:
        mock_validate_comparison.assert_called_once_with(
            e2e_group,
            e2e_runs[0]["convert_variable_table_path"],
            e2e_runs[0]["filters_directory"],
            e2e_runs[0]["use_accepted_ranges"],
        )
        mock_compare.assert_called_once_with(
            json_output_path=averaged_results_path,
            convert_variable_table_path=e2e_runs[0]["convert_variable_table_path"],
            output_prefix=e2e_group,
            must_change_variables=False,
            accepted_ranges={},
            variable_tolerances={},
        )
        mock_post_processing.assert_called_once_with(
            args={**e2e_runs[0], "output_prefix": e2e_group},
            input_manager=mock_input_manager,
            output_manager=mock_output_manager,
            task_id="E2E comparison 1/1",
            should_flush_im_pool=True,
            produce_graphics=False,
            save_results=True,
        )
        mock_update.assert_not_called()

    else:
        mock_update.assert_called_once_with(averaged_results_path, e2e_group, [42])
        mock_validate_comparison.assert_not_called()
        mock_compare.assert_not_called()
        mock_post_processing.assert_not_called()
        mock_add_log.assert_called_once_with(
            "End-to-end testing",
            "Completed generation of new set of end-to-end expected test results",
            info_map={
                "class": TaskManager.__name__,
                "function": TaskManager._process_e2e_group_results.__name__,
                "units": MeasurementUnits.UNITLESS,
            },
        )


def test_process_e2e_group_results_invalid_input(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    mocker: MockerFixture,
    e2e_comparison_args: dict[str, Any],
) -> None:
    """Test that invalid input prevents E2E result averaging."""
    mock_input_manager = mocker.Mock(spec=InputManager)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)
    mocker.patch("RUFAS.task_manager.OutputManager", return_value=mock_output_manager)
    for run in e2e_comparison_args["e2e_runs"]:
        run["task_type"] = TaskType.END_TO_END_TESTING

    mocker.patch.object(TaskManager, "handle_input_data_audit", return_value=False)
    mock_averaging = mocker.patch.object(E2ETestResultsHandler, "process_test_result_averaging")
    mock_post_processing = mocker.patch.object(TaskManager, "handle_post_processing")

    result = task_manager._process_e2e_group_results(
        comparison_args=e2e_comparison_args,
        produce_graphics=False,
        metadata_depth_limit=10,
        workers=2,
        output_directory=Path("/fake/output"),
        verbosity=LogVerbosity.ERRORS,
    )

    assert result == (e2e_comparison_args["e2e_group"], None)
    mock_averaging.assert_not_called()
    mock_post_processing.assert_called_once_with(
        e2e_comparison_args,
        mock_input_manager,
        mock_output_manager,
        e2e_comparison_args["task_id"],
        False,
    )


@pytest.mark.parametrize(
    "failing_method, task_type",
    [
        ("process_test_result_averaging", TaskType.END_TO_END_TESTING),
        ("validate_comparison_configuration", TaskType.END_TO_END_TESTING),
        ("compare_actual_and_expected_test_results", TaskType.END_TO_END_TESTING),
        ("update_expected_test_results", TaskType.UPDATE_E2E_TEST_RESULTS),
    ],
)
def test_process_e2e_group_results_exception(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    mocker: MockerFixture,
    e2e_comparison_args: dict[str, Any],
    failing_method: str,
    task_type: TaskType,
) -> None:
    """Test that E2E processing failures are logged and reported."""
    mock_input_manager = mocker.Mock(spec=InputManager)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)
    mocker.patch("RUFAS.task_manager.OutputManager", return_value=mock_output_manager)

    for run in e2e_comparison_args["e2e_runs"]:
        run["task_type"] = task_type
        run["random_seed"] = 42

    mocker.patch.object(TaskManager, "handle_input_data_audit", return_value=True)
    mocker.patch.object(
        E2ETestResultsHandler,
        "process_test_result_averaging",
        return_value=Path("/fake/averaged/results.json"),
    )
    mocker.patch.object(
        E2ETestResultsHandler,
        "validate_comparison_configuration",
        return_value=(
            False,
            {},
            {},
            {
                "Animal": [42, 51],
                "CropAndSoil": [42, 51],
                "Manure": [42, 51],
                "Feed": [42, 51],
            },
        ),
    )
    mocker.patch.object(E2ETestResultsHandler, "compare_actual_and_expected_test_results")
    mocker.patch.object(E2ETestResultsHandler, "update_expected_test_results")
    mocker.patch.object(TaskManager, "handle_post_processing")

    mock_failing_method = mocker.patch.object(
        E2ETestResultsHandler,
        failing_method,
        side_effect=ValueError("Test processing failure"),
    )
    mock_dump_pools = mocker.patch.object(mock_output_manager, "dump_all_nondata_pools")
    mock_add_error = mocker.patch.object(mock_output_manager, "add_error")

    result = task_manager._process_e2e_group_results(
        comparison_args=e2e_comparison_args,
        produce_graphics=False,
        metadata_depth_limit=10,
        workers=2,
        output_directory=Path("/fake/output"),
        verbosity=LogVerbosity.ERRORS,
    )

    assert result == (e2e_comparison_args["e2e_group"], None)
    mock_failing_method.assert_called_once()
    mock_add_error.assert_called_once()
    assert "Test processing failure" in mock_add_error.call_args.args[1]
    mock_dump_pools.assert_called_once_with(
        e2e_comparison_args["e2e_runs"][0]["logs_directory"],
        e2e_comparison_args["e2e_runs"][0]["exclude_info_maps"],
        "block",
    )


@pytest.mark.parametrize(
    "random_seeds",
    [
        [42],
        [42, 51],
        [42, 51, 60, 70],
        [],
    ],
)
def test_expand_end_to_end_testing_args(
    task_manager: TaskManager,
    random_seeds: list[int],
) -> None:
    """Test that E2E arguments are expanded into one run per random seed."""
    e2e_args = {
        "output_prefix": "freestall_e2e",
        "random_seeds": random_seeds,
        "task_type": TaskType.END_TO_END_TESTING,
        "log_verbosity": LogVerbosity.ERRORS.value,
    }

    expanded_args = task_manager._expand_end_to_end_testing_args(e2e_args)

    assert len(expanded_args) == len(random_seeds)

    for run_number, (random_seed, run_args) in enumerate(zip(random_seeds, expanded_args), start=1):
        assert run_args == {
            "output_prefix": f"freestall_e2e_run_{run_number}",
            "random_seed": random_seed,
            "e2e_group": "freestall_e2e",
            "e2e_run_number": run_number,
            "task_type": TaskType.END_TO_END_TESTING,
            "log_verbosity": LogVerbosity.ERRORS.value,
        }

    assert e2e_args["output_prefix"] == "freestall_e2e"
    assert e2e_args["random_seeds"] == random_seeds
    assert "random_seed" not in e2e_args
    assert "e2e_group" not in e2e_args
    assert "e2e_run_number" not in e2e_args


def test_handle_post_processing_load_pool(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    mocker: MockerFixture,
) -> None:
    """Unit test for TaskManager.handle_post_processing() when load_pool_from_file is set to True."""
    mock_input_manager = mocker.MagicMock(auto_spec=InputManager)
    mocker.patch.object(mock_input_manager, "dump_get_data_logs", return_value=None)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)
    mock_flush_pools = mocker.patch.object(mock_output_manager, "flush_pools", return_value=None)
    mock_load_variables_pool_from_file = mocker.patch.object(
        mock_output_manager, "load_variables_pool_from_file", return_value=None
    )
    mock_set_metadata_prefix = mocker.patch.object(mock_output_manager, "set_metadata_prefix", return_value=None)

    mocker.patch.object(mock_output_manager, "dict_to_file_json", return_value=None)

    args = {
        "filters_directory": Path("/fake/filters"),
        "exclude_info_maps": False,
        "variable_name_style": "verbose",
        "graphics_directory": Path("/fake/graphics"),
        "csv_output_directory": Path("/fake/CSV"),
        "json_output_directory": Path("/fake/JSON"),
        "report_directory": Path("/fake/reports"),
        "output_pool_path": Path("/fake/pool"),
        "logs_directory": Path("/fake/logs"),
        "suppress_log_files": True,
        "output_prefix": "output_prefix",
    }
    task_manager.handle_post_processing(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id="1/1",
        should_flush_im_pool=False,
        load_pool_from_file=True,
    )

    mock_flush_pools.assert_called_once()
    mock_load_variables_pool_from_file.assert_called_once_with(args["output_pool_path"])
    mock_set_metadata_prefix.assert_called_once_with("reload")


def test_handle_post_processing_save_result(
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    mocker: MockerFixture,
) -> None:
    """Unit test for TaskManager.handle_post_processing() when save_result is set to True."""
    mock_input_manager = mocker.MagicMock(auto_spec=InputManager)
    mocker.patch.object(mock_input_manager, "dump_get_data_logs", return_value=None)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)

    mocker.patch.object(mock_output_manager, "dict_to_file_json", return_value=None)
    mock_save_results = mocker.patch.object(mock_output_manager, "save_results", return_value=None)

    args = {
        "filters_directory": Path("/fake/filters"),
        "exclude_info_maps": False,
        "variable_name_style": "verbose",
        "graphics_directory": Path("/fake/graphics"),
        "csv_output_directory": Path("/fake/CSV"),
        "json_output_directory": Path("/fake/JSON"),
        "report_directory": Path("/fake/reports"),
        "output_pool_path": Path("/fake/pool"),
        "logs_directory": Path("/fake/logs"),
        "suppress_log_files": True,
        "output_prefix": "output_prefix",
    }
    task_manager.handle_post_processing(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id="1/1",
        should_flush_im_pool=False,
        save_results=True,
    )

    mock_save_results.assert_called_once_with(
        args["filters_directory"],
        args["exclude_info_maps"],
        False,
        args["report_directory"],
        args["graphics_directory"],
        args["csv_output_directory"],
        args["json_output_directory"],
    )


@pytest.mark.parametrize(
    "suppress_logs, export_input_data_to_csv", [(True, True), (False, True), (True, False), (False, False)]
)
def test_input_data_audit(
    suppress_logs: bool,
    export_input_data_to_csv: bool,
    mock_output_manager: OutputManager,
    task_manager: TaskManager,
    mocker: MockerFixture,
) -> None:
    """Unit test for TaskManager.handle_input_data_audit()"""
    args = {
        "metadata_file_path": Path("/fake/metadata"),
        "output_prefix": "test",
        "logs_directory": Path("/fake/output/logs"),
        "suppress_log_files": suppress_logs,
        "export_input_data_to_csv": export_input_data_to_csv,
        "input_data_csv_export_path": Path("/fake/output/saved_input"),
        "input_root": "",
        "task_id": "1",
    }
    mock_input_manager = mocker.MagicMock(auto_spec=InputManager)
    mocker.patch.object(mock_input_manager, "start_data_processing", return_value=True)
    mock_save_metadata_properties = mocker.patch.object(
        mock_input_manager, "save_metadata_properties", return_value=None
    )
    mocve_export_pool_to_csv = mocker.patch.object(mock_input_manager, "export_pool_to_csv", return_value=None)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)
    task_manager.input_manager = mock_input_manager
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log", return_value=None)

    result = task_manager.handle_input_data_audit(args, mock_input_manager, mock_output_manager, True)
    assert result
    if not suppress_logs:
        mock_add_log.assert_called_with(
            "Saving metadata properties",
            f"Saving metadata properties {args['metadata_file_path']} at {args['logs_directory']}",
            {"class": "TaskManager", "function": "handle_input_data_audit", "units": MeasurementUnits.UNITLESS},
        )
        mock_save_metadata_properties.assert_called_once()
    else:
        mock_save_metadata_properties.assert_not_called()

    if export_input_data_to_csv:
        mocve_export_pool_to_csv.assert_called_once_with(
            args["output_prefix"], TaskManager.INPUT_DATA_CSV_WORKING_FOLDER
        )
    else:
        mocve_export_pool_to_csv.assert_not_called()


@pytest.mark.parametrize(
    "task_type,pre_validate",
    [
        [TaskType.INPUT_DATA_AUDIT, True],
        [TaskType.COMPARE_METADATA_PROPERTIES, True],
        [TaskType.HERD_INITIALIZATION, False],
        [TaskType.SIMULATION_SINGLE_RUN, False],
        [TaskType.POST_PROCESSING, False],
        [TaskType.END_TO_END_TESTING, False],
    ],
)
def test_task(
    task_manager: TaskManager,
    mocker: MockerFixture,
    task_type: TaskType,
    pre_validate: bool,
) -> None:
    """Tests that all available tasks were able to be mapped and run"""
    args = {
        "task_type": task_type,
        "log_verbosity": LogVerbosity.LOGS,
        "exclude_info_maps": False,
        "chunkification": False,
        "save_chunk_threshold_call_count": 0,
        "maximum_memory_usage": 0,
        "maximum_memory_usage_percent": 0,
        "output_prefix": "test",
        "logs_directory": Path("/fake/logs"),
        "filters_directory": Path("/fake/filters"),
        "task_id": 1,
        "random_seed": 924,
        "suppress_log_files": True,
        "metadata_file_path": Path("/fake/logs"),
        "properties_file_path": Path("more/fake/paths"),
        "produce_graphics": False,
    }

    mock_im_init = mocker.patch.object(InputManager, "__init__", return_value=None)
    produce_graphics = False

    mock_handler = mocker.patch.object(TaskManager, "call_handler", return_value=None)
    mock_handle_input_data_audit = mocker.patch.object(TaskManager, "handle_input_data_audit", return_value=True)
    mock_set_random_seed = mocker.patch.object(TaskManager, "set_random_seed", return_value=None)
    mocker.patch.object(OutputManager, "validate_filter_constant_content")
    task_manager.task(
        args,
        produce_graphics,
        2,
        10,
        metadata_path=Path("metadata/path"),
        output_directory=Path("output/"),
        verbosity=LogVerbosity.LOGS,
    )
    mock_im_init.assert_called_once_with(10)

    if pre_validate:
        mock_handler.assert_called_once()
    else:
        mock_handle_input_data_audit.assert_called_once()
        mock_set_random_seed.assert_called_once()
        mock_handler.assert_called_once()


def test_task_invalid_data(mocker: MockerFixture, mock_output_manager: OutputManager) -> None:
    """Unit test for TaskManager.task() with invalid data"""
    task_manager = TaskManager()
    mock_im_init = mocker.patch.object(InputManager, "__init__", return_value=None)

    mock_om_init = mocker.patch("RUFAS.task_manager.OutputManager", return_value=mock_output_manager)

    mock_handler = mocker.patch.object(TaskManager, "call_handler", return_value=None)
    mock_handle_input_data_audit = mocker.patch.object(TaskManager, "handle_input_data_audit", return_value=False)
    mock_handle_post_processing = mocker.patch.object(TaskManager, "handle_post_processing")
    mock_run_startup_sequence = mocker.patch.object(mock_output_manager, "run_startup_sequence")
    mock_add_error = mocker.patch.object(mock_output_manager, "add_error")
    task_manager.output_manager = mock_output_manager

    args = {
        "task_type": TaskType.SIMULATION_SINGLE_RUN,
        "log_verbosity": LogVerbosity.LOGS,
        "exclude_info_maps": False,
        "output_prefix": "test",
        "logs_directory": Path("/fake/logs"),
        "task_id": 1,
        "random_seed": 924,
        "suppress_log_files": True,
        "metadata_file_path": Path("/fake/logs"),
        "properties_file_path": Path("more/fake/paths"),
        "produce_graphics": False,
        "chunkification": False,
        "maximum_memory_usage_percent": 0,
        "maximum_memory_usage": 0,
        "save_chunk_threshold_call_count": 0,
    }
    produce_graphics = False
    result = task_manager.task(
        args,
        produce_graphics,
        1,
        10,
        metadata_path=Path("metadata/path"),
        output_directory=Path("output/"),
        verbosity=LogVerbosity.LOGS,
    )

    assert result is None

    mock_om_init.assert_called_once()
    mock_run_startup_sequence.assert_called_once_with(
        verbosity=LogVerbosity.LOGS,
        exclude_info_maps=args["exclude_info_maps"],
        output_directory=Path("output/"),
        clear_output_directory=False,
        chunkification=False,
        max_memory_usage_percent=0,
        max_memory_usage=0,
        save_chunk_threshold_call_count=0,
        variables_file_path=Path(""),
        output_prefix=args["output_prefix"],
        task_id=args["task_id"],
        is_end_to_end_testing_run=False,
    )
    mock_im_init.assert_called_once_with(10)
    mock_handler.assert_not_called()
    mock_handle_input_data_audit.assert_called_once()

    info_map = {
        "class": TaskManager.__name__,
        "function": TaskManager.task.__name__,
        "units": MeasurementUnits.UNITLESS,
    }
    mock_add_error.assert_called_once_with(
        "No task run", f"Data not valid for {args['output_prefix']}, task not run", info_map
    )

    mock_handle_post_processing.assert_called_once()


def test_task_failed(task_manager: TaskManager) -> None:
    """Tests that error were handled correctly"""
    args = {
        "task_type": "failure",
        "log_verbosity": LogVerbosity.LOGS,
        "exclude_info_maps": False,
        "output_prefix": "test",
        "logs_directory": Path("/fake/logs"),
        "task_id": 1,
        "random_seeds": [924],
        "suppress_log_files": True,
        "metadata_file_path": Path("/fake/logs"),
        "properties_file_path": Path("more/fake/paths"),
        "produce_graphics": False,
        "chunkification": False,
        "maximum_memory_usage_percent": 1,
        "maximum_memory_usage": 0,
        "save_chunk_threshold_call_count": 0,
    }
    produce_graphics = False
    result = task_manager.task(
        args,
        produce_graphics,
        2,
        10,
        metadata_path=Path("metadata/path"),
        output_directory=Path("output/"),
        verbosity=LogVerbosity.LOGS,
    )
    assert result == "test (1)"


@pytest.mark.parametrize(
    "init_herd, save_animals, save_animals_directory",
    [
        (True, True, Path("dummy/path")),
        (True, False, Path("dummy/path")),
        (False, True, Path("dummy/path")),
        (False, False, Path("dummy/path")),
    ],
)
def test_handle_herd_initialization(
    init_herd: bool,
    save_animals: bool,
    save_animals_directory: Path,
    task_manager: TaskManager,
    mock_output_manager: OutputManager,
    mocker: MockerFixture,
) -> None:
    """Tests herd initialization and associated logging."""
    args = {
        "init_herd": init_herd,
        "save_animals": save_animals,
        "save_animals_directory": save_animals_directory,
    }

    mock_herd_factory_init = mocker.patch(
        "RUFAS.biophysical.animal.herd_factory.HerdFactory",
        autospec=True,
    )
    mock_herd_factory = mock_herd_factory_init.return_value
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log", return_value=None)

    task_manager.handle_herd_initialization(args, mock_output_manager)

    info_map = {
        "class": TaskManager.__name__,
        "function": TaskManager.handle_herd_initialization.__name__,
        "units": MeasurementUnits.UNITLESS,
    }
    om_add_log_call_list = [
        call("Herd initialization start", "Initializing herd data...", info_map),
        call("Herd initialization complete", "Herd data initialized.", info_map),
    ]

    mock_add_log.assert_has_calls(om_add_log_call_list)
    mock_herd_factory_init.assert_called_once_with(init_herd, save_animals, save_animals_directory)
    mock_herd_factory.initialize_herd.assert_called_once_with()


def test_single_simulation_run(
    task_manager: TaskManager, mock_output_manager: OutputManager, mocker: MockerFixture
) -> None:
    """Tests single simulation execution and associated logging."""
    mock_handle_herd_initialization = mocker.patch.object(TaskManager, "handle_herd_initialization")

    args: dict[str, Any] = {
        "task_type": TaskType.SIMULATION_SINGLE_RUN,
        "simulation_type": "full_farm",
    }

    mock_simulation_engine_init = mocker.patch(
        "RUFAS.simulation_engine.SimulationEngine",
        autospec=True,
    )
    mock_simulation_engine = mock_simulation_engine_init.return_value
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log", return_value=None)

    task_manager.handle_single_simulation_run(args, mock_output_manager)

    mock_handle_herd_initialization.assert_called_once_with(args, mock_output_manager)

    info_map = {
        "class": TaskManager.__name__,
        "function": TaskManager.handle_single_simulation_run.__name__,
        "units": MeasurementUnits.UNITLESS,
    }
    om_add_log_call_list = [
        call("Starting the simulation", "Starting the simulation", info_map),
        call("Simulation completed", "Simulation completed", info_map),
    ]
    mock_add_log.assert_has_calls(om_add_log_call_list)

    mock_simulation_engine_init.assert_called_once_with(simulation_type=SimulationType.FULL_FARM)
    mock_simulation_engine.simulate.assert_called_once_with()


def test_compare_metadata_properties_tasks(mocker: MockerFixture) -> None:
    """Tests that all compare metadata properties tasks were handled"""
    args = {
        "properties_file_path": Path("fake/properties/path"),
        "comparison_properties_file_path": Path("fake/comparison/properties/path"),
        "logs_directory": Path("/fake/logs"),
    }
    mock_input_manager = MagicMock(name="InputManager")
    mock_output_manager = MagicMock(name="OutputManager")
    produce_graphic = False
    task_id = 6
    should_flush_im_pool = True

    mock_compare_metadata_properties = mocker.patch.object(
        mock_input_manager, "compare_metadata_properties", return_value=None
    )

    TaskManager._handle_compare_metadata_properties_tasks(
        args, mock_input_manager, mock_output_manager, task_id, produce_graphic, should_flush_im_pool
    )

    mock_compare_metadata_properties.assert_called_once_with(
        args["properties_file_path"], args["comparison_properties_file_path"], args["logs_directory"]
    )


def test_herd_init_tasks(mocker: MockerFixture) -> None:
    """Tests that all herd initialization tasks were handled"""
    args = {
        "log_verbosity": "logs",
        "exclude_info_maps": False,
        "output_prefix": "test",
        "logs_directory": "/fake/logs",
        "task_id": 1,
        "random_seeds": [924],
        "suppress_log_files": True,
        "metadata_file_path": "/fake/logs",
        "properties_file_path": "more/fake/paths",
    }
    task_id = 5

    # Create mocks for InputManager and OutputManager
    mock_input_manager = MagicMock(name="InputManager")
    mock_output_manager = MagicMock(name="OutputManager")
    produce_graphic = False
    should_flush_im_pool = True
    mock_handle_herd_initialization = mocker.patch.object(TaskManager, "handle_herd_initialization", return_value=None)
    mock_handle_post_processing = mocker.patch.object(TaskManager, "handle_post_processing", return_value=None)

    TaskManager._handle_herd_init_tasks(
        args, mock_input_manager, mock_output_manager, task_id, produce_graphic, should_flush_im_pool
    )
    mock_handle_herd_initialization.assert_called_once_with(args=args, output_manager=mock_output_manager)
    mock_handle_post_processing.assert_called_once_with(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id=task_id,
        should_flush_im_pool=should_flush_im_pool,
    )


@pytest.mark.parametrize("input_patch,produce_graphics", [(True, True), (False, True), (False, False), (True, False)])
def test_simulation_engine_run_tasks(input_patch: bool, produce_graphics: bool, mocker: MockerFixture) -> None:
    """Tests that all simulation engine run tasks were handled"""
    args = {
        "log_verbosity": "logs",
        "exclude_info_maps": False,
        "output_prefix": "test",
        "logs_directory": "/fake/logs",
        "task_id": 1,
        "random_seeds": [924],
        "suppress_log_files": True,
        "metadata_file_path": "/fake/logs",
        "properties_file_path": "more/fake/paths",
        "input_patch": input_patch,
    }
    task_id = 5
    mock_input_manager = MagicMock(name="InputManager")
    mock_output_manager = MagicMock(name="OutputManager")

    mock_handle_single_simulation_run = mocker.patch.object(
        TaskManager, "handle_single_simulation_run", return_value=None
    )
    mock_handle_post_processing = mocker.patch.object(TaskManager, "handle_post_processing", return_value=None)
    mock_deep_merge = mocker.patch.object(Utility, "deep_merge", return_value=None)

    TaskManager._handle_simulation_engine_run_tasks(
        args, mock_input_manager, mock_output_manager, task_id, produce_graphics, should_flush_im_pool=True
    )
    if input_patch:
        mock_deep_merge.assert_called_once_with(mock_input_manager.pool, args["input_patch"])
    else:
        mock_deep_merge.assert_not_called()

    mock_handle_single_simulation_run.assert_called_once_with(args, mock_output_manager)
    mock_handle_post_processing.assert_called_once_with(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id=task_id,
        should_flush_im_pool=True,
        produce_graphics=produce_graphics,
        save_results=True,
    )


@pytest.mark.parametrize("produce_graphics", [True, False])
def test_postprocessing_tasks(produce_graphics: bool, mocker: MockerFixture) -> None:
    """Tests that all postprocessing tasks were handled"""
    args = {
        "log_verbosity": "logs",
        "exclude_info_maps": False,
        "output_prefix": "test",
        "logs_directory": "/fake/logs",
        "task_id": 1,
        "random_seeds": [924],
        "suppress_log_files": True,
        "metadata_file_path": "/fake/logs",
        "properties_file_path": "more/fake/paths",
    }
    task_id = 5
    mock_input_manager = MagicMock(name="InputManager")
    mock_output_manager = MagicMock(name="OutputManager")
    should_flush_im_pool = True

    mock_handle_post_processing = mocker.patch.object(TaskManager, "handle_post_processing", return_value=None)

    TaskManager._handle_postprocessing_tasks(
        args, mock_input_manager, mock_output_manager, task_id, produce_graphics, should_flush_im_pool
    )
    mock_handle_post_processing.assert_called_once_with(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id=task_id,
        should_flush_im_pool=True,
        produce_graphics=produce_graphics,
    )


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::UserWarning")
@pytest.mark.parametrize(
    "multi_run_args, expected_output_prefixes, expected_input_patches",
    [
        (
            {
                "task_type": "SENSITIVITY_ANALYSIS",
                "output_prefix": "Task 2",
                "log_verbosity": "errors",
                "sampler": "fractional_factorial",
                "random_seeds": [42],
                "SA_load_balancing_start": 0,
                "SA_load_balancing_stop": 1,
                "skip_values": 0,
                "sampler_n": 2,
                "SA_input_variables": [
                    {
                        "variable_name": "animal.herd_information.calf_num",
                        "lower_bound": 6,
                        "upper_bound": 10,
                        "data_type": "int",
                    },
                    {
                        "variable_name": "animal.herd_information.cow_num",
                        "lower_bound": 98,
                        "upper_bound": 102,
                        "data_type": "int",
                    },
                    {
                        "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                        "lower_bound": 378,
                        "upper_bound": 382,
                        "data_type": "int",
                    },
                ],
            },
            [
                "Task 2 run 1",
                "Task 2 run 2",
                "Task 2 run 3",
                "Task 2 run 4",
                "Task 2 run 5",
                "Task 2 run 6",
                "Task 2 run 7",
                "Task 2 run 8",
            ],
            [
                {
                    "animal": {
                        "herd_information": {"calf_num": 10, "cow_num": 102},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 382}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 10, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 382}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 10, "cow_num": 102},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 378}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 10, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 378}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 378}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 102},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 378}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 382}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 102},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 382}},
                    }
                },
            ],
        ),
        (
            {
                "task_type": "SENSITIVITY_ANALYSIS",
                "output_prefix": "Task 3",
                "log_verbosity": "errors",
                "sampler": "sobol",
                "random_seeds": [42],
                "SA_load_balancing_start": 0,
                "SA_load_balancing_stop": 1,
                "skip_values": 0,
                "sampler_n": 2,
                "SA_input_variables": [
                    {
                        "variable_name": "animal.herd_information.calf_num",
                        "lower_bound": 6,
                        "upper_bound": 10,
                        "data_type": "int",
                    },
                    {
                        "variable_name": "animal.herd_information.cow_num",
                        "lower_bound": 98,
                        "upper_bound": 102,
                        "data_type": "int",
                    },
                    {
                        "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                        "lower_bound": 378,
                        "upper_bound": 382,
                        "data_type": "int",
                    },
                ],
            },
            [
                "Task 3 run 01",
                "Task 3 run 02",
                "Task 3 run 03",
                "Task 3 run 04",
                "Task 3 run 05",
                "Task 3 run 06",
                "Task 3 run 07",
                "Task 3 run 08",
                "Task 3 run 09",
                "Task 3 run 10",
                "Task 3 run 11",
                "Task 3 run 12",
                "Task 3 run 13",
                "Task 3 run 14",
                "Task 3 run 15",
                "Task 3 run 16",
            ],
            [
                {
                    "animal": {
                        "herd_information": {"calf_num": 7, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 7, "cow_num": 99},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 7, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 7, "cow_num": 99},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 99},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 99},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 381}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 9, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 8, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 9, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 9, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 9, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 8, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 8, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 8, "cow_num": 101},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 379}},
                    }
                },
            ],
        ),
        (
            {
                "task_type": "SENSITIVITY_ANALYSIS",
                "output_prefix": "Task 4",
                "log_verbosity": "errors",
                "sampler": "morris",
                "random_seeds": [42],
                "SA_load_balancing_start": 0,
                "SA_load_balancing_stop": 1,
                "skip_values": 0,
                "sampler_n": 2,
                "SA_input_variables": [
                    {
                        "variable_name": "animal.herd_information.calf_num",
                        "lower_bound": 6,
                        "upper_bound": 10,
                        "data_type": "int",
                    },
                    {
                        "variable_name": "animal.herd_information.cow_num",
                        "lower_bound": 98,
                        "upper_bound": 102,
                        "data_type": "int",
                    },
                    {
                        "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                        "lower_bound": 378,
                        "upper_bound": 382,
                        "data_type": "int",
                    },
                ],
            },
            [
                "Task 4 run 1",
                "Task 4 run 2",
                "Task 4 run 3",
                "Task 4 run 4",
                "Task 4 run 5",
                "Task 4 run 6",
                "Task 4 run 7",
                "Task 4 run 8",
            ],
            [
                {
                    "animal": {
                        "herd_information": {"calf_num": 10, "cow_num": 100},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 380}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 7, "cow_num": 100},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 380}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 7, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 380}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 7, "cow_num": 98},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 378}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 8, "cow_num": 102},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 380}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 102},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 380}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 99},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 380}},
                    }
                },
                {
                    "animal": {
                        "herd_information": {"calf_num": 6, "cow_num": 99},
                        "animal_config": {"management_decisions": {"breeding_start_day_h": 378}},
                    }
                },
            ],
        ),
    ],
)
def test_expand_sensitivity_analysis_args(
    multi_run_args: dict[str, Any],
    expected_output_prefixes: list[str],
    expected_input_patches: list[dict[str, dict[str, dict[str, Any]]]],
    task_manager: TaskManager,
) -> None:
    """Unit test for TaskManager._expand_sensitivity_analysis_args() with fractional_factorial and sobol methods
    as samplers."""
    result = task_manager._expand_sensitivity_analysis_args(multi_run_args)
    expected_output = [
        {
            "task_type": TaskType.SIMULATION_SINGLE_RUN,
            "output_prefix": expected_output_prefixes[i],
            "log_verbosity": "errors",
            "sampler": multi_run_args["sampler"],
            "random_seed": multi_run_args["random_seeds"][0],
            "SA_load_balancing_start": 0,
            "SA_load_balancing_stop": 1,
            "skip_values": 0,
            "sampler_n": 2,
            "SA_input_variables": [
                {
                    "variable_name": "animal.herd_information.calf_num",
                    "lower_bound": 6,
                    "upper_bound": 10,
                    "data_type": "int",
                },
                {
                    "variable_name": "animal.herd_information.cow_num",
                    "lower_bound": 98,
                    "upper_bound": 102,
                    "data_type": "int",
                },
                {
                    "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                    "lower_bound": 378,
                    "upper_bound": 382,
                    "data_type": "int",
                },
            ],
            "input_patch": expected_input_patches[i],
        }
        for i in range(len(expected_output_prefixes))
    ]

    assert result == expected_output


@pytest.mark.parametrize(
    "multi_run_args",
    [
        {
            "task_type": "SENSITIVITY_ANALYSIS",
            "output_prefix": "Task 4",
            "log_verbosity": "errors",
            "sampler": "invalid_sampler",
            "random_seeds": [42],
            "SA_load_balancing_start": 0,
            "SA_load_balancing_stop": 1,
            "SA_input_variables": [
                {
                    "variable_name": "animal.herd_information.calf_num",
                    "lower_bound": 6,
                    "upper_bound": 10,
                    "data_type": "int",
                },
                {
                    "variable_name": "animal.herd_information.cow_num",
                    "lower_bound": 98,
                    "upper_bound": 102,
                    "data_type": "int",
                },
                {
                    "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                    "lower_bound": 378,
                    "upper_bound": 382,
                    "data_type": "int",
                },
            ],
        },
        {
            "task_type": "SENSITIVITY_ANALYSIS",
            "output_prefix": "Task 5",
            "log_verbosity": "warning",
            "sampler": "random_sampler",
            "random_seeds": [42],
            "SA_load_balancing_start": 0,
            "SA_load_balancing_stop": 1,
            "SA_input_variables": [
                {
                    "variable_name": "animal.herd_information.calf_num",
                    "lower_bound": 6,
                    "upper_bound": 10,
                    "data_type": "int",
                },
                {
                    "variable_name": "animal.herd_information.cow_num",
                    "lower_bound": 98,
                    "upper_bound": 102,
                    "data_type": "int",
                },
                {
                    "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                    "lower_bound": 378,
                    "upper_bound": 382,
                    "data_type": "int",
                },
            ],
        },
    ],
)
def test_expand_sensitivity_analysis_args_invalid_sampler(
    multi_run_args: dict[str, Any],
    mock_output_manager: OutputManager,
    task_manager: TaskManager,
    mocker: MockerFixture,
) -> None:
    """Unit test for TaskManager._expand_sensitivity_analysis_args() with invalid sampler"""
    mock_add_log = mocker.patch.object(mock_output_manager, "add_log")
    task_manager.output_manager = mock_output_manager

    with pytest.raises(ValueError) as exception_raised:
        task_manager._expand_sensitivity_analysis_args(multi_run_args)

    mock_add_log.assert_called_once_with(
        "Invalid sampler",
        f"The sampler {multi_run_args['sampler']} is not supported",
        {
            "class": TaskManager.__name__,
            "function": TaskManager.task.__name__,
            "units": MeasurementUnits.UNITLESS,
            "output_prefix": multi_run_args["output_prefix"],
        },
    )
    assert str(exception_raised.value) == f"INVALID SAMPLER: The sampler {multi_run_args['sampler']} is not supported"


@pytest.mark.parametrize(
    "single_run_tasks, produce_graphics, metadata_depth_limit",
    [
        (
            [
                {
                    "task_type": TaskType.SIMULATION_SINGLE_RUN,
                    "metadata_file_path": Path("input/metadata/default_metadata.json"),
                    "output_prefix": "default",
                    "log_verbosity": LogVerbosity.LOGS,
                    "random_seed": 42,
                    "properties_file_path": Path("input/metadata/properties/default.json"),
                    "comparison_properties_file_path": Path("input/metadata/properties/default.json"),
                    "variable_name_style": "basic",
                    "exclude_info_maps": False,
                    "init_herd": False,
                    "save_animals": False,
                    "save_animals_directory": Path("output"),
                    "filters_directory": Path("output/output_filters"),
                    "csv_output_directory": Path("output/CSVs"),
                    "json_output_directory": Path("output/JSONs"),
                    "report_directory": Path("output/reports"),
                    "graphics_directory": Path("output/graphics"),
                    "logs_directory": Path("output/logs"),
                    "suppress_log_files": False,
                    "output_pool_path": Path("."),
                    "multi_run_counts": 4,
                    "sampler": "sobol",
                    "skip_values": 0,
                    "sampler_n": 2,
                    "SA_load_balancing_start": 0,
                    "SA_load_balancing_stop": 1,
                    "input_patch": None,
                    "task_id": 1,
                },
                {
                    "task_type": TaskType.SIMULATION_SINGLE_RUN,
                    "metadata_file_path": Path("input/metadata/default_metadata.json"),
                    "output_prefix": "default",
                    "log_verbosity": LogVerbosity.WARNINGS,
                    "random_seed": 31415,
                    "properties_file_path": Path("input/metadata/properties/default.json"),
                    "comparison_properties_file_path": Path("input/metadata/properties/default.json"),
                    "variable_name_style": "basic",
                    "exclude_info_maps": False,
                    "init_herd": False,
                    "save_animals": False,
                    "save_animals_directory": Path("output"),
                    "filters_directory": Path("output/output_filters"),
                    "csv_output_directory": Path("output/CSVs"),
                    "json_output_directory": Path("output/JSONs"),
                    "report_directory": Path("output/reports"),
                    "graphics_directory": Path("output/graphics"),
                    "logs_directory": Path("output/logs"),
                    "suppress_log_files": False,
                    "output_pool_path": Path("."),
                    "multi_run_counts": 4,
                    "sampler": "sobol",
                    "skip_values": 0,
                    "sampler_n": 2,
                    "SA_load_balancing_start": 0,
                    "SA_load_balancing_stop": 1,
                    "input_patch": None,
                    "task_id": 1,
                },
            ],
            True,
            10,
        ),
        (
            [
                {
                    "task_type": "HERD_INITIALIZATION",
                    "metadata_file_path": "input/metadata/default_metadata.json",
                    "output_prefix": "herd_init",
                    "save_animals": True,
                    "log_verbosity": "errors",
                    "random_seed": 42,
                },
                {
                    "task_type": "SENSITIVITY_ANALYSIS",
                    "output_prefix": "Task 5",
                    "log_verbosity": "errors",
                    "sampler": "fractional_factorial",
                    "random_seed": 42,
                    "SA_load_balancing_start": 0,
                    "SA_load_balancing_stop": 1,
                    "SA_input_variables": [
                        {
                            "variable_name": "animal.herd_information.calf_num",
                            "lower_bound": 6,
                            "upper_bound": 10,
                            "data_type": "int",
                        },
                        {
                            "variable_name": "animal.herd_information.cow_num",
                            "lower_bound": 98,
                            "upper_bound": 102,
                            "data_type": "int",
                        },
                        {
                            "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                            "lower_bound": 378,
                            "upper_bound": 382,
                            "data_type": "int",
                        },
                    ],
                },
            ],
            False,
            8,
        ),
    ],
)
def test_run_tasks(
    single_run_tasks: list[dict[str, Any]],
    produce_graphics: bool,
    metadata_depth_limit: int,
    task_manager: TaskManager,
    mocker: MockerFixture,
) -> None:
    """Unit tests for TaskManager._run_tasks() with all tasks run successfully."""
    task_manager = TaskManager()
    mock_task = mocker.patch.object(task_manager, "task", return_value=None)

    task_manager.pool = None
    verbosity = None

    failed_tasks = task_manager._run_tasks(
        single_run_tasks,
        produce_graphics=produce_graphics,
        metadata_depth_limit=metadata_depth_limit,
        workers=1,
        metadata_path=Path("metadata/path"),
        output_directory=Path("output"),
        verbosity=verbosity,
    )

    assert failed_tasks == []

    mock_task_call_list = [
        call(
            single_run_task,
            metadata_path=Path("metadata/path"),
            produce_graphics=produce_graphics,
            metadata_depth_limit=metadata_depth_limit,
            workers=1,
            output_directory=Path("output"),
            verbosity=verbosity,
        )
        for single_run_task in single_run_tasks
    ]
    mock_task.assert_has_calls(mock_task_call_list)


@pytest.mark.parametrize(
    "single_run_tasks, produce_graphics, metadata_depth_limit, task_return_values",
    [
        (
            [
                {"dummy": "task"},
                {
                    "task_type": TaskType.SIMULATION_SINGLE_RUN,
                    "metadata_file_path": Path("input/metadata/default_metadata.json"),
                    "output_prefix": "default",
                    "log_verbosity": LogVerbosity.WARNINGS,
                    "random_seed": 42,
                    "properties_file_path": Path("input/metadata/properties/default.json"),
                    "comparison_properties_file_path": Path("input/metadata/properties/default.json"),
                    "variable_name_style": "verbose",
                    "exclude_info_maps": False,
                    "init_herd": False,
                    "save_animals": False,
                    "save_animals_directory": Path("output"),
                    "filters_directory": Path("output/output_filters"),
                    "csv_output_directory": Path("output/CSVs"),
                    "json_output_directory": Path("output/JSONs"),
                    "report_directory": Path("output/reports"),
                    "graphics_directory": Path("output/graphics"),
                    "logs_directory": Path("output/logs"),
                    "suppress_log_files": False,
                    "output_pool_path": Path("."),
                    "multi_run_counts": 4,
                    "sampler": "sobol",
                    "skip_values": 0,
                    "sampler_n": 2,
                    "SA_load_balancing_start": 0,
                    "SA_load_balancing_stop": 1,
                    "input_patch": None,
                    "task_id": 1,
                },
            ],
            True,
            10,
            ["default (1)", None],
        ),
        (
            [
                {"dummy": "task"},
                {
                    "task_type": "SENSITIVITY_ANALYSIS",
                    "output_prefix": "Task 1",
                    "log_verbosity": "errors",
                    "sampler": "fractional_factorial",
                    "random_seed": 42,
                    "SA_load_balancing_start": 0,
                    "SA_load_balancing_stop": 1,
                    "SA_input_variables": [
                        {
                            "variable_name": "animal.herd_information.calf_num",
                            "lower_bound": 6,
                            "upper_bound": 10,
                            "data_type": "int",
                        },
                        {
                            "variable_name": "animal.herd_information.cow_num",
                            "lower_bound": 98,
                            "upper_bound": 102,
                            "data_type": "int",
                        },
                        {
                            "variable_name": "animal.animal_config.management_decisions.breeding_start_day_h",
                            "lower_bound": 378,
                            "upper_bound": 382,
                            "data_type": "int",
                        },
                    ],
                },
            ],
            False,
            8,
            ["default (1)", None],
        ),
        (
            [
                {"dummy": "task"},
                {"dummy": "task"},
                {
                    "task_type": "SIMULATION_SINGLE_RUN",
                    "metadata_file_path": "input/metadata/default_metadata.json",
                    "output_prefix": "Task 2",
                    "log_verbosity": "errors",
                    "random_seed": 42,
                },
            ],
            False,
            8,
            ["default (1)", "default (2)", None],
        ),
    ],
)
def test_run_tasks_fail(
    single_run_tasks: list[dict[str, Any]],
    produce_graphics: bool,
    metadata_depth_limit: int,
    task_return_values: list[str | None],
    mock_output_manager: OutputManager,
    task_manager: TaskManager,
    mocker: MockerFixture,
) -> None:
    """Unit tests for TaskManager._run_tasks() with failed tasks."""
    task_manager = TaskManager()
    mock_task = mocker.patch.object(task_manager, "task")
    mock_task.side_effect = task_return_values

    mock_om_init = mocker.patch("RUFAS.task_manager.OutputManager", return_value=mock_output_manager)
    mock_add_error = mocker.patch.object(mock_output_manager, "add_error", return_value=None)

    task_manager.pool = None
    verbosity = LogVerbosity.LOGS

    failed_tasks = task_manager._run_tasks(
        single_run_tasks,
        produce_graphics=produce_graphics,
        metadata_depth_limit=metadata_depth_limit,
        workers=1,
        metadata_path=Path("metadata/path"),
        output_directory=Path("output"),
        verbosity=verbosity,
    )

    mock_om_init.assert_called_once()
    info_map = {"class": TaskManager.__name__, "function": TaskManager._run_tasks.__name__}
    failed = [fail for fail in task_return_values if fail is not None]
    assert failed_tasks == failed
    mock_add_error.assert_called_once_with(
        "Task(s) failed",
        f"Failed task(s) and output prefix are: {failed}",
        info_map,
    )


def test_call_handler(mocker: MockerFixture) -> None:
    """Tests that wrapper handler function were handled"""
    args = {
        "log_verbosity": "logs",
        "exclude_info_maps": False,
        "output_prefix": "test",
        "logs_directory": "/fake/logs",
        "task_id": 1,
        "random_seed": 924,
        "suppress_log_files": True,
        "metadata_file_path": "/fake/logs",
        "properties_file_path": "more/fake/paths",
    }
    task_id = 5
    mock_input_manager = MagicMock(name="InputManager")
    mock_output_manager = MagicMock(name="OutputManager")
    produce_graphics = False
    should_flush_im_pool = True

    # Call the call_handler method
    mock_handle_post_processing = mocker.patch.object(TaskManager, "_handle_postprocessing_tasks", return_value=None)

    TaskManager.call_handler(
        mock_handle_post_processing,
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id=task_id,
        produce_graphics=produce_graphics,
        should_flush_im_pool=should_flush_im_pool,
    )

    mock_handle_post_processing.assert_called_once_with(
        args, mock_input_manager, mock_output_manager, task_id, produce_graphics, should_flush_im_pool
    )


def test_input_data_audit_tasks(mocker: MockerFixture) -> None:
    """Tests that all input data audit tasks were handled"""
    args = {
        "log_verbosity": LogVerbosity.LOGS,
        "exclude_info_maps": False,
        "output_prefix": "test",
        "logs_directory": Path("/fake/logs"),
        "task_id": 1,
        "random_seed": 924,
        "suppress_log_files": True,
        "metadata_file_path": Path("/fake/logs"),
        "properties_file_path": Path("more/fake/paths"),
    }
    task_id = 5

    mock_handle_input_data_audit = mocker.patch.object(TaskManager, "handle_input_data_audit", return_value=None)
    mock_handle_post_processing = mocker.patch.object(TaskManager, "handle_post_processing", return_value=None)

    mock_input_manager = mocker.MagicMock(auto_spec=InputManager)
    mocker.patch("RUFAS.task_manager.InputManager", return_value=mock_input_manager)

    mock_output_manager = mocker.MagicMock(auto_spec=OutputManager)
    produce_graphic = False
    should_flush_im_pool = True

    TaskManager._handle_input_data_audit_tasks(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id=task_id,
        produce_grahics=produce_graphic,
        should_flush_im_pool=should_flush_im_pool,
    )

    mock_handle_input_data_audit.assert_called_once_with(
        args=args, input_manager=mock_input_manager, output_manager=mock_output_manager, eager_termination=False
    )
    mock_handle_post_processing.assert_called_once_with(
        args=args,
        input_manager=mock_input_manager,
        output_manager=mock_output_manager,
        task_id=task_id,
        should_flush_im_pool=True,
    )


def test_handle_data_collection_app_update(mocker: MockerFixture, task_manager: TaskManager) -> None:
    """Tests that the DataCollectionAppUpdater is initialized and called correctly."""
    mock_init = mocker.patch("RUFAS.data_collection_app_updater.DataCollectionAppUpdater.__init__", return_value=None)
    mock_update = mocker.patch(
        "RUFAS.data_collection_app_updater.DataCollectionAppUpdater.update_data_collection_app", return_value=None
    )
    args = {"task_manager_metadata_properties": {"task_properties": {"dummy": "property"}}}

    task_manager._handle_data_collection_app_update(args, mocker.MagicMock(), mocker.MagicMock(), "test", False, False)

    mock_init.assert_called_once()
    mock_update.assert_called_once()


@pytest.mark.parametrize(
    "dependencies, installed_versions, missing_package, expected_error, error_message_part",
    [
        # Case 1: all dependencies are satisfied
        (
            ["numpy==2.2.0"],
            {"numpy": "2.2.0"},
            None,
            None,
            None,
        ),
        # Case 2: missing package
        (
            ["numpy>=1.24.0"],
            {},
            "numpy",
            RuntimeError,
            "Required package 'numpy' is not installed",
        ),
        # Case 3: wrong version
        (
            ["numpy>=2.0.0"],
            {"numpy": "1.24.0"},
            None,
            RuntimeError,
            "Required package 'numpy' version does not match. Installed: 1.24.0, Required: >=2.0.0",
        ),
    ],
)
def test_check_dependencies(
    dependencies: list[str],
    installed_versions: dict[str, str],
    missing_package: str | None,
    expected_error: type[Exception] | None,
    error_message_part: str | None,
    mocker: MockerFixture,
) -> None:
    """Test the check_dependencies method of TaskManager."""
    task_manager = TaskManager()
    mock_log_error = mocker.patch.object(task_manager.output_manager, "add_error")
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mock_tomllib_load = mocker.patch("tomllib.load")
    mock_tomllib_load.return_value = {"project": {"dependencies": dependencies}}

    mocker.patch(
        "RUFAS.task_manager.get_installed_version",
        side_effect=lambda pkg: (
            (_ for _ in ()).throw(PackageNotFoundError()) if pkg == missing_package else installed_versions[pkg]
        ),
    )

    if expected_error:
        with pytest.raises(expected_error, match=error_message_part):
            task_manager.check_dependencies()
        assert mock_log_error.called
    else:
        task_manager.check_dependencies()
        mock_log_error.assert_not_called()


def test_check_dependencies_invalid_requirement(mocker: MockerFixture) -> None:
    """Test that check_dependencies raises an error for invalid dependency strings."""
    task_manager = TaskManager()
    mock_log_error = mocker.patch.object(task_manager.output_manager, "add_error")
    mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mock_tomllib_load = mocker.patch("tomllib.load")
    mock_tomllib_load.return_value = {"project": {"dependencies": ["numpy>>1.0"]}}

    with pytest.raises(RuntimeError, match="Invalid dependency string"):
        task_manager.check_dependencies()

    mock_log_error.assert_called_once()


@pytest.mark.parametrize(
    "python_version, pyproject_data, open_side_effect, load_side_effect, expected_error, error_message",
    [
        # Valid case, no exception expected
        ((3, 12, 1), {"project": {"requires-python": ">=3.12, <=3.13"}}, None, None, None, None),
        # tomllib not available (Python 3.10 or earlier)
        (
            (3, 10, 0),
            None,
            None,
            ImportError,
            RuntimeError,
            f"RUFAS requires Python {str(MINIMUM_PYTHON_VERSION)} or later. Please upgrade your Python version.",
        ),
        # pyproject.toml not found
        ((3, 12, 1), None, FileNotFoundError, None, RuntimeError, "pyproject.toml file not found"),
        # Missing requires-python field
        ((3, 12, 1), {"project": {}}, None, None, RuntimeError, "The 'requires-python' field is missing"),
        # Incompatible Python version
        (
            (3, 11, 0),
            {"project": {"requires-python": ">=3.12, <=3.13"}},
            None,
            None,
            RuntimeError,
            "RUFAS requires Python >=3.12, <=3.13",
        ),
        # Unexpected error
        (
            (3, 12, 1),
            None,
            RuntimeError("Unexpected error"),
            None,
            RuntimeError,
            "An unexpected error occurred while checking the Python version",
        ),
        # Python version mismatch
        (
            (3, 12, 1),
            {"project": {"requires-python": ">=3.12"}},
            None,
            None,
            None,
            "RUFAS requires Python >=3.12",
        ),
    ],
)
def test_check_python_version(
    mocker: MockerFixture,
    python_version: tuple[int, int, int],
    pyproject_data: dict[str, Any],
    open_side_effect: Exception | None,
    load_side_effect: Exception | None,
    expected_error: Type[Exception] | None,
    error_message: str | None,
) -> None:
    """Test the check_python_version method of TaskManager."""
    task_manager = TaskManager()
    version_mock = SimpleNamespace(major=python_version[0], minor=python_version[1], micro=python_version[2])
    mocker.patch("sys.version_info", version_mock)
    mock_tomllib_load = mocker.patch("tomllib.load")
    mock_open = mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mock_log_error = mocker.patch.object(task_manager.output_manager, "add_error")

    if open_side_effect:
        mock_open.side_effect = open_side_effect
    if load_side_effect:
        mock_tomllib_load.side_effect = load_side_effect
    if pyproject_data:
        mock_tomllib_load.return_value = pyproject_data

    if expected_error:
        with pytest.raises(expected_error, match=error_message):
            task_manager.check_python_version()
    else:
        if error_message and "RUFAS requires Python >=3.12" in error_message:
            mocker.patch("RUFAS.task_manager.MINIMUM_PYTHON_VERSION", Version("3.11"))
            task_manager.check_python_version()
            mock_log_error.assert_called_once_with(
                "Python pyproject.toml version mismatch",
                mocker.ANY,
                {"class": TaskManager.__name__, "function": "check_python_version"},
            )
        else:
            task_manager.check_python_version()
            mock_log_error.assert_not_called()


@pytest.mark.parametrize(
    "pyproject_data, open_side_effect, load_side_effect, expected_version, expected_log_error",
    [
        # Valid case: RUFAS version is successfully read
        ({"project": {"version": "1.2.3"}}, None, None, "1.2.3", None),
        # pyproject.toml file not found
        (None, FileNotFoundError, None, "Unknown", "Unable to read RUFAS version from pyproject.toml file."),
        # Missing 'version' field in pyproject.toml
        ({"project": {}}, None, None, "Unknown", "Unable to read RUFAS version from pyproject.toml file."),
        # Unexpected error during file read or parsing
        (
            None,
            None,
            RuntimeError("Unexpected error"),
            "Unknown",
            "Unable to read RUFAS version from pyproject.toml file.",
        ),
    ],
)
def test_get_rufas_version(
    mocker: MockerFixture,
    pyproject_data: dict[str, Any] | None,
    open_side_effect: Exception | None,
    load_side_effect: Exception | None,
    expected_version: str,
    expected_log_error: str | None,
) -> None:
    """Test the get_rufas_version method of TaskManager."""
    task_manager = TaskManager()
    mock_tomllib_load = mocker.patch("tomllib.load")
    mock_open = mocker.patch("builtins.open", mocker.mock_open(read_data=b""))
    mock_log_error = mocker.patch.object(task_manager.output_manager, "add_error")

    if open_side_effect:
        mock_open.side_effect = open_side_effect
    if load_side_effect:
        mock_tomllib_load.side_effect = load_side_effect
    if pyproject_data:
        mock_tomllib_load.return_value = pyproject_data

    version = task_manager.get_rufas_version()

    assert version == expected_version

    if expected_log_error:
        mock_log_error.assert_called_once_with(
            "Error reading RuFaS version",
            mocker.ANY,
            {"class": TaskManager.__name__, "function": "get_rufas_version"},
        )
    else:
        mock_log_error.assert_not_called()


@pytest.mark.parametrize(
    "task_type, init_herd",
    [
        (TaskType.HERD_INITIALIZATION, False),
        (TaskType.SIMULATION_SINGLE_RUN, True),
        (TaskType.END_TO_END_TESTING, True),
    ],
)
def test_check_herd_save_conflicts_shared_directory(
    task_manager: TaskManager,
    mocker: MockerFixture,
    task_type: TaskType,
    init_herd: bool,
) -> None:
    """Test that runs saving herds to the same directory are rejected."""
    run = {
        "task_type": task_type,
        "init_herd": init_herd,
        "save_animals": True,
        "save_animals_directory": Path("output/."),
        "output_prefix": "first",
    }
    other_run = {**run, "save_animals_directory": Path("output"), "output_prefix": "second"}
    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    with pytest.raises(ValueError, match=r"\(first, second\)"):
        task_manager._check_herd_save_conflicts([run, other_run])

    mock_add_error.assert_called_once()
    assert mock_add_error.call_args.args[0] == "Herd save directory conflict"


@pytest.mark.parametrize(
    "overrides",
    [
        {"save_animals_directory": Path("output/other")},
        {"save_animals": False},
        {"init_herd": False},
        {"task_type": TaskType.POST_PROCESSING},
    ],
)
def test_check_herd_save_conflicts_no_conflict(
    task_manager: TaskManager,
    mocker: MockerFixture,
    overrides: dict[str, Any],
) -> None:
    """Test that runs which cannot overwrite each other's herd files are accepted."""
    run = {
        "task_type": TaskType.SIMULATION_SINGLE_RUN,
        "init_herd": True,
        "save_animals": True,
        "save_animals_directory": Path("output"),
        "output_prefix": "first",
    }
    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    task_manager._check_herd_save_conflicts([run, {**run, **overrides}])

    mock_add_error.assert_not_called()


def _pool_reload_run(output_prefix: str) -> dict[str, Any]:
    """Create the arguments of a run that reloads saved output pools."""
    return {
        "task_type": TaskType.POST_PROCESSING,
        "output_prefix": output_prefix,
        "load_saved_output_pools": True,
        "saved_output_pools": [{"name": "baseline", "path": Path("output/saved_pools/baseline.json")}],
        "csv_output_directory": Path("output/CSVs"),
        "json_output_directory": Path("output/JSONs"),
        "report_directory": Path("output/reports"),
        "graphics_directory": Path("output/graphics"),
        "logs_directory": Path("output/logs"),
        "suppress_log_files": False,
    }


def test_check_pool_reload_conflicts_shared_directories(task_manager: TaskManager, mocker: MockerFixture) -> None:
    """Test that pool reloading runs writing to the same directories are rejected."""
    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    with pytest.raises(ValueError, match=r"\(first, second\)"):
        task_manager._check_pool_reload_conflicts([_pool_reload_run("first"), _pool_reload_run("second")])

    mock_add_error.assert_called_once()
    assert mock_add_error.call_args.args[0] == "Saved pool reload conflict"


@pytest.mark.parametrize(
    "overrides",
    [
        {"load_saved_output_pools": False},
        {"saved_output_pools": []},
        {"task_type": TaskType.DATA_COLLECTION_APP_UPDATE},
        {
            "csv_output_directory": Path("other/CSVs"),
            "json_output_directory": Path("other/JSONs"),
            "report_directory": Path("other/reports"),
            "graphics_directory": Path("other/graphics"),
            "logs_directory": Path("other/logs"),
        },
    ],
)
def test_check_pool_reload_conflicts_no_conflict(
    task_manager: TaskManager,
    mocker: MockerFixture,
    overrides: dict[str, Any],
) -> None:
    """Test that runs which cannot overwrite each other's reloaded results are accepted."""
    mock_add_error = mocker.patch.object(task_manager.output_manager, "add_error")

    task_manager._check_pool_reload_conflicts([_pool_reload_run("first"), {**_pool_reload_run("second"), **overrides}])

    mock_add_error.assert_not_called()
