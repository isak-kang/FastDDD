"""Hook input/output helpers."""

import json
import os
import sys
from pathlib import Path
from typing import Any


def read_payload(text: str | None = None) -> dict[str, Any]:
    """The hook input object (read from stdin unless ``text`` is given); ``{}`` for empty input."""
    raw = sys.stdin.read() if text is None else text
    if not raw.strip():
        return {}
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("hook input is not a JSON object")
    return payload


def project_root(payload: dict[str, Any]) -> Path:
    """``$CLAUDE_PROJECT_DIR``, else the ``cwd`` of the hook input, else the process cwd."""
    for candidate in (os.environ.get("CLAUDE_PROJECT_DIR"), payload.get("cwd")):
        if isinstance(candidate, str) and candidate:
            return Path(candidate)
    return Path.cwd()


def emit(answer: dict[str, Any] | None) -> None:
    if answer:
        sys.stdout.write(json.dumps(answer))
        sys.stdout.flush()
