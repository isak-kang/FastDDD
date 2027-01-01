"""Command line: ``python -m tools.gate [--quick | --ci] [--only STAGES] [--json] [--root PATH]``."""

import argparse
import io
import json
import sys
from pathlib import Path
from typing import NoReturn

from tools.gate.model import EXIT_CANNOT_RUN, StageResult
from tools.gate.runner import STAGE_NAMES, render_final, render_stage, run_gate, to_json


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse exits 2 on usage errors; 2 means "gate failed" here, so use 1 ("cannot run").
        self.print_usage(sys.stderr)
        self.exit(EXIT_CANNOT_RUN, f"{self.prog}: error: {message}\n")


def find_root(start: Path) -> Path:
    """The nearest directory (``start`` included) that holds a pyproject.toml; ``start`` if none."""
    for directory in (start, *start.parents):
        if (directory / "pyproject.toml").is_file():
            return directory
    return start


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(
        prog="python -m tools.gate",
        description="Completion gate. Exit 0 pass, 2 fail, 1 cannot run. Stages: " + ", ".join(STAGE_NAMES) + ".",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--quick", action="store_true", help="for hooks: skip tooling tests and coverage, stop at the first failure"
    )
    mode.add_argument("--ci", action="store_true", help="final check: run every stage and report every failure")
    parser.add_argument("--only", metavar="STAGES", help="comma-separated stages to run (default: all)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--root", type=Path, help="project root (default: nearest parent with pyproject.toml)")
    args = parser.parse_args(argv)

    only = None
    if args.only:
        only = [name.strip() for name in args.only.split(",") if name.strip()]
        unknown = sorted(set(only) - set(STAGE_NAMES))
        if unknown:
            parser.error(f"unknown stage(s): {', '.join(unknown)} (choose from {', '.join(STAGE_NAMES)})")

    root = (args.root or find_root(Path.cwd())).resolve()
    if isinstance(sys.stdout, io.TextIOWrapper):
        # Paths or tool output a narrow console encoding cannot show must not crash the gate.
        sys.stdout.reconfigure(errors="replace")

    if args.json:
        report = run_gate(root, quick=args.quick, ci=args.ci, only=only)
        print(json.dumps(to_json(report), ensure_ascii=False, indent=2))
        return report.exit_code

    def show(result: StageResult) -> None:
        print("\n".join(render_stage(result)), flush=True)

    report = run_gate(root, quick=args.quick, ci=args.ci, only=only, on_stage=show)
    print(render_final(report), flush=True)
    return report.exit_code
