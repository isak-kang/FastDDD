"""Finding and running the external tools a stage needs (ruff, lint-imports, pytest)."""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from tools.gate.model import CannotRun, tail_lines

INSTALL_HINT = "run `uv sync --extra dev`"


@dataclass
class ToolRun:
    returncode: int
    output: str


def find_tool(name: str) -> str | None:
    """Locate a console script: next to the running interpreter (the venv) first, then on PATH."""
    bindir = Path(sys.executable).parent
    for candidate in (bindir / name, bindir / f"{name}.exe"):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which(name)


def require_tool(name: str) -> str:
    path = find_tool(name)
    if path is None:
        raise CannotRun(f"`{name}` not found next to {sys.executable} or on PATH; {INSTALL_HINT}")
    return path


def run_tool(args: list[str], cwd: Path, timeout: float, what: str) -> ToolRun:
    """Run ``args`` in ``cwd`` with stdout and stderr merged; never raises anything but CannotRun."""
    env = os.environ.copy()
    env.pop("FORCE_COLOR", None)
    env.update(NO_COLOR="1", PY_COLORS="0", TERM="dumb", COLUMNS="250", PYTHONIOENCODING="utf-8")
    try:
        completed = subprocess.run(
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise CannotRun(f"{what}: `{args[0]}` not found; {INSTALL_HINT}") from exc
    except subprocess.TimeoutExpired as exc:
        partial = exc.output.decode("utf-8", "replace") if isinstance(exc.output, bytes) else ""
        raise CannotRun(f"{what} timed out after {timeout:g}s", tail_lines(partial)) from exc
    except OSError as exc:
        raise CannotRun(f"{what}: cannot start `{args[0]}`: {exc}") from exc
    return ToolRun(completed.returncode, completed.stdout.decode("utf-8", "replace"))


def is_crash(output: str) -> bool:
    """True when a Python tool died with a traceback (as opposed to reporting problems)."""
    return "Traceback (most recent call last)" in output
