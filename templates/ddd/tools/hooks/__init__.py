"""Claude Code hook entry points (wired in ``.claude/settings.json``).

- ``python -m tools.hooks.stop_gate``: Stop hook, runs ``tools.gate --quick`` when Python files changed.
- ``python -m tools.hooks.guard_files``: PreToolUse hook, refuses secret files, asks before gate/agent files.

Hooks read one JSON object on stdin and answer with JSON on stdout (exit 0). A hook must never break
the session: on an internal error it lets the action proceed (stop) or asks the user (file edit).
"""
