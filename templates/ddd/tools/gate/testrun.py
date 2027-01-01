"""Stage 6: the test suite (``python -m pytest``).

Default and ``--ci`` run the suite as configured in pytest.ini (coverage included).
``--quick`` (the Stop hook) skips ``tooling`` tests and coverage and stops at the first failure.

Besides failures, the stage fails when no test passed (everything skipped, deselected or only
collected) and when pytest reports a skip or xfail with its default reason (``Skipped``,
``unconditional skip``, an xfail without a reason): the run-time backstop for skips the static
test-integrity scan cannot see (a helper that calls ``pytest.skip()``, an alias, ...).
pytest exit codes 3/4 (internal error, a conftest that cannot be loaded, a bad option in the
config) are failures of the project, not of the environment.
"""

import importlib.util
import re
import sys

from tools.gate.model import FAIL, MAX_FAILURES, CannotRun, GateContext, StageResult, clip, tail_lines
from tools.gate.proc import run_tool

TIMEOUT = 900
QUICK_TIMEOUT = 240
HINT = "fix the code (or the test, if the test is wrong); iterate with `uv run pytest <file>::<test> --no-cov`"
SKIP_HINT = "give every skip/xfail an explicit reason, or remove it"
NO_TESTS_HINT = "the suite must run tests: check pytest.ini (testpaths, addopts) and the test markers"

_SECTION = re.compile(r"^=+ (FAILURES|ERRORS) =+$")
_OTHER_SECTION = re.compile(r"^=+ .+ =+$")
_BLOCK = re.compile(r"^_{3,} (?P<title>.+?) _{3,}$")
_LOCATION = re.compile(r"^(?P<path>[^\s:][^:]*\.py):(?P<line>\d+): ")
_SUMMARY = re.compile(r"^=*\s*(?P<summary>(\d+ \w+(, )?)+) in [\d.]+s")
_COUNT = re.compile(r"(\d+) (\w+)")
# -rsx short summary lines.
_SKIPPED = re.compile(r"^SKIPPED \[\d+\] (?P<where>.+?:\d+): (?P<reason>.*)$")
_XFAIL = re.compile(r"^XFAIL (?P<test>\S+)(?: - (?P<reason>.*))?$")
DEFAULT_SKIP_REASONS = frozenset({"", "Skipped", "unconditional skip"})


def pytest_args(quick: bool) -> list[str]:
    # -rfEsx: the default short summary (failures, errors) plus skips and xfails with their reasons.
    args = [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", "--color=no", "-rfEsx"]
    if quick:
        args += ["-m", "not tooling", "-x"]
        if importlib.util.find_spec("pytest_cov") is not None:
            args.append("--no-cov")
    return args


def run(ctx: GateContext) -> StageResult:
    if importlib.util.find_spec("pytest") is None:
        raise CannotRun(f"pytest is not installed for {sys.executable}; run `uv sync --extra dev`")
    timeout = QUICK_TIMEOUT if ctx.quick else TIMEOUT
    result = run_tool(pytest_args(ctx.quick), ctx.root, timeout, "pytest")
    summary = _summary(result.output)
    notes = [summary] if summary else []

    if result.returncode == 0:
        if not _counts(summary).get("passed"):
            what = f"pytest summary: {summary}" if summary else "no pytest summary line"
            return StageResult(
                "tests", status=FAIL, notes=notes, locations=[f"no test passed ({what})"], hint=NO_TESTS_HINT
            )
        silent = silent_skips(result.output)
        if silent:
            return StageResult("tests", status=FAIL, notes=notes, locations=silent, hint=SKIP_HINT)
        return StageResult("tests", notes=notes)
    if result.returncode in (1, 2):  # tests failed / collection errors (interrupted)
        return StageResult(
            "tests",
            status=FAIL,
            notes=notes,
            locations=parse_failures(result.output) + silent_skips(result.output),
            tail=tail_lines(result.output),
            hint=HINT,
        )
    if result.returncode == 5:
        return StageResult("tests", status=FAIL, locations=["no tests were collected"], hint=NO_TESTS_HINT)
    if result.returncode in (3, 4):
        return StageResult(
            "tests",
            status=FAIL,
            locations=[f"pytest exited {result.returncode} (a conftest that cannot be loaded, or a bad option)"],
            tail=tail_lines(result.output),
            hint=HINT,
        )
    raise CannotRun(f"pytest exited {result.returncode}", tail_lines(result.output))


def silent_skips(output: str) -> list[str]:
    """Skips and xfails that pytest reports with its default reason, i.e. none was given."""
    found: list[str] = []
    for line in output.splitlines():
        skipped = _SKIPPED.match(line)
        if skipped and skipped.group("reason").strip() in DEFAULT_SKIP_REASONS:
            found.append(clip(f"{skipped.group('where')}: skipped without a reason (pytest: '{skipped['reason']}')"))
            continue
        xfail = _XFAIL.match(line)
        if xfail and not (xfail.group("reason") or "").strip():
            found.append(clip(f"{xfail.group('test')}: xfail without a reason"))
    return found


def parse_failures(output: str, limit: int = MAX_FAILURES) -> list[str]:
    """One line per failed test or collection error: ``file:line: title - first error line``."""
    failures: list[str] = []
    in_section = False
    block: list[str] = []
    title = ""

    def flush() -> None:
        if title:
            failures.append(_describe(title, block))

    for line in output.splitlines():
        if _SECTION.match(line):
            flush()
            in_section, title, block = True, "", []
            continue
        if not in_section:
            continue
        if _OTHER_SECTION.match(line):
            flush()
            in_section, title, block = False, "", []
            continue
        match = _BLOCK.match(line)
        if match:
            flush()
            title, block = match.group("title"), []
        else:
            block.append(line)
    flush()

    if len(failures) > limit:
        failures = failures[:limit] + [f"... and {len(failures) - limit} more failure(s)"]
    return failures


def _describe(title: str, block: list[str]) -> str:
    locations = [match for line in block if (match := _LOCATION.match(line))]
    # The deepest frame inside the project (relative path) is where it failed; library frames are absolute.
    local = [match for match in locations if not match.group("path").startswith(("/", "\\"))]
    chosen = (local or locations or [None])[-1]
    where = f"{chosen.group('path')}:{chosen.group('line')}" if chosen else title
    error = next((line[1:].strip() for line in block if line.startswith("E ")), "")
    return clip(f"{where}: {title}" + (f" - {error}" if error else ""))


def _summary(output: str) -> str:
    for line in reversed(output.splitlines()):
        match = _SUMMARY.match(line.strip())
        if match:
            return match.group("summary")
    return ""


def _counts(summary: str) -> dict[str, int]:
    return {word: int(number) for number, word in _COUNT.findall(summary)}
