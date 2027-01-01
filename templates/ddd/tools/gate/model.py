"""Result types shared by the gate stages."""

from dataclasses import dataclass, field
from pathlib import Path

OK = "ok"
FAIL = "fail"
ERROR = "error"

EXIT_PASS = 0
EXIT_CANNOT_RUN = 1
EXIT_FAIL = 2

# Output budget: keep the gate output short enough to paste into an agent conversation.
MAX_LOCATIONS = 10
MAX_FAILURES = 6
MAX_TAIL = 8
MAX_LINE = 220


class CannotRun(Exception):
    """The stage could not run (tool missing, timeout, crash). The gate exits 1."""

    def __init__(self, message: str, lines: list[str] | None = None) -> None:
        super().__init__(message)
        self.lines = lines or []


@dataclass
class GateContext:
    root: Path
    quick: bool = False
    ci: bool = False


@dataclass
class StageResult:
    name: str
    status: str = OK
    seconds: float = 0.0
    # "file:line: problem" lines (or plain problem lines when there is no location).
    locations: list[str] = field(default_factory=list)
    # Last lines of tool output, shown after the locations.
    tail: list[str] = field(default_factory=list)
    hint: str = ""
    # Short remarks shown on the stage line, e.g. a sub-check that was skipped.
    notes: list[str] = field(default_factory=list)
    # Why the stage could not run (status == ERROR).
    error: str = ""

    @property
    def passed(self) -> bool:
        return self.status == OK


@dataclass
class GateReport:
    mode: str
    stages: list[StageResult]
    seconds: float

    @property
    def failed(self) -> list[StageResult]:
        return [stage for stage in self.stages if not stage.passed]

    @property
    def exit_code(self) -> int:
        # A proven failure outranks "could not run": the result is already known to be bad.
        if any(stage.status == FAIL for stage in self.stages):
            return EXIT_FAIL
        if any(stage.status == ERROR for stage in self.stages):
            return EXIT_CANNOT_RUN
        return EXIT_PASS


def clip(line: str, limit: int = MAX_LINE) -> str:
    line = line.rstrip()
    return line if len(line) <= limit else line[: limit - 3] + "..."


def tail_lines(output: str, limit: int = MAX_TAIL) -> list[str]:
    """The last ``limit`` non-blank lines of ``output``, without banner-only lines."""
    lines = [line.rstrip() for line in output.splitlines()]
    lines = [line for line in lines if line.strip() and line.strip("=-_ !") != ""]
    return [clip(line) for line in lines[-limit:]]
