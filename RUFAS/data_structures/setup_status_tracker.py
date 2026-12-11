from dataclasses import dataclass
from enum import Enum


class SetupCheckStatus(Enum):
    """Possible outcomes of a RuFaS setup check."""

    PASSED = "PASS"
    FAILED = "FAIL"
    WARNING = "WARN"
    SKIPPED = "SKIP"


@dataclass(frozen=True)
class SetupCheckResult:
    """Stores the outcome of an individual RuFaS setup check."""

    name: str
    status: SetupCheckStatus
    message: str = ""
