"""Running the stages in order and rendering the compact report."""

import time
from collections.abc import Callable, Collection
from dataclasses import asdict
from pathlib import Path

from tools.gate import agent, imports, integrity, lint, structure, testrun
from tools.gate.model import (
    ERROR,
    FAIL,
    MAX_LOCATIONS,
    MAX_TAIL,
    CannotRun,
    GateContext,
    GateReport,
    StageResult,
    clip,
)

Stage = Callable[[GateContext], StageResult]

STAGES: tuple[tuple[str, Stage], ...] = (
    ("structure", structure.run),
    ("lint", lint.run),
    ("imports", imports.run),
    ("agent", agent.run),
    ("test-integrity", integrity.run),
    ("tests", testrun.run),
)
STAGE_NAMES = tuple(name for name, _ in STAGES)

_LABELS = {"ok": "ok", FAIL: "FAIL", ERROR: "ERROR"}


def run_gate(
    root: Path,
    *,
    quick: bool = False,
    ci: bool = False,
    only: Collection[str] | None = None,
    on_stage: Callable[[StageResult], None] | None = None,
) -> GateReport:
    """Run the stages in order. Default and quick stop at the first stage that does not pass; ci runs all."""
    ctx = GateContext(root=root, quick=quick, ci=ci)
    mode = "ci" if ci else "quick" if quick else "default"
    started = time.monotonic()
    results: list[StageResult] = []
    for name, stage in STAGES:
        if only and name not in only:
            continue
        stage_started = time.monotonic()
        try:
            result = stage(ctx)
        except CannotRun as exc:
            result = StageResult(name, status=ERROR, error=str(exc), tail=exc.lines)
        except Exception as exc:  # a bug in a stage must never look like a pass
            result = StageResult(name, status=ERROR, error=f"internal error: {type(exc).__name__}: {exc}")
        result.seconds = time.monotonic() - stage_started
        results.append(result)
        if on_stage is not None:
            on_stage(result)
        if not result.passed and not ci:
            break
    return GateReport(mode=mode, stages=results, seconds=time.monotonic() - started)


def render_stage(result: StageResult) -> list[str]:
    head = f"[gate] {result.name} {_LABELS.get(result.status, result.status)} ({result.seconds:.1f}s)"
    if result.notes:
        head += " - " + "; ".join(result.notes)
    lines = [head]
    if result.passed:
        return lines
    if result.error:
        lines.append("  " + clip(result.error))
    lines.extend("  " + clip(location) for location in result.locations[:MAX_LOCATIONS])
    if len(result.locations) > MAX_LOCATIONS:
        lines.append(f"  ... and {len(result.locations) - MAX_LOCATIONS} more")
    if result.tail:
        lines.append("  output (last lines):")
        lines.extend("  | " + clip(line) for line in result.tail[-MAX_TAIL:])
    if result.hint:
        lines.append("  fix: " + result.hint)
    return lines


def render_final(report: GateReport) -> str:
    code = report.exit_code
    if code == 0:
        count = len(report.stages)
        return f"[gate] PASS ({count} stage{'' if count == 1 else 's'}, {report.seconds:.1f}s)"
    failed = [stage.name for stage in report.stages if stage.status == FAIL]
    errored = [stage.name for stage in report.stages if stage.status == ERROR]
    if failed:
        extra = f"; cannot run: {', '.join(errored)}" if errored else ""
        return f"[gate] FAIL {', '.join(failed)}{extra} (exit {code})"
    return f"[gate] CANNOT RUN {', '.join(errored)} (exit {code})"


def render(report: GateReport) -> str:
    lines: list[str] = []
    for stage in report.stages:
        lines.extend(render_stage(stage))
    lines.append(render_final(report))
    return "\n".join(lines)


def to_json(report: GateReport) -> dict[str, object]:
    return {
        "exit_code": report.exit_code,
        "mode": report.mode,
        "seconds": round(report.seconds, 2),
        "stages": [asdict(stage) | {"seconds": round(stage.seconds, 2)} for stage in report.stages],
    }
