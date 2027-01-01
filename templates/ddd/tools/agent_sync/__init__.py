"""Single-source agent files: agent/skills and agent/rules -> .claude/, .cursor/, .agents/.

Usage: ``uv run python -m tools.agent_sync [--check] [--root PATH]``.
``run(root, check=True)`` gives the same result in-process (exit code, output lines).
"""

from tools.agent_sync.cli import EXIT_DRIFT, EXIT_ERROR, EXIT_OK, main, run

__all__ = ["EXIT_DRIFT", "EXIT_ERROR", "EXIT_OK", "main", "run"]
