"""Stage 2: ``ruff check`` and ``ruff format --check`` (never fixes anything).

ruff runs with ``--config pyproject.toml --no-cache``: one configuration for every file (a nested
``ruff.toml`` cannot relax the rules) and no stale cache. The stage also fails on what would let
code skip linting: a ``ruff.toml``/``.ruff.toml`` anywhere, a file-level ``# ruff: noqa`` /
``# flake8: noqa`` in app/, tests/ or main.py, ``per-file-ignores`` and ``exclude`` entries that
cover app/, tests/, tools/ or main.py in ``[tool.ruff]``.

ruff exits 2 both for a file it cannot parse (it still prints ``file:line:col`` diagnostics)
and for a broken configuration (no diagnostics). The first is a finding (FAIL); only the
second means the stage cannot run.
"""

import io
import os
import re
import tokenize
import tomllib
from fnmatch import fnmatch
from pathlib import Path

from tools.gate.model import FAIL, CannotRun, GateContext, StageResult, clip, tail_lines
from tools.gate.proc import ToolRun, require_tool, run_tool

TIMEOUT = 120
HINT = "run `uv run ruff check --fix .` and `uv run ruff format .`, then fix what remains by hand"
CONFIG_HINT = (
    "lint every file with the project rules: ruff settings only in pyproject.toml [tool.ruff], no per-file-ignores"
    " or excludes for app/tests/tools/main.py, no file-level noqa (use `# noqa: <code>` on the line)"
)

LINTED = ("app", "tests", "tools", "main.py")
SCANNED_FOR_NOQA = ("app", "tests", "main.py")
_DIAGNOSTIC = re.compile(r"^\S.*?:\d+:\d+: ")
_REFORMAT = re.compile(r"^Would reformat: (.+)$")
_FILE_NOQA = re.compile(r"#\s*(?:ruff|flake8)\s*[:=]\s*noqa", re.IGNORECASE)
_SKIPPED_DIRS = frozenset({"__pycache__", "node_modules"})


def run(ctx: GateContext) -> StageResult:
    ruff = require_tool("ruff")
    config_problems = check_config(ctx.root)
    options = ["--no-cache"]
    if (ctx.root / "pyproject.toml").is_file():
        options = ["--config", "pyproject.toml", *options]
    locations: list[str] = []

    # --no-fix: a project config with `fix = true` must not make the gate edit files.
    check = run_tool(
        [ruff, "check", ".", "--no-fix", "--output-format", "concise", *options], ctx.root, TIMEOUT, "ruff check"
    )
    found = _diagnostics(check.output)
    if check.returncode not in (0, 1) and not found:
        raise CannotRun(f"ruff check exited {check.returncode}", tail_lines(check.output))
    if check.returncode != 0:
        locations.extend(found or tail_lines(check.output))

    fmt = _format_check(ruff, ctx.root, options)
    found = _diagnostics(fmt.output)
    # Exit 2 with diagnostics: a file ruff cannot parse. Exit 2 without them after `ruff check`
    # already failed: report what check found rather than discarding it.
    if fmt.returncode not in (0, 1) and not found and not locations:
        raise CannotRun(f"ruff format --check exited {fmt.returncode}", tail_lines(fmt.output))
    if fmt.returncode == 1:
        locations.extend(found or tail_lines(fmt.output))
    elif fmt.returncode != 0:
        locations.extend(found)

    if not locations and not config_problems:
        return StageResult("lint")
    hints = ([CONFIG_HINT] if config_problems else []) + ([HINT] if locations else [])
    # A syntax error shows up in both commands with the same line; list it once.
    return StageResult(
        "lint", status=FAIL, locations=config_problems + list(dict.fromkeys(locations)), hint="; ".join(hints)
    )


def _diagnostics(output: str) -> list[str]:
    found: list[str] = []
    for line in output.splitlines():
        reformat = _REFORMAT.match(line.strip())
        if reformat:
            found.append(f"{reformat.group(1)}: not formatted")
        elif _DIAGNOSTIC.match(line):
            found.append(clip(line))
    return found


