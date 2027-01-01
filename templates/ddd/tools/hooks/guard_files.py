"""PreToolUse hook for Edit|Write|MultiEdit|NotebookEdit: ``python -m tools.hooks.guard_files``.

- deny: ``.env`` / ``.env.*`` (``.env.example`` is fine), key and certificate files, ``secrets/``.
- ask (the user confirms): gate and test configuration (the root ``conftest.py`` and any
  ``conftest.py`` under ``tests/``), ``tools/``, agent rules, generated agent files, the stop
  hook's state in ``.fastddd/``.
- anything else: no output, the normal permission flow applies.

A mistake guard, not a security boundary.
"""

import os
import sys
from pathlib import Path, PurePath
from typing import Any

from tools.hooks.common import emit, project_root, read_payload

DENY = "deny"
ASK = "ask"

KEY_SUFFIXES = (".pem", ".key", ".p12")
KEY_PREFIXES = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")
# A context package may legitimately be called "secrets"; a secrets/ folder elsewhere holds secrets.
CODE_ROOTS = frozenset({"app", "tests"})

GATE_FILES = {
    ".importlinter": "the import contracts",
    "pytest.ini": "the test configuration",
    "pyproject.toml": "dependencies and tool configuration",
    ".claude/settings.json": "the Claude Code hooks and permissions",
    ".claude/settings.local.json": "local Claude Code hooks and permissions",
    "conftest.py": "a root test setup (a conftest can skip or deselect tests)",
    "tests/conftest.py": "the shared test setup",
    "tests/network_guard.py": "the no-network guard for tests",
    "agents.md": "the agent rules read in every session",
    "claude.md": "the Claude Code rules read in every session",
}
GENERATED_PREFIXES = (".claude/skills/", ".cursor/", ".agents/")
GENERATED_REASON = "generated — edit agent/ then run tools.agent_sync"
STATE_PREFIX = ".fastddd/"


def main() -> int:
    try:
        payload = read_payload()
        answer = decide(payload, project_root(payload))
    except Exception as exc:  # never break the session: let the user decide instead
        answer = _answer(ASK, f"FastDDD guard could not check this edit ({type(exc).__name__}: {exc}); confirm it")
    emit(answer)
    return 0


def decide(payload: dict[str, Any], root: Path) -> dict[str, Any] | None:
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return None
    raw = tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path")
    if not isinstance(raw, str) or not raw:
        return None
    base = payload.get("cwd") if isinstance(payload.get("cwd"), str) else str(root)
    verdict = classify(raw, root, base)
    return _answer(*verdict) if verdict else None


def _answer(decision: str, reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def classify(raw: str, root: Path, base: str | None = None) -> tuple[str, str] | None:
    """(decision, reason) for editing ``raw``, or None when the guard has no opinion."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path(base or root) / path
    absolute = os.path.normpath(os.path.abspath(path))
    # Check the path as given and with symlinks resolved: a link must not smuggle an edit past the guard.
    candidates = list(dict.fromkeys([absolute, os.path.realpath(absolute)]))
    roots = list(dict.fromkeys([os.path.abspath(root), os.path.realpath(root)]))

    located = [(candidate, _relative_parts(candidate, roots)) for candidate in candidates]
    for candidate, parts in located:
        reason = _deny_reason(candidate, parts)
        if reason:
            return DENY, reason
    for _, parts in located:
        if parts is not None:
            verdict = _ask_reason(parts)
            if verdict:
                return ASK, verdict
    return None


def _relative_parts(path: str, roots: list[str]) -> list[str] | None:
    """Path parts relative to the project root, or None when outside it."""
    folded = os.path.normcase(path)
    for root in roots:
        folded_root = os.path.normcase(root)
        if folded == folded_root or folded.startswith(folded_root.rstrip(os.sep) + os.sep):
            relative = os.path.relpath(path, root)
            return [part for part in PurePath(relative).parts if part not in ("", ".")]
    return None


def _deny_reason(path: str, parts: list[str] | None) -> str | None:
    # Matching is case-insensitive: on macOS and Windows `.ENV` is the same file as `.env`.
    name = PurePath(path).name.lower()
    shown = "/".join(parts) if parts else path
    env_file = name == ".env" or (name.startswith(".env.") and name != ".env.example")
    secret = env_file or name.endswith(KEY_SUFFIXES) or name.startswith(KEY_PREFIXES)
    if not secret:
        folders = [part.lower() for part in (parts[:-1] if parts is not None else PurePath(path).parts[:-1])]
        secret = "secrets" in folders and not (parts and parts[0].lower() in CODE_ROOTS)
    if not secret:
        return None
    advice = " Document settings in .env.example instead." if env_file else ""
    return f"FastDDD guard: `{shown}` may hold secrets or keys; ask the user to change it by hand.{advice}"


def _ask_reason(parts: list[str]) -> str | None:
    relative = "/".join(parts)
    folded = relative.lower()
    if folded.startswith(GENERATED_PREFIXES):
        return f"FastDDD guard: `{relative}` is {GENERATED_REASON}"
    if folded.startswith(STATE_PREFIX):
        return (
            f"FastDDD guard: `{relative}` is the stop hook's state (its failure counter). "
            "Confirm only if the user asked to reset it."
        )
    what = GATE_FILES.get(folded)
    if what is None and folded.startswith("tests/") and folded.endswith("/conftest.py"):
        what = "test setup (a conftest can skip or deselect tests)"
    if what is not None:
        return (
            f"FastDDD guard: `{relative}` is {what}, which the gate relies on. "
            "Confirm only if this change is intended (never to make a failing gate pass)."
        )
    if folded.startswith("tools/"):
        return f"FastDDD guard: `{relative}` is project tooling (scaffold, gate, agent_sync, hooks). Confirm the edit."
    if folded.startswith("agent/"):
        return (
            f"FastDDD guard: `{relative}` is an agent rule/skill source. Confirm the edit, "
            "then run `uv run python -m tools.agent_sync`."
        )
    return None


if __name__ == "__main__":
    sys.exit(main())
