"""Code generator for FastDDD projects (stdlib only, never imports ``app``).

    python -m tools.scaffold context <name> [--aggregate <name>] [--prefix /path] [--dry-run]
    python -m tools.scaffold config <name> [--dry-run]

Generated files come from ``templates/`` in this package. The generator never overwrites a file, and it
writes nothing when a check fails. Exit codes: 0 success, 2 user error, 1 unexpected error.
"""