def _format_check(ruff: str, root: Path, options: list[str]) -> ToolRun:
    # Recent ruff prints a diff per file by default; the concise format gives one line per file.
    command = [ruff, "format", "--check", *options]
    result = run_tool([*command, "--output-format", "concise", "."], root, TIMEOUT, "ruff format")
    if result.returncode == 2 and "--output-format" in result.output:  # older ruff: option not supported
        result = run_tool([*command, "."], root, TIMEOUT, "ruff format")
    return result


# --- what would let code skip linting --------------------------------------------------------------


def check_config(root: Path) -> list[str]:
    return nested_ruff_configs(root) + file_level_noqa(root) + ruff_settings_problems(root)


def _walk(directory: Path):
    """Files below ``directory``, skipping hidden directories, caches and virtualenvs."""
    for current, dirnames, filenames in os.walk(directory):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in _SKIPPED_DIRS)
        if Path(current) != directory and (Path(current) / "pyvenv.cfg").is_file():
            dirnames[:] = []
            continue
        for name in sorted(filenames):
            yield Path(current) / name


def nested_ruff_configs(root: Path) -> list[str]:
    return [
        f"{path.relative_to(root).as_posix()}: ruff settings belong in pyproject.toml [tool.ruff] (the gate ignores it)"
        for path in _walk(root)
        if path.name in {"ruff.toml", ".ruff.toml"}
    ]


def file_level_noqa(root: Path) -> list[str]:
    files: list[Path] = []
    for name in SCANNED_FOR_NOQA:
        path = root / name
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(file for file in _walk(path) if file.suffix == ".py")
    problems: list[str] = []
    for path in files:
        for number in _noqa_lines(path.read_text(encoding="utf-8-sig", errors="replace")):
            problems.append(
                f"{path.relative_to(root).as_posix()}:{number}: file-level noqa turns lint off for the whole file"
            )
    return problems


def _noqa_lines(source: str) -> list[int]:
    try:
        return [
            token.start[0]
            for token in tokenize.generate_tokens(io.StringIO(source).readline)
            if token.type == tokenize.COMMENT and _FILE_NOQA.search(token.string)
        ]
    except (tokenize.TokenError, SyntaxError):  # unparsable: ruff reports it; fall back to plain text
        return [number for number, line in enumerate(source.splitlines(), 1) if _FILE_NOQA.search(line)]


def ruff_settings_problems(root: Path) -> list[str]:
    path = root / "pyproject.toml"
    if not path.is_file():
        return []
    try:
        ruff = tomllib.loads(path.read_text(encoding="utf-8-sig")).get("tool", {}).get("ruff", {})
    except tomllib.TOMLDecodeError:
        return []  # ruff itself reports it (exit 2, cannot run)
    if not isinstance(ruff, dict):
        return []
    tables = {"[tool.ruff]": ruff}
    for sub in ("lint", "format"):
        if isinstance(ruff.get(sub), dict):
            tables[f"[tool.ruff.{sub}]"] = ruff[sub]

    problems: list[str] = []
    linted = _linted_paths(root)
    for label, table in tables.items():
        for key in ("per-file-ignores", "extend-per-file-ignores"):
            if table.get(key):
                problems.append(f"pyproject.toml: {label} {key} relaxes the rules for some files")
        for key in ("exclude", "extend-exclude"):
            for pattern in table.get(key) or []:
                hit = _first_match(str(pattern), linted)
                if hit:
                    problems.append(f"pyproject.toml: {label} {key} entry {pattern!r} excludes {hit}")
    return problems


def _linted_paths(root: Path) -> list[str]:
    """app/, tests/, tools/, main.py and every directory and .py file below them (relative paths)."""
    paths: list[str] = []
    for name in LINTED:
        path = root / name
        if path.is_file() or path.is_dir():
            paths.append(name)
        if path.is_dir():
            for file in _walk(path):
                relative = file.relative_to(root)
                paths.extend(parent.as_posix() for parent in reversed(relative.parents) if parent.as_posix() != ".")
                if file.suffix == ".py":
                    paths.append(relative.as_posix())
    return list(dict.fromkeys(paths))


def _first_match(pattern: str, paths: list[str]) -> str | None:
    pattern = pattern.strip().removeprefix("./").rstrip("/")
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        if path == pattern or fnmatch(path, pattern) or ("/" not in pattern and fnmatch(name, pattern)):
            return path
    return None
