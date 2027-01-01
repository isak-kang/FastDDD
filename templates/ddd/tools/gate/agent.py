"""Stage 4: agent files.

(a) generated skill/rule files match their sources (``python -m tools.agent_sync --check``),
(b) ``AGENTS.md`` / ``CLAUDE.md`` stay within the token budgets in ``[tool.fastddd]``,
(c) ``CLAUDE.md`` imports ``AGENTS.md`` with a line ``@AGENTS.md``.
"""

import math
import re
import sys
import tomllib
from pathlib import Path

from tools.gate.model import FAIL, CannotRun, GateContext, StageResult, clip, tail_lines
from tools.gate.proc import is_crash, run_tool

TIMEOUT = 120
DEFAULT_AGENTS_BUDGET = 2000
DEFAULT_CLAUDE_BUDGET = 500
IMPORT_LINE = "@AGENTS.md"

SYNC_HINT = "edit agent/ (not the generated .claude/ .cursor/ .agents/ files), then `uv run python -m tools.agent_sync`"
BUDGET_HINT = "keep AGENTS.md short: move detail into agent/rules/*.md"
CLAUDE_HINT = "CLAUDE.md is a line `@AGENTS.md` plus a few Claude-only lines"

# What `python -m` prints (no traceback, no quotes) when the module or its __main__ is missing.
_MISSING_SELF = re.compile(r"No module named tools\.agent_sync(\.__main__)?(;|\s*$)", re.MULTILINE)


def estimate_tokens(text: str) -> int:
    """Rough token estimate: Hangul and other non-ASCII characters count 1 each, ASCII 4 per token."""
    ascii_chars = sum(1 for char in text if ord(char) < 128)
    return (len(text) - ascii_chars) + math.ceil(ascii_chars / 4)


def run(ctx: GateContext) -> StageResult:
    locations: list[str] = []
    notes: list[str] = []
    hints: list[str] = []

    sync_problems, sync_note = check_sync(ctx.root)
    if sync_note:
        notes.append(sync_note)
    if sync_problems:
        locations.extend(sync_problems)
        hints.append(SYNC_HINT)

    for problem, hint in check_agent_files(ctx.root):
        locations.append(problem)
        if hint not in hints:
            hints.append(hint)

    if not locations:
        return StageResult("agent", notes=notes)
    return StageResult("agent", status=FAIL, locations=locations, notes=notes, hint="; ".join(hints))


def check_sync(root: Path) -> tuple[list[str], str]:
    """Problems reported by ``tools.agent_sync --check`` and a note when the check was skipped."""
    if not (root / "tools" / "agent_sync").is_dir():
        return [], "tools/agent_sync not found, sync check skipped"
    result = run_tool([sys.executable, "-m", "tools.agent_sync", "--check"], root, TIMEOUT, "agent_sync --check")
    if result.returncode == 0:
        return [], ""
    # Only `-m tools.agent_sync` itself being absent is a skip; a module it fails to import is a crash.
    if not is_crash(result.output) and _MISSING_SELF.search(result.output):
        return [], "tools.agent_sync is not runnable yet, sync check skipped"
    if is_crash(result.output):
        raise CannotRun(f"tools.agent_sync --check crashed (exit {result.returncode})", tail_lines(result.output))
    lines = [clip(line) for line in result.output.splitlines() if line.strip()]
    # agent_sync prints its own hint line; the gate adds one hint per stage.
    return [line for line in lines if not line.startswith("hint:")] or tail_lines(result.output), ""


def read_budgets(root: Path) -> tuple[int, int]:
    agents, claude = DEFAULT_AGENTS_BUDGET, DEFAULT_CLAUDE_BUDGET
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            section = tomllib.loads(pyproject.read_text(encoding="utf-8-sig")).get("tool", {}).get("fastddd", {})
        except tomllib.TOMLDecodeError as exc:
            raise CannotRun(f"pyproject.toml is not valid TOML: {exc}") from exc
        agents = _positive_int(section.get("agents-token-budget", agents), "agents-token-budget")
        claude = _positive_int(section.get("claude-token-budget", claude), "claude-token-budget")
    return agents, claude


def _positive_int(value: object, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise CannotRun(f"pyproject.toml [tool.fastddd] {key} must be a positive integer, got {value!r}")
    return value


def check_agent_files(root: Path) -> list[tuple[str, str]]:
    """(problem, hint) pairs for AGENTS.md / CLAUDE.md."""
    agents_budget, claude_budget = read_budgets(root)
    problems: list[tuple[str, str]] = []

    agents = root / "AGENTS.md"
    if not agents.is_file():
        problems.append(("AGENTS.md: missing (canonical agent rules, read by every agent)", BUDGET_HINT))
    else:
        tokens = estimate_tokens(agents.read_text(encoding="utf-8-sig", errors="replace"))
        if tokens > agents_budget:
            problems.append((f"AGENTS.md: ~{tokens} est. tokens, budget {agents_budget}", BUDGET_HINT))

    claude = root / "CLAUDE.md"
    if not claude.is_file():
        problems.append((f"CLAUDE.md: missing (it must contain a line `{IMPORT_LINE}`)", CLAUDE_HINT))
    else:
        text = claude.read_text(encoding="utf-8-sig", errors="replace")
        if not has_import_line(text):
            problems.append((f"CLAUDE.md: no `{IMPORT_LINE}` line (import AGENTS.md, do not repeat it)", CLAUDE_HINT))
        tokens = estimate_tokens(text)
        if tokens > claude_budget:
            problems.append((f"CLAUDE.md: ~{tokens} est. tokens, budget {claude_budget}", CLAUDE_HINT))
    return problems


def has_import_line(markdown: str) -> bool:
    """A ``@AGENTS.md`` line that Claude Code evaluates: not in a code block or an HTML comment."""
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", markdown, flags=re.DOTALL)
    fence: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        marker = re.match(r"(`{3,}|~{3,})", stripped)
        if fence is None and marker:
            fence = marker.group(1)
            continue
        if fence is not None:
            if stripped.startswith(fence[0] * len(fence)) and not stripped.strip(fence[0]):
                fence = None
            continue
        indent = len(line) - len(line.lstrip(" "))
        if stripped == IMPORT_LINE and indent < 4 and not line.startswith("\t"):
            return True
    return False
