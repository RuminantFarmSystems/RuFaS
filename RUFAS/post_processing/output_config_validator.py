from functools import partial
from pathlib import Path
from typing import Any, Callable

from RUFAS.post_processing.file_manager import FileManager
from RUFAS.post_processing.rufas_logger import get_logger
from RUFAS.user_constants import UserConstants
from RUFAS.util import Utility

logger = get_logger(__name__)

FilterValidator = Callable[[Any, str, str], None]


class OutputConfigValidator:
    """
    Class in charge of validating output filters including graphing and reporting.

    Parameters
    ----------
    file_manager : FileManager
        The ``FileManager`` used to load the content of filter files.
    filter_files_lister : Callable[[Path], list[str]]
        Returns the names of the supported filter files in a given directory.

    Attributes
    ----------
    file_manager : FileManager
        The ``FileManager`` used to load the content of filter files.
    """

    SUPPORTED_DIRECTIONS = frozenset({"portrait", "landscape"})

    SUPPORTED_AGGREGATORS = frozenset({"average", "division", "product", "SD", "sum", "subtraction"})

    SUPPORTED_GRAPH_TYPES = frozenset(
        {
            "barbs",
            "boxplot",
            "hexbin",
            "histogram",
            "pie",
            "plot",
            "polar",
            "quiver",
            "scatter",
            "spy",
            "stackplot",
            "stem",
            "violin",
        }
    )

    SUPPORTED_CUSTOMIZATION_OPTIONS = frozenset(
        {
            "align_labels",
            "aspect",
            "canvas",
            "constrained_layout",
            "dpi",
            "edgecolor",
            "facecolor",
            "figheight",
            "figsize",
            "figwidth",
            "frameon",
            "grid",
            "legend",
            "snap",
            "subplot_adjust",
            "tight_layout",
            "title",
            "transform",
            "xlabel",
            "xticklabels",
            "xticks",
            "xlim",
            "ylabel",
            "yticklabels",
            "yticks",
            "ylim",
            "yscale",
            "xscale",
            "zorder",
        }
    )

    REQUIRED_GRAPH_DETAILS_KEYS = ("type", "filters")

    def __init__(self, file_manager: FileManager, filter_files_lister: Callable[[Path], list[str]]) -> None:
        self.file_manager = file_manager
        self._filter_files_lister = filter_files_lister

    def _type_validator(self, expected: type | tuple[type, ...], type_label: str) -> FilterValidator:
        """Returns a ``validate_type`` partial that checks for the ``expected`` type."""
        return partial(self.validate_type, expected=expected, type_label=type_label)

    @staticmethod
    def _log_error(name: str, message: str) -> None:
        """Logs an error through the RuFaS logger."""
        logger.error(message, extra={"rufas_log_name": name})

    def validate_filter_content(self, filters_dir_path: Path) -> None:
        """
        Validates the content of the filters, including keys and values.

        Parameters
        ----------
        filters_dir_path : Path
            Path of the directory containing the files containing the keys for filtering.
        """
        for filter_file in self._filter_files_lister(filters_dir_path):
            if filter_file.endswith(".txt"):
                logger.info(
                    f"Filter validation is not supported for {filter_file}.",
                    extra={"rufas_log_name": "Filter validations skipped"},
                )
                continue
            filter_contents, _ = self.file_manager.load_filter_file_content(filters_dir_path / filter_file)
            for filter_content in filter_contents:
                if filter_file.startswith("graph_"):
                    self.validate_graph_details(filter_content, "graph_report", filter_file)
                elif filter_file.startswith("csv_"):
                    self.validate_csv_filters(filter_content, filter_file)
                elif filter_file.startswith("json_"):
                    self.validate_json_filters(filter_content, filter_file)
                else:
                    self.validate_report_filters(filter_content, filter_file)

    def _validate_keys(
        self,
        filter_content: dict[Any, Any],
        filter_name: str,
        key_validators: dict[str, FilterValidator],
        filter_label: str,
        ignored_keys: frozenset[str] = frozenset(),
    ) -> None:
        """
        Runs the matching validator on every entry of ``filter_content`` and logs an error for unknown keys.

        Parameters
        ----------
        filter_content : dict[Any, Any]
            The filter to validate.
        filter_name : str
            The name of the filter to validate.
        key_validators : dict[str, FilterValidator]
            Maps each supported key to the function that validates its value.
        filter_label : str
            The kind of filter validated, used in error reporting.
        ignored_keys : frozenset[str], default frozenset()
            Keys that are supported but whose values are not validated.
        """
        for key, value in filter_content.items():
            if key in ignored_keys:
                continue
            if key not in key_validators:
                self._log_error(
                    f"Unknown key in {filter_label}",
                    f"Key: {key}, is not a supported option for {filter_label} {filter_content.get('name')=} in "
                    f"{filter_name}.",
                )
                continue
            key_validators[key](value, key, filter_name)

    def validate_json_filters(self, filter_content: dict[Any, Any], filter_name: str) -> None:
        """
        Validate the JSON filter.

        Parameters
        ----------
        filter_content : dict[Any, Any]
            The report filter to validate.
        filter_name : str
            The name of the filter to validate.
        """
        if not isinstance(filter_content, dict) or "filters" not in filter_content:
            self._log_error(
                "JSON filter parsing error",
                f"Could not parse {filter_name}, it has to be a JSON blob and have a `filters` entry.",
            )
            return

        key_validators: dict[str, FilterValidator] = {
            "name": self._type_validator(str, "a string"),
            "filters": self.validate_list_of_strings,
            "variables": self.validate_list_of_strings,
        }
        self._validate_keys(filter_content, filter_name, key_validators, "JSON filter")

    def validate_csv_filters(self, filter_content: dict[Any, Any], filter_name: str) -> None:
        """
        Validate the CSV filter.

        Parameters
        ----------
        filter_content : dict[Any, Any]
            The report filter to validate.
        filter_name : str
            The name of the filter to validate.
        """
        if not isinstance(filter_content, dict) or "filters" not in filter_content:
            self._log_error(
                "CSV parsing error",
                f"Could not parse {filter_name}, it has to be a JSON blob and have a `filters` entry.",
            )
            return

        key_validators: dict[str, FilterValidator] = {
            "name": self._type_validator(str, "a string"),
            "filters": self.validate_list_of_strings,
            "direction": self.validate_direction,
        }
        self._validate_keys(filter_content, filter_name, key_validators, "CSV filter")

    def validate_report_filters(self, filter_content: dict[Any, Any], filter_name: str) -> None:
        """
        Validate the report filter.

        Parameters
        ----------
        filter_content : dict[Any, Any]
            The report filter to validate.
        filter_name : str
            The name of the filter to validate.

        Raises
        ------
        ValueError
            If ``omit_none_values`` is ``True`` and ``vertical_aggregation`` is missing or ``horizontal_aggregation``
            is set.

        Notes
        -----
        ``omit_none_values`` only works with ``vertical_aggregation`` alone, because removing ``None`` values makes
        the columns different lengths, which breaks non-aggregated reports and ``horizontal_aggregation``.
        """
        if not isinstance(filter_content, dict) or (
            "filters" not in filter_content and "cross_references" not in filter_content
        ):
            report_name = filter_content.get("name") if isinstance(filter_content, dict) else None
            self._log_error(
                "Report filter parsing error",
                f"Could not parse {report_name=} in {filter_name}, it has to be a JSON blob and have a `filters` "
                "entry. The `filters` can only be skipped if `cross_references` entry is present and the purpose is "
                "to generate a derived report.",
            )
            return

        is_bool = self._type_validator(bool, "a boolean")
        is_int = self._type_validator(int, "an integer")
        key_validators: dict[str, FilterValidator] = {
            "name": self._type_validator(str, "a string"),
            "filters": self.validate_list_of_strings,
            "variables": self.validate_list_of_strings,
            "filter_by_exclusion": is_bool,
            "constants": self.validate_dict_of_numbers,
            "cross_references": self.validate_list_of_strings,
            "vertical_aggregation": self.validate_aggregator,
            "horizontal_aggregation": self.validate_aggregator,
            "horizontal_first": is_bool,
            "horizontal_order": self.validate_list_of_strings,
            "slice_start": is_int,
            "slice_end": is_int,
            "graph_and_report": is_bool,
            "graph_details": self.validate_graph_details,
            "expand_data": is_bool,
            "use_fill_value_in_gaps": is_bool,
            "use_fill_value_at_end": is_bool,
            "display_units": is_bool,
            "simplify_units": is_bool,
            "data_significant_digits": is_int,
            "direction": self.validate_direction,
            "use_name": is_bool,
            "use_verbose_report_name": is_bool,
            "expand_data_to_observed_range": is_bool,
            "use_fill_value_before_start": is_bool,
            "omit_none_values": is_bool,
        }
        self._validate_keys(
            filter_content, filter_name, key_validators, "report filter", ignored_keys=frozenset({"fill_value"})
        )

        if filter_content.get("omit_none_values") is True and (
            not filter_content.get("vertical_aggregation") or filter_content.get("horizontal_aggregation")
        ):
            error_message = (
                f"Invalid configuration for report '{filter_content.get('name')}' in filter file '{filter_name}'. "
                "The 'omit_none_values' option can only be enabled when 'vertical_aggregation' is specified and "
                "'horizontal_aggregation' is not. Please update the report filter configuration to avoid incorrect "
                "aggregation results."
            )
            self._log_error("Invalid report filter configuration", error_message)
            raise ValueError(error_message)

    def validate_filter_constant_content(self, filters_dir_path: Path) -> None:
        """
        Overwrites ``UserConstants`` with the ``constants`` provided in the filters, warning on each overwrite.

        Parameters
        ----------
        filters_dir_path : Path
            Path of the directory containing the files containing the keys for filtering.
        """
        for filter_file in self._filter_files_lister(filters_dir_path):
            filter_contents, _ = self.file_manager.load_filter_file_content(filters_dir_path / filter_file)
            for content in filter_contents:
                for name, new_value in content.get("constants", {}).items():
                    if not hasattr(UserConstants, name) or getattr(UserConstants, name) == new_value:
                        continue
                    setattr(UserConstants, name, new_value)
                    logger.warning(
                        f"{name} overwritten by report filter {filter_file}; now set to {new_value}.",
                        extra={"rufas_log_name": "UserConstants overwritten"},
                    )

    def validate_direction(self, value: Any, content_name: str, filter_name: str) -> None:
        """
        Validates the direction of CSV outputs.

        Parameters
        ----------
        value : Any
            The aggregator option to validate.
        content_name : str
            The corresponding filter option to provide in error reporting.
        filter_name : str
            Name of the filter to validate.
        """
        if not isinstance(value, str) or value not in self.SUPPORTED_DIRECTIONS:
            self._log_error(
                "Invalid report direction",
                f"'{content_name}' in {filter_name} must be portrait or landscape, but got {value!r}.",
            )

    def validate_graph_details(self, value: Any, content_name: str, filter_name: str) -> None:
        """
        Validate the graph details provided.

        Parameters
        ----------
        value : Any
            The graph details to validate.
        content_name : str
            The corresponding filter option to provide in error reporting.
        filter_name : str
            Name of the filter to validate.
        """
        if not isinstance(value, dict):
            self._log_error(
                "Incorrect graph filter format",
                f"'{content_name}' must be a dictionary format in {filter_name}.",
            )
            return

        for required_key in self.REQUIRED_GRAPH_DETAILS_KEYS:
            if required_key not in value:
                self._log_error(
                    f"Can't plot {value.get('title')} data set",
                    f"Required key '{required_key}' not in {filter_name}.",
                )

        is_bool = self._type_validator(bool, "a boolean")
        is_int = self._type_validator(int, "an integer")
        key_validators: dict[str, FilterValidator] = {
            "type": self.validate_graph_type,
            "filters": self.validate_list_of_strings,
            "variables": self.validate_list_of_strings,
            "filter_by_exclusion": is_bool,
            "customization_details": self.validate_customization_details,
            "legend": self.validate_list_of_strings,
            "display_units": is_bool,
            "omit_legend_prefix": is_bool,
            "omit_legend_suffix": is_bool,
            "expand_data": is_bool,
            "use_fill_value_in_gaps": is_bool,
            "use_fill_value_before_start": is_bool,
            "use_fill_value_at_end": is_bool,
            "mask_values": is_bool,
            "use_calendar_dates": is_bool,
            "data_significant_digits": is_int,
            "title": self._type_validator(str, "a string"),
            "slice_start": is_int,
            "slice_end": is_int,
        }

        for key, option in value.items():
            if key == "fill_value":
                continue
            if key == "date_format":
                if not isinstance(option, str) or not Utility.validate_date_format(option):
                    self._log_error(
                        "Invalid date format in graph details",
                        f"'{key}' in {filter_name} must be a valid datetime format string, but got {option!r}.",
                    )
                continue
            if key not in key_validators:
                self._log_error(
                    "Unknown key in graph details",
                    f"Key: {key}, is not a supported option in {filter_name}.",
                )
                continue
            key_validators[key](option, key, filter_name)

    def validate_type(
        self, value: Any, content_name: str, filter_name: str, expected: type | tuple[type, ...], type_label: str
    ) -> None:
        """
        Generic type checker.

        Parameters
        ----------
        value : Any
            The value to check.
        content_name : str
            Name of the field, for error messages.
        filter_name: str
            Name of the filter validated.
        expected : type | tuple[type, ...]
            A type or tuple of types that value must be an instance of.
        type_label : str
            A human-readable description of the type (used in the error message).

        Notes
        -----
        ``bool`` is a subclass of ``int`` in Python, so booleans are rejected when an integer is expected unless
        ``bool`` is explicitly part of ``expected``.
        """
        expected_types = expected if isinstance(expected, tuple) else (expected,)
        is_unexpected_bool = isinstance(value, bool) and bool not in expected_types
        if not isinstance(value, expected) or is_unexpected_bool:
            self._log_error(
                "Invalid report filter data type",
                f"'{content_name}' in {filter_name} must be {type_label} but received {type(value)}.",
            )

    def validate_aggregator(self, value: Any, content_name: str, filter_name: str) -> None:
        """
        Validate the aggregator option provided.

        Parameters
        ----------
        value : Any
            The aggregator option to validate.
        content_name : str
            The corresponding filter option to provide in error reporting.
        filter_name : str
            Name of the filter to validate.

        Raises
        ------
        ValueError
            If ``value`` is not one of the supported aggregators.
        """
        self.validate_type(value, content_name, filter_name, expected=str, type_label="a string")
        if not isinstance(value, str) or value not in self.SUPPORTED_AGGREGATORS:
            error_message = (
                f"ReportGenerator Aggregator error: '{content_name}' in {filter_name} must be one of "
                f"{sorted(self.SUPPORTED_AGGREGATORS)}, but got {value!r}."
            )
            self._log_error("Unsupported aggregator in report filter content", error_message)
            raise ValueError(error_message)

    def validate_list_of_strings(self, value: Any, content_name: str, filter_name: str) -> None:
        """
        Validate filter content that should be a list of strings.

        Parameters
        ----------
        value : Any
            The filter content to validate.
        content_name : str
            The corresponding filter option to provide in error reporting.
        filter_name : str
            The name of the filter to validate.
        """
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            self._log_error(
                "Invalid report filter data type",
                f"'{content_name}' in {filter_name} must be a list of strings.",
            )

    def validate_dict_of_numbers(self, value: Any, content_name: str, filter_name: str) -> None:
        """
        Validate filter content that should be a dictionary with string type as keys and int or float as values.

        Parameters
        ----------
        value : Any
            The filter content to validate.
        content_name : str
            The corresponding filter option to provide in error reporting.
        filter_name : str
            Name of the filter to validate.
        """
        if not isinstance(value, dict) or not all(
            isinstance(key, str) and isinstance(number, (int, float)) and not isinstance(number, bool)
            for key, number in value.items()
        ):
            self._log_error(
                "Invalid report filter data type",
                f"'{content_name}' in {filter_name} must be a dictionary with string keys and numeric values "
                "(int or float).",
            )

    def validate_graph_type(self, value: Any, content_name: str, filter_name: str) -> None:
        """
        Validate the provided graph type in the filter contents.

        Parameters
        ----------
        value : Any
            The filter content to validate.
        content_name : str
            The corresponding filter option to provide in error reporting.
        filter_name : str
            Name of the filter to validate.
        """
        self.validate_type(value, content_name, filter_name, expected=str, type_label="a string")
        if isinstance(value, str) and value not in self.SUPPORTED_GRAPH_TYPES:
            self._log_error(
                "Unsupported graph type",
                f"'{content_name}' in {filter_name} must be one of {sorted(self.SUPPORTED_GRAPH_TYPES)}, but got "
                f"{value!r}.",
            )

    def validate_customization_details(self, value: Any, content_name: str, filter_name: str) -> None:
        """
        Validate the graph customization details in the filter contents.

        Parameters
        ----------
        value : Any
            The filter content to validate.
        content_name : str
            The corresponding filter option to provide in error reporting.
        filter_name : str
            Name of the filter to validate.
        """
        if not isinstance(value, dict):
            self._log_error(
                "Unsupported customization option type",
                f"'{content_name}' in {filter_name} must be a dict of customization options, but received "
                f"{type(value)}.",
            )
            return
        for option in value:
            if option not in self.SUPPORTED_CUSTOMIZATION_OPTIONS:
                self._log_error(
                    "Unsupported customization option",
                    f"Unknown customization option '{option}' in '{content_name}' of {filter_name}.",
                )
