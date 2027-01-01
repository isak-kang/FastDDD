"""Command line: ``python -m tools.agent_sync [--check] [--root PATH]``.

Exit codes: 0 in sync (or synced), 2 drift found by ``--check``, 1 invalid sources / cannot run.
"""

import argparse
from pathlib import Path

from tools.agent_sync.core import SYNC_COMMAND, apply_plan, build_plan, find_drift

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_DRIFT = 2

MAX_OUTPUT_LINES = 20
DRIFT_HINT = f"hint: edit agent/ then run {SYNC_COMMAND}"


def run(root: Path, check: bool = False) -> tuple[int, list[str]]:
    """Sync (or with ``check``, only compare) the generated agent files under ``root``.

    Returns the exit code and the lines to print. ``check`` never writes anything.
    """
    plan = build_plan(root)
    if plan.errors:
        return EXIT_ERROR, _limit([f"error: {error}" for error in plan.errors], "error(s)")

    if check:
        drift = find_drift(root, plan)
        if not drift:
            return EXIT_OK, [f"agent_sync: in sync ({len(plan.expected)} generated files)"]
        lines = _limit([f"drift: {item.path} ({item.kind})" for item in drift], "drift(s)", reserve=1)
        return EXIT_DRIFT, [*lines, DRIFT_HINT]

    result = apply_plan(root, plan)
    return EXIT_OK, [f"agent_sync: {result.written} written, {result.removed} removed, {result.unchanged} unchanged"]


def _limit(lines: list[str], what: str, reserve: int = 0) -> list[str]:
    """Cap ``lines`` so that, with ``reserve`` extra lines, at most MAX_OUTPUT_LINES are printed."""
    room = MAX_OUTPUT_LINES - reserve
    if len(lines) <= room:
        return lines
    return [*lines[: room - 1], f"... and {len(lines) - room + 1} more {what}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.agent_sync",
        description="Generate .claude/, .cursor/ and .agents/ skill and rule files from agent/.",
    )
    parser.add_argument("--check", action="store_true", help="only compare; exit 2 on drift, write nothing")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="project root (default: current directory)")
    args = parser.parse_args(argv)

    code, lines = run(args.root.resolve(), check=args.check)
    for line in lines:
        print(line)
    return code
