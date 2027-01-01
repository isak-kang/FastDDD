"""Bounded contexts. One folder per context: domain / application / infrastructure / presentation.

Create a new context with ``uv run python -m tools.scaffold context <name>``.
Contexts must not import each other (enforced by the import contracts in ``.importlinter``).
"""
