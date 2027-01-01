"""Completion gate: ``uv run python -m tools.gate [--quick] [--ci]``.

Stages, in order: structure, lint, imports, agent, test-integrity, tests.
Exit codes: 0 pass, 2 fail, 1 cannot run (tool missing, timeout, crash).

Known limitations (deliberately not closed by the gate):

- Deleted tests, or tests reduced to ``assert True``, pass as long as coverage stays above
  ``[tool.fastddd] coverage-floor``.
- A skip/xfail reason is only required to be present, not to be meaningful (``reason="x"`` passes).
- Raising ``coverage-floor`` or the token budgets in pyproject.toml is not detected; pyproject.toml
  edits are guarded by the PreToolUse hook (the user confirms) and by review in CI.
"""
