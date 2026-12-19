from datetime import datetime
import logging
import sys
from RUFAS.post_processing.shared_data_types import LogVerbosity
from pathlib import Path
from typing import Any, Callable

LOGGER_NAME = "RUFAS"

LOG_FORMAT = "[%(asctime)s][%(levelname)s][%(rufas_metadata_prefix)s] " "%(rufas_log_name)s: %(message)s"
DATE_FORMAT = "%d-%b-%Y_%a_%H-%M-%S"


class RufasContextFilter(logging.Filter):
    """Adds simulation context to RuFaS log records."""

    def __init__(self, metadata_prefix: str = "") -> None:
        super().__init__()
        self.metadata_prefix = metadata_prefix

    def filter(self, record: logging.LogRecord) -> bool:
        """
        Validates the descriptive name associated with a RuFaS log record.

        Raises
        ------
        ValueError
            If the log record does not contain a non-empty ``rufas_log_name``.
        """
        log_name = getattr(record, "rufas_log_name", None)

        if not isinstance(log_name, str) or not log_name.strip():
            raise ValueError(
                f"Missing or invalid 'rufas_log_name' for logger '{record.name}' "
                f"at {record.pathname}:{record.lineno}. "
                "Every RuFaS log record must provide a non-empty descriptive log name. "
                "Pass it using extra={'rufas_log_name': 'Descriptive log name'}."
            )

        if not hasattr(record, "rufas_metadata_prefix"):
            setattr(record, "rufas_metadata_prefix", self.metadata_prefix)

        if not hasattr(record, "rufas_info_map"):
            setattr(record, "rufas_info_map", {})

        return True


class RufasLogFormatter(logging.Formatter):
    """Formats RuFaS log messages with timestamps, metadata, and optional console colors."""

    COLORS = {
        logging.INFO: "\033[92m",
        logging.WARNING: "\033[93m",
        logging.ERROR: "\033[91m",
        logging.CRITICAL: "\033[95m",
    }

    RESET_COLOR = "\033[0m"

    def __init__(self, use_colors: bool = False) -> None:
        super().__init__(
            fmt=LOG_FORMAT,
            datefmt=DATE_FORMAT,
            defaults={"rufas_metadata_prefix": ""},
        )
        self.use_colors = use_colors

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        """Log timestamp formatting helper function."""
        timestamp = datetime.fromtimestamp(record.created)
        return timestamp.strftime(DATE_FORMAT) + f".{timestamp.microsecond:06d}"

    def format(self, record: logging.LogRecord) -> str:
        """Log formatting helper function."""
        formatted_message = super().format(record)

        if self.use_colors:
            color = self.COLORS.get(record.levelno, "")
            if color:
                return f"{color}{formatted_message}{self.RESET_COLOR}"

        return formatted_message


def get_log_level(verbosity: LogVerbosity) -> int:
    """
    Maps a RuFaS log verbosity setting to the corresponding Python logging level.

    Parameters
    ----------
    verbosity : LogVerbosity
        The RuFaS verbosity setting used to determine the minimum logging level.
        NONE and CREDITS suppress all standard logging levels.

    Returns
    -------
    int
        The corresponding Python logging level. Returns a value above CRITICAL
        for NONE and CREDITS to suppress standard log messages.
    """
    log_levels = {
        LogVerbosity.NONE: logging.CRITICAL + 1,
        LogVerbosity.CREDITS: logging.CRITICAL + 1,
        LogVerbosity.ERRORS: logging.ERROR,
        LogVerbosity.WARNINGS: logging.WARNING,
        LogVerbosity.LOGS: logging.INFO,
    }

    return log_levels[verbosity]


def configure_logging(
    log_directory: Path,
    log_level: int = logging.INFO,
    output_prefix: str = "rufas",
    write_log_file: bool = True,
    metadata_prefix: str = "",
    pool_handler: logging.Handler | None = None,
) -> None:
    """
    Configures the RuFaS logging system.

    Parameters
    ----------
    log_directory : Path
        Directory in which log files should be written.
    log_level : int, default=logging.INFO
        Minimum logging level that will be emitted.
    output_prefix : str, default="rufas"
        Prefix used for the generated log file.
    write_log_file : bool, default=True
        Indicates whether logs should be written to a file.
    metadata_prefix : str, default=""
        The metadata prefix.
    pool_handler : logging.Handler | None, default=None
        Handler responsible for collecting log records for later export.
        If None, log records are not collected by a pool handler.
    """
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    context_filter = RufasContextFilter(metadata_prefix)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(RufasLogFormatter(use_colors=True))
    console_handler.addFilter(context_filter)
    logger.addHandler(console_handler)

    if pool_handler is not None:
        pool_handler.addFilter(context_filter)
        logger.addHandler(pool_handler)


def get_logger(name: str) -> logging.Logger:
    """
    Gets a RuFaS logger.

    Parameters
    ----------
    name : str
        Name of the logger.

    Returns
    -------
    logging.Logger
        A child logger of the main RuFaS logger.
    """
    if name == LOGGER_NAME or name.startswith(f"{LOGGER_NAME}."):
        return logging.getLogger(name)

    return logging.getLogger(f"{LOGGER_NAME}.{name}")


def log(
    logger: logging.Logger,
    level: int,
    name: str,
    message: str,
    info_map: dict[str, Any] | None = None,
) -> None:
    """
    Logs a RuFaS message with its associated metadata.

    Parameters
    ----------
    logger : logging.Logger
        Logger used to emit the message.
    level : int
        Python logging level for the message.
    name : str
        Descriptive name of the logged event.
    message : str
        Detailed log message.
    info_map : dict[str, Any] | None, default=None
        Additional RuFaS metadata associated with the message.
    """
    logger.log(
        level,
        message,
        extra={
            "rufas_log_name": name,
            "rufas_info_map": info_map or {},
        },
    )


class RufasPoolHandler(logging.Handler):
    """Routes RuFaS log records to the log pool storage system."""

    def __init__(
        self,
        store_record: Callable[[logging.LogRecord], None],
    ) -> None:
        super().__init__(level=logging.INFO)
        self._store_record = store_record

    def emit(self, record: logging.LogRecord) -> None:
        """Stores a log record in the appropriate RuFaS pool."""
        self._store_record(record)
